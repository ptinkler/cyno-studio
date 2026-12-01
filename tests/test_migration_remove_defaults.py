"""Migration 0041: what a chat inherited from the defaults becomes its own, then the default columns go."""

import importlib.util
import json
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from web.types import JsonValue

MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "0041_remove_defaults.py"
DEFAULTS = "default_character_ids_json TEXT, default_instruction_ids_json TEXT, default_instruction_group_ids_json TEXT"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_0041", MIGRATION)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sa.Connection]:
    """Two users' settings, a space with defaults, and chats in and out of it as before the migration."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        c.execute(sa.text(f"CREATE TABLE chat_settings (id INTEGER PRIMARY KEY, user_id VARCHAR(50), {DEFAULTS})"))
        c.execute(
            sa.text(
                f"CREATE TABLE chat_spaces (id INTEGER PRIMARY KEY, user_id VARCHAR(50), name VARCHAR(255), {DEFAULTS})"
            )
        )
        c.execute(
            sa.text(
                "CREATE TABLE chat_conversations (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(50), space_id INTEGER,"
                " character_ids_json TEXT, instruction_ids_json TEXT, instruction_group_ids_json TEXT,"
                " hidden_defaults_json TEXT, paused_instructions_json TEXT)"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO chat_settings VALUES (1, 'u1', '[1]', '[10, 11]', '[20]'), (2, 'u2', NULL, '[99]', NULL)"
            )
        )
        c.execute(sa.text("INSERT INTO chat_spaces VALUES (5, 'u1', 'Novel', '[2]', '[11, 12]', NULL)"))
        rows = [
            ("plain", "u1", None, None, None, None, None, None),
            ("in-space", "u1", 5, "[3]", "[13]", None, None, '{"instruction": [12]}'),
            ("hid", "u1", 5, None, None, None, '{"instruction": [10], "character": [2]}', None),
            ("other", "u2", None, None, "[50]", None, None, None),
        ]
        for r in rows:
            c.execute(
                sa.text("INSERT INTO chat_conversations VALUES (:a, :b, :c, :d, :e, :f, :g, :h)"),
                dict(zip("abcdefgh", r, strict=True)),
            )
        yield c
    engine.dispose()


def _run(conn: sa.Connection, direction: str) -> None:
    with Operations.context(MigrationContext.configure(conn)):
        getattr(_load(), direction)()


OWN = ("character_ids_json", "instruction_ids_json", "instruction_group_ids_json", "paused_instructions_json")


def _own(conn: sa.Connection, conv_id: str) -> dict[str, JsonValue]:
    row = conn.execute(
        sa.text(
            "SELECT character_ids_json, instruction_ids_json, instruction_group_ids_json, paused_instructions_json"
            " FROM chat_conversations WHERE id = :id"
        ),
        {"id": conv_id},
    ).one()
    values = cast("tuple[str | None, ...]", tuple(row))
    return {k: cast("JsonValue", json.loads(v)) if v else None for k, v in zip(OWN, values, strict=True)}


def _columns(conn: sa.Connection, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def test_each_chat_keeps_what_it_inherited_as_its_own(conn: sa.Connection) -> None:
    """Global first, then the space's, then the chat's own, each once; hidden ones left out; pauses kept."""
    _run(conn, "upgrade")
    assert _own(conn, "plain") == {
        "character_ids_json": [1],
        "instruction_ids_json": [10, 11],
        "instruction_group_ids_json": [20],
        "paused_instructions_json": None,
    }
    assert _own(conn, "in-space") == {
        "character_ids_json": [1, 2, 3],
        "instruction_ids_json": [10, 11, 12, 13],
        "instruction_group_ids_json": [20],
        "paused_instructions_json": {"instruction": [12]},
    }
    assert _own(conn, "hid")["character_ids_json"] == [1]
    assert _own(conn, "hid")["instruction_ids_json"] == [11, 12]
    assert _own(conn, "other")["instruction_ids_json"] == [99, 50]  # only its own user's defaults


def test_upgrade_drops_the_default_columns(conn: sa.Connection) -> None:
    """The default lists and hidden defaults are gone; the rest of each table stays."""
    _run(conn, "upgrade")
    assert _columns(conn, "chat_settings") == {"id", "user_id"}
    assert _columns(conn, "chat_spaces") == {"id", "user_id", "name"}
    assert "hidden_defaults_json" not in _columns(conn, "chat_conversations")
    assert "paused_instructions_json" in _columns(conn, "chat_conversations")


def test_downgrade_brings_the_columns_back_empty(conn: sa.Connection) -> None:
    """The columns return, with nothing in them."""
    _run(conn, "upgrade")
    _run(conn, "downgrade")
    assert "default_instruction_ids_json" in _columns(conn, "chat_settings")
    assert "default_character_ids_json" in _columns(conn, "chat_spaces")
    assert conn.execute(sa.text("SELECT default_instruction_ids_json FROM chat_settings")).scalars().all() == [
        None,
        None,
    ]
    assert "hidden_defaults_json" in _columns(conn, "chat_conversations")
