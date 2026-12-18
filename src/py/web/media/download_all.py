"""Every media file of the user's as one zip: pictures, videos and sounds, never chat text.

All the Media page can list (library, chat media, orphans), whatever its filters. Not for importing back (that's
the chat export): no manifest, just files. Two layouts:

    folders   library/<file> and chats/<chat title>/<file>; a picture in several chats goes in each one's folder
    flat      every file at the top, a clashing name numbered (-2, -3, …)

The zip is streamed as it is written (stored, not compressed: media already is), so a library of many GB needs
no copy of itself on the server.
"""

import io
import zipfile
from collections.abc import Buffer, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from web.auth.users import require_user
from web.core.metadata import get_db
from web.media.index import build_items
from web.media.paths import LibraryEntry, chat_dir, library_dir

router = APIRouter(prefix="/api/media/download", dependencies=[Depends(require_user)])

Layout = Literal["folders", "flat"]
CHUNK = 1 << 20
_BAD_CHARS = '/\\:*?"<>|'
_UNSAFE = str.maketrans(_BAD_CHARS, "_" * len(_BAD_CHARS))


def _source_path(item: LibraryEntry) -> Path | None:
    """The file a listed item is: "lib:<file>" or "chat:<chat id>:<file>"."""
    origin, _, rest = item["id"].partition(":")
    if origin == "lib":
        return library_dir() / rest
    conv_id, _, file = rest.partition(":")
    return chat_dir(conv_id) / file if origin == "chat" and conv_id and file else None


class _Names:
    """Folder and file names in the zip, each once."""

    def __init__(self) -> None:
        self.folders: dict[str, str] = {}  # chat id -> its folder
        self.taken: set[str] = set()

    def chat_folder(self, conv_id: str, title: str | None) -> str:
        if conv_id not in self.folders:
            name = (title or "").translate(_UNSAFE).strip().lstrip(".") or "Untitled"
            if f"chats/{name}" in self.folders.values():  # two chats of one title
                name = f"{name} ({conv_id[:8]})"
            self.folders[conv_id] = f"chats/{name}"
        return self.folders[conv_id]

    def unique(self, name: str) -> str:
        stem, dot, suffix = name.rpartition(".")
        if not dot:
            stem, suffix = name, ""
        out, n = name, 1
        while out in self.taken:
            n += 1
            out = f"{stem}-{n}{dot}{suffix}"
        self.taken.add(out)
        return out


def _folders_of(item: LibraryEntry, names: _Names) -> list[str]:
    """Where an item goes in the folders layout: the library, every chat it's in, or its own chat's folder."""
    places = ["library"] if item["origin"] == "library" else []
    places += [names.chat_folder(c["id"], c["title"]) for c in item.get("chats", [])]
    conv_id = item["id"].split(":")[1] if item["origin"] != "library" else None
    if not places and conv_id:  # an orphan whose chat was deleted (kept files)
        places.append(names.chat_folder(conv_id, item.get("conversation_title") or "Deleted chat"))
    return places


def plan(items: Iterable[LibraryEntry], layout: Layout, *, uploads: bool) -> list[tuple[str, Path]]:
    """Each file's name in the zip and where it is; uploads only when asked for."""
    names = _Names()
    out: list[tuple[str, Path]] = []
    for item in items:
        path = _source_path(item)
        if path is None or (item["source"] == "upload" and not uploads):
            continue
        folders = _folders_of(item, names) if layout == "folders" else [""]
        out.extend((names.unique(f"{folder}/{path.name}" if folder else path.name), path) for folder in folders)
    return out


class _Pipe(io.RawIOBase):
    """Where the zip is written: collects what's written until it's taken.

    Not seekable, so the zip uses data descriptors and needs no going back.
    """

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


def stream_zip(files: Iterable[tuple[str, Path]]) -> Iterator[bytes]:
    """The zip of these files, a piece at a time. A file gone since it was listed is left out."""
    pipe = _Pipe()
    with zipfile.ZipFile(pipe, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for arcname, path in files:
            try:
                info = zipfile.ZipInfo.from_file(path, arcname, strict_timestamps=False)
                src = path.open("rb")
            except OSError:
                continue
            with src, zf.open(info, "w", force_zip64=True) as dst:
                while chunk := src.read(CHUNK):
                    dst.write(chunk)
                    yield pipe.take()
            yield pipe.take()
    yield pipe.take()


@dataclass
class DownloadOptions:
    """The zip's layout, and whether uploads go in, as query parameters."""

    layout: Layout = "folders"  # folders: library/ and chats/<title>/; flat: one folder
    uploads: bool = False  # uploaded pictures, videos and sounds too


@router.get("")
def api_download_all_media(options: Annotated[DownloadOptions, Depends()]) -> StreamingResponse:
    """Download every picture, video and sound clip the user has (library, chats, orphans) as one zip."""
    files = plan(build_items(get_db()), options.layout, uploads=options.uploads)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M")
    return StreamingResponse(
        (piece for piece in stream_zip(files) if piece),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="media-{stamp}.zip"'},
    )
