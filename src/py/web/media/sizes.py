"""Pictures' and videos' shapes (portrait, square, landscape), for the library's Shape filter.

A size comes from the file's header (PIL for a picture, OpenCV for a video), read only when the list is
filtered by shape and remembered in the media cache, like video lengths: slow once, quick after.
"""

import threading
from pathlib import Path
from typing import Literal

import cv2
from PIL import Image, UnidentifiedImageError

from web.media import cache as media_cache
from web.media.paths import LibraryEntry, item_path

Shape = Literal["portrait", "square", "landscape"]
SQUARE_SLACK = 0.05  # within 5% of 1:1 counts as square


class _Sizes:
    """Known sizes by path: (mtime_ns, width, height), read from the media cache once per process."""

    def __init__(self) -> None:
        self._known: dict[str, tuple[int, int, int]] | None = None
        self._lock = threading.Lock()

    def get(self) -> dict[str, tuple[int, int, int]]:
        with self._lock:
            if self._known is None:
                self._known = media_cache.sizes()
            return self._known

    def update(self, read: list[tuple[str, int, int, int]]) -> None:
        with self._lock:
            if self._known is not None:
                self._known.update({path: (mtime_ns, w, h) for path, mtime_ns, w, h in read})

    def reset(self) -> None:
        with self._lock:
            self._known = None


_sizes = _Sizes()


def reset_sizes() -> None:
    """Forget the in-memory sizes (tests; a fresh process starts this way)."""
    _sizes.reset()


def _read_size(path: Path, kind: str | None) -> tuple[int, int] | None:
    """Width and height from the file's header; None if it can't be read."""
    try:
        if kind == "video":
            cap = cv2.VideoCapture(str(path))
            try:
                w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            finally:
                cap.release()
            return (w, h) if w and h else None
        with Image.open(path) as img:
            return img.size
    except (OSError, UnidentifiedImageError, cv2.error):
        return None


def shape_of(width: int, height: int) -> Shape:
    """Portrait, square (within a few percent) or landscape."""
    ratio = width / height
    if abs(ratio - 1) <= SQUARE_SLACK:
        return "square"
    return "landscape" if ratio > 1 else "portrait"


Known = dict[str, tuple[int, int, int]]
Read = list[tuple[str, int, int, int]]


def _size(item: LibraryEntry, known: Known, read: Read) -> tuple[int, int] | None:
    """An item's size: remembered, or read now (and added to `read`); None when its file can't be read."""
    path = item_path(item)
    if path is None:
        return None
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return None
    cached = known.get(str(path))
    if cached and cached[0] == mtime_ns:
        return cached[1], cached[2]
    size = _read_size(path, item.get("kind"))
    if size:
        read.append((str(path), mtime_ns, *size))
    return size


def shapes(items: list[LibraryEntry]) -> dict[str, Shape]:
    """Each item's shape by id, reading (and remembering) the sizes not yet known; unreadable ones are left out."""
    known = _sizes.get()
    read: Read = []
    out: dict[str, Shape] = {}
    for item in items:
        size = _size(item, known, read)
        if size:
            out[item["id"]] = shape_of(*size)
    if read:
        _sizes.update(read)
        media_cache.remember_sizes(read)
    return out
