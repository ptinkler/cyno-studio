"""Video and audio without metadata: the sound and picture streams copied into a fresh container.

Nothing is re-encoded. Tags (location, device, times, titles), cover art, timed-metadata and other
non-media tracks are left behind; a phone video's rotation travels with its picture stream, so it stays. The shape
its pixels are shown at is carried over by hand: the container can hold one the stream doesn't.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import av
import av.error
from av.container import InputContainer
from av.stream import Disposition, Stream
from av.video.stream import VideoStream

from web.media.scrub.errors import BadMediaError

if TYPE_CHECKING:
    from av.packet import Packet

# stored suffix -> the muxer that writes it
FORMATS = {
    ".mp4": "mp4",
    ".mov": "mov",
    ".m4a": "ipod",
    ".webm": "webm",
    ".mp3": "mp3",
    ".wav": "wav",
    ".aac": "adts",
    ".ogg": "ogg",
}
_OPTIONS = {"fflags": "+bitexact"}  # no encoder version tags
_MOV_OPTIONS = {**_OPTIONS, "movflags": "+faststart"}  # the index first, so it plays while it loads
_MEDIA = ("video", "audio")

# What a cleaned file still reports: the container's brand and the muxer's own generic labels
_CLEAN_CONTAINER = {"major_brand": None, "minor_version": None, "compatible_brands": None, "encoder": {"Lavf"}}
_CLEAN_STREAM = {"language": None, "handler_name": {"VideoHandler", "SoundHandler"}, "DURATION": None}


class _Output(Protocol):
    """The parts of PyAV's output container used here (its own hints leave the stream template untyped)."""

    def add_stream_from_template(self, template: Stream) -> Stream: ...
    def mux(self, packets: "Packet[Stream]") -> None: ...


def _allowed(tags: Mapping[str, str], allowed: Mapping[str, set[str] | None]) -> bool:
    return all(k in allowed and (allowed[k] is None or v in (allowed[k] or ())) for k, v in tags.items())


def _media_streams(container: InputContainer) -> list[Stream]:
    """The sound and picture streams, without cover art."""
    return [s for s in container.streams if s.type in _MEDIA and not s.disposition & Disposition.attached_pic]


def is_clean(path: Path) -> bool:
    """Whether the file holds nothing but media streams and generic labels.

    Raises:
        BadMediaError: For a file the demuxer can't open.
    """
    try:
        with av.open(str(path)) as c:
            media = _media_streams(c)
            return (
                len(media) == len(c.streams)
                and _allowed(c.metadata, _CLEAN_CONTAINER)
                and all(_allowed(s.metadata, _CLEAN_STREAM) for s in media)
            )
    except av.error.FFmpegError as e:
        raise BadMediaError(path.suffix) from e


def _add_stream(out: _Output, stream: Stream) -> Stream:
    """A copy of `stream`'s setup in `out`, shown at the same shape (else a video is stretched)."""
    added = out.add_stream_from_template(stream)
    if isinstance(stream, VideoStream) and isinstance(added, VideoStream) and stream.sample_aspect_ratio:
        added.sample_aspect_ratio = stream.sample_aspect_ratio
    return added


def remux(src: Path, dst: Path) -> None:
    """Copy `src`'s sound and picture streams into a fresh container at `dst`, in `src`'s format.

    Raises:
        BadMediaError: For a file that can't be read or written.
    """
    fmt = FORMATS[src.suffix.lower()]
    options = _MOV_OPTIONS if fmt in {"mp4", "mov", "ipod"} else _OPTIONS
    try:
        with av.open(str(src)) as inp, av.open(str(dst), "w", format=fmt, options=options) as container:
            out = cast("_Output", container)
            keep = _media_streams(inp)
            streams = {s.index: _add_stream(out, s) for s in keep}
            for packet in inp.demux(tuple(keep)):
                if packet.dts is None or packet.stream is None:  # the demuxer's end-of-stream marker
                    continue
                packet.stream = streams[packet.stream.index]
                out.mux(packet)
    except av.error.FFmpegError as e:
        dst.unlink(missing_ok=True)
        raise BadMediaError(fmt) from e
