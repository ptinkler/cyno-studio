"""Tests for web.media.download — every media file as one zip."""

import io
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import web.core.config as config
from tests.jsonpath import obj, text
from web.core.metadata import MetadataDB
from web.media.download import stream_zip

pytest_plugins = ["tests.api_fixtures"]


def _png(color: str) -> bytes:  # each file of a test its own colour, or the list shows them as one
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(buf, "PNG")
    return buf.getvalue()


def _chat(db: MetadataDB, title: str, files: dict[str, str]) -> str:
    """A chat with these files (name -> "upload" or "generated"), each recorded on a message, its name as prompt."""
    c = db.create_conversation(title=title)
    d = config.ROOT_DIR / "chat" / c.id
    d.mkdir(parents=True, exist_ok=True)
    for name, source in files.items():
        if not (d / name).exists():
            (d / name).write_bytes(_png("red" if source == "upload" else "green" if name == "img_1.png" else "white"))
        db.add_chat_message(
            c.id,
            "assistant",
            "",
            media=[{"id": name, "kind": "image", "source": source, "status": "done", "file": name, "prompt": name}],
        )
    return c.id


@pytest.fixture
def library(client: TestClient, db: MetadataDB) -> dict[str, str]:
    """An upload in the library, two chats called Fox (one sharing a file with the other), a chat note, and orphans.

    One orphan is in a live chat, one in a deleted chat whose files were kept.
    """
    up = text(obj(client.post("/api/media/upload", files={"file": ("a.png", _png("blue"), "image/png")})), "name")
    fox = _chat(db, "Fox", {"up_1.png": "upload", "img_1.png": "generated", "img_hedgehog.png": "generated"})
    root = config.ROOT_DIR / "chat"
    fox2 = _chat(db, "Fox", {})
    os.link(root / fox / "img_1.png", root / fox2 / "img_1.png")  # a branch links its media in under the same name
    _chat(db, "Fox", {})  # no media: no folder in the zip
    db.add_chat_message(
        fox2,
        "assistant",
        "",
        media=[{"id": "b", "kind": "image", "source": "generated", "status": "done", "file": "img_1.png"}],
    )
    (root / fox / "img_lost.png").write_bytes(_png("purple"))
    (root / fox / "notes.txt").write_text("not media")
    (root / "gone").mkdir()
    (root / "gone" / "img_old.png").write_bytes(_png("yellow"))
    db.keep_chat_folder("gone")
    for p in root.rglob("*"):
        if p.is_file():
            os.utime(p, (0, 0))
    return {"fox": fox, "fox2": fox2, "upload": up}


def _names(client: TestClient, query: str = "") -> set[str]:
    r = client.get(f"/api/media/download{query}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert "attachment" in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert zf.testzip() is None
        return set(zf.namelist())


def test_no_filters_gives_every_picture_by_folder(client: TestClient, library: dict[str, str]) -> None:
    """Test that with no filters the zip holds every picture (uploads, chats, orphans), in folders, and no text."""
    fox2 = library["fox2"][:8]
    assert _names(client, "?kind=image") == {
        f"library/{library['upload']}",
        "chats/Fox/up_1.png",
        "chats/Fox/img_1.png",
        f"chats/Fox ({fox2})/img_1.png",  # the same file in a second chat of the same title
        "chats/Fox/img_hedgehog.png",
        "chats/Fox/img_lost.png",
        "chats/Deleted chat/img_old.png",
    }


def test_filters_and_search_narrow_it(client: TestClient, library: dict[str, str]) -> None:
    """Test that the list's filters and search pick what goes in, as they pick what the list shows."""
    assert library
    flat = "?kind=image&layout=flat"
    assert _names(client, f"{flat}&q=hedgehog") == {"img_hedgehog.png"}
    assert _names(client, f"{flat}&source=upload") == {library["upload"], "up_1.png"}
    assert _names(client, f"{flat}&origin=orphan") == {"img_lost.png", "img_old.png"}
    assert _names(client, "?kind=video") == set()


def test_flat_layout_has_no_folders_and_one_copy(client: TestClient, library: dict[str, str]) -> None:
    """Test that the flat zip puts everything at the top, each picture once."""
    assert _names(client, "?kind=image&layout=flat&source=generated") == {
        "img_1.png",
        "img_hedgehog.png",
        "img_lost.png",
        "img_old.png",
    }
    assert library


def test_bad_layout_is_refused(client: TestClient) -> None:
    """Test that an unknown layout is a 422."""
    assert client.get("/api/media/download?layout=tree").status_code == 422


def test_stream_skips_missing_files(tmp_path: Path) -> None:
    """Test that the zip streams in pieces, keeps big files whole, and leaves out a file gone since listing."""
    big = tmp_path / "big.mp4"
    big.write_bytes(os.urandom(3 * (1 << 20) + 5))
    pieces = list(stream_zip([("v/big.mp4", big), ("gone.png", tmp_path / "gone.png")]))
    assert len(pieces) > 3
    with zipfile.ZipFile(io.BytesIO(b"".join(pieces))) as zf:
        assert zf.namelist() == ["v/big.mp4"]
        assert zf.read("v/big.mp4") == big.read_bytes()
        assert zf.getinfo("v/big.mp4").compress_type == zipfile.ZIP_STORED
