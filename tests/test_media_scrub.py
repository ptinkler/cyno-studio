"""Tests for web/media/scrub: pictures lose their metadata, never their pixels."""

import asyncio
import base64
import io
import os
from pathlib import Path

import pytest
from fastapi import UploadFile
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from starlette.datastructures import Headers

from tests.migrations import run_migration
from web.core import config
from web.media import scrub
from web.uploads.files import file_to_data_url, read_image_upload

GPS_IFD, ORIENTATION, MAKE = 0x8825, 0x0112, 0x010F
ROTATED_90 = 6  # EXIF orientation: the camera stored it turned a quarter
XMP = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF/></x:xmpmeta>'
IDENTIFYING = b"Owner's phone 51.5N"
TRAILER = b"SEFHvendor-trailer" + IDENTIFYING


def _exif(orientation: int = 1) -> Image.Exif:
    exif = Image.Exif()
    exif[MAKE] = IDENTIFYING.decode()
    exif[ORIENTATION] = orientation
    exif.get_ifd(GPS_IFD)[2] = (51.0, 30.0, 0.0)  # latitude
    return exif


def _picture(size: tuple[int, int] = (32, 16)) -> Image.Image:
    img = Image.new("RGB", size, (10, 120, 60))
    for x in range(size[0]):
        img.putpixel((x, 0), (x * 7 % 256, 40, 200))
    return img


def _saved(fmt: str, img: Image.Image | None = None, **kw: object) -> bytes:
    buf = io.BytesIO()
    (img or _picture()).save(buf, fmt, **kw)
    return buf.getvalue()


def _png_text() -> PngInfo:
    info = PngInfo()
    info.add_text("Author", IDENTIFYING.decode())
    info.add_itxt("XML:com.adobe.xmp", XMP.decode())
    return info


def _assert_clean(data: bytes) -> Image.Image:
    assert IDENTIFYING not in data
    assert b"Exif" not in data
    assert b"xmpmeta" not in data
    img = Image.open(io.BytesIO(data))
    img.load()
    assert not img.getexif()
    assert not {"exif", "xmp", "XML:com.adobe.xmp", "comment", "Author"} & set(img.info)
    return img


def _pixels(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as img:
        return img.convert("RGB").tobytes()


CASES = {
    "jpeg": lambda: _saved("JPEG", exif=_exif(), comment=IDENTIFYING, xmp=XMP, quality=90) + TRAILER,
    "png": lambda: _saved("PNG", exif=_exif(), pnginfo=_png_text()),
    "webp": lambda: _saved("WEBP", exif=_exif(), xmp=XMP, lossless=True),
    "gif": lambda: _saved("GIF", comment=IDENTIFYING),
}


@pytest.mark.parametrize("fmt", CASES)
def test_metadata_goes_pixels_stay(fmt: str) -> None:
    """Test that EXIF, XMP, text, comments and trailers are removed, and the picture data copied as it is."""
    raw = CASES[fmt]()
    assert IDENTIFYING in raw
    cleaned = scrub.clean_bytes(raw)
    _assert_clean(cleaned)
    assert _pixels(cleaned) == _pixels(raw)
    assert scrub.clean_bytes(cleaned) == cleaned  # nothing left to remove


def test_jpeg_keeps_colour_profile() -> None:
    """Test that a JPEG's colour profile stays, so colours don't shift."""
    icc = b"\0\0\0\x80fake-profile" + b"\0" * 116
    cleaned = scrub.clean_bytes(_saved("JPEG", exif=_exif(), icc_profile=icc))
    assert Image.open(io.BytesIO(cleaned)).info.get("icc_profile") == icc


def test_animated_gif_keeps_frames_and_loop() -> None:
    """Test that an animated GIF keeps every frame and its loop setting."""
    frames = [_picture(), Image.new("RGB", (32, 16), (200, 0, 0))]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], loop=0, duration=100, comment=IDENTIFYING)
    img = _assert_clean(scrub.clean_bytes(buf.getvalue()))
    assert getattr(img, "n_frames", 1) == len(frames)
    assert img.info.get("loop") == 0


def test_sideways_photo_is_redrawn_upright() -> None:
    """Test that a photo stored turned (EXIF orientation) comes out upright, since its orientation tag goes."""
    raw = _saved("JPEG", _picture((40, 20)), exif=_exif(ROTATED_90), quality=95)
    img = _assert_clean(scrub.clean_bytes(raw))
    assert img.size == (20, 40)


def test_other_files_untouched() -> None:
    """Test that a file that isn't a picture comes back unchanged."""
    assert scrub.clean_bytes(b"\0\0\0\x18ftypmp42 video") == b"\0\0\0\x18ftypmp42 video"


def test_upload_is_cleaned_before_it_is_stored() -> None:
    """Test that an image upload comes back without its metadata."""
    raw = CASES["jpeg"]()
    upload = UploadFile(io.BytesIO(raw), headers=Headers({"content-type": "image/jpeg"}))
    content, ext = asyncio.run(read_image_upload(upload))
    assert ext == ".jpg"
    _assert_clean(content)


def test_clean_file_keeps_time_and_cleans_every_link(tmp_path: Path) -> None:
    """Test that a file is cleaned in place: its time kept and every hard link to it clean too."""
    path, link = tmp_path / "up_1.jpg", tmp_path / "up_2.jpg"
    path.write_bytes(CASES["jpeg"]())
    os.utime(path, (1_000_000, 1_000_000))
    os.link(path, link)
    assert scrub.clean_file(path)
    assert path.stat().st_mtime == 1_000_000
    _assert_clean(link.read_bytes())
    assert not scrub.pending_copy(path).exists()
    assert not scrub.clean_file(path)  # already clean


def test_sent_pictures_are_cleaned(tmp_path: Path) -> None:
    """Test that a picture sent to a provider inline goes, and stays on disk, without metadata."""
    path = tmp_path / "ref.png"
    path.write_bytes(CASES["png"]())
    url = file_to_data_url(path)
    _assert_clean(base64.b64decode(url.split(",", 1)[1]))
    _assert_clean(path.read_bytes())


def test_migration_cleans_stored_pictures() -> None:
    """Test that migration 0044 cleans pictures in the media folders, drops the old sweep marker, and nothing else."""
    root = config.ROOT_DIR
    stored = [
        root / "chat" / "c1" / "up_a.jpg",
        root / "library" / "u1" / "b.webp",
        root / "characters" / "3" / "c.png",
    ]
    for path, fmt in zip(stored, ("jpeg", "webp", "png"), strict=True):
        path.parent.mkdir(parents=True)
        path.write_bytes(CASES[fmt]())
    elsewhere = root / "src" / "fixture.jpg"  # outside the media folders: in development that is the repo
    elsewhere.parent.mkdir()
    elsewhere.write_bytes(CASES["jpeg"]())
    marker = config.DB_PATH.parent / ".metadata-swept-v2"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("done\n")
    run_migration("0044_strip_stored_media_metadata.py")
    for path in stored:
        _assert_clean(path.read_bytes())
    assert IDENTIFYING in elsewhere.read_bytes()
    assert not marker.exists()


def test_cleaning_finishes_an_interrupted_write() -> None:
    """Test that a write a crash cut short is completed from the copy left beside it, next time the file is cleaned."""
    path = config.ROOT_DIR / "chat" / "c1" / "up_a.jpg"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"half-written")
    clean = scrub.clean_bytes(CASES["jpeg"]())
    scrub.pending_copy(path).write_bytes(clean)
    scrub.clean_file(path)
    assert path.read_bytes() == clean
    assert not scrub.pending_copy(path).exists()


def test_cleaning_drops_an_incomplete_copy() -> None:
    """Test that a copy a crash cut short is deleted, never written over the file."""
    path = config.ROOT_DIR / "chat" / "c1" / "up_a.jpg"
    path.parent.mkdir(parents=True)
    original = CASES["jpeg"]()
    path.write_bytes(original)
    scrub.partial_copy(path).write_bytes(b"half")
    scrub.clean_file(path)
    _assert_clean(path.read_bytes())
    assert path.read_bytes() != b"half"
    assert not scrub.partial_copy(path).exists()
