"""check pictures: the "Allow retries" setting becomes "Check pictures" (the chat model asks before a second try).

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | Sequence[str] | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Rename the setting, keeping what the user chose."""
    columns = {str(c["name"]) for c in sa.inspect(op.get_bind()).get_columns("chat_settings")}
    with op.batch_alter_table("chat_settings") as batch_op:
        if "check_pictures" in columns:  # a table made from today's models already has it
            batch_op.drop_column("allow_retries")
        else:
            batch_op.alter_column("allow_retries", new_column_name="check_pictures")


def downgrade() -> None:
    """Give the setting its old name back."""
    with op.batch_alter_table("chat_settings") as batch_op:
        batch_op.alter_column("check_pictures", new_column_name="allow_retries")
