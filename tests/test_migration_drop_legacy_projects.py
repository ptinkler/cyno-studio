"""Migration 0049: the old Generate-page tables and assets folder are deleted; thread files linked from it stay."""

import os
from pathlib import Path

import pytest
import sqlalchemy as sa

import web.core.config as config
from tests.migrations import run_migration

MIGRATION = "0049_drop_legacy_projects.py"


def test_the_legacy_tables_and_assets_folder_go_and_linked_thread_files_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that the four old tables are dropped, the assets folder deleted, and a thread's linked copy kept."""
    root = tmp_path / "data"
    monkeypatch.setattr(config, "ROOT_DIR", root)
    original = root / "assets" / "old-folder" / "clip.mp4"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"video")
    linked = root / "chat" / "c1" / "clip.mp4"
    linked.parent.mkdir(parents=True)
    os.link(original, linked)
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        for table in ("projects", "jobs", "downloads", "generation_favourites", "chat_conversations"):
            c.execute(sa.text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)"))
        run_migration(MIGRATION, c)
        run_migration(MIGRATION, c)  # a second run finds nothing left to do
        assert set(sa.inspect(c).get_table_names()) == {"chat_conversations"}
    assert not (root / "assets").exists()
    assert linked.read_bytes() == b"video"
