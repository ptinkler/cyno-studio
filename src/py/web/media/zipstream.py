"""A zip of files, streamed as it is written, with its exact size known before the first byte.

Entries are stored, not compressed (media already is), so the zip's size is the files' sizes plus headers whose
sizes follow from the names alone: the response can carry Content-Length, and the browser shows the total and
time left. The zip is written to a pipe that can't seek, so it uses data descriptors and never goes back.

The sizes below follow CPython's zipfile writer (stored entries, force_zip64, data descriptors); the tests check
the sum against real zips, the ZIP64 cases included.
"""

import io
import struct
import zipfile
from collections.abc import Buffer, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from fastapi.responses import StreamingResponse

CHUNK = 1 << 20
# Record layouts, as zipfile packs them (its own size constants are private)
_FILE_HEADER = struct.calcsize("<4s2B4HL2L2H")
_CENTRAL_DIR = struct.calcsize("<4s4B4HL2L5H2L")
_END = struct.calcsize("<4s4H2LH")
_END64 = struct.calcsize("<4sQ2H2L4Q") + struct.calcsize("<4sLQL")  # the ZIP64 end record and its locator
_LOCAL = _FILE_HEADER + struct.calcsize("<HHQQ")  # the local header, with its forced ZIP64 sizes
_DESCRIPTOR = struct.calcsize("<LLQQ")  # after the data: signature, CRC and both sizes, ZIP64
_ZIP64_FIELD = struct.calcsize("<Q")  # each value too big for the central directory's 4 bytes
_ZIP64_HEAD = struct.calcsize("<HH")  # the central directory's ZIP64 extra field: its id and length


@dataclass(frozen=True)
class Entry:
    """One file of the zip: its header (name, size, time) and where it is read from."""

    info: zipfile.ZipInfo
    path: Path


def entries(files: Iterable[tuple[str, Path]]) -> list[Entry]:
    """The zip's entries, each file's size and time read now; a file already gone is left out."""
    out: list[Entry] = []
    for arcname, path in files:
        try:
            out.append(Entry(zipfile.ZipInfo.from_file(path, arcname, strict_timestamps=False), path))
        except OSError:
            continue
    return out


def _name_size(info: zipfile.ZipInfo) -> int:
    return len(info.filename.encode("ascii" if info.filename.isascii() else "utf-8"))


def zip_size(items: Iterable[Entry]) -> int:
    """The exact size of the zip `stream` writes for these entries."""
    offset = central = count = 0
    for e in items:
        name, size = _name_size(e.info), e.info.file_size
        fields = 2 * (size > zipfile.ZIP64_LIMIT) + (offset > zipfile.ZIP64_LIMIT)
        central += _CENTRAL_DIR + name + (_ZIP64_HEAD + fields * _ZIP64_FIELD if fields else 0)
        offset += _LOCAL + name + size + _DESCRIPTOR
        count += 1
    big = count > zipfile.ZIP_FILECOUNT_LIMIT or offset > zipfile.ZIP64_LIMIT or central > zipfile.ZIP64_LIMIT
    return offset + central + _END + (_END64 if big else 0)


class _Pipe(io.RawIOBase):
    """Where the zip is written: collects what's written until it's taken."""

    def __init__(self) -> None:
        super().__init__()
        self.buf = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, b: Buffer) -> int:
        view = memoryview(b)
        self.buf += view
        return view.nbytes

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


class FileChangedError(OSError):
    """A file shrank or went between listing and zipping: the zip can't be the size already sent."""

    def __init__(self, path: Path) -> None:
        """Name the file."""
        super().__init__(f"{path.name} changed while it was being zipped")


def _copy(path: Path, size: int, dst: IO[bytes], pipe: _Pipe) -> Iterator[bytes]:
    """Exactly `size` bytes of the file, as it was listed (a file grown since is cut there)."""
    left = size
    with path.open("rb") as src:
        while left and (chunk := src.read(min(CHUNK, left))):
            left -= len(chunk)
            dst.write(chunk)
            yield pipe.take()
    if left:
        raise FileChangedError(path)


def stream(items: Iterable[Entry]) -> Iterator[bytes]:
    """The zip of these entries, a piece at a time (empty pieces left out).

    A file that went or shrank since its entry was made stops the download: the size sent can't be kept.
    """
    pipe = _Pipe()
    with zipfile.ZipFile(pipe, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for e in items:
            with zf.open(e.info, "w", force_zip64=True) as dst:
                yield from (piece for piece in _copy(e.path, e.info.file_size, dst, pipe) if piece)
            yield pipe.take()
    yield pipe.take()


def zip_response(files: Iterable[tuple[str, Path]], filename: str) -> StreamingResponse:
    """These files as a zip download, its size given up front."""
    items = entries(files)
    return StreamingResponse(
        (piece for piece in stream(items) if piece),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(zip_size(items)),
        },
    )
