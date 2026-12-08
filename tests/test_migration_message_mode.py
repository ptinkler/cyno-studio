"""Migration 0045: every message has a mode, and every reply wording names the prompt wording it answers."""

import json
from pathlib import Path
from typing import cast

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from tests.migrations import run_migration

WORDINGS = {"items": [{"content": "a", "model": "m"}, {"content": "b", "prompt_version": 2}], "shown": 1}


def test_messages_get_a_mode_and_wordings_a_prompt_version(tmp_path: Path) -> None:
    """Empty modes become "auto" and the column turns required; a recorded prompt_version is kept."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        c.execute(
            sa.text(
                "CREATE TABLE chat_messages (id INTEGER PRIMARY KEY, role VARCHAR(20), mode VARCHAR(10), "
                "text_versions_json TEXT)"
            )
        )
        rows = (
            (1, "assistant", None, json.dumps(WORDINGS)),
            (2, "user", "image", json.dumps({"items": [{"content": "p"}], "shown": 0})),
            (3, "assistant", None, "not json"),
        )
        for row in rows:
            c.execute(sa.text("INSERT INTO chat_messages VALUES (:i, :r, :m, :t)"), dict(zip("irmt", row, strict=True)))
        run_migration("0045_message_mode_and_wording.py", c)
        got = {r[0]: (r[1], r[2]) for r in c.execute(sa.text("SELECT id, mode, text_versions_json FROM chat_messages"))}
        with pytest.raises(IntegrityError):
            c.execute(sa.text("INSERT INTO chat_messages (id, role, mode) VALUES (4, 'user', NULL)"))
    engine.dispose()
    assert [cast("str", got[i][0]) for i in (1, 2, 3)] == ["auto", "image", "auto"]
    wordings = cast("dict[str, list[dict[str, object]]]", json.loads(cast("str", got[1][1])))
    assert [i["prompt_version"] for i in wordings["items"]] == [0, 2]
    assert got[2][1] == rows[1][3]  # a prompt's wordings are its own versions, not answers
    assert got[3][1] == "not json"
