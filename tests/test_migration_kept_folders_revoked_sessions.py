"""Migration 0046: the kept-chat-folder and revoked-session tables."""

from pathlib import Path

import sqlalchemy as sa

from tests.migrations import run_migration


def test_creates_both_tables_and_is_safe_to_run_twice(tmp_path: Path) -> None:
    """The tables exist afterwards, and a second run (tables made at startup) changes nothing."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        run_migration("0046_kept_folders_revoked_sessions.py", c)
        run_migration("0046_kept_folders_revoked_sessions.py", c)
        tables = set(sa.inspect(c).get_table_names())
    engine.dispose()
    assert {"kept_chat_folders", "revoked_sessions"} <= tables
