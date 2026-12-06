"""Tests for web/uploads/files.py — image upload helpers shared by chat and Generate."""

import asyncio
import io
import os
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image
from starlette.datastructures import Headers

from web.uploads.files import (
    MAX_IMAGE_UPLOAD_BYTES,
    image_media_type,
    read_image_upload,
    safe_filename,
    store_deduped,
)


def _upload(content: bytes, content_type: str) -> UploadFile:
    """An upload carrying ``content`` and reporting ``content_type``."""
    return UploadFile(io.BytesIO(content), headers=Headers({"content-type": content_type}))


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("name", ["", "a/b.png", "..", "x..png", "a\\b.png", ".env", "../x"])
def test_safe_filename_rejects(name: str) -> None:
    """Test that safe filename rejects."""
    with pytest.raises(HTTPException) as e:
        safe_filename(name)
    assert e.value.status_code == 400


def test_safe_filename_accepts_plain_names() -> None:
    """Test that safe filename accepts plain names."""
    assert safe_filename("img_abc123.png") == "img_abc123.png"


def test_image_media_type() -> None:
    """Test that image media type."""
    assert image_media_type("a.JPG") == "image/jpeg"
    assert image_media_type("a.webp") == "image/webp"
    assert image_media_type("a.mp4") is None


def test_read_image_upload_ok() -> None:
    """Test that read image upload ok."""
    content, ext = asyncio.run(read_image_upload(_upload(_png(), "image/png")))
    assert ext == ".png"
    assert content.startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("content", "content_type", "msg"),
    [
        (b"x", "text/plain", "Unsupported file type"),
        (b"not an image", "image/png", "not a valid image"),
    ],
)
def test_read_image_upload_rejects(content: bytes, content_type: str, msg: str) -> None:
    """Test that read image upload rejects."""
    with pytest.raises(HTTPException) as e:
        asyncio.run(read_image_upload(_upload(content, content_type)))
    assert e.value.status_code == 400
    assert msg in e.value.detail


def test_read_image_upload_refuses_an_image_format_that_is_not_accepted() -> None:
    """A real image in a format outside the accepted four (here BMP) is refused whatever type it claims."""
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, "BMP")
    with pytest.raises(HTTPException) as e:
        asyncio.run(read_image_upload(_upload(buf.getvalue(), "image/png")))
    assert e.value.status_code == 400
    assert "not a valid image" in e.value.detail


def test_an_upload_known_to_be_too_big_is_refused_unread() -> None:
    """A file whose size is announced as over the cap is refused before any of it is read."""
    big = UploadFile(io.BytesIO(b""), size=MAX_IMAGE_UPLOAD_BYTES + 1, headers=Headers({"content-type": "image/png"}))
    with pytest.raises(HTTPException) as e:
        asyncio.run(read_image_upload(big))
    assert e.value.status_code == 400
    assert "too large" in e.value.detail


def test_an_upload_that_lies_about_its_size_is_still_capped() -> None:
    """Without a known size, no more than the cap (plus one byte, to notice) is ever read."""
    over = UploadFile(io.BytesIO(b"x" * (MAX_IMAGE_UPLOAD_BYTES + 5)), headers=Headers({"content-type": "image/png"}))
    with pytest.raises(HTTPException) as e:
        asyncio.run(read_image_upload(over))
    assert "too large" in e.value.detail


def test_uploading_a_stored_picture_again_makes_it_the_newest(tmp_path: Path) -> None:
    """The library dates an upload by its file: sent again, it is touched, so it lists first."""
    name = store_deduped(tmp_path, "up_", b"same", "png")
    os.utime(tmp_path / name, (1000, 1000))
    assert store_deduped(tmp_path, "up_", b"same", "png") == name
    assert (tmp_path / name).stat().st_mtime > 1000
