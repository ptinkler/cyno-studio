"""allow retries: a setting that lets the chat model look at a picture it made and try once more.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | Sequence[str] | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the setting, off."""
    columns = {str(c["name"]) for c in sa.inspect(op.get_bind()).get_columns("chat_settings")}
    if "allow_retries" not in columns:  # a table made from today's models already has it
        with op.batch_alter_table("chat_settings") as batch_op:
            batch_op.add_column(sa.Column("allow_retries", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    """Drop the setting."""
    with op.batch_alter_table("chat_settings") as batch_op:
        batch_op.drop_column("allow_retries")
