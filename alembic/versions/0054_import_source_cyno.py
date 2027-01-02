"""import source cyno: chats brought in from this app's own exports are marked "cyno", not "pollo".

Revision ID: 0054
Revises: 0053
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | Sequence[str] | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename(old: str, new: str) -> None:
    names = {"old": old, "new": new}
    op.get_bind().execute(
        sa.text("UPDATE chat_conversations SET import_source = :new WHERE import_source = :old"), names
    )
    op.get_bind().execute(sa.text("UPDATE chat_import_skips SET source = :new WHERE source = :old"), names)


def upgrade() -> None:
    """Rename the mark, so importing the same chats again still recognises them."""
    _rename("pollo", "cyno")


def downgrade() -> None:
    """Give the mark its old name back."""
    _rename("cyno", "pollo")
