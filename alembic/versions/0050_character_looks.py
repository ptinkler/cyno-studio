"""character looks: a character's pictures become its first look.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-28

A character now has one or more looks, each with a name and its own pictures, one of them chosen.
"""

import json
import uuid
from collections.abc import Sequence
from typing import TYPE_CHECKING, cast

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from web.types import JsonValue

revision: str = "0050"
down_revision: str | Sequence[str] | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


LOOK_COLUMNS = [sa.Column("looks_json", sa.Text(), nullable=True), sa.Column("look_id", sa.String(20), nullable=True)]


def _columns() -> set[str]:
    return {str(c["name"]) for c in sa.inspect(op.get_bind()).get_columns("characters")}


def upgrade() -> None:
    """Give every character a first look holding its pictures."""
    conn = op.get_bind()
    existing = _columns()  # a table made from today's models already has the new shape
    with op.batch_alter_table("characters") as batch_op:
        for column in LOOK_COLUMNS:
            if column.name not in existing:
                batch_op.add_column(column.copy())
    if "images_json" not in existing:
        return
    rows = cast("list[tuple[int, str | None]]", conn.execute(sa.text("SELECT id, images_json FROM characters")).all())
    for character_id, images in rows:
        look = {"id": uuid.uuid4().hex[:8], "name": "Look 1", "images": json.loads(images or "[]")}
        conn.execute(
            sa.text("UPDATE characters SET looks_json = :looks, look_id = :look WHERE id = :id"),
            {"looks": json.dumps([look]), "look": look["id"], "id": character_id},
        )
    with op.batch_alter_table("characters") as batch_op:
        batch_op.drop_column("images_json")


def downgrade() -> None:
    """Keep only the chosen look's pictures."""
    conn = op.get_bind()
    with op.batch_alter_table("characters") as batch_op:
        batch_op.add_column(sa.Column("images_json", sa.Text(), nullable=True))
    rows = cast(
        "list[tuple[int, str | None, str | None]]",
        conn.execute(sa.text("SELECT id, looks_json, look_id FROM characters")).all(),
    )
    for character_id, looks_json, look_id in rows:
        looks = cast("list[dict[str, JsonValue]]", json.loads(looks_json or "[]"))
        images = next((k["images"] for k in looks if k["id"] == look_id), looks[0]["images"] if looks else [])
        conn.execute(
            sa.text("UPDATE characters SET images_json = :images WHERE id = :id"),
            {"images": json.dumps(images), "id": character_id},
        )
    with op.batch_alter_table("characters") as batch_op:
        batch_op.drop_column("look_id")
        batch_op.drop_column("looks_json")
