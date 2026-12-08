"""Migration 0043: every media card and version says its status, and `spent` goes."""

import json
from pathlib import Path
from typing import cast

import sqlalchemy as sa

from tests.migrations import run_migration

OLD_CARD = {
    "id": "m1",
    "kind": "image",
    "file": "a.png",
    "spent": [0.1],
    "versions": [{"file": "b.png"}, {"status": "error", "error": "no"}],
}
NEW_CARD = {"id": "m2", "kind": "image", "status": "pending", "file": None}


def test_cards_get_a_status_and_lose_spent(tmp_path: Path) -> None:
    """Old cards were finished ones; a status already there is kept; unreadable rows are left alone."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE chat_messages (id INTEGER PRIMARY KEY, media_json TEXT)"))
        c.execute(sa.text("CREATE TABLE chat_library_items (id INTEGER PRIMARY KEY, item_json TEXT NOT NULL)"))
        for row_id, media in ((1, json.dumps([OLD_CARD, NEW_CARD])), (2, None), (3, "not json")):
            c.execute(sa.text("INSERT INTO chat_messages VALUES (:id, :v)"), {"id": row_id, "v": media})
        c.execute(sa.text("INSERT INTO chat_library_items VALUES (1, :v)"), {"v": json.dumps(OLD_CARD)})
        run_migration("0043_media_item_status.py", c)
        rows = cast(
            "dict[int, str | None]",
            {r[0]: r[1] for r in c.execute(sa.text("SELECT id, media_json FROM chat_messages"))},
        )
        library = cast("str", c.execute(sa.text("SELECT item_json FROM chat_library_items")).scalar_one())
    engine.dispose()
    old, new = cast("list[dict[str, object]]", json.loads(rows[1] or ""))
    assert old["status"] == "done"
    assert "spent" not in old
    assert [v["status"] for v in cast("list[dict[str, object]]", old["versions"])] == ["done", "error"]
    assert new == NEW_CARD
    assert rows[2] is None
    assert rows[3] == "not json"
    assert cast("object", json.loads(library)) == old
