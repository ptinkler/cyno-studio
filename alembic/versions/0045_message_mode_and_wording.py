"""message mode and wording: every message has a mode, every reply wording says which prompt wording it answers.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-08

Messages from before the composer mode was kept get "auto" (the chat model chose), and the column becomes
required. Reply wordings (chat_messages.text_versions_json items) from before they recorded the prompt wording
they answer get prompt_version 0, the first wording.
"""

import json
from collections.abc import Sequence
from typing import cast

import sqlalchemy as sa
from alembic import op

from web.jsonutil import as_object, as_objects, loads

revision: str = "0045"
down_revision: str | Sequence[str] | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamp_wordings() -> None:
    conn = op.get_bind()
    select = (
        "SELECT id, text_versions_json FROM chat_messages WHERE role = 'assistant' AND text_versions_json IS NOT NULL"
    )
    for row in conn.execute(sa.text(select)).all():
        row_id, raw = cast("tuple[int, str]", tuple(row))
        try:
            data = as_object(loads(raw))
        except ValueError:
            continue
        items = [{"prompt_version": 0, **i} for i in as_objects(data.get("items"))]
        text = json.dumps({**data, "items": items})
        if text != raw:
            conn.execute(
                sa.text("UPDATE chat_messages SET text_versions_json = :v WHERE id = :id"), {"v": text, "id": row_id}
            )


def upgrade() -> None:
    """Fill in the mode and the wordings, then require the mode."""
    op.execute("UPDATE chat_messages SET mode = 'auto' WHERE mode IS NULL")
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.alter_column("mode", existing_type=sa.String(10), nullable=False, server_default="auto")
    _stamp_wordings()


def downgrade() -> None:
    """Let the mode be empty again (the filled-in values stay)."""
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.alter_column("mode", existing_type=sa.String(10), nullable=True, server_default=None)
