"""Pictures without metadata: no EXIF (location, camera, times), XMP, IPTC, comments or embedded thumbnails.

Lossless: the picture data is copied as it is. Only a photo its camera stored sideways is redrawn upright
first, since dropping the EXIF orientation would otherwise turn it.
"""

import io
import logging
from collections.abc import Callable

from PIL import Image, ImageOps

from web.media.scrub import gif, jpeg, png, webp
from web.media.scrub.errors import BadMediaError

log = logging.getLogger(__name__)

_ORIENTATION = 0x0112
_NOT_AN_IMAGE = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)

# file signature -> (Pillow's format name, stripper)
_FORMATS: tuple[tuple[Callable[[bytes], bool], str, Callable[[bytes], bytes]], ...] = (
    (lambda d: d.startswith(b"\xff\xd8\xff"), "JPEG", jpeg.strip),
    (lambda d: d.startswith(png.SIGNATURE), "PNG", png.strip),
    (lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP", "WEBP", webp.strip),
    (lambda d: d[:6] in {b"GIF87a", b"GIF89a"}, "GIF", gif.strip),
)

# What a redrawn upright picture is saved with, per format
_SAVE_ARGS: dict[str, dict[str, object]] = {"JPEG": {"quality": 95}, "WEBP": {"quality": 95}, "PNG": {}}


def format_of(data: bytes) -> tuple[str, Callable[[bytes], bytes]] | None:
    """The picture format the bytes start like, and its stripper; None for anything else."""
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


def clean(data: bytes) -> bytes:
    """A picture's bytes without metadata; anything that isn't a JPEG, PNG, WebP or GIF comes back as it is.

    Raises:
        BadMediaError: For a picture that can neither be followed nor decoded.
    """
    found = format_of(data)
    if found is None:
        return data
    fmt, strip = found
    try:
        return strip(_upright(data, fmt))
    except BadMediaError:
        log.warning("metadata: %s structure not followed; redrawing it", fmt)
        return strip(_redrawn(data, fmt))
