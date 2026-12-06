"""A clip's length, for the models that must be told it (Pollo speech to text)."""

from pathlib import Path
from typing import Protocol, cast

import mutagen

from web.media.video import video_seconds


class _Tagged(Protocol):
    """What mutagen reads from a file: one of a dozen stream-info classes, each with a length."""

    @property
    def info(self) -> object: ...


class _TagReader(Protocol):
    def __call__(self, filething: Path, /) -> _Tagged | None: ...


# mutagen leaves File's arguments untyped, so the reader is typed by the Protocols above
read_tags = cast("_TagReader", mutagen.File)


def _tagged_seconds(path: Path) -> float | None:
    """An audio file's (or MP4 / M4A container's) length, read from its header by mutagen."""
    try:
        tagged = read_tags(path)
    except mutagen.MutagenError:
        return None
    length: object = getattr(tagged.info, "length", None) if tagged is not None else None  # no tags = falsy
    return float(length) if isinstance(length, int | float) and length > 0 else None


def clip_ms(path: Path) -> int | None:
    """An audio or video file's length in milliseconds; None when it can't be read."""
    seconds = _tagged_seconds(path) or video_seconds(str(path), path.stat().st_mtime_ns)  # OpenCV: other containers
    return round(seconds * 1000) if seconds else None
