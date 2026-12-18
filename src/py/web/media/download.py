"""The Media page's list as one zip: the open tab's pictures, videos or sounds under its filters and search.

Never chat text, and not for importing back (that's the chat export): no manifest, just files. Two layouts:

    folders   library/<file> and chats/<chat title>/<file>; a picture in several chats goes in each one's folder
    flat      every file at the top, a clashing name numbered (-2, -3, …)

The zip is streamed as it is written, its size sent first (see zipstream), so a library of many GB needs no copy
of itself on the server and the browser shows the total.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from web.auth.users import require_user
from web.media.index import all_items
from web.media.listing import ExtraFilter
from web.media.paths import LibraryEntry, chat_dir, library_dir
from web.media.routes import MediaFilter, filtered
from web.media.zipstream import zip_response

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


def plan(items: Iterable[LibraryEntry], layout: Layout) -> list[tuple[str, Path]]:
    """Each file's name in the zip and where it is."""
    names = _Names()
    out: list[tuple[str, Path]] = []
    for item in items:
        path = _source_path(item)
        if path is None:
            continue
        folders = _folders_of(item, names) if layout == "folders" else [""]
        out.extend((names.unique(f"{folder}/{path.name}" if folder else path.name), path) for folder in folders)
    return out


@dataclass
class DownloadLayout:
    """The zip's layout, as a query parameter."""

    layout: Layout = "folders"  # folders: library/ and chats/<title>/; flat: one folder


@router.get("")
def api_download_media(
    filters: Annotated[MediaFilter, Depends()],
    extra: Annotated[ExtraFilter, Depends()],
    layout: Annotated[DownloadLayout, Depends()],
) -> StreamingResponse:
    """Download what the media list shows under these filters (the same ones as GET /api/media) as one zip."""
    files = plan(filtered(all_items(), filters, extra), layout.layout)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M")
    return zip_response(files, f"media-{stamp}.zip")
