"""upload address: the old host choices become the one upload setting.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-08

users.upload_prefs_json held {"primary", "backup", "expiry_minutes", "selfhost_base"}. It now holds the user's upload
address ({"target": …}, encrypted when saved from Settings). A tmpfiles choice becomes its upload address, self-host
becomes `self`, and the hosts that are gone (litterbox, uguu) go back to Pollo's own upload (the column is cleared).
Written as plain JSON: none of these values is a secret, and the next save from Settings encrypts it.
"""

import json
from collections.abc import Sequence
from typing import cast

import sqlalchemy as sa
from alembic import op

from web.jsonutil import as_object, as_str, loads

revision: str = "0042"
down_revision: str | Sequence[str] | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_HOSTS = {"tmpfiles": "https://tmpfiles.org/api/v1/upload#expire=3600", "selfhost": "self"}


def converted(raw: str) -> str | None:
    """The new column value for an old one (None: Pollo's own upload); anything else is left as it is."""
    try:
        old = as_object(loads(raw))
    except ValueError:
        return raw  # encrypted: already a new-style setting
    if "primary" not in old:
        return raw
    target = OLD_HOSTS.get(as_str(old["primary"]) or "")
    return json.dumps({"target": target}) if target else None


def upgrade() -> None:
    """Rewrite each user's old host choice as an upload address."""
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, upload_prefs_json FROM users WHERE upload_prefs_json IS NOT NULL"))
    for row in rows.all():
        user_id, raw = cast("tuple[str, str]", tuple(row))
        new = converted(raw)
        if new != raw:
            conn.execute(sa.text("UPDATE users SET upload_prefs_json = :v WHERE id = :id"), {"v": new, "id": user_id})


def downgrade() -> None:
    """Nothing to undo: older code reads an unknown setting as its defaults."""
