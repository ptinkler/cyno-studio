"""Tests for web/media/scrub/remux.py: video and audio lose their tags, never their streams or rotation."""

import asyncio
import io
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import av
import numpy as np
import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from tests.migrations import run_migration
from web.core import config
from web.media import scrub
from web.uploads.files import read_video_upload

if TYPE_CHECKING:
    from av.packet import Packet
    from av.stream import Stream

IDENTIFYING = {
    "location": "+51.5074-000.1278/",
    "com.apple.quicktime.model": "Owner's phone",
    "creation_time": "2026-01-01T10:00:00Z",
    "title": "Owner's private clip",
}
PLANTED = (b"+51.5074", b"Owner's")
FRAMES, ROTATION = 6, 90
RATE = 16000
SAMPLES = 1152


class _Encoder(Protocol):
    """The parts of a PyAV output stream these fixtures use (PyAV leaves them partly untyped)."""

    width: int
    height: int
    pix_fmt: str

    def set_display_rotation(self, angle: float) -> None: ...
    def encode(self, frame: av.VideoFrame | av.AudioFrame | None) -> "list[Packet[Stream]]": ...


class _Writer(Protocol):
    metadata: dict[str, str]

    def add_stream(self, codec_name: str, rate: int) -> _Encoder: ...
    def mux(self, packets: "list[Packet[Stream]]") -> None: ...


def _video(path: Path) -> Path:
    """An MP4 shaped like a phone clip: picture turned a quarter, sound, location and device tags."""
    with av.open(str(path), "w", options={"movflags": "use_metadata_tags"}) as container:
        out = cast("_Writer", container)
        out.metadata.update(IDENTIFYING)
        video = out.add_stream("mpeg4", rate=10)
        video.width, video.height, video.pix_fmt = 32, 16, "yuv420p"
        video.set_display_rotation(ROTATION)
        audio = out.add_stream("aac", rate=RATE)
        for i in range(FRAMES):
            frame = av.VideoFrame.from_ndarray(np.full((16, 32, 3), i * 30, np.uint8), format="rgb24")
            out.mux(video.encode(frame))
        out.mux(video.encode(None))
        for i in range(FRAMES):
            sound = av.AudioFrame.from_ndarray(np.zeros((1, 1024), np.float32), format="fltp", layout="mono")
            sound.sample_rate, sound.pts = RATE, i * 1024
            out.mux(audio.encode(sound))
        out.mux(audio.encode(None))
    return path


def _mp3(path: Path) -> Path:
    with av.open(str(path), "w", format="mp3") as container:
        out = cast("_Writer", container)
        out.metadata.update({"artist": "Owner's name", "comment": "+51.5074 recorded at home"})
        audio = out.add_stream("libmp3lame", rate=44100)
        for i in range(10):
            sound = av.AudioFrame.from_ndarray(np.zeros((1, SAMPLES), np.int32), format="s32p", layout="mono")
            sound.sample_rate, sound.pts = 44100, i * SAMPLES
            out.mux(audio.encode(sound))
        out.mux(audio.encode(None))
    return path


def _summary(path: Path) -> tuple[dict[str, str], list[str], int, list[int]]:
    with av.open(str(path)) as c:
        tags = {**c.metadata, **{k: v for s in c.streams for k, v in s.metadata.items()}}
        rotation = next(c.decode(video=0)).rotation if c.streams.video else 0
    with av.open(str(path)) as c:
        packets = [sum(1 for p in c.demux(s) if p.size) for s in c.streams]
        return tags, [s.type for s in c.streams], rotation, packets


def _assert_clean(path: Path) -> None:
    data = path.read_bytes()
    assert not any(p in data for p in PLANTED)
    tags = _summary(path)[0]
    assert not {"location", "creation_time", "title", "artist", "comment", "com.apple.quicktime.model"} & set(tags)


def test_video_loses_tags_keeps_streams_and_rotation(tmp_path: Path) -> None:
    """Test that a phone clip loses its location, device and times, and keeps its picture, sound and rotation."""
    src = _video(tmp_path / "clip.mp4")
    before = _summary(src)
    assert any(p in src.read_bytes() for p in PLANTED)
    assert scrub.clean_file(src)
    _assert_clean(src)
    _, kinds, rotation, packets = _summary(src)
    assert (kinds, rotation, packets) == (before[1], ROTATION, before[3])
    assert not scrub.clean_file(src)  # nothing left to remove


def test_mp3_loses_its_tags(tmp_path: Path) -> None:
    """Test that an MP3's ID3 tags go and its sound stays."""
    src = _mp3(tmp_path / "voice.mp3")
    packets = _summary(src)[3]
    assert scrub.clean_file(src)
    _assert_clean(src)
    assert _summary(src)[3] == packets


def test_video_upload_is_cleaned_before_it_is_stored(tmp_path: Path) -> None:
    """Test that a video upload comes back without its metadata."""
    raw = _video(tmp_path / "clip.mp4").read_bytes()
    upload = UploadFile(io.BytesIO(raw), headers=Headers({"content-type": "video/mp4"}))
    content, ext = asyncio.run(read_video_upload(upload))
    out = tmp_path / f"stored{ext}"
    out.write_bytes(content)
    _assert_clean(out)


def test_unreadable_video_upload_is_refused() -> None:
    """Test that a file that only looks like an MP4 is refused rather than stored with whatever it holds."""
    upload = UploadFile(io.BytesIO(b"\0\0\0\x18ftypmp42" + b"\0" * 64), headers=Headers({"content-type": "video/mp4"}))
    with pytest.raises(Exception, match="not a valid MP4 video"):
        asyncio.run(read_video_upload(upload))


def test_migration_cleans_stored_video() -> None:
    """Test that migration 0044 cleans video stored before cleaning existed."""
    path = config.ROOT_DIR / "chat" / "c1" / "vid_a.mp4"
    path.parent.mkdir(parents=True)
    _video(path)
    run_migration("0044_strip_stored_media_metadata.py")
    _assert_clean(path)
