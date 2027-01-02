"""Importing this app's own chat export (export.py), from here or another server."""

import json
import logging
import zipfile
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal, TypedDict, cast

from pydantic import TypeAdapter

from web.chat import CHAT_PREVIEW_SIZE, ConversationCreate, api_create_conversation, conversation_dir
from web.core.clock import local_now
from web.core.metadata import from_json, get_db
from web.core.metadata.imports import ImportStamp
from web.core.metadata.models import ChatConversation
from web.core.threads import start_thread
from web.media.thumbs import THUMB_SIZE, make_thumb
from web.transfer.export import FORMAT, MANIFEST, VERSION
from web.transfer.limits import EntryTooLargeError, copy_entry, is_media_file
from web.types import JsonValue
from web.uploads.files import safe_filename

if TYPE_CHECKING:
    from web.core.metadata.imports import NativeLibraryItem, NativeMessage

log = logging.getLogger(__name__)

SOURCE = "cyno"  # import_source of the chats brought in
_MANIFEST = TypeAdapter(dict[str, JsonValue])

type Outcome = Literal["new", "updated", "unchanged", "deleted", "empty"]


class ImportStats(TypedDict):
    """Counters of one import run, shown as its progress."""

    total: int
    processed: int
    new: int
    updated: int
    unchanged: int
    deleted: int
    empty: int
    images: int
    failed: list[dict[str, JsonValue]]


def is_export(zf: zipfile.ZipFile) -> bool:
    """Whether a zip is a chat export."""
    return MANIFEST in zf.namelist()


def _when(value: JsonValue) -> datetime | None:
    """A stored timestamp back as naive server-local time, as the database keeps them."""
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def _str(value: JsonValue) -> str | None:
    return value if isinstance(value, str) else None


def _num(value: JsonValue) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _obj(value: JsonValue) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _space_id(name: str | None, cache: dict[str, int]) -> int | None:
    if not name:
        return None
    key = name.strip().lower()
    if key not in cache:
        db = get_db()
        space = next((s for s in db.list_spaces() if s.name.strip().lower() == key), None) or db.save_space(
            name=name.strip()
        )
        cache[key] = space.id
    return cache[key]


def _new_conversation(data: Mapping[str, JsonValue], spaces: dict[str, int]) -> ChatConversation:
    """Make the chat here, like one started in its space, carrying its own settings."""
    made = api_create_conversation(
        ConversationCreate(
            title=_str(data.get("title")),
            kind=_str(data.get("kind")),
            text_model=_str(data.get("text_model")),
            image_model=_str(data.get("image_model")),
            video_model=_str(data.get("video_model")),
            space_id=_space_id(_str(data.get("space")), spaces),
        )
    )
    settings = data.get("settings")
    conv = get_db().update_conversation(
        made.id,
        import_source=SOURCE,
        import_id=_str(data.get("id")),
        pinned=data.get("pinned") is True,
        settings_json=json.dumps(settings) if isinstance(settings, dict) and settings else None,
        inherited_cost=_num(data.get("inherited_cost")),
        inherited_credits=_num(data.get("inherited_credits")),
        created_at=_when(data.get("created_at")) or local_now(),
    )
    if conv is None:
        raise LookupError(made.id)
    return conv


def _messages(data: Mapping[str, JsonValue]) -> list["NativeMessage"]:
    rows: list[NativeMessage] = []
    raw = data.get("messages")
    for m in sorted((_obj(x) for x in (raw if isinstance(raw, list) else [])), key=lambda x: _num(x.get("id")) or 0):
        msg_id, role = m.get("id"), _str(m.get("role"))
        if not isinstance(msg_id, int) or role not in ("user", "assistant"):
            continue
        parent = m.get("parent_id")
        media = m.get("media")
        status = _str(m.get("status")) or "done"
        rows.append(
            {
                "import_id": str(msg_id),
                "parent_import_id": str(parent) if isinstance(parent, int) else None,
                "role": role,
                "content": _str(m.get("content")) or "",
                "media": [from_json(_obj(i)) for i in media if isinstance(i, dict)] if isinstance(media, list) else [],
                "model": _str(m.get("model")),
                "mode": _str(m.get("mode")) or "auto",
                "lane": _str(m.get("lane")),
                # A reply mid-stream when exported won't finish here
                "status": "error" if status == "streaming" else status,
                "error": "Still being written when exported" if status == "streaming" else _str(m.get("error")),
                "cost": _num(m.get("cost")),
                "text_versions_json": _str(m.get("text_versions_json")),
                "questions_json": _str(m.get("questions_json")),
                "created_at": _when(m.get("created_at")) or local_now(),
            }
        )
    return rows


def _settle_pending(rows: list["NativeMessage"]) -> None:
    """A generation still running when exported won't be polled here: mark it failed, not stuck."""
    for row in rows:
        for item in row["media"]:
            if item.get("status") == "pending":
                item.update(status="error", error="Still being made when exported", job_id=None)


def _library(data: Mapping[str, JsonValue]) -> list["NativeLibraryItem"]:
    out: list[NativeLibraryItem] = []
    raw = data.get("library")
    for lib in (_obj(x) for x in (raw if isinstance(raw, list) else [])):
        media_id, item = _str(lib.get("media_id")), _obj(lib.get("item"))
        if not media_id or not item:
            continue
        now = local_now()
        out.append(
            {
                "media_id": media_id,
                "item": from_json(item),
                "created_at": _when(lib.get("created_at")) or now,
                "detached_at": _when(lib.get("detached_at")) or now,
            }
        )
    return out


def _copy_files(zf: zipfile.ZipFile, src_id: str, conv_id: str, stats: ImportStats) -> list[Path]:
    """The chat's files into its folder here; ones already there are left alone."""
    folder = conversation_dir(conv_id)
    prefix = f"chats/{src_id}/"
    written: list[Path] = []
    for name in zf.namelist():
        if not name.startswith(prefix) or name.endswith("/"):
            continue
        file = safe_filename(name[len(prefix) :])
        target = folder / file
        if not is_media_file(file) or target.exists():
            continue  # a chat's folder holds pictures, videos and audio, so that is all that is unpacked
        try:
            copy_entry(zf, name, target)
        except (EntryTooLargeError, zipfile.BadZipFile):
            log.warning("import: skipped %s (too large or damaged)", name)
            continue
        written.append(target)
        stats["images"] += 1
    return written


class _Importer:
    """One export's import: what's here already, and the spaces made along the way."""

    def __init__(self, zf: zipfile.ZipFile, stats: ImportStats) -> None:
        db = get_db()
        self.zf, self.stats = zf, stats
        self.imported = db.get_imported_conversations(SOURCE)
        self.skips = db.get_import_skips(SOURCE)
        self.spaces: dict[str, int] = {}
        self.written: list[Path] = []

    def chat(self, data: Mapping[str, JsonValue]) -> Outcome:
        """Import one chat: "new", "updated", "unchanged", "deleted" or "empty"."""
        src_id = _str(data.get("id"))
        updated = _when(data.get("updated_at"))
        stamp = updated.timestamp() if updated else None
        if not src_id:
            return "empty"
        if src_id in self.skips:
            return "deleted"
        conv = self.imported.get(src_id)
        if conv and conv.import_updated_at == stamp:
            return "unchanged"
        rows = _messages(data)
        if conv is None and not rows:
            return "empty"
        target = conv or _new_conversation(data, self.spaces)
        _settle_pending(rows)
        self.written += _copy_files(self.zf, src_id, target.id, self.stats)
        leaf = data.get("current_leaf_id")
        added, changed = get_db().add_native_import(
            target.id,
            rows,
            _library(data),
            str(leaf) if isinstance(leaf, int) else None,
            ImportStamp(stamp, updated),
        )
        if conv is None:
            return "new"
        return "updated" if added or changed else "unchanged"


class NotAChatExportError(ValueError):
    """The zip is not one of this app's chat exports."""

    def __init__(self) -> None:
        """Name the file that makes it one."""
        super().__init__(f"Not a chat export: it has no {MANIFEST}")


class ExportTooNewError(ValueError):
    """The export was written by a newer version of the app than this server."""

    def __init__(self) -> None:
        """Build the fixed message."""
        super().__init__("This export is from a newer version of the app — update this server first")


def _fresh_stats(progress: dict[str, JsonValue] | None) -> ImportStats:
    """Zero the import counters (in `progress` when given, so a poller sees them move)."""
    stats = cast("ImportStats", progress if progress is not None else {})
    stats.update(total=0, processed=0, new=0, updated=0, unchanged=0, deleted=0, empty=0, images=0, failed=[])
    return stats


def _conversations(zf: zipfile.ZipFile) -> list[dict[str, JsonValue]]:
    """The chats in an export, refusing a zip that isn't one or is from a newer version."""
    if not is_export(zf):
        raise NotAChatExportError
    manifest = _MANIFEST.validate_json(zf.read(MANIFEST))
    if manifest.get("format") != FORMAT:
        raise NotAChatExportError
    version = manifest.get("version")
    if not isinstance(version, int) or version > VERSION:
        raise ExportTooNewError
    raw = manifest.get("conversations")
    return [_obj(c) for c in (raw if isinstance(raw, list) else [])]


def run_import(path: Path, progress: dict[str, JsonValue] | None = None) -> ImportStats:
    """Import the export at `path`; returns (and keeps `progress` up to date with) what became of its chats."""
    stats = _fresh_stats(progress)
    with zipfile.ZipFile(path) as zf:
        chats = _conversations(zf)
        stats["total"] = len(chats)
        importer = _Importer(zf, stats)
        for data in chats:
            try:
                stats[importer.chat(data)] += 1
            except Exception as e:  # one bad chat shouldn't stop the rest
                log.exception("importing one chat from the export failed")
                stats["failed"].append({"title": data.get("title"), "error": str(e)})
            stats["processed"] += 1
    if importer.written:
        start_thread(lambda: _warm_thumbnails(importer.written), name="import-thumbs")
    return stats


def _warm_thumbnails(paths: list[Path]) -> None:
    """Make the new images' grid thumbnails and chat previews now, one at a time in the background.

    So opening the chats and the Media page later doesn't wait for hundreds of them to be made.
    """
    for path in paths:
        for size in (THUMB_SIZE, CHAT_PREVIEW_SIZE):
            make_thumb(path, size)
