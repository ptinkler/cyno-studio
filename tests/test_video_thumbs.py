"""Video thumbnails, and videos cleaned of metadata, keep the shape the video plays at."""

import struct
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import av
import numpy as np
import pytest
from PIL import Image

from web.media.scrub.remux import remux
from web.media.thumbs import make_thumb

if TYPE_CHECKING:
    from av.packet import Packet
    from av.stream import Stream


class _Pixels(Protocol):
    sample_aspect_ratio: Fraction


class _Encoder(Protocol):
    """The parts of a PyAV video stream used here (PyAV leaves them partly untyped)."""

    width: int
    height: int
    pix_fmt: str
    codec_context: _Pixels

    def encode(self, frame: av.VideoFrame | None) -> "list[Packet[Stream]]": ...


class _Writer(Protocol):
    def add_stream(self, codec_name: str, rate: int) -> _Encoder: ...
    def mux(self, packets: "list[Packet[Stream]]") -> None: ...


def _clip(path: Path, pixel_shape: Fraction | None) -> Path:
    """A few 640x640 frames, saying (or not) how wide each pixel is shown."""
    with av.open(str(path), "w") as container:
        out = cast("_Writer", container)
        stream = out.add_stream("mpeg4", rate=8)
        stream.width, stream.height, stream.pix_fmt = 640, 640, "yuv420p"
        if pixel_shape:
            stream.codec_context.sample_aspect_ratio = pixel_shape
        frame = av.VideoFrame.from_ndarray(np.zeros((640, 640, 3), np.uint8), format="rgb24")
        out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
    return path


@pytest.mark.parametrize(
    ("pixel_shape", "ratio"), [(None, 1), (Fraction(1), 1), (Fraction(3, 2), 1.5), (Fraction(2, 3), 2 / 3)]
)
def test_thumbnail_has_the_shape_the_video_plays_at(tmp_path: Path, pixel_shape: Fraction | None, ratio: float) -> None:
    """A video whose pixels aren't square is not squashed."""
    thumb = make_thumb(_clip(tmp_path / "clip.mp4", pixel_shape))
    assert thumb is not None
    with Image.open(thumb) as img:
        assert img.width / img.height == pytest.approx(ratio, abs=0.02)


def test_cleaning_a_video_keeps_the_shape_only_its_container_holds(tmp_path: Path) -> None:
    """The container's pixel shape (2:1 here) wins over the stream's (3:2) when played, so it has to survive."""
    clip = _clip(tmp_path / "clip.mp4", Fraction(3, 2))
    data = bytearray(clip.read_bytes())
    at = data.index(b"pasp") + 4
    data[at : at + 8] = struct.pack(">II", 2, 1)
    clip.write_bytes(data)
    cleaned = tmp_path / "cleaned.mp4"
    remux(clip, cleaned)
    thumb = make_thumb(cleaned)
    assert thumb is not None
    with Image.open(thumb) as img:
        assert img.width / img.height == pytest.approx(2, abs=0.02)
