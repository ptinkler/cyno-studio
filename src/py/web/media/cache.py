"""Derived facts about media files, cached beside the thumbnails.

A video's length is read by opening the file with OpenCV, which on network or slow
storage costs a fraction of a second each — enough to make listing a library of videos take
the best part of a minute. The answers are kept here rather than in the
metadata database: this is a cache of what's on disk, not anything a user
wrote, so it lives with the thumbnails under <data>/cache, where deleting the
folder wipes it and nothing is left among real records.

It can't grow unchecked:

  • the file's path is the primary key, so a re-encoded file replaces its row
    instead of adding one — at most one row per file that exists;
  • deleting media drops its row, next to the thumbnail it already deletes;
  • a sweep on first use drops rows whose file has since gone.

Every call degrades to "not cached" if the file can't be opened or read: it's
a cache, so losing it costs time, never correctness.
"""

import logging
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import cast

from web.core import config
from web.core.resets import on_reset
from web.core.threads import start_thread

log = logging.getLogger(__name__)

_SCHEMA = "CREATE TABLE IF NOT EXISTS durations (path TEXT PRIMARY KEY, mtime_ns INTEGER, seconds REAL)"
# A picture's or video's width and height (for the library's Shape filter), kept the same way
_SIZES_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS sizes (path TEXT PRIMARY KEY, mtime_ns INTEGER, width INTEGER, height INTEGER)"
)
_TIMEOUT = 5.0
_swept = threading.Event()  # set once the stale-row sweep has been started
_sweep_lock = threading.Lock()


def db_path() -> Path:
    """Return the SQLite file path used for cached media durations."""
    # Read config at call time so tests can redirect the data directory
    return config.cache_dir() / "media-cache.sqlite"


def _with_db[T, D](work: Callable[[sqlite3.Connection], T], default: D) -> T | D:
    """Run `work` against the cache, or return `default` if it can't be used.

    The connection is opened per call: these happen once per process, once per
    filled page and once per delete, so there's nothing to gain from a shared
    one and a lock to hold. Any failure — a missing folder, a locked or corrupt
    file — is reported and shrugged off, because a cache must never break the
    request that used it.
    """
    conn: sqlite3.Connection | None = None
    try:
        path = db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=_TIMEOUT)
        conn.execute(_SCHEMA)
        conn.execute(_SIZES_SCHEMA)
        result = work(conn)
        conn.commit()
    except (OSError, sqlite3.Error) as e:  # cache failures must not break the request
        log.warning("media cache unusable (%s) — lengths will be read from the files", e)
        return default
    else:
        return result
    finally:
        if conn is not None:
            conn.close()


def _rows(conn: sqlite3.Connection, query: str) -> list[tuple[str, int, float | None]]:
    """Every row of a durations query (SQLite hands rows back untyped)."""
    return cast("list[tuple[str, int, float | None]]", conn.execute(query).fetchall())


def durations() -> dict[str, tuple[int, float | None]]:
    """Every known length: path → (the mtime it was read at, seconds)."""
    read = "SELECT path, mtime_ns, seconds FROM durations"
    empty: dict[str, tuple[int, float | None]] = {}
    return _with_db(lambda c: {path: (mtime_ns, seconds) for path, mtime_ns, seconds in _rows(c, read)}, empty)


def remember(rows: list[tuple[str, int, float | None]]) -> None:
    """Record lengths just read, one transaction for the lot."""
    if rows:
        _with_db(lambda c: c.executemany("INSERT OR REPLACE INTO durations VALUES (?, ?, ?)", rows), None)


def sizes() -> dict[str, tuple[int, int, int]]:
    """Every known size: path → (the mtime it was read at, width, height)."""
    query = "SELECT path, mtime_ns, width, height FROM sizes"

    def read(c: sqlite3.Connection) -> dict[str, tuple[int, int, int]]:
        rows = cast("list[tuple[str, int, int, int]]", c.execute(query).fetchall())
        return {path: (mtime_ns, w, h) for path, mtime_ns, w, h in rows}

    empty: dict[str, tuple[int, int, int]] = {}
    return _with_db(read, empty)


def remember_sizes(rows: list[tuple[str, int, int, int]]) -> None:
    """Record sizes just read, one transaction for the lot."""
    if rows:
        _with_db(lambda c: c.executemany("INSERT OR REPLACE INTO sizes VALUES (?, ?, ?, ?)", rows), None)


def forget(path: Path | str) -> None:
    """Drop a deleted file's rows, so nothing is left behind for it."""

    def drop(c: sqlite3.Connection) -> None:
        c.execute("DELETE FROM durations WHERE path = ?", (str(path),))
        c.execute("DELETE FROM sizes WHERE path = ?", (str(path),))

    _with_db(drop, None)


def sweep() -> int:
    """Drop rows whose file has gone or changed. Returns how many went."""
    return _with_db(_sweep, 0)


# Each table's rows, and how to drop one (fixed statements, one pair per table)
_SWEEPS = (
    ("SELECT path, mtime_ns FROM durations", "DELETE FROM durations WHERE path = ?"),
    ("SELECT path, mtime_ns FROM sizes", "DELETE FROM sizes WHERE path = ?"),
)


def _sweep(conn: sqlite3.Connection) -> int:
    gone = 0
    for select, delete in _SWEEPS:
        rows = cast("list[tuple[str, int]]", conn.execute(select).fetchall())
        stale = [(p,) for p, mtime_ns in rows if not _still_there(p, mtime_ns)]
        conn.executemany(delete, stale)
        gone += len(stale)
    return gone


def _still_there(path: str, mtime_ns: int) -> bool:
    try:
        return Path(path).stat().st_mtime_ns == mtime_ns
    except OSError:
        return False


@on_reset
def reset_sweep() -> None:
    """Allow the stale-row sweep to run again (tests; a fresh process starts this way)."""
    with _sweep_lock:
        _swept.clear()


def sweep_in_background() -> None:
    """Start the one-time stale-row sweep in a daemon thread.

    The sweep stats every cached path, so requests do not wait for it.
    """
    with _sweep_lock:
        if _swept.is_set():
            return
        _swept.set()
    start_thread(sweep, name="media-cache-sweep")
