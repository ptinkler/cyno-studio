"""Tests for web.storage — the admin's check for files no user's Media list can show."""

import io
import os
import types
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import web.api
import web.auth.users
import web.core.config as config
from tests.jsonpath import obj, rows, seq, text
from web.core import metadata
from web.core.metadata import MetadataDB, User

pytest_plugins = ["tests.api_fixtures"]

ME = "test-user"  # the tests' signed-in admin (see conftest)


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, "PNG")
    return buf.getvalue()


def _write(rel: str, data: bytes | None = None) -> Path:
    path = config.ROOT_DIR / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png() if data is None else data)
    return path


@pytest.fixture
def disk(db: MetadataDB) -> dict[str, str]:
    """My chat (with a recorded picture, an orphan, a transcript and a temp file), another user's chat, and dead files.

    Everything is old enough except one ownerless file written just now.
    """
    with db.write_session() as session:
        session.add(User(id=ME, provider="local", provider_sub=ME))
        session.commit()
    mine = db.create_conversation(title="Mine")
    db.add_chat_message(
        mine.id,
        "assistant",
        "",
        media=[
            {"id": "g", "kind": "image", "source": "generated", "status": "done", "file": "img_1.png"},
            {"id": "t", "kind": "transcript", "status": "done", "file": "talk.srt"},
        ],
    )
    token = metadata.set_tenant("someone-else")
    try:
        theirs = db.create_conversation(title="Theirs")
    finally:
        metadata.reset_tenant(token)
    for rel in (
        f"chat/{mine.id}/img_1.png",
        f"chat/{mine.id}/img_orphan.png",  # in my Media list already
        f"chat/{theirs.id}/img_2.png",  # someone else's, still someone's
        "chat/lost-chat/img_lost.png",
        "chat/.deleting-old/img_old.png",
        "library/up_root.png",
        "library/gone-user/up_gone.png",
        f"library/{ME}/up_mine.png",
    ):
        _write(rel)
    _write(f"chat/{mine.id}/talk.srt", b"1\n")
    _write(f"chat/{mine.id}/img_3.png.part", b"half")
    _write(f"library/{ME}/notes.txt", b"x")
    for p in config.ROOT_DIR.rglob("*"):
        if p.is_file():
            os.utime(p, (0, 0))
    _write("chat/lost-chat/img_new.png")  # too new to call dead
    return {"mine": mine.id, "theirs": theirs.id}


def _scan(client: TestClient) -> dict[str, str]:
    r = client.get("/api/admin/storage")
    assert r.status_code == 200
    return {text(f, "path"): text(f, "group") for f in rows(r, "files")}


def test_scan_lists_only_what_no_one_can_see(client: TestClient, disk: dict[str, str]) -> None:
    """Test that the scan finds each kind of dead file, and leaves out what a user can see or is too new."""
    assert _scan(client) == {
        "chat/lost-chat/img_lost.png": "ownerless",
        "chat/.deleting-old/img_old.png": "deleting",
        "library/up_root.png": "library",
        "library/gone-user/up_gone.png": "library",
        f"chat/{disk['mine']}/img_3.png.part": "stray",
        f"library/{ME}/notes.txt": "stray",
    }


def test_only_the_admin_may_look(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that every route is refused to a user who isn't the admin."""
    user = types.SimpleNamespace(id=ME, is_admin=False, email="u@local", name="U", password_hash=None)

    def resolve(_cookie: str | None = None) -> types.SimpleNamespace:
        return user

    for module in (web.auth.users, web.api):
        monkeypatch.setattr(module, "resolve_current_user", resolve)
    assert client.get("/api/admin/storage").status_code == 403
    assert client.get("/api/admin/storage/file", params={"path": "library/up_root.png"}).status_code == 403
    assert client.post("/api/admin/storage/delete", json={"paths": ["library/up_root.png"]}).status_code == 403


def test_file_and_thumb_of_a_dead_picture(client: TestClient, disk: dict[str, str]) -> None:
    """Test that a dead picture can be seen and thumbnailed, and a live or outside one can't."""
    assert disk
    assert client.get("/api/admin/storage/file", params={"path": "chat/lost-chat/img_lost.png"}).content == _png()
    assert client.get("/api/admin/storage/thumb", params={"path": "chat/lost-chat/img_lost.png"}).status_code == 200
    for path in (f"chat/{disk['theirs']}/img_2.png", "chat/lost-chat/img_new.png", "../data/metadata.db", "chat"):
        assert client.get("/api/admin/storage/file", params={"path": path}).status_code == 404, path


def test_download_a_group_or_folder(client: TestClient, disk: dict[str, str]) -> None:
    """Test that the zip holds the dead files asked for, at their paths."""
    assert disk

    def names(**params: str) -> set[str]:
        r = client.get("/api/admin/storage/download", params=params)
        assert r.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
            return set(zf.namelist())

    assert names(group="library") == {"library/up_root.png", "library/gone-user/up_gone.png"}
    assert names(folder="chat/lost-chat") == {"chat/lost-chat/img_lost.png"}
    assert len(names()) == 6


def test_delete_removes_dead_files_and_their_empty_folders(client: TestClient, disk: dict[str, str]) -> None:
    """Test that a delete removes dead files (and folders left empty), and skips anything someone can see."""
    live = [f"chat/{disk['theirs']}/img_2.png", f"chat/{disk['mine']}/img_orphan.png", "chat/lost-chat/img_new.png"]
    dead = ["chat/.deleting-old/img_old.png", "library/gone-user/up_gone.png", "chat/lost-chat/img_lost.png"]
    r = obj(client.post("/api/admin/storage/delete", json={"paths": [*dead, *live, "../etc/passwd"]}))
    assert seq(r, "deleted") == dead
    assert seq(r, "skipped") == [*live, "../etc/passwd"]
    root = config.ROOT_DIR
    assert not (root / "chat/.deleting-old").exists()
    assert not (root / "library/gone-user").exists()
    assert (root / "chat/lost-chat/img_new.png").exists()  # its folder stays: not empty
    assert all((root / p).exists() for p in live)
    assert (root / "chat").is_dir()
    assert (root / "library").is_dir()
