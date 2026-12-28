"""add chat_messages.questions_json: the questions a reply asked the user, with the options to pick from.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | Sequence[str] | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the column, empty."""
    columns = {str(c["name"]) for c in sa.inspect(op.get_bind()).get_columns("chat_messages")}
    if "questions_json" not in columns:  # a table made from today's models already has it
        with op.batch_alter_table("chat_messages") as batch_op:
            batch_op.add_column(sa.Column("questions_json", sa.Text(), nullable=True))


def downgrade() -> None:
    """Drop the column."""
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.drop_column("questions_json")
