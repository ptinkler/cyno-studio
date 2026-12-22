"""Small real media files for the mock's answers (thumbnailing and probing need valid ones)."""

import io
import itertools
import tempfile
from functools import cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

_serial = itertools.count()  # numbers the pictures, so no two are the same file


def png(color: str = "teal") -> bytes:
    """A 64x64 PNG of one colour, unlike any other it has made.

    The Media list shows identical files once, so two tests' pictures that matched would be one row there.
    """
    image = Image.new("RGB", (64, 64), color)
    number = next(_serial)
    for bit in range(32):
        if number >> bit & 1:
            image.putpixel((bit, 63), (0, 0, 0))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


@cache
def mp4() -> bytes:
    """A one-second 64x64 MP4."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "clip.mp4"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 8, (64, 64))
        for i in range(8):
            writer.write(np.full((64, 64, 3), i * 30, dtype=np.uint8))
        writer.release()
        return path.read_bytes()
