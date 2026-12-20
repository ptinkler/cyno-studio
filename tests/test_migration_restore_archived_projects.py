"""Migration 0048: Generate-page projects that never became threads (the archived ones) become gallery threads."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest
import sqlalchemy as sa

import web.core.config as config
from tests.migrations import run_migration
from web.jsonutil import as_objects, loads

MIGRATION = "0048_restore_archived_projects.py"


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The data folder the migration reads and writes."""
    monkeypatch.setattr(config, "ROOT_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "ASSETS_DIR", tmp_path / "data" / "assets")
    return tmp_path / "data"


@pytest.fixture
def conn(tmp_path: Path, root: Path) -> Iterator[sa.Connection]:
    """Three old projects: one already a thread, one archived with files, one archived whose files are gone."""
    clip = root / "assets" / "old-folder" / "clip.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"video")
    (root / "assets" / "old-folder" / "still.png").write_bytes(b"image")
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c:
        for ddl in (
            (
                "CREATE TABLE projects (slug TEXT, name TEXT, assets_folder TEXT, user_id TEXT, archived BOOLEAN,"
                " created_at TEXT, updated_at TEXT)"
            ),
            (
                "CREATE TABLE jobs (project TEXT, task_id TEXT, model TEXT, prompt TEXT, job_type TEXT,"
                " video_path TEXT, image_url TEXT, status TEXT, aspect_ratio TEXT, resolution TEXT, length INTEGER,"
                " generate_audio BOOLEAN, credits_used INTEGER, created_at TEXT)"
            ),
            "CREATE TABLE downloads (task_id TEXT, local_path TEXT, file_type TEXT)",
            "CREATE TABLE generation_favourites (filename TEXT)",
            (
                "CREATE TABLE chat_conversations (id TEXT PRIMARY KEY, user_id TEXT, title TEXT, kind TEXT,"
                " pinned BOOLEAN, import_source TEXT, import_id TEXT, created_at TEXT, updated_at TEXT)"
            ),
            (
                "CREATE TABLE chat_messages (id INTEGER PRIMARY KEY, conversation_id TEXT, user_id TEXT,"
                " parent_id INTEGER, role TEXT, content TEXT, media_json TEXT, model TEXT, mode TEXT, lane TEXT,"
                " status TEXT, created_at TEXT)"
            ),
        ):
            c.execute(sa.text(ddl))
        c.execute(
            sa.text(
                "INSERT INTO projects VALUES ('live', 'Live', 'live-folder', 'u1', 0, '2026-01-01', NULL),"
                " ('old', 'Old one', 'old-folder', 'u1', 1, '2026-02-01', '2026-02-03'),"
                " ('gone', 'Gone', 'gone-folder', 'u1', 1, '2026-03-01', NULL)"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO jobs VALUES"
                " ('old', 't1', 'kling-v2-1', 'a fox', 'video', '/nas/somewhere/clip.mp4', NULL, 'succeeded', '16:9',"
                " '720p', 5, 1, 40, '2026-02-01 10:00'),"
                " ('old', 't2', 'flux', 'a hat', 'image', NULL, NULL, 'done', '1:1', NULL, NULL, NULL, NULL,"
                " '2026-02-02 10:00'),"
                " ('old', 't3', 'flux', 'failed', 'image', NULL, NULL, 'failed', NULL, NULL, NULL, NULL, NULL,"
                " '2026-02-02 11:00'),"
                " ('gone', 't4', 'flux', 'lost', 'image', '/nas/missing.png', NULL, 'done', NULL, NULL, NULL, NULL,"
                " NULL, '2026-03-01 10:00')"
            )
        )
        c.execute(sa.text("INSERT INTO downloads VALUES ('t2', '/nas/elsewhere/still.png', 'image/png')"))
        c.execute(sa.text("INSERT INTO generation_favourites VALUES ('still.png')"))
        c.execute(
            sa.text(
                "INSERT INTO chat_conversations (id, user_id, title, kind, import_source, import_id)"
                " VALUES ('done-already', 'u1', 'Live', 'gallery', 'migrated-project', 'live')"
            )
        )
        yield c


def _threads(conn: sa.Connection) -> list[tuple[str, str, str, str, str]]:
    return cast(
        "list[tuple[str, str, str, str, str]]",
        conn.execute(
            sa.text(
                "SELECT id, title, kind, import_id, user_id FROM chat_conversations"
                " WHERE import_source = 'archived-project'"
            )
        ).all(),
    )


def test_an_archived_project_becomes_a_gallery_thread_of_its_finished_jobs(conn: sa.Connection, root: Path) -> None:
    """Test that each finished job with files is one gallery exchange, its files linked into the thread's folder."""
    run_migration(MIGRATION, conn)
    [(conv_id, title, kind, slug, user)] = _threads(conn)
    assert (title, kind, slug, user) == ("Old one", "gallery", "old", "u1")
    rows = cast(
        "list[tuple[int, str, int | None, str, str | None, str, str]]",
        conn.execute(
            sa.text(
                "SELECT id, role, parent_id, content, media_json, mode, lane FROM chat_messages"
                " WHERE conversation_id = :c ORDER BY id"
            ),
            {"c": conv_id},
        ).all(),
    )
    assert [(r[1], r[5], r[6]) for r in rows] == [
        ("user", "video", "gallery"),
        ("assistant", "video", "gallery"),
        ("user", "image", "gallery"),
        ("assistant", "image", "gallery"),
    ]
    assert rows[0][2] is None
    assert rows[1][2] == rows[0][0]  # the reply answers its prompt
    assert rows[0][3] == "a fox"
    [video] = as_objects(loads(str(rows[1][4])))
    assert {k: video[k] for k in ("kind", "source", "status", "file", "prompt", "model", "credits")} == {
        "kind": "video",
        "source": "generated",
        "status": "done",
        "file": "clip.mp4",
        "prompt": "a fox",
        "model": "kling-v2-1",
        "credits": 40,
    }
    assert video["params"] == {"aspect_ratio": "16:9", "resolution": "720p", "length": 5, "generate_audio": True}
    [still] = as_objects(loads(str(rows[3][4])))
    assert still["favourite"] is True
    for name in ("clip.mp4", "still.png"):
        linked = root / "chat" / conv_id / name
        assert os.path.samestat(linked.stat(), (root / "assets" / "old-folder" / name).stat())


def test_projects_already_threads_or_without_files_get_none(conn: sa.Connection) -> None:
    """Test that the project 0018 moved, and one whose files are all gone, get no thread; a second run adds none."""
    run_migration(MIGRATION, conn)
    run_migration(MIGRATION, conn)
    assert [t[3] for t in _threads(conn)] == ["old"]


def test_without_the_old_tables_nothing_happens(tmp_path: Path, root: Path) -> None:
    """Test that a database made after the project pages went (no projects table) is left alone."""
    del root
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE chat_conversations (id TEXT PRIMARY KEY, import_source TEXT)"))
        run_migration(MIGRATION, c)
        assert c.execute(sa.text("SELECT count(*) FROM chat_conversations")).scalar_one() == 0
