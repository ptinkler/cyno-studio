"""add chat_messages.transcript_json: the tool calls a reply made and the results they got, as sent.

Revision ID: 0039
Revises: 0038
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | Sequence[str] | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the column."""
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("chat_messages")}
    if "transcript_json" in have:
        return
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.add_column(sa.Column("transcript_json", sa.Text(), nullable=True))


def downgrade() -> None:
    """Drop the column."""
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.drop_column("transcript_json")
