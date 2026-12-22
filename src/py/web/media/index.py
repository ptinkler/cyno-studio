"""The media index: every library upload, recorded chat media and orphaned file, built and cached per user."""

import itertools
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from web.core import config
from web.core.metadata import (
    ChatLibraryItem,
    ChatMessage,
    MediaItem,
    MetadataDB,
    current_tenant,
    get_db,
    iso,
    media_change_count,
)
from web.core.resets import on_reset
from web.core.threads import start_as_caller
from web.jsonutil import as_list, as_number, as_object, as_objects, as_str
from web.media.digest import file_digest
from web.media.durations import known_duration
from web.media.folders import Folders, entry_mtime_iso, stat_of
from web.media.paths import ChatRef, LibraryEntry, chat_dir, library_dir, library_kind, media_thumb_url

if TYPE_CHECKING:
    from web.types import JsonValue

# A new chat file isn't orphaned until it's this old (s): attachments wait in
# the composer, and generations are written before their message records them
ORPHAN_GRACE = 3600


UPLOAD_PREFIXES = ("up_", "upv_", "upa_")  # what an uploaded picture, video and sound are saved as
PARAM_FILES = ("first_frame", "last_frame", "source_video")  # chat media params naming one file


def library_entry(path: Path, created_at: str | None) -> LibraryEntry:
    """The row for one file uploaded straight to the library."""
    kind = library_kind(path)
    return LibraryEntry(
        id=f"lib:{path.name}",
        kind=kind,
        source="upload",
        origin="library",
        name=path.name,
        url=f"/api/media/library/{path.name}",
        thumb_url=media_thumb_url(f"lib:{path.name}"),
        created_at=created_at,
        duration=known_duration(path, kind),
    )


def library_items(folders: Folders | None = None) -> list[LibraryEntry]:
    """The images uploaded straight to the library."""
    d = library_dir()
    found = (folders or Folders()).files(d)
    return [library_entry(d / name, entry_mtime_iso(e)) for name, e in found.items() if library_kind(name)]


class _ChatRecords:
    """The rows for media that chat messages and detached library entries record, one per file name.

    Keyed by file name alone: a branched chat links its media in under the same names (web/chat/routes.py
    api_fork_conversation), so each shows once, in the oldest chat that still has it, naming every chat it's in.
    """

    def __init__(self, titles: dict[str, str], folders: Folders) -> None:
        self.titles = titles
        self.folders = folders
        self.items: dict[str, LibraryEntry] = {}
        self.seen_in: dict[str, list[str]] = defaultdict(list)  # each file's chats, newest first

    def add(
        self,
        conv_id: str,
        item: MediaItem,
        created_at: datetime,
        *,
        message_id: int | None = None,
        replace: bool = False,
    ) -> None:
        """Record a file in a chat; with `replace`, this (older) record becomes the row."""
        file = as_str(item.get("file"))
        if not file or item.get("status") != "done" or item.get("kind") == "transcript":
            return  # a transcript (.srt) is no picture, video or sound for the library
        if not self.folders.file(chat_dir(conv_id) / file):
            return
        if conv_id not in self.seen_in[file]:
            self.seen_in[file].append(conv_id)
        if file not in self.items or replace:
            self.items[file] = self._row(conv_id, file, item, created_at, message_id)

    def _row(
        self, conv_id: str, file: str, item: MediaItem, created_at: datetime, message_id: int | None
    ) -> LibraryEntry:
        kind = as_str(item.get("kind")) or library_kind(file)
        return LibraryEntry(
            id=f"chat:{conv_id}:{file}",
            kind=kind,
            duration=known_duration(chat_dir(conv_id) / file, kind),
            source="upload" if item.get("source") == "upload" else "generated",
            origin="chat",
            name=file,
            url=f"/api/chat/media/{conv_id}/{file}",
            thumb_url=media_thumb_url(f"chat:{conv_id}:{file}"),
            created_at=iso(created_at),
            conversation_id=conv_id,
            conversation_title=self.titles.get(conv_id),
            prompt=as_str(item.get("prompt")),
            model=as_str(item.get("model")),
            cost=as_number(item.get("cost")),
            params=as_object(item.get("params")) or None,
            message_id=message_id,
            media_id=as_str(item.get("id")) if message_id is not None else None,
            favourite=item.get("favourite") is True,
        )

    def rows(self) -> list[LibraryEntry]:
        """The rows, each naming every chat its file is in (oldest first)."""
        for file, entry in self.items.items():
            entry["chats"] = chat_refs(reversed(self.seen_in[file]), self.titles)
        return list(self.items.values())


def chat_records(
    msgs: list[ChatMessage], lib_items: list[ChatLibraryItem], titles: dict[str, str], folders: Folders | None = None
) -> list[LibraryEntry]:
    """The media each chat message and detached library entry records."""
    records = _ChatRecords(titles, folders or Folders())
    for msg in msgs:  # newest first, so older copies win
        for item in msg.media:
            records.add(msg.conversation_id, item, msg.created_at, message_id=msg.id, replace=True)
    for lib in lib_items:  # media detached from its message by older edits/retries
        records.add(lib.conversation_id, lib.item, lib.created_at)
    return records.rows()


def chat_refs(conv_ids: Iterable[str], titles: dict[str, str]) -> list[ChatRef]:
    """The user's chats among these ids (oldest first, as given), with their titles."""
    return [ChatRef(id=c, title=titles.get(c)) for c in dict.fromkeys(conv_ids) if c in titles]


def referenced_files(item: MediaItem) -> list[str]:
    """Return files referenced by a chat media item and its versions.

    Includes source references retained for retries and replaced images retained
    for version navigation.
    """
    files: list[JsonValue] = [item.get("file")]
    for source in (item, *as_objects(item.get("versions"))):
        params = as_object(source.get("params"))
        named = (as_object(i).get("file") for i in as_list(params.get("ref_items")))
        files += [source.get("file"), *as_list(params.get("refs")), *(params.get(k) for k in PARAM_FILES), *named]
    return [f for f in files if isinstance(f, str) and f]


def file_in_use(db: MetadataDB, conv_id: str, name: str) -> bool:
    """Whether a message or detached library entry of this chat still uses the file (picture, reference, frame)."""
    return any(name in referenced_files(i) for m in db.get_chat_messages(conv_id) for i in m.media) or any(
        lib.conversation_id == conv_id and name in referenced_files(lib.item) for lib in db.list_chat_library()
    )


def remove_unused_file(db: MetadataDB, conv_id: str, path: Path) -> bool:
    """Delete a chat's file unless something in the chat still uses it; True when it was deleted.

    Call it after the record that held the file is gone. Another picture of the chat that took this one as its
    reference keeps it: the reference would break (redo, "use settings") if the file went.
    """
    if file_in_use(db, conv_id, path.name):
        return False
    path.unlink(missing_ok=True)
    forget_file_urls(f"/api/chat/media/{conv_id}/{path.name}")
    return True


def used_files(msgs: list[ChatMessage], lib_items: list[ChatLibraryItem]) -> set[tuple[str, str]]:
    """Every (conversation id, file name) that a message or library entry records."""
    used: set[tuple[str, str]] = set()
    for msg in msgs:
        used.update((msg.conversation_id, f) for i in msg.media for f in referenced_files(i))
    for lib in lib_items:
        used.update((lib.conversation_id, f) for f in referenced_files(lib.item))
    return used


def _orphan_item(p: Path, created_at: str | None, conv_id: str, kind: str, titles: dict[str, str]) -> LibraryEntry:
    """The library row for one unrecorded file in a chat's folder."""
    media_id = f"chat:{conv_id}:{p.name}"
    return LibraryEntry(
        id=media_id,
        kind=kind,
        source="upload" if p.name.startswith(UPLOAD_PREFIXES) else "generated",
        origin="orphan",
        name=p.name,
        url=f"/api/chat/media/{conv_id}/{p.name}",
        thumb_url=media_thumb_url(media_id),
        created_at=created_at,
        duration=known_duration(p, kind),
        conversation_id=conv_id if conv_id in titles else None,
        conversation_title=titles.get(conv_id),
        chats=chat_refs([conv_id], titles),
    )


def _orphans_in(
    folder: Path, used: set[tuple[str, str]], cutoff: float, titles: dict[str, str], folders: Folders
) -> list[LibraryEntry]:
    """The old-enough, unrecorded media files in one chat folder."""
    items: list[LibraryEntry] = []
    for name, entry in folders.files(folder).items():
        kind = library_kind(name) if (folder.name, name) not in used else None
        st = stat_of(entry) if kind else None
        if kind and st and st.st_mtime <= cutoff:
            items.append(_orphan_item(folder / name, entry_mtime_iso(entry), folder.name, kind, titles))
    return items


def _chat_orphans(
    msgs: list[ChatMessage], lib_items: list[ChatLibraryItem], titles: dict[str, str], folders: Folders
) -> list[LibraryEntry]:
    """Files in chat folders that no message or library entry records."""
    root = config.ROOT_DIR / "chat"
    if not root.is_dir():
        return []
    used = used_files(msgs, lib_items)
    cutoff = time.time() - ORPHAN_GRACE
    items: list[LibraryEntry] = []
    # Only the current user's chats and the deleted ones of theirs that kept their files (both tenant-scoped),
    # so one user's orphan scan never lists another user's files.
    for conv_id in [*titles, *get_db().kept_chat_folders()]:
        if conv_id.startswith("."):  # .deleting-<id>: a deleted chat's files, going
            continue
        items.extend(_orphans_in(root / conv_id, used, cutoff, titles, folders))
    return items


_ORIGIN_RANK = {"library": 0, "chat": 1, "orphan": 2}


def _item_path(item: LibraryEntry) -> Path | None:
    """The file a row shows."""
    if item["origin"] == "library":
        return library_dir() / item["name"]
    conv_id = item.get("conversation_id")
    return chat_dir(conv_id) / item["name"] if conv_id else None


def _by_size(items: list[LibraryEntry], folders: Folders) -> list[list[tuple[LibraryEntry, Path]]]:
    """Rows grouped by their file's size; only groups of several can hold a duplicate."""
    sizes: dict[int, list[tuple[LibraryEntry, Path]]] = defaultdict(list)
    for item in items:
        path = _item_path(item)
        entry = folders.file(path) if path else None
        st = stat_of(entry) if entry else None
        if path and st:  # one gone since it was listed stays as it is
            sizes[st.st_size].append((item, path))
    return [g for g in sizes.values() if len(g) > 1]


def _same_picture_groups(items: list[LibraryEntry], folders: Folders) -> list[list[LibraryEntry]]:
    """Rows whose files hold the same bytes (only files of one size are read)."""
    groups: list[list[LibraryEntry]] = []
    for same_size in _by_size(items, folders):
        by_digest: dict[str, list[LibraryEntry]] = defaultdict(list)
        for item, path in same_size:
            if digest := file_digest(path):
                by_digest[digest].append(item)
        groups.extend(g for g in by_digest.values() if len(g) > 1)
    return groups


def _all_chats(group: list[LibraryEntry]) -> list[ChatRef]:
    """Every chat any of these copies is in, oldest copy first, each once."""
    oldest_first = sorted(group, key=lambda i: as_str(i.get("created_at")) or "")
    return list({r["id"]: r for i in oldest_first for r in i.get("chats", [])}.values())


def without_duplicates(items: list[LibraryEntry], folders: Folders | None = None) -> list[LibraryEntry]:
    """The list with each picture once, however many times it was uploaded or copied into a chat.

    An upload is stored under its content hash, so using a library picture in a chat, or uploading it
    to several chats, leaves identical files in different folders. The library's own copy stays; failing
    that the oldest recorded one.
    """
    hidden: set[str] = set()
    for group in _same_picture_groups(items, folders or Folders()):
        keep = min(group, key=lambda i: (_ORIGIN_RANK[i["origin"]], as_str(i.get("created_at")) or ""))
        hidden.update(i["id"] for i in group if i is not keep)
        keep["chats"] = _all_chats(group)  # the one row left names every chat the picture is in
    return [i for i in items if i["id"] not in hidden]


def build_items(db: MetadataDB) -> list[LibraryEntry]:
    """Build the complete library, newest first.

    Fetches chat messages and detached library entries once for both the
    recorded-media and orphan passes. A picture kept in several places is listed once.
    """
    msgs = db.get_chat_messages_with_media()  # newest first (id desc)
    lib_items = db.list_chat_library()
    titles = db.conversation_titles()
    folders = Folders()  # each folder read once for the whole build
    items = [
        *library_items(folders),
        *chat_records(msgs, lib_items, titles, folders),
        *_chat_orphans(msgs, lib_items, titles, folders),
    ]
    items.sort(key=lambda i: as_str(i.get("created_at")) or "", reverse=True)
    return without_duplicates(items, folders)


# The built list, cached so paging and filtering never rebuild it (scanning the user's chat folders and the chat DB
# takes seconds on network storage). Keyed on (ROOT_DIR, tenant) so one user never sees another's list, and tests
# (each with their own ROOT_DIR) stay isolated. It goes stale after a write that changes what it shows (see
# web/core/metadata/media_changes.py), after a library change, and after a short TTL (files that changed with no
# write). A stale list is still served at once while a fresh one is built in the background: only the very first
# build makes a request wait. Uploads, deletes and finished generations patch the cached list in place, so they show
# straight away; a patch is kept until a build that started after it lands, and re-applied to any build that started
# before it (that build's snapshot may not have it).
_LIST_TTL = 30.0

type _Key = tuple[Path, str | None]
type _Patch = Callable[[list[LibraryEntry]], list[LibraryEntry]]


@dataclass
class _ListCacheEntry:
    """A built media list and when (monotonic seconds) it was built."""

    at: float
    changes: int  # media_change_count() when the build began: a change during the build leaves it stale
    items: list[LibraryEntry]


_list_cache: dict[_Key, _ListCacheEntry] = {}
_patches: dict[_Key, list[tuple[int, _Patch]]] = {}  # (sequence number, patch), oldest first
_seq = itertools.count()  # orders patches and build starts
_building: set[_Key] = set()
_lock = threading.Lock()


def in_background(work: Callable[[], None]) -> None:
    """Run `work` on its own thread, in this request's context (its tenant). Tests replace it to run inline."""
    start_as_caller(work, name="media-list-build")


def _key() -> _Key:
    return (config.ROOT_DIR, current_tenant())


def _stale(entry: _ListCacheEntry) -> bool:
    return entry.changes != media_change_count() or time.monotonic() - entry.at > _LIST_TTL


def _build(key: _Key) -> _ListCacheEntry:
    with _lock:
        seen = next(_seq)  # each patch before this was made after its write, so this build reads it from the DB
    entry = _ListCacheEntry(at=time.monotonic(), changes=media_change_count(), items=build_items(get_db()))
    with _lock:
        later = [(n, p) for n, p in _patches.get(key, []) if n > seen]
        for _, patch in later:
            entry.items = patch(entry.items)
        _patches[key] = later
        _list_cache[key] = entry
    return entry


def _rebuild(key: _Key) -> None:
    try:
        _build(key)
    finally:
        with _lock:
            _building.discard(key)


def listing() -> tuple[list[LibraryEntry], bool]:
    """The current user's media list, newest first, and whether it is up to date.

    A stale list comes back at once while it is rebuilt in the background; ask again shortly for the fresh one.
    """
    key = _key()
    entry = _list_cache.get(key)
    if entry is None:
        return _build(key).items, True
    if not _stale(entry):
        return entry.items, True
    with _lock:
        start = key not in _building
        _building.add(key)
    if start:
        in_background(lambda: _rebuild(key))
    entry = _list_cache[key]  # already rebuilt when the work ran inline
    return entry.items, not _stale(entry)


def all_items() -> list[LibraryEntry]:
    """The complete media list for the current user, newest first (possibly a little stale; see `listing`)."""
    return listing()[0]


@on_reset
def _forget_lists() -> None:
    with _lock:
        _list_cache.clear()
        _patches.clear()
        _building.clear()


def invalidate_list() -> None:
    """Mark the cached lists stale: the next request still gets them, and starts a rebuild."""
    for entry in _list_cache.values():
        entry.at = -_LIST_TTL


def _patch(patch: _Patch) -> None:
    """Apply `patch` to the current user's cached list now, and to a build already under way when it lands."""
    key = _key()
    with _lock:
        _patches.setdefault(key, []).append((next(_seq), patch))
        entry = _list_cache.get(key)
        if entry:
            entry.items = patch(entry.items)


def _newest_first(items: list[LibraryEntry]) -> list[LibraryEntry]:
    return sorted(items, key=lambda i: as_str(i.get("created_at")) or "", reverse=True)


def remember_item(item: LibraryEntry) -> None:
    """Put a new item (an upload) at the top of the current user's cached list, so it shows before any rebuild."""
    _patch(lambda items: items if any(i["id"] == item["id"] for i in items) else [item, *items])


def remember_message_media(msg: ChatMessage) -> None:
    """Put a chat message's media (a generation that just finished) into the cached list straight away.

    Its database write made the list stale, so the next request would otherwise get the old list, without the file.
    """
    fresh = chat_records([msg], [], get_db().conversation_titles())
    ids = {i["id"] for i in fresh}
    _patch(lambda items: _newest_first([*fresh, *(i for i in items if i["id"] not in ids)]))


def forget_items(ids: set[str]) -> None:
    """Take deleted items out of the current user's cached list straight away."""
    _patch(lambda items: [i for i in items if i["id"] not in ids])


def forget_file_urls(url: str) -> None:
    """Take a deleted file's rows out of the cached list; a `url` ending in "/" means everything under it."""

    def gone(item: LibraryEntry) -> bool:
        found = as_str(item.get("url")) or ""
        return found.startswith(url) if url.endswith("/") else found == url

    _patch(lambda items: [i for i in items if not gone(i)])


def origin_label(item: LibraryEntry) -> str:
    """Where an item is from, for search — mirrors mediaOrigin in the frontend."""
    origin = item.get("origin")
    if origin == "chat":
        return as_str(item.get("conversation_title")) or "Chat"
    if origin == "orphan":
        title = as_str(item.get("conversation_title"))
        return f"{title} (orphaned)" if title else "Orphaned"
    return "Library"


def item_matches(item: LibraryEntry, kind: str, source: str, origin: str, q: str) -> bool:
    """Whether an item passes the list's kind / source / origin filters and the search text."""
    if kind != "all" and item.get("kind") != kind:
        return False
    if source != "all" and item.get("source") != source:
        return False
    if origin != "all" and item.get("origin") != origin:
        return False
    if not q:
        return True
    texts = (as_str(item.get("prompt")), as_str(item.get("name")), origin_label(item))
    return any(s and q in s.lower() for s in texts)
