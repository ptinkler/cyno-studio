"""add chat_instructions.conversation_id: an instruction that belongs to one chat.

Revision ID: 0037
Revises: 0036
Create Date: 2026-11-29

Mirrors characters.conversation_id: set means chat-only until promoted to the library.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | Sequence[str] | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the column and its index."""
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("chat_instructions")}
    if "conversation_id" in have:
        return
    with op.batch_alter_table("chat_instructions") as batch_op:
        batch_op.add_column(sa.Column("conversation_id", sa.String(length=50), nullable=True))
        batch_op.create_index("ix_chat_instructions_conversation_id", ["conversation_id"])


def downgrade() -> None:
    """Drop the index and column."""
    with op.batch_alter_table("chat_instructions") as batch_op:
        batch_op.drop_index("ix_chat_instructions_conversation_id")
        batch_op.drop_column("conversation_id")
