"""Copy the database next to the media when it lives on another disk (CYNO_DB_DIR): every night, and before a migration.

One snapshot of the data folder then holds both. There is one copy of each kind, replaced only when the new one is
complete.
"""

import logging
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from web.core import config
from web.core.metadata import get_db
from web.core.threads import start_thread

log = logging.getLogger(__name__)

HOUR, MINUTE = 1, 30  # UTC


def copy_path(name: str = "metadata.db") -> Path:
    """Where a copy goes; the nightly one by default."""
    return config.ROOT_DIR / "database-copy" / name


def is_needed() -> bool:
    """Whether the database lives outside the data folder."""
    return not config.DB_PATH.resolve().is_relative_to(config.ROOT_DIR.resolve())


def copy_database(final: Path | None = None) -> Path:
    """Write a copy, replacing the last one; the nightly one by default."""
    final = final or copy_path()
    final.parent.mkdir(parents=True, exist_ok=True, mode=0o700)  # it holds every user's chats and stored keys
    partial = final.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    get_db().copy_to(partial)
    partial.chmod(0o600)
    partial.replace(final)
    return final


def copy_before_migration(version: str) -> None:
    """Keep the database as it is before it is migrated to `version`.

    A failed migration is tried again at every restart: the copy from before the first try stays.
    """
    final = copy_path(f"before-{version}.db")
    if not is_needed() or final.exists():
        return
    copy_database(final)
    log.info("database copied to %s before its migration", final)
    for old in final.parent.glob("before-*.db"):
        if old != final:
            old.unlink()


def seconds_until_due(now: datetime) -> float:
    """How long until the next copy."""
    due = now.replace(hour=HOUR, minute=MINUTE, second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    return (due - now).total_seconds()


def _loop(stop: threading.Event) -> None:
    while not stop.wait(seconds_until_due(datetime.now(UTC))):
        try:
            log.info("database copied to %s", copy_database())
        except Exception:  # one failed copy must not stop the next
            log.exception("copying the database failed")


def start_db_copy() -> threading.Event:
    """Start the nightly copy if it is needed; returns the event that stops it."""
    stop = threading.Event()
    if is_needed():
        start_thread(lambda: _loop(stop), name="db-copy")
        log.info("the database is copied to %s every night at %02d:%02d UTC", copy_path(), HOUR, MINUTE)
    return stop
