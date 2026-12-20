"""drop legacy projects: the old Generate-page tables and assets folder go, now every project is a thread.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-20

0018 and 0048 turned every Generate-page project into a gallery thread, hard-linking its files into the thread's
folder. The projects, jobs, downloads and generation_favourites tables are then read by nothing, and the assets
folder holds only those links' other names plus what no thread kept (failed jobs, a project's own source files).
Both are deleted for good.
"""

import shutil
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from web.core import config

revision: str = "0049"
down_revision: str | Sequence[str] | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY_TABLES = ("generation_favourites", "downloads", "jobs", "projects")


def upgrade() -> None:
    """Drop the legacy tables and delete the assets folder."""
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in (t for t in LEGACY_TABLES if t in tables):
        op.drop_table(table)
    assets = config.ROOT_DIR / "assets"
    if assets.is_dir() and not assets.is_symlink():
        shutil.rmtree(assets)


def downgrade() -> None:
    """Nothing to undo: the dropped rows and deleted files can't be put back."""
