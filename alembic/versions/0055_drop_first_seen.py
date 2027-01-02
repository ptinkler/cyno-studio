"""drop first_seen: a refused sign-in's first date was never shown.

Revision ID: 0055
Revises: 0054
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055"
down_revision: str | Sequence[str] | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Drop the column."""
    with op.batch_alter_table("signin_requests") as batch_op:
        batch_op.drop_column("first_seen")


def downgrade() -> None:
    """Bring it back, dated by the last time seen."""
    with op.batch_alter_table("signin_requests") as batch_op:
        batch_op.add_column(sa.Column("first_seen", sa.DateTime(), nullable=True))
    op.execute("UPDATE signin_requests SET first_seen = last_seen")
    with op.batch_alter_table("signin_requests") as batch_op:
        batch_op.alter_column("first_seen", nullable=False)
