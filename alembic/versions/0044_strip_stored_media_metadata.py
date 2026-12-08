"""strip stored media metadata: every media file already on disk loses its metadata.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-08

Media has been cleaned on its way in since this ran; this cleans what was stored before (pictures losslessly, video
and audio remuxed), in place. It also removes the marker the old startup sweep left beside the database.
Only the media folders are walked, never the whole data folder (in development that is the repo itself).
"""

import os
from collections.abc import Sequence
from pathlib import Path

from web.core import config
from web.media import scrub

revision: str = "0044"
down_revision: str | Sequence[str] | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MEDIA_FOLDERS = ("chat", "library", "characters", "assets", "imports")


def upgrade() -> None:
    """Clean every stored media file."""
    roots = [config.ROOT_DIR / name for name in MEDIA_FOLDERS] + [config.cache_dir()]
    for root in (r for r in roots if r.is_dir()):
        for folder, _dirs, names in os.walk(root):
            for name in names:
                scrub.clean_file(Path(folder) / name)
    for marker in config.DB_PATH.parent.glob(".metadata-swept-v*"):
        marker.unlink()


def downgrade() -> None:
    """Nothing to undo: removed metadata can't be put back."""
