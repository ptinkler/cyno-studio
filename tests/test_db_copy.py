"""Copies of the database: complete, private, replaced in one go, and only when the database lives elsewhere."""

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from web.core import config, db_copy
from web.core.metadata import get_db


@pytest.fixture
def data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """A data folder apart from the database."""
    folder = tmp_path / "media"
    monkeypatch.setattr(config, "ROOT_DIR", folder)
    return folder


def test_the_copy_is_a_complete_database(data: Path) -> None:
    """Test that the copy has the app's tables and a name of its own."""
    path = db_copy.copy_database()
    assert path == data / "database-copy" / "metadata.db"
    assert path != get_db().db_path
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'chat_conversations'").fetchone()


@pytest.mark.usefixtures("data")
def test_the_copy_is_private_to_the_owner() -> None:
    """The copy holds every user's chats and stored keys."""
    path = db_copy.copy_database()
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


@pytest.mark.usefixtures("data")
def test_the_next_copy_replaces_it_and_a_half_one() -> None:
    """Test that a leftover of an interrupted copy is no obstacle, and one file remains."""
    path = db_copy.copy_database()
    path.write_bytes(b"old")
    path.with_suffix(".partial").write_bytes(b"half")
    db_copy.copy_database()
    assert path.read_bytes().startswith(b"SQLite format 3")
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.usefixtures("data")
def test_a_failed_copy_leaves_the_last_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the good copy survives a copy that fails halfway."""
    path = db_copy.copy_database()
    good = path.read_bytes()

    def fail(target: Path) -> None:
        target.write_bytes(b"half")
        raise sqlite3.OperationalError

    monkeypatch.setattr(get_db(), "copy_to", fail)
    with pytest.raises(sqlite3.OperationalError):
        db_copy.copy_database()
    assert path.read_bytes() == good


def test_a_retried_migration_keeps_the_first_copy(data: Path) -> None:
    """Test that a crash loop can't replace the good copy with a half-migrated database."""
    db_copy.copy_before_migration("0055")
    path = data / "database-copy" / "before-0055.db"
    assert path.read_bytes().startswith(b"SQLite format 3")
    path.write_bytes(b"from before the first try")
    db_copy.copy_before_migration("0055")
    assert path.read_bytes() == b"from before the first try"


def test_the_next_migration_replaces_it_and_leaves_the_nightly_copy(data: Path) -> None:
    """Test that one copy of each kind remains."""
    nightly = db_copy.copy_database()
    db_copy.copy_before_migration("0055")
    db_copy.copy_before_migration("0056")
    assert set(nightly.parent.iterdir()) == {nightly, data / "database-copy" / "before-0056.db"}


@pytest.mark.parametrize(
    ("now", "hours"),
    [
        (datetime(2027, 1, 2, 0, 30, tzinfo=UTC), 1),
        (datetime(2027, 1, 2, 1, 30, tzinfo=UTC), 24),
        (datetime(2027, 1, 2, 2, 30, tzinfo=UTC), 23),
    ],
)
def test_it_is_due_at_half_past_one(now: datetime, hours: int) -> None:
    """Test the wait before, at and after the time of the copy."""
    assert db_copy.seconds_until_due(now) == hours * 3600


def _started(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    names: list[str] = []

    def start(_target: object, *, name: str) -> None:
        names.append(name)

    monkeypatch.setattr(db_copy, "start_thread", start)
    return names


def test_it_runs_when_the_database_is_elsewhere(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test the server's layout: media on a share, database on a local disk."""
    names = _started(monkeypatch)
    monkeypatch.setattr(config, "ROOT_DIR", tmp_path / "share")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "disk" / "metadata.db")
    assert isinstance(db_copy.start_db_copy(), threading.Event)
    assert names == ["db-copy"]


def test_it_stays_off_when_the_database_is_with_the_media(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test the default layout, which the dev server uses."""
    names = _started(monkeypatch)
    monkeypatch.setattr(config, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "metadata.db")
    db_copy.start_db_copy()
    db_copy.copy_before_migration("0055")
    assert names == []
    assert not db_copy.copy_path().parent.exists()
