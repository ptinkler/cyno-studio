"""Once a day, delete chat exports (import zips) nobody has touched for a week; never one an import is reading."""

import logging
import threading
import time
from pathlib import Path

from web.core import config
from web.core.threads import start_thread
from web.storage import usage
from web.transfer.chatgpt import routes as imports

log = logging.getLogger(__name__)

KEEP_SECONDS = 7 * 24 * 3600
INTERVAL_SECONDS = 24 * 3600
FIRST_RUN_SECONDS = 600


def _old_zips(folder: Path, cutoff: float) -> list[Path]:
    """The zips straight in `folder` last changed before `cutoff`."""
    out: list[Path] = []
    for path in folder.glob("*.zip"):
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                out.append(path)
        except OSError:
            continue
    return out


def delete_old_imports(now: float | None = None) -> list[Path]:
    """Delete every user's week-old import zips (except one being imported); returns what went."""
    root = config.ROOT_DIR / "imports"
    cutoff = (now or time.time()) - KEEP_SECONDS
    gone: list[Path] = []
    folders = [p for p in root.iterdir() if p.is_dir()] if root.is_dir() else []
    for folder in folders:
        busy = imports.importing(folder.name)
        for path in _old_zips(folder, cutoff):
            if path.name == busy:
                continue
            try:
                path.unlink()
            except OSError:
                continue
            gone.append(path)
        usage.forget(folder.name)
    if gone:
        log.info("deleted %d import zip(s) older than a week", len(gone))
    return gone


def _loop(stop: threading.Event) -> None:
    wait = FIRST_RUN_SECONDS
    while not stop.wait(wait):
        wait = INTERVAL_SECONDS
        try:
            delete_old_imports()
        except Exception:  # one bad pass must not stop the next
            log.exception("import cleanup failed")


def start_storage_cleanup() -> threading.Event:
    """Start the daily cleanup thread; returns the event that stops it."""
    stop = threading.Event()
    start_thread(lambda: _loop(stop), name="storage-cleanup")
    return stop
