"""Tests for web.core.metadata.schema: Alembic brings the database up to date."""

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory

from tests.jsonpath import must
from tests.stubs import stub
from web.core.metadata import MetadataDB
from web.core.metadata.schema import MigrationFailedError, ensure_schema, pending_version

pytestmark = pytest.mark.no_tenant


def _head() -> str | None:
    cfg = Config("alembic.ini")
    cfg.set_main_option("script_location", "alembic")
    return ScriptDirectory.from_config(cfg).get_current_head()


def _version(path: Path) -> str | None:
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as c:
        return c.execute(
            sa.select(sa.column("version_num", sa.String)).select_from(sa.table("alembic_version"))
        ).scalar()


def _at(path: Path, version: str) -> MetadataDB:
    """A database stamped at `version`."""
    db = MetadataDB(db_path=path)
    ensure_schema(db.engine, path)
    with db.engine.begin() as c:
        c.execute(sa.text("UPDATE alembic_version SET version_num = :v"), {"v": version})
    return db


def test_a_new_database_is_stamped_at_head(tmp_path: Path) -> None:
    """create_all already made the current schema, so no migration runs."""
    path = tmp_path / "new.db"
    db = MetadataDB(db_path=path)
    ensure_schema(db.engine, path)
    assert _version(path) == _head()


@pytest.mark.parametrize("version", ["0053", "0054"])
def test_a_database_from_the_last_releases_is_upgraded(tmp_path: Path, version: str) -> None:
    """The oldest versions still taken: their data stays, the later migrations run."""
    path = tmp_path / "old.db"
    db = _at(path, version)
    with db.engine.begin() as c:
        c.execute(sa.text("ALTER TABLE signin_requests ADD COLUMN first_seen DATETIME"))
    conv = db.create_conversation(title="Fox")
    ensure_schema(db.engine, path)
    assert _version(path) == _head()
    assert "first_seen" not in {c["name"] for c in sa.inspect(db.engine).get_columns("signin_requests")}
    assert must(db.get_conversation(conv.id)).title == "Fox"


def test_only_an_older_database_has_a_migration_pending(tmp_path: Path) -> None:
    """Test a new file, an old version and an up-to-date one."""
    path = tmp_path / "x.db"
    db = MetadataDB(db_path=path)
    assert pending_version(db.engine, path) is None
    old = _at(path, "0053")
    assert pending_version(old.engine, path) == _head()
    with old.engine.begin() as c:
        c.execute(sa.text("UPDATE alembic_version SET version_num = :v"), {"v": _head()})
    assert pending_version(old.engine, path) is None


def test_an_older_database_stops_startup(tmp_path: Path) -> None:
    """Its migrations are gone: the app must refuse it, not run on tables that don't fit."""
    path = tmp_path / "ancient.db"
    db = _at(path, "0032")
    with pytest.raises(MigrationFailedError):
        ensure_schema(db.engine, path)
    assert _version(path) == "0032"


def test_a_broken_migration_stops_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A server that can't migrate must not start on a half-migrated database."""
    path = tmp_path / "x.db"
    db = _at(path, "0054")
    monkeypatch.setattr(
        "web.core.metadata.schema.command.upgrade", stub(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    )
    with pytest.raises(MigrationFailedError, match="could not bring the database") as raised:
        ensure_schema(db.engine, path)
    assert isinstance(raised.value.__cause__, RuntimeError)  # the original failure is chained, not lost
