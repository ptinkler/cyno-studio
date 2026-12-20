"""Disk limits: what counts as a user's, who sees and sets the limit, what is refused, and the import-zip cleanup."""

import io
import os
import time
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import web.api
import web.auth.users
import web.core.config as config
from tests.jsonpath import obj, rows, text
from web.core import metadata
from web.core.metadata import MetadataDB, User
from web.storage import cleanup, usage
from web.transfer.chatgpt import routes as imports

pytest_plugins = ["tests.api_fixtures"]

ME = "test-user"  # the tests' signed-in admin (see conftest)
MB = 1024 * 1024


def _png(side: int) -> bytes:
    """A PNG of noise (it doesn't compress): about 3 bytes a pixel."""
    buf = io.BytesIO()
    Image.frombytes("RGB", (side, side), os.urandom(side * side * 3)).save(buf, "PNG")
    return buf.getvalue()


def _write(rel: str, size: int) -> Path:
    path = config.ROOT_DIR / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


@pytest.fixture
def me(db: MetadataDB) -> str:
    """The signed-in admin as a stored user, with a chat; returns the chat's id."""
    with db.write_session() as session:
        session.add(User(id=ME, email="me@local", provider="local", provider_sub=ME))
        session.add(User(id="other", email="other@local", provider="local", provider_sub="other"))
        session.commit()
    return db.create_conversation(title="Mine").id


def test_a_users_files_are_their_chats_characters_library_and_imports(db: MetadataDB, me: str) -> None:
    """Every folder of theirs counts; another user's files and the caches don't."""
    character = db.create_character("Ann")
    token = metadata.set_tenant("other")
    try:
        theirs = db.create_conversation(title="Theirs").id
    finally:
        metadata.reset_tenant(token)
    _write(f"chat/{me}/a.png", 100)
    _write(f"chat/{me}/sub/b.png", 20)
    _write(f"characters/{character.id}/c.png", 3)
    _write(f"library/{ME}/d.png", 4000)
    _write(f"imports/{ME}/e.zip", 50000)
    _write(f"chat/{theirs}/f.png", 999)
    _write("cache/media-thumbs/g.webp", 999)
    assert usage.used_bytes(ME) == 100 + 20 + 3 + 4000 + 50000
    assert usage.used_bytes("other") == 999


def test_everyone_sees_their_own_use_and_the_admin_sets_limits(client: TestClient, me: str) -> None:
    """GET /api/storage is the user's own; the admin lists everyone and sets or clears a limit."""
    _write(f"chat/{me}/a.png", 2 * MB)
    assert obj(client.get("/api/storage")) == {"used_bytes": 2 * MB, "limit_bytes": None}
    assert client.put("/api/admin/storage/users/other/quota", json={"quota_mb": 5}).status_code == 200
    listed = {text(u, "id"): u for u in rows(client.get("/api/admin/storage/users"))}
    assert listed["other"]["quota_mb"] == 5
    assert listed[ME]["used_bytes"] == 2 * MB
    assert client.put("/api/admin/storage/users/other/quota", json={"quota_mb": None}).status_code == 200
    assert client.put("/api/admin/storage/users/nobody/quota", json={"quota_mb": 5}).status_code == 404
    assert client.put("/api/admin/storage/users/other/quota", json={"quota_mb": 0}).status_code == 422


def test_only_the_admin_sees_everyone(client: TestClient, monkeypatch: pytest.MonkeyPatch, me: str) -> None:
    """A user who isn't the admin can't list others or set limits."""
    user = types.SimpleNamespace(id=ME, is_admin=False, email="u@local", name="U", password_hash=None)

    def resolve(_cookie: str | None = None) -> types.SimpleNamespace:
        return user

    for module in (web.auth.users, web.api):
        monkeypatch.setattr(module, "resolve_current_user", resolve)
    assert client.get("/api/admin/storage/users").status_code == 403
    assert client.put(f"/api/admin/storage/users/{ME}/quota", json={"quota_mb": 9}).status_code == 403
    assert client.get("/api/storage").status_code == 200


def test_an_upload_that_would_go_over_the_limit_is_refused(client: TestClient, db: MetadataDB, me: str) -> None:
    """Under the limit an upload is kept; one that would pass it gets 507 and says how full the account is."""
    db.set_user_disk_quota(ME, 1)
    _write(f"chat/{me}/a.png", MB - 20_000)
    small = client.post("/api/media/upload", files={"file": ("s.png", _png(4), "image/png")})
    assert small.status_code == 200, small.text
    big = client.post("/api/media/upload", files={"file": ("b.png", _png(100), "image/png")})
    assert big.status_code == 507
    assert "Your storage is full" in text(big, "detail")


def test_an_export_too_big_for_the_room_left_is_refused_before_upload(
    client: TestClient, db: MetadataDB, me: str
) -> None:
    """The chunked import upload says up front how big it will be, so a full account is told before it sends."""
    db.set_user_disk_quota(ME, 1)
    r = client.post("/api/chat/import/chatgpt/uploads", json={"name": "chats.zip", "size": 2 * MB})
    assert r.status_code == 507


def test_week_old_import_zips_go_but_not_newer_ones_or_one_being_imported(
    me: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The daily cleanup deletes zips older than a week, except the one an import is reading."""
    old = _write(f"imports/{ME}/old.zip", 10)
    busy = _write(f"imports/{ME}/busy.zip", 10)
    fresh = _write(f"imports/{ME}/fresh.zip", 10)
    other = _write(f"imports/{ME}/notes.txt", 10)
    week_ago = time.time() - cleanup.KEEP_SECONDS - 60
    for path in (old, busy, other):
        os.utime(path, (week_ago, week_ago))

    def importing(user_id: str) -> str | None:
        return "busy.zip" if user_id == ME else None

    monkeypatch.setattr(imports, "importing", importing)
    assert cleanup.delete_old_imports() == [old]
    assert busy.exists()
    assert fresh.exists()
    assert other.exists()
