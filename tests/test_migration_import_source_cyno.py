"""Migration 0054: chats imported from this app's own exports are marked "cyno"."""

from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa

from tests.migrations import run_migration


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sa.Connection]:
    """One chat and one deleted chat of each origin."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE chat_conversations (id TEXT PRIMARY KEY, import_source TEXT)"))
        c.execute(sa.text("CREATE TABLE chat_import_skips (source TEXT, import_id TEXT)"))
        for name, source in {"own": "pollo", "gpt": "chatgpt", "made-here": None}.items():
            c.execute(sa.text("INSERT INTO chat_conversations VALUES (:n, :s)"), {"n": name, "s": source})
        for name, source in {"own": "pollo", "gpt": "chatgpt"}.items():
            c.execute(sa.text("INSERT INTO chat_import_skips VALUES (:s, :n)"), {"n": name, "s": source})
        run_migration("0054_import_source_cyno.py", c)
        yield c
    engine.dispose()


def test_only_own_imports_are_renamed(conn: sa.Connection) -> None:
    """Chats and deletions from own exports change; ChatGPT's and chats made here do not."""
    chats = conn.execute(sa.text("SELECT id, import_source FROM chat_conversations")).all()
    assert {tuple(r) for r in chats} == {("own", "cyno"), ("gpt", "chatgpt"), ("made-here", None)}
    skips = conn.execute(sa.text("SELECT import_id, source FROM chat_import_skips")).all()
    assert {tuple(r) for r in skips} == {("own", "cyno"), ("gpt", "chatgpt")}
