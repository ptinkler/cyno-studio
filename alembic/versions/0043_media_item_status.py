"""media item status: every media card says its status, and the unbilled `spent` charges go.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-08

Media cards (chat_messages.media_json, chat_library_items.item_json, and the earlier versions inside each card)
written before cards carried a status were finished ones: they get "status": "done". The `spent` list (failed
attempts' prices, never billed) is dropped. After this the app reads both as they are, with no defaults.
"""

import json
from collections.abc import Sequence
from typing import cast

import sqlalchemy as sa
from alembic import op

from web.jsonutil import as_object, as_objects, loads
from web.types import JsonValue

revision: str = "0043"
down_revision: str | Sequence[str] | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def fixed(item: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """The card with a status, without `spent`, and the same for each earlier version."""
    out = {k: v for k, v in item.items() if k != "spent"}
    out.setdefault("status", "done")
    if "versions" in out:
        out["versions"] = [fixed(v) for v in as_objects(out["versions"])]
    return out


# (select, update, whether the column holds a list of cards or one card)
_COLUMNS = (
    (
        "SELECT id, media_json FROM chat_messages WHERE media_json IS NOT NULL",
        "UPDATE chat_messages SET media_json = :v WHERE id = :id",
        True,
    ),
    (
        "SELECT id, item_json FROM chat_library_items",
        "UPDATE chat_library_items SET item_json = :v WHERE id = :id",
        False,
    ),
)


def _rewrite(select: str, update: str, *, many: bool) -> None:
    conn = op.get_bind()
    for row in conn.execute(sa.text(select)).all():
        row_id, raw = cast("tuple[int, str]", tuple(row))
        try:
            data = loads(raw)
        except ValueError:
            continue
        new = [fixed(i) for i in as_objects(data)] if many else fixed(as_object(data))
        text = json.dumps(new)
        if text != raw:
            conn.execute(sa.text(update), {"v": text, "id": row_id})


def upgrade() -> None:
    """Give every card a status and drop `spent`."""
    for select, update, many in _COLUMNS:
        _rewrite(select, update, many=many)


def downgrade() -> None:
    """Nothing to undo: older code reads an explicit "done" the same as a missing status."""
