"""Running one Alembic migration's upgrade in a test."""

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING, cast

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

if TYPE_CHECKING:
    from collections.abc import Callable

VERSIONS = Path(__file__).parent.parent / "alembic" / "versions"


def run_migration(filename: str, conn: sa.Connection | None = None) -> None:
    """Run `filename`'s upgrade, against `conn` when it touches the database."""
    spec = importlib.util.spec_from_file_location(f"migration_{filename.split('_', 1)[0]}", VERSIONS / filename)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    upgrade = cast("Callable[[], None]", module.upgrade)
    if conn is None:
        upgrade()
        return
    with Operations.context(MigrationContext.configure(conn)):
        upgrade()
