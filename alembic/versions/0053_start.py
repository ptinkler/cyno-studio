"""start: the migrations before this one are gone; a new database's tables come from the models.

Revision ID: 0053
Revises:
Create Date: 2027-01-02
"""

from collections.abc import Sequence

revision: str = "0053"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nothing: where the history starts."""


def downgrade() -> None:
    """Nothing: where the history starts."""
