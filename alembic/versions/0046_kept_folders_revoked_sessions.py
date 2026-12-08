"""add kept_chat_folders and revoked_sessions.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-08

kept_chat_folders: a deleted chat whose files were kept, with its owner, so only the owner sees them as orphans.
revoked_sessions: login cookies that were signed out, refused until they would have expired anyway.
Folders kept before this have no recorded owner and are not shown to anyone.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046"
down_revision: str | Sequence[str] | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the tables."""
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("kept_chat_folders"):
        op.create_table(
            "kept_chat_folders",
            sa.Column("user_id", sa.String(length=50), nullable=True),
            sa.Column("conversation_id", sa.String(length=50), primary_key=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_kept_chat_folders_user_id", "kept_chat_folders", ["user_id"])
    if not insp.has_table("revoked_sessions"):
        op.create_table(
            "revoked_sessions",
            sa.Column("token_id", sa.String(length=64), primary_key=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_revoked_sessions_expires_at", "revoked_sessions", ["expires_at"])


def downgrade() -> None:
    """Drop the tables."""
    op.drop_table("revoked_sessions")
    op.drop_table("kept_chat_folders")
