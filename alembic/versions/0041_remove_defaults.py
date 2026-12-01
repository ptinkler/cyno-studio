"""remove defaults: what a chat inherited becomes its own, then the default lists go.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-01

Characters and instructions could be defaults for every chat (chat_settings) or every chat in a space
(chat_spaces), and a chat could hide one (chat_conversations.hidden_defaults_json). Defaults are gone: each chat
first gets what it was inheriting (global, then its space's, minus what it hid) added to its own attachments, so
nothing changes in a story, then the default columns are dropped. Pauses (paused_instructions_json) stay: they
apply to any attached instruction.
"""

import json
from collections.abc import Sequence
from typing import cast

import sqlalchemy as sa
from alembic import op

from web.jsonutil import as_int

revision: str = "0041"
down_revision: str | Sequence[str] | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (a chat's own column, the default lists' column, the key in hidden_defaults_json)
KINDS = (
    ("character_ids_json", "default_character_ids_json", "character"),
    ("instruction_ids_json", "default_instruction_ids_json", "instruction"),
    ("instruction_group_ids_json", "default_instruction_group_ids_json", "instruction_group"),
)
DEFAULT_COLUMNS = tuple(d for _, d, _ in KINDS)

type Row = sa.RowMapping


def ids(raw: object) -> list[int]:
    """The ids in a JSON list column (anything unreadable counts as none)."""
    try:
        parsed: object = json.loads(raw) if isinstance(raw, str) and raw else []
    except ValueError:
        return []
    items = cast("list[object]", parsed) if isinstance(parsed, list) else []
    return [i for i in (as_int(v) for v in items) if i is not None]


def hidden(raw: object) -> dict[str, list[int]]:
    """A chat's hidden defaults by kind."""
    try:
        parsed: object = json.loads(raw) if isinstance(raw, str) and raw else {}
    except ValueError:
        return {}
    groups = cast("dict[str, object]", parsed) if isinstance(parsed, dict) else {}
    return {k: ids(json.dumps(v)) for k, v in groups.items()}


def merged(conv: Row, settings: Row | None, space: Row | None) -> dict[str, str | None]:
    """A chat's own lists with what it inherited added: global first, then its space's, minus what it hid."""
    off = hidden(conv.get("hidden_defaults_json"))
    out: dict[str, str | None] = {}
    for own_col, default_col, key in KINDS:
        inherited = [i for bucket in (settings, space) if bucket for i in ids(bucket.get(default_col))]
        kept = [i for i in inherited if i not in off.get(key, [])]
        together = list(dict.fromkeys([*kept, *ids(conv.get(own_col))]))
        out[own_col] = json.dumps(together) if together else None
    return out


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _by_user(rows: Sequence[Row]) -> dict[object, Row]:
    return {r["user_id"]: r for r in rows}


def upgrade() -> None:
    """Give each chat what it inherited, then drop the defaults."""
    conn = op.get_bind()
    if "default_character_ids_json" in _columns("chat_settings"):
        settings = _by_user(conn.execute(sa.text("SELECT * FROM chat_settings")).mappings().all())
        spaces = {r["id"]: r for r in conn.execute(sa.text("SELECT * FROM chat_spaces")).mappings().all()}
        for conv in conn.execute(sa.text("SELECT * FROM chat_conversations")).mappings().all():
            user = cast("object", conv["user_id"])
            space_id = cast("object", conv["space_id"])
            new = merged(conv, settings.get(user), spaces.get(space_id))
            conn.execute(
                sa.text(
                    "UPDATE chat_conversations SET character_ids_json = :character_ids_json, "
                    "instruction_ids_json = :instruction_ids_json, "
                    "instruction_group_ids_json = :instruction_group_ids_json WHERE id = :id"
                ),
                {**new, "id": conv["id"]},
            )
    for table, columns in (("chat_settings", DEFAULT_COLUMNS), ("chat_spaces", DEFAULT_COLUMNS)):
        present = _columns(table)
        with op.batch_alter_table(table) as batch:
            for column in columns:
                if column in present:
                    batch.drop_column(column)
    if "hidden_defaults_json" in _columns("chat_conversations"):
        with op.batch_alter_table("chat_conversations") as batch:
            batch.drop_column("hidden_defaults_json")


def downgrade() -> None:
    """Bring the columns back (empty: the defaults themselves can't be recovered)."""
    for table in ("chat_settings", "chat_spaces"):
        with op.batch_alter_table(table) as batch:
            for column in DEFAULT_COLUMNS:
                batch.add_column(sa.Column(column, sa.Text(), nullable=True))
    with op.batch_alter_table("chat_conversations") as batch:
        batch.add_column(sa.Column("hidden_defaults_json", sa.Text(), nullable=True))
