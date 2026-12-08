"""Migration 0042: the old upload host choices become the one upload address."""

import importlib.util
import json
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, cast

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

if TYPE_CHECKING:
    from collections.abc import Callable

MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "0042_upload_address.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_0042", MIGRATION)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _old(primary: str) -> str:
    return json.dumps({"primary": primary, "backup": "tmpfiles", "expiry_minutes": 60, "selfhost_base": ""})


ROWS = {
    "tmp": _old("tmpfiles"),
    "self": _old("selfhost"),
    "litter": _old("litterbox"),
    "uguu": _old("uguu"),
    "new": json.dumps({"target": "s3://a:b@h.example/b"}),
    "sealed": "gAAAAABnot-json",
}


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sa.Connection]:
    """Users with each kind of stored setting, and one with none."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE users (id VARCHAR(50) PRIMARY KEY, upload_prefs_json TEXT)"))
        for uid, blob in {**ROWS, "none": None}.items():
            c.execute(sa.text("INSERT INTO users VALUES (:id, :v)"), {"id": uid, "v": blob})
        with Operations.context(MigrationContext.configure(c)):
            cast("Callable[[], None]", _load().upgrade)()
        yield c
    engine.dispose()


def _stored(conn: sa.Connection) -> dict[str, str | None]:
    rows = conn.execute(sa.text("SELECT id, upload_prefs_json FROM users")).all()
    return dict(cast("list[tuple[str, str | None]]", [tuple(r) for r in rows]))


def test_old_choices_become_upload_addresses(conn: sa.Connection) -> None:
    """Tmpfiles becomes its address, self-host `self`, the hosts that are gone the default (cleared)."""
    stored = _stored(conn)
    assert stored["tmp"] == json.dumps({"target": "https://tmpfiles.org/api/v1/upload#expire=3600"})
    assert stored["self"] == json.dumps({"target": "self"})
    assert stored["litter"] is None
    assert stored["uguu"] is None


def test_new_and_empty_settings_are_left_alone(conn: sa.Connection) -> None:
    """Already-new settings, encrypted ones and empty rows are untouched."""
    stored = _stored(conn)
    assert stored["new"] == ROWS["new"]
    assert stored["sealed"] == ROWS["sealed"]
    assert stored["none"] is None
