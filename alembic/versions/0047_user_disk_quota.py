"""add users.disk_quota_mb.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-20

How much disk a user's files may take, in MB; null (every existing user) = no limit.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | Sequence[str] | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the column."""
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    if "disk_quota_mb" not in columns:
        op.add_column("users", sa.Column("disk_quota_mb", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Drop the column."""
    op.drop_column("users", "disk_quota_mb")
