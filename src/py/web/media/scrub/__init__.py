"""Media without metadata: nothing that could say where, when or on what it was made.

No EXIF, XMP, tags or cover art. Media is cleaned where it comes in (uploads, imports, generated results)
and again on its way out (to a provider or an upload host), and a one-time sweep cleans what was stored
before (`sweep.py`). Pictures are stripped in place (`pictures.py`), video and audio remuxed (`remux.py`);
neither is re-encoded.
"""

import logging
import os
import shutil
import tempfile
import threading
from pathlib import Path

from web.media.scrub import pictures, remux
from web.media.scrub.errors import BadMediaError

log = logging.getLogger(__name__)

_lock = threading.Lock()
PENDING, PARTIAL = ".scrub", ".part"


def _is_av(path: Path) -> bool:
    return path.suffix.lower() in remux.FORMATS


def clean_bytes(data: bytes, suffix: str = "") -> bytes:
    """Media bytes without metadata: a picture by its content, video or audio by the `suffix` it is stored with.

    Anything else comes back as it is.

    Raises:
        BadMediaError: For media that can't be read.
    """
    if pictures.format_of(data) is not None or suffix.lower() not in remux.FORMATS:
        return pictures.clean(data)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"media{suffix.lower()}"
        path.write_bytes(data)
        _clean_av(path)
        return path.read_bytes()


def is_picture(path: Path) -> bool:
    """Whether the file starts like a picture `pictures.clean` cleans."""
    try:
        with path.open("rb") as f:
            return pictures.format_of(f.read(12)) is not None
    except OSError:
        return False


def _staged(path: Path) -> Path:
    """Promote the complete new bytes at `partial_copy(path)` to the pending copy; its path."""
    part = partial_copy(path)
    with part.open("rb+") as f:
        os.fsync(f.fileno())
    part.replace(pending_copy(path))  # only a complete copy ever has the pending name
    return pending_copy(path)


def overwrite_from(path: Path, spare: Path) -> None:
    """Write `spare`'s bytes over `path` in place, keeping its times, then remove `spare`.

    In place, so every hard link to the file is cleaned too.
    """
    st = path.stat()
    with spare.open("rb") as src, path.open("r+b") as f:
        shutil.copyfileobj(src, f)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))  # the library dates uploads by their file's time
    spare.unlink()


def pending_copy(path: Path) -> Path:
    """Where the complete new bytes wait while they are written over the file.

    The sweep finishes a write a crash cut short from it.
    """
    return path.with_name(f".{path.name}{PENDING}")


def partial_copy(path: Path) -> Path:
    """Where the new bytes are written first; one left by a crash is incomplete and only deleted."""
    return path.with_name(f".{path.name}{PENDING}{PARTIAL}")


def _clean_picture(path: Path) -> bool:
    data = path.read_bytes()
    cleaned = pictures.clean(data)
    if cleaned == data:
        return False
    partial_copy(path).write_bytes(cleaned)
    overwrite_from(path, _staged(path))
    return True


def _clean_av(path: Path) -> bool:
    if remux.is_clean(path):
        return False
    try:
        remux.remux(path, partial_copy(path))
    except BadMediaError:
        partial_copy(path).unlink(missing_ok=True)
        raise
    overwrite_from(path, _staged(path))
    return True


def clean_file(path: Path) -> bool:
    """Clean stored media in place; whether it had anything to remove.

    A file that isn't media, or one that can't be read, is left alone (and logged).
    """
    picture = is_picture(path)
    if not picture and not _is_av(path):
        return False
    with _lock:
        try:
            return _clean_picture(path) if picture else _clean_av(path)
        except (OSError, BadMediaError) as e:
            log.warning("metadata: could not clean %s: %s", path.name, e)
            return False
