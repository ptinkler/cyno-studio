"""Bringing the database up to date at startup, so every way of starting the app lands on the same schema.

A new file's tables come from the models (create_all) and are stamped at Alembic's head; after that, migrations
change them.
"""

import logging
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

log = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parents[5]  # src/py/web/core/metadata/schema.py


def _config(db_path: Path) -> Config:
    cfg = Config(str(_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    cfg.attributes["configure_logger"] = False  # keep the app's logging (see alembic/env.py)
    return cfg


class MigrationFailedError(RuntimeError):
    """The database could not be brought up to date, so the app must not start on it."""

    def __init__(self, db_path: Path) -> None:
        super().__init__(f"could not bring the database at {db_path} up to date (see the error above)")


def pending_version(engine: sa.Engine, db_path: Path) -> str | None:
    """The version `ensure_schema` will migrate to; None when there is nothing to migrate."""
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    head = ScriptDirectory.from_config(_config(db_path)).get_current_head()
    return head if current and current != head else None


def ensure_schema(engine: sa.Engine, db_path: Path) -> None:
    """Bring the database up to the current Alembic revision.

    A failure raises ``MigrationFailedError``: the server must not start on a half-migrated database, where it
    would fail later and more confusingly, or write data the next migration can't read.
    """
    try:
        cfg = _config(db_path)
        if sa.inspect(engine).has_table("alembic_version"):
            command.upgrade(cfg, "head")
        else:
            command.stamp(cfg, "head")
    except Exception as exc:
        raise MigrationFailedError(db_path) from exc
