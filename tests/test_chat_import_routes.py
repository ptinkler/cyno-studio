"""Tests for web.transfer.import_routes: the imports folder, chunked uploads and a run's progress."""

import json
import os
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from tests.chat_fixtures import png_bytes
from tests.jsonpath import dig, obj, rows, seq, text
from tests.stubs import stub
from web.core.metadata import MetadataDB
from web.transfer import import_routes as imp_routes
from web.transfer import importer

pytest_plugins = ["tests.chat_fixtures"]


@pytest.fixture
def imp(chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch) -> None:
    """The importer, on the test database."""
    monkeypatch.setattr(importer, "get_db", stub(lambda: db))


@pytest.fixture
def export_zip(tmp_path: Path) -> Path:
    """An export of one chat, a few upload chunks long."""
    path = tmp_path / "export.zip"
    message = {"id": 1, "parent_id": None, "role": "user", "content": "draw a fox"}
    chat = {"id": "c1", "title": "Foxes", "messages": [message], "current_leaf_id": 1}
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("cyno-chats.json", json.dumps({"format": "cyno-chats", "version": 1, "conversations": [chat]}))
        zf.writestr("chats/c1/img_fox.png", png_bytes())
        zf.writestr("chats/c1/notes.txt", os.urandom(3000))
    return path


class TestRoutes:
    """Tests for routes."""

    def test_lists_exports_and_runs_an_import(
        self, imp: None, client: TestClient, export_zip: Path, tmp_path: Path
    ) -> None:
        """Test that lists exports and runs an import."""
        (tmp_path / "imports" / "test-user").mkdir(parents=True)
        export_zip.rename(tmp_path / "imports" / "test-user" / "export1.zip")
        data = client.get("/api/chat/import")
        assert [f["name"] for f in rows(data, "files")] == ["export1.zip"]
        assert dig(data, "job", "state") == "idle"
        assert client.post("/api/chat/import", json={"file": "export1.zip"}).status_code == 200
        job = obj(client.get("/api/chat/import"), "job")
        for _ in range(100):
            job = obj(client.get("/api/chat/import"), "job")
            if job["state"] != "running":
                break
            time.sleep(0.05)
        assert job["state"] == "done"
        assert job["new"] == 1
        assert [c["title"] for c in rows(client.get("/api/chat/conversations"), "conversations")] == ["Foxes"]

    def test_only_exports_in_the_imports_folder(self, imp: None, client: TestClient) -> None:
        """Test that only exports in the imports folder."""
        assert client.post("/api/chat/import", json={"file": "nope.zip"}).status_code == 404
        assert client.post("/api/chat/import", json={"file": "../x.zip"}).status_code == 400

    def test_the_folder_is_named_within_the_data_folder_not_on_the_server(self, imp: None, client: TestClient) -> None:
        """The page says where in the data folder to put an export, without giving away where that is."""
        assert client.get("/api/chat/import").json()["folder"] == "imports/test-user"

    def test_another_users_export_is_not_importable(
        self, imp: None, client: TestClient, export_zip: Path, tmp_path: Path
    ) -> None:
        """The imports folder is per-tenant.

        So a user can't list or import an export another user uploaded (even knowing its filename).
        """
        (tmp_path / "imports" / "other-user").mkdir(parents=True)
        export_zip.rename(tmp_path / "imports" / "other-user" / "export1.zip")
        assert seq(client.get("/api/chat/import"), "files") == []  # not listed
        assert client.post("/api/chat/import", json={"file": "export1.zip"}).status_code == 404


class TestUpload:
    """Tests for upload."""

    @pytest.fixture
    def small_chunks(self, imp: None, monkeypatch: pytest.MonkeyPatch) -> None:
        """Make uploads go in small chunks."""
        monkeypatch.setattr(imp_routes, "UPLOAD_CHUNK", 1000)

    def _start(self, client: TestClient, raw: bytes, name: str = "export1.zip") -> str:
        """Start an upload; return its id."""
        return text(client.post("/api/chat/import/uploads", json={"name": name, "size": len(raw)}), "id")

    def _send(self, client: TestClient, upload_id: str, offset: int, raw: bytes) -> Response:
        return client.post(
            f"/api/chat/import/uploads/{upload_id}",
            data={"offset": str(offset)},
            files={"chunk": ("blob", raw, "application/octet-stream")},
        )

    def _upload(self, client: TestClient, raw: bytes, name: str = "export1.zip") -> Response:
        up = self._start(client, raw, name)
        sent = [self._send(client, up, offset, raw[offset : offset + 1000]) for offset in range(0, len(raw), 1000)]
        return sent[-1]

    def test_chunks_become_an_export_in_the_imports_folder(
        self, small_chunks: None, client: TestClient, export_zip: Path, tmp_path: Path
    ) -> None:
        """Test that chunks become an export in the imports folder."""
        raw = export_zip.read_bytes()
        assert len(raw) > 2000  # several chunks
        resp = self._upload(client, raw)
        assert dig(resp) == {"received": len(raw), "file": "export1.zip"}
        assert (tmp_path / "imports" / "test-user" / "export1.zip").read_bytes() == raw
        files = rows(client.get("/api/chat/import"), "files")
        assert [f["name"] for f in files] == ["export1.zip"]  # the upload's own files aren't listed
        assert sorted(p.name for p in (tmp_path / "imports" / "test-user").iterdir()) == ["export1.zip"]

    def test_a_resent_chunk_replaces_itself(
        self, small_chunks: None, client: TestClient, export_zip: Path, tmp_path: Path
    ) -> None:
        """Test that a resent chunk replaces itself."""
        raw = export_zip.read_bytes()
        up = self._start(client, raw)
        assert dig(self._send(client, up, 0, raw[:1000])) == {"received": 1000, "file": None}
        assert dig(self._send(client, up, 0, raw[:1000])) == {"received": 1000, "file": None}
        assert self._send(client, up, 2000, raw[2000:3000]).status_code == 409  # one was skipped
        sent = [self._send(client, up, offset, raw[offset : offset + 1000]) for offset in range(1000, len(raw), 1000)]
        assert text(sent[-1], "file") == "export1.zip"
        assert (tmp_path / "imports" / "test-user" / "export1.zip").read_bytes() == raw

    def test_the_same_name_twice_is_kept_apart(self, small_chunks: None, client: TestClient, export_zip: Path) -> None:
        """Test that the same name twice is kept apart."""
        raw = export_zip.read_bytes()
        self._upload(client, raw)
        assert text(self._upload(client, raw), "file") == "export1 (2).zip"

    def test_only_chat_exports(self, small_chunks: None, client: TestClient, tmp_path: Path) -> None:
        """Test that only chat exports are taken."""
        assert client.post("/api/chat/import/uploads", json={"name": "x.txt", "size": 5}).status_code == 400
        assert self._upload(client, b"not a zip").status_code == 400
        other = tmp_path / "other.zip"
        with zipfile.ZipFile(other, "w") as zf:
            zf.writestr("readme.txt", "hi")
        assert "cyno-chats.json" in text(self._upload(client, other.read_bytes()), "detail")
        assert list((tmp_path / "imports" / "test-user").iterdir()) == []

    def test_chunks_past_the_end_or_too_big(self, small_chunks: None, client: TestClient) -> None:
        """Test that chunks past the end or too big."""
        up = self._start(client, b"x" * 1500)
        assert self._send(client, up, 1000, b"x" * 600).status_code == 400
        assert self._send(client, up, 0, b"x" * 1001).status_code == 400

    def test_cancel_and_unknown_uploads(self, small_chunks: None, client: TestClient, tmp_path: Path) -> None:
        """Test that cancel and unknown uploads."""
        up = self._start(client, b"x" * 1500)
        client.delete(f"/api/chat/import/uploads/{up}")
        assert list((tmp_path / "imports" / "test-user").iterdir()) == []
        assert self._send(client, up, 0, b"x").status_code == 404
        assert self._send(client, "not-an-id", 0, b"x").status_code == 404
