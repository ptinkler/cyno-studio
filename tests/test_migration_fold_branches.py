"""Migration 0040: retried replies and edited prompts, once branches, become versions of one response."""

import importlib.util
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from tests.jsonpath import dig
from web.types import JsonValue

MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "0040_fold_branches.py"


class _Message(Protocol):
    id: int
    parent_id: int | None
    content: str
    media: list[dict[str, JsonValue]]
    text_versions: dict[str, JsonValue] | None
    cost: float | None


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_0040", MIGRATION)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MOD = _load()
_MESSAGE = cast("Callable[..., _Message]", MOD.Message)
_FOLD = cast("Callable[[list[_Message], int | None], tuple[list[_Message], list[int]]]", MOD.fold)
_UPGRADE = cast("Callable[[], None]", MOD.upgrade)


def _msg(mid: int, parent: int | None, role: str, content: str = "", **extra: object) -> _Message:
    return _MESSAGE(mid, parent, role, content, **extra)


def _image(mid: str, file: str, prompt: str) -> dict[str, JsonValue]:
    return {"id": mid, "kind": "image", "source": "generated", "status": "done", "file": file, "prompt": prompt}


def _fold(messages: list[_Message], leaf: int | None) -> tuple[list[_Message], list[int]]:
    return _FOLD(messages, leaf)


class TestFold:
    """Tests for the fold itself."""

    def test_retried_replies_become_versions_of_the_one_showing(self) -> None:
        """Test that a prompt's replies fold into the shown one: words as text versions, pictures as versions."""
        q = _msg(1, None, "user", "draw a fox")
        a = _msg(2, 1, "assistant", "Old words.", media=[_image("i1", "a.png", "fox")], cost=0.1)
        b = _msg(3, 1, "assistant", "New words.", media=[_image("i2", "b.png", "fox, again")], cost=0.2)
        changed, deleted = _fold([q, a, b], leaf=3)
        assert deleted == [2]
        (kept,) = changed
        assert kept.id == 3
        assert kept.text_versions == {
            "items": [{"content": "Old words.", "model": None}, {"content": "New words.", "model": None}],
            "shown": 1,
        }
        (card,) = kept.media
        assert (card["file"], card["version_shown"]) == ("b.png", 1)  # what showed still shows
        assert dig(card, "versions", 0, "file") == "a.png"
        assert kept.cost == pytest.approx(0.3)

    def test_the_older_reply_can_be_the_one_showing(self) -> None:
        """Test that when the older reply was being shown, it stays shown and the newer one is a later version."""
        q = _msg(1, None, "user", "q")
        a = _msg(2, 1, "assistant", "first", media=[_image("i1", "a.png", "p")])
        b = _msg(3, 1, "assistant", "second", media=[_image("i2", "b.png", "p")])
        (kept,), _ = _fold([q, a, b], leaf=2)
        assert kept.id == 2
        assert dig(kept.text_versions, "shown") == 0
        assert (kept.media[0]["file"], kept.media[0]["version_shown"]) == ("a.png", 0)

    def test_a_branch_that_went_on_is_left_alone(self) -> None:
        """Test that a reply with messages after it isn't folded: its story would be lost."""
        q = _msg(1, None, "user", "q")
        a = _msg(2, 1, "assistant", "first")
        later = _msg(3, 2, "user", "and then?")
        b = _msg(4, 1, "assistant", "second")
        changed, deleted = _fold([q, a, later, b], leaf=4)
        assert (changed, deleted) == ([], [])

    def test_an_edited_prompt_becomes_an_earlier_wording(self) -> None:
        """Test that an edit's old prompt joins the prompt's history and its reply becomes a version."""
        old = _msg(1, None, "user", "draw a fox")
        old_reply = _msg(2, 1, "assistant", "A fox.")
        new = _msg(3, None, "user", "draw a red fox")
        new_reply = _msg(4, 3, "assistant", "A red fox.")
        changed, deleted = _fold([old, old_reply, new, new_reply], leaf=4)
        assert deleted == [1, 2]  # the old prompt, and its reply (now a version of the shown one)
        prompt = next(m for m in changed if m.id == 3)
        assert prompt.text_versions == {"items": [{"content": "draw a fox"}, {"content": "draw a red fox"}], "shown": 1}
        reply = next(m for m in changed if m.id == 4)
        assert dig(reply.text_versions, "items", 0, "content") == "A fox."
        assert dig(reply.text_versions, "shown") == 1


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sa.Connection]:
    """A database with one chat whose prompt has two replies (a retry), showing the newer."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE chat_conversations (id VARCHAR(50) PRIMARY KEY, current_leaf_id INTEGER)"))
        c.execute(
            sa.text(
                "CREATE TABLE chat_messages (id INTEGER PRIMARY KEY, conversation_id VARCHAR(50), parent_id INTEGER, "
                "role VARCHAR(10), content TEXT, model VARCHAR(255), media_json TEXT, text_versions_json TEXT, "
                "cost FLOAT, lane VARCHAR(20))"
            )
        )
        c.execute(sa.text("INSERT INTO chat_conversations VALUES ('c1', 3)"))
        rows = [
            (1, None, "user", "q", None, None),
            (2, 1, "assistant", "first", json.dumps([_image("i1", "a.png", "p")]), None),
            (3, 1, "assistant", "second", json.dumps([_image("i2", "b.png", "p")]), None),
            (4, None, "user", "gallery", None, "gallery"),
            (5, None, "user", "gallery too", None, "gallery"),
        ]
        for mid, parent, role, content, media, lane in rows:
            c.execute(
                sa.text(
                    "INSERT INTO chat_messages (id, conversation_id, parent_id, role, content, media_json, lane) "
                    "VALUES (:id, 'c1', :parent, :role, :content, :media, :lane)"
                ),
                {"id": mid, "parent": parent, "role": role, "content": content, "media": media, "lane": lane},
            )
        yield c


def test_the_migration_folds_the_database(conn: sa.Connection) -> None:
    """Test that the upgrade rewrites the kept reply, deletes the folded one and leaves the gallery alone."""
    with Operations.context(MigrationContext.configure(conn)):
        _UPGRADE()
    ids = [r[0] for r in conn.execute(sa.text("SELECT id FROM chat_messages ORDER BY id"))]
    assert ids == [1, 3, 4, 5]
    media = cast("str", conn.execute(sa.text("SELECT media_json FROM chat_messages WHERE id = 3")).scalar_one())
    (card,) = cast("list[dict[str, JsonValue]]", json.loads(media))
    assert dig(card, "versions", 0, "file") == "a.png"
