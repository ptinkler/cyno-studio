"""add chat_messages.calls_json: the chat-model calls a reply made, for the per-request spend list.

Revision ID: 0038
Revises: 0037
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | Sequence[str] | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the column."""
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("chat_messages")}
    if "calls_json" in have:
        return
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.add_column(sa.Column("calls_json", sa.Text(), nullable=True))


def downgrade() -> None:
    """Drop the column."""
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.drop_column("calls_json")
