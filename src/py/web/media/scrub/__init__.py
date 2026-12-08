"""Pictures without metadata: no EXIF (location, camera, times), XMP, IPTC, comments or embedded thumbnails.

Every picture is cleaned where it comes in (uploads, imports, generated results) and again on its way out
(to a provider or an upload host), and a one-time sweep cleans what was stored before (`sweep.py`).
Cleaning is lossless: the picture data is copied as it is. Only a photo its camera stored sideways is
redrawn upright first, since dropping the EXIF orientation would otherwise turn it.
"""

import io
import logging
import os
import shutil
import threading
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageOps

from web.media.scrub import gif, jpeg, png, webp
from web.media.scrub.errors import BadMediaError

log = logging.getLogger(__name__)

_ORIENTATION = 0x0112
_NOT_AN_IMAGE = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)
_lock = threading.Lock()
PENDING, PARTIAL = ".scrub", ".part"

# file signature -> (Pillow's format name, stripper)
_FORMATS: tuple[tuple[Callable[[bytes], bool], str, Callable[[bytes], bytes]], ...] = (
    (lambda d: d.startswith(b"\xff\xd8\xff"), "JPEG", jpeg.strip),
    (lambda d: d.startswith(png.SIGNATURE), "PNG", png.strip),
    (lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP", "WEBP", webp.strip),
    (lambda d: d[:6] in {b"GIF87a", b"GIF89a"}, "GIF", gif.strip),
)

# What a redrawn upright picture is saved with, per format
_SAVE_ARGS: dict[str, dict[str, object]] = {"JPEG": {"quality": 95}, "WEBP": {"quality": 95}, "PNG": {}}


def _format_of(data: bytes) -> tuple[str, Callable[[bytes], bytes]] | None:
    return next(((name, fn) for test, name, fn in _FORMATS if test(data)), None)


def _upright(data: bytes, fmt: str) -> bytes:
    """`data` redrawn upright when its EXIF says the camera stored it turned, else as it is."""
    if fmt not in _SAVE_ARGS:
        return data
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.getexif().get(_ORIENTATION, 1) in {0, 1}:
                return data
            turned = ImageOps.exif_transpose(img)
            buf = io.BytesIO()
            icc = img.info.get("icc_profile")
            turned.save(buf, fmt, **_SAVE_ARGS[fmt], **({"icc_profile": icc} if icc else {}))
            return buf.getvalue()
    except _NOT_AN_IMAGE:
        return data


def _redrawn(data: bytes, fmt: str) -> bytes:
    """The picture decoded and saved again with nothing but its pixels (and colour profile).

    For a file whose structure the strippers can't follow; lossy for JPEG and lossy WebP.
    """
    try:
        with Image.open(io.BytesIO(data)) as img:
            icc = img.info.get("icc_profile")
            frames = getattr(img, "n_frames", 1) > 1
            img.info = {}
            buf = io.BytesIO()
            extra = {"icc_profile": icc} if icc and fmt != "GIF" else {}
            img.save(buf, fmt, save_all=frames, **_SAVE_ARGS.get(fmt, {}), **extra)
            return buf.getvalue()
    except _NOT_AN_IMAGE as e:
        raise BadMediaError(fmt) from e


def clean_bytes(data: bytes) -> bytes:
    """A picture's bytes without metadata; anything that isn't a JPEG, PNG, WebP or GIF comes back as it is.

    Raises:
        BadMediaError: For a picture that can neither be followed nor decoded.
    """
    found = _format_of(data)
    if found is None:
        return data
    fmt, strip = found
    try:
        return strip(_upright(data, fmt))
    except BadMediaError:
        log.warning("metadata: %s structure not followed; redrawing it", fmt)
        return strip(_redrawn(data, fmt))


def is_picture(path: Path) -> bool:
    """Whether the file starts like a picture `clean_bytes` cleans."""
    try:
        with path.open("rb") as f:
            return _format_of(f.read(12)) is not None
    except OSError:
        return False


def _overwrite(path: Path, data: bytes) -> None:
    """Replace the file's bytes in place, so every hard link to it is cleaned too, keeping its times.

    A complete copy of the new bytes waits beside it until the write is done; the sweep finishes a write a
    crash cut short from that copy.
    """
    part = partial_copy(path)
    with part.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    part.replace(pending_copy(path))  # only a complete copy ever has the pending name
    overwrite_from(path, pending_copy(path))


def overwrite_from(path: Path, spare: Path) -> None:
    """Write `spare`'s bytes over `path` in place, keeping its times, then remove `spare`."""
    st = path.stat()
    with spare.open("rb") as src, path.open("r+b") as f:
        shutil.copyfileobj(src, f)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))  # the library dates uploads by their file's time
    spare.unlink()


def pending_copy(path: Path) -> Path:
    """Where `_overwrite` keeps the complete new bytes while it writes them over the file."""
    return path.with_name(f".{path.name}{PENDING}")


def partial_copy(path: Path) -> Path:
    """Where the new bytes are written first; one left by a crash is incomplete and only deleted."""
    return path.with_name(f".{path.name}{PENDING}{PARTIAL}")


def clean_file(path: Path) -> bool:
    """Clean a stored picture in place; whether it had anything to remove.

    A file that isn't a picture, or one that can't be followed, is left alone (and logged).
    """
    if not is_picture(path):
        return False
    with _lock:
        try:
            data = path.read_bytes()
            cleaned = clean_bytes(data)
        except (OSError, BadMediaError) as e:
            log.warning("metadata: could not clean %s: %s", path.name, e)
            return False
        if cleaned == data:
            return False
        _overwrite(path, cleaned)
        return True
