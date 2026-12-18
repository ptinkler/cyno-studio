"""Tests for web.media.zipstream — a streamed zip whose size is known before it is written."""

import io
import os
import zipfile
from pathlib import Path

import pytest

from web.media.zipstream import FileChangedError, entries, stream, zip_size


def _files(tmp_path: Path, sizes: dict[str, int]) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    for i, (name, size) in enumerate(sizes.items()):
        path = tmp_path / f"f{i}"
        path.write_bytes(os.urandom(size))
        out.append((name, path))
    return out


def _check(files: list[tuple[str, Path]]) -> None:
    """The size worked out matches the zip written, which opens and holds every file whole."""
    items = entries(files)
    data = b"".join(stream(items))
    assert zip_size(items) == len(data)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert zf.testzip() is None
        assert {n: zf.read(n) for n in zf.namelist()} == {n: p.read_bytes() for n, p in files}


SIZES = {"a.png": 10, "chats/Fox/b.mp4": 3 * (1 << 20) + 7, "empty.wav": 0, "chats/Fuchs ü/ç.png": 500}


def test_size_matches_the_zip(tmp_path: Path) -> None:
    """Test that the size is exact for plain, empty, large and non-ASCII names."""
    _check(_files(tmp_path, SIZES))


def test_size_matches_with_zip64_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the size stays exact past the ZIP64 limits: big files, far offsets, many files (limits shrunk)."""
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 1000)
    monkeypatch.setattr(zipfile, "ZIP_FILECOUNT_LIMIT", 3)
    _check(_files(tmp_path, {"small.png": 10, "big.mp4": 5000, "after.png": 20, "last.png": 2000, "x.png": 1}))


def test_a_file_gone_before_zipping_is_left_out(tmp_path: Path) -> None:
    """Test that a file missing when the entries are made isn't in the zip or its size."""
    files = _files(tmp_path, {"a.png": 10})
    _check(files)
    assert [e.info.filename for e in entries([*files, ("gone.png", tmp_path / "gone")])] == ["a.png"]


def test_a_file_that_shrinks_stops_the_zip(tmp_path: Path) -> None:
    """Test that a file cut short after its size was sent stops the stream instead of sending a wrong size."""
    files = _files(tmp_path, {"a.png": 100})
    items = entries(files)
    files[0][1].write_bytes(b"x")
    with pytest.raises(FileChangedError):
        _ = b"".join(stream(items))


def test_a_file_that_grows_is_cut_to_its_listed_size(tmp_path: Path) -> None:
    """Test that a file grown after listing still gives a zip of the size sent."""
    files = _files(tmp_path, {"a.png": 100})
    items = entries(files)
    files[0][1].write_bytes(os.urandom(300))
    assert len(b"".join(stream(items))) == zip_size(items)
