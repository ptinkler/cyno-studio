"""How much disk each user's files take: their chats' folders (deleted ones kept too), library, imports, characters.

Thumbnails and other caches aren't counted: they are the app's, and can be rebuilt. A total is cached for a minute,
so a burst of uploads walks the folders once.
"""

import os
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from web.core import config
from web.core.metadata import get_db
from web.core.metadata.tenant import reset_tenant, set_tenant
from web.core.resets import on_reset

CACHE_SECONDS = 60

_cache: dict[str, tuple[float, int]] = {}
_lock = threading.Lock()


@on_reset
def forget_all() -> None:
    """Drop every cached total (tests, between runs)."""
    _cache.clear()


def forget(user_id: str) -> None:
    """Drop one user's cached total, so the next look counts again (after a delete, say)."""
    _cache.pop(user_id, None)


def folder_bytes(folder: Path) -> int:
    """The bytes of every file under `folder` (0 when it doesn't exist); links aren't followed."""
    total = 0
    stack = [folder]
    while stack:
        try:
            entries = list(os.scandir(stack.pop()))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue  # gone while we looked
    return total


@contextmanager
def _as(user_id: str) -> Generator[None]:
    token = set_tenant(user_id)
    try:
        yield
    finally:
        reset_tenant(token)


def user_folders(user_id: str) -> list[Path]:
    """Every folder holding the user's files."""
    db = get_db()
    root = config.ROOT_DIR
    with _as(user_id):
        chats = [c.id for c in db.list_conversations(limit=None)] + db.kept_chat_folders()
        characters = [c.id for c in db.list_characters()]
    return [
        *(root / "chat" / conv_id for conv_id in chats),
        *(root / "characters" / str(char_id) for char_id in characters),
        root / "library" / user_id,
        root / "imports" / user_id,
    ]


def used_bytes(user_id: str) -> int:
    """The bytes the user's files take now (counted at most once a minute)."""
    now = time.monotonic()
    with _lock:
        hit = _cache.get(user_id)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    total = sum(folder_bytes(folder) for folder in user_folders(user_id))
    with _lock:
        _cache[user_id] = (now, total)
    return total


def add(user_id: str, size: int) -> None:
    """Count a file just written into the cached total, so the next check sees it before a recount."""
    with _lock:
        if hit := _cache.get(user_id):
            _cache[user_id] = (hit[0], hit[1] + size)
