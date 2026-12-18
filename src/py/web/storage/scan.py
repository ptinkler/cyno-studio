"""Finding dead files: ones under chat/ and library/ that no user's Media list can show.

Every user's data is looked at (the admin's check), in four groups:

    ownerless   chat/<id>/…    a folder no chat of anyone's has, and no deleted chat kept
    deleting    chat/.deleting-<id>/…    a chat delete that stopped halfway (the next delete clears these too)
    library     library/<file>, library/<uid>/…    a library file outside any user's folder, or of a user gone
    stray       anything else no list shows: a file that isn't a picture, video or sound (and nothing records),
                or one in a subfolder or loose in chat/

Orphaned media in a user's own chat folders isn't dead: that user's Media list shows it. A file changed in the last
hour is left out: it may belong to a chat being made right now.
"""

import os
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from web.core import config
from web.core.metadata import get_db
from web.core.metadata.tenant import reset_tenant, set_tenant
from web.media.index import ORPHAN_GRACE, used_files
from web.media.paths import library_kind
from web.safepath import inside

Group = Literal["ownerless", "deleting", "library", "stray"]
TOPS = ("chat", "library")
DELETING = ".deleting-"
IN_TOP = 2  # parts of a path straight in chat/ or library/ (top, name)
IN_FOLDER = 3  # parts of a path in a chat's or user's folder (top, folder, name)


@contextmanager
def _every_tenant() -> Generator[None]:
    """Database reads over every user's rows, not just the signed-in one's."""
    token = set_tenant(None)
    try:
        yield
    finally:
        reset_tenant(token)


@dataclass(frozen=True)
class Known:
    """What the database says is someone's: every user's chats, kept folders, recorded files, and the users."""

    chats: frozenset[str]
    kept: frozenset[str]
    users: frozenset[str]
    used: frozenset[tuple[str, str]]  # (chat id, file name) a message or library entry records


def load_known() -> Known:
    """Read, from every user's rows, what is someone's."""
    db = get_db()
    with _every_tenant():
        return Known(
            chats=frozenset(c.id for c in db.list_conversations(limit=None)),
            kept=frozenset(db.kept_chat_folders()),
            users=frozenset(db.user_ids()),
            used=frozenset(used_files(db.get_chat_messages_with_media(), db.list_chat_library())),
        )


def _chat_group(parts: tuple[str, ...], known: Known) -> Group | None:
    if len(parts) == IN_TOP:  # loose in chat/
        return "stray"
    folder, name = parts[1], parts[-1]
    if folder.startswith(DELETING):
        return "deleting"
    if folder not in known.chats and folder not in known.kept:
        return "ownerless"
    if len(parts) > IN_FOLDER:
        return "stray"
    return "stray" if library_kind(name) is None and (folder, name) not in known.used else None


def group_of(parts: tuple[str, ...], known: Known) -> Group | None:
    """The group a file is dead in, from its path's parts under the data folder; None when someone can see it."""
    if len(parts) < IN_TOP or parts[0] not in TOPS:
        return None
    if parts[0] == "chat":
        return _chat_group(parts, known)
    if len(parts) == IN_TOP or parts[1] not in known.users:
        return "library"
    return "stray" if len(parts) > IN_FOLDER or library_kind(parts[-1]) is None else None


class DeadFile(BaseModel):
    """One dead file: its path under the data folder (posix), group, size and when it last changed."""

    path: str
    group: Group
    size: int
    modified: str
    kind: str | None  # image / video / audio, for a thumbnail


def _too_new(st: os.stat_result) -> bool:
    return st.st_mtime > time.time() - ORPHAN_GRACE


def _files_under(top: Path) -> Iterator[Path]:
    for folder, _dirs, files in os.walk(top):
        for name in files:
            yield Path(folder) / name


def scan(known: Known) -> list[DeadFile]:
    """Every dead file, by path."""
    root = config.ROOT_DIR
    found: list[DeadFile] = []
    for top in TOPS:
        for path in _files_under(root / top):
            parts = path.relative_to(root).parts
            group = group_of(parts, known)
            try:
                st = path.lstat()
            except OSError:
                continue
            if group is None or _too_new(st) or not path.is_file():
                continue
            modified = datetime.fromtimestamp(st.st_mtime).astimezone().isoformat()
            found.append(
                DeadFile(
                    path="/".join(parts), group=group, size=st.st_size, modified=modified, kind=library_kind(path.name)
                )
            )
    found.sort(key=lambda f: f.path)
    return found


def dead_path(rel: str, known: Known) -> tuple[Path, Group]:
    """The file a dead path names, checked again now (404 if it isn't one: someone's, too new, gone, or outside)."""
    parts = PurePosixPath(rel).parts
    group = group_of(parts, known) if ".." not in parts else None
    path = inside(config.ROOT_DIR, *parts) if group else None
    try:
        st = path.lstat() if path else None
    except OSError:
        st = None
    if path is None or group is None or st is None or not path.is_file() or _too_new(st):
        raise HTTPException(404, "Not a dead file")
    return path, group


def _live_folder(parts: tuple[str, ...], known: Known) -> bool:
    """Whether a folder is someone's own: a chat's, a kept one, or a user's library."""
    if len(parts) != IN_TOP:
        return False
    if parts[0] == "chat":
        return parts[1] in known.chats or parts[1] in known.kept
    return parts[1] in known.users


def drop_empty_folders(path: Path, known: Known) -> None:
    """Remove the dead folders a delete emptied (an ownerless chat's, a gone user's), never a live one."""
    root = config.ROOT_DIR
    folder = path.parent
    while folder.parent != root and not _live_folder(folder.relative_to(root).parts, known):
        try:
            folder.rmdir()  # only when empty
        except OSError:
            return
        folder = folder.parent
