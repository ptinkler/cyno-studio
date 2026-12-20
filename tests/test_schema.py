"""Tests for web.core.metadata.schema — Alembic brings the database up to date.

This replaces the hand-maintained `_LATE_COLUMNS` / `_BACKFILLS` catch-up that
used to live in _base.py and had to be kept in step with the migrations by hand.
The case that matters is the real one: a database this app created *before*
Alembic was wired in here, which has no version row but a current schema.
"""

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory

import web.core.metadata._base as base
from tests.jsonpath import must
from tests.stubs import stub
from web.core.metadata import MetadataDB
from web.core.metadata.schema import ADOPT_AT, MigrationFailedError, ensure_schema

pytestmark = pytest.mark.no_tenant


def _version(path: Path) -> str | None:
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as c:
        return c.execute(
            sa.select(sa.column("version_num", sa.String)).select_from(sa.table("alembic_version"))
        ).scalar()


def test_a_new_database_is_stamped_at_head(tmp_path: Path) -> None:
    """create_all already made the current schema, so nothing should re-run."""
    path = tmp_path / "new.db"
    db = MetadataDB(db_path=path)
    assert db.is_fresh is True
    ensure_schema(db.engine, path, fresh=True)

    cfg = Config("alembic.ini")
    cfg.set_main_option("script_location", "alembic")
    assert _version(path) == ScriptDirectory.from_config(cfg).get_current_head()


def test_an_unversioned_database_is_adopted_not_replayed(tmp_path: Path) -> None:
    """Replaying from 0001 fails on a populated database.

    Migration 0002 re-adds a column, so one without a version row is adopted at ADOPT_AT instead.
    """
    path = tmp_path / "old.db"
    db = MetadataDB(db_path=path)
    conv = db.create_conversation(title="Fox")
    db.engine.dispose()
    # forget that Alembic was ever here — this is the shape of a pre-Alembic DB
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as c:
        c.execute(sa.text("DROP TABLE IF EXISTS alembic_version"))
    eng.dispose()

    db2 = MetadataDB(db_path=path)
    ensure_schema(db2.engine, path, fresh=False)
    assert _version(path) is not None
    assert must(db2.get_conversation(conv.id)).title == "Fox"  # data untouched


def test_adopting_still_runs_the_migrations_after_it(tmp_path: Path) -> None:
    """The point of adopting at ADOPT_AT rather than head: anything newer must still run.

    0027 rewrites stored Pollo model ids.
    """
    path = tmp_path / "old.db"
    db = MetadataDB(db_path=path)
    conv = db.create_conversation(title="Fox")
    msg = db.add_chat_message(
        conv.id,
        "assistant",
        "here",
        media=[{"id": "m1", "kind": "image", "source": "generated", "status": "done", "model": "pollo/seedreamv1"}],
    )
    db.engine.dispose()
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as c:
        c.execute(sa.text("DROP TABLE IF EXISTS alembic_version"))
    eng.dispose()

    db2 = MetadataDB(db_path=path)
    ensure_schema(db2.engine, path, fresh=False)
    assert must(_version(path)) > ADOPT_AT  # moved past the adoption point
    media = must(db2.get_chat_message(msg.id)).media
    assert media[0].get("model") == "pollo/seedream"  # 0027 ran


def test_a_broken_migration_stops_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A server that can't migrate must not start on a half-migrated database."""
    path = tmp_path / "x.db"
    db = MetadataDB(db_path=path)
    monkeypatch.setattr(
        "web.core.metadata.schema.command.upgrade", stub(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    )
    with pytest.raises(MigrationFailedError, match="could not bring the database") as raised:
        ensure_schema(db.engine, path, fresh=True)
    assert isinstance(raised.value.__cause__, RuntimeError)  # the original failure is chained, not lost


def test_the_old_handwritten_catch_up_is_gone(tmp_path: Path) -> None:
    """It was a second copy of the schema; Alembic is the only one now."""
    src = Path(must(base.__file__)).read_text()
    assert "_LATE_COLUMNS" not in src
    assert "_BACKFILLS" not in src


def test_the_legacy_instruction_id_column_is_dropped_and_instructions_kept(tmp_path: Path) -> None:
    """Migration 0030 removes chat_conversations.instruction_id; the carried-over instruction_ids_json stays."""
    path = tmp_path / "old.db"
    db = MetadataDB(db_path=path)
    ensure_schema(db.engine, path, fresh=True)
    conv = db.create_conversation(title="Fox")
    db.update_conversation(conv.id, instruction_ids=[7])
    db.engine.dispose()
    # put the database back in its pre-0030 shape: the legacy column present, versioned at 0029
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as c:
        c.execute(sa.text("ALTER TABLE chat_conversations ADD COLUMN instruction_id INTEGER"))
        c.execute(sa.text("UPDATE alembic_version SET version_num = '0029'"))
    eng.dispose()

    db2 = MetadataDB(db_path=path)
    ensure_schema(db2.engine, path, fresh=False)
    columns = {c["name"] for c in sa.inspect(db2.engine).get_columns("chat_conversations")}
    assert "instruction_id" not in columns
    assert must(_version(path)) >= "0030"
    assert must(db2.get_conversation(conv.id)).instruction_ids == [7]
