"""The storage check's routes, admin only: list the dead files, see one, download them as a zip, delete them.

Every route names files by their path under the data folder and checks again that each is dead before touching it.
"""

from datetime import datetime
from typing import Annotated

from anyio import to_thread
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from web.auth.users import require_admin
from web.media.download_all import stream_zip
from web.media.thumbs import forget_file, thumb_response
from web.storage.scan import DeadFile, Group, dead_path, drop_empty_folders, load_known, scan

router = APIRouter(prefix="/api/admin/storage", dependencies=[Depends(require_admin)])

PathParam = Annotated[str, Query(description="The file's path under the data folder, e.g. chat/<id>/img.png")]


class StorageReport(BaseModel):
    """Every dead file, by path."""

    files: list[DeadFile]


class DeletePaths(BaseModel):
    """The dead files to delete."""

    paths: list[str]


class DeletedFiles(BaseModel):
    """What a delete removed, and what it left (no longer dead, or gone already)."""

    deleted: list[str]
    skipped: list[str]
    bytes: int


@router.get("")
def api_storage_scan() -> StorageReport:
    """Every file under chat/ and library/ that no user's Media list can show."""
    return StorageReport(files=scan(load_known()))


@router.get("/file")
def api_storage_file(path: PathParam) -> FileResponse:
    """One dead file, to view or save."""
    return FileResponse(dead_path(path, load_known())[0])


@router.get("/thumb")
async def api_storage_thumb(path: PathParam) -> FileResponse:
    """A dead picture's or video's thumbnail."""
    file, _ = await to_thread.run_sync(lambda: dead_path(path, load_known()))
    return await thumb_response(file)


@router.get("/download")
def api_storage_download(
    group: Annotated[Group | None, Query(description="Only this group")] = None,
    folder: Annotated[str, Query(description="Only files under this path, e.g. chat/<id>")] = "",
) -> StreamingResponse:
    """The dead files (of a group, under a folder) as one zip, each at its path under the data folder."""
    prefix = f"{folder.strip('/')}/" if folder else ""
    known = load_known()
    files = [
        (f.path, dead_path(f.path, known)[0])
        for f in scan(known)
        if (group is None or f.group == group) and f.path.startswith(prefix)
    ]
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M")
    return StreamingResponse(
        (piece for piece in stream_zip(files) if piece),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="dead-files-{stamp}.zip"'},
    )


@router.post("/delete")
def api_storage_delete(data: DeletePaths) -> DeletedFiles:
    """Delete dead files; a path that's no longer dead (someone's now, changed just now, gone) is skipped."""
    known = load_known()
    deleted: list[str] = []
    skipped: list[str] = []
    freed = 0
    for rel in dict.fromkeys(data.paths):
        try:
            path, _ = dead_path(rel, known)
            size = path.lstat().st_size
            forget_file(path)
            path.unlink()
        except (HTTPException, OSError):
            skipped.append(rel)
            continue
        freed += size
        deleted.append(rel)
        drop_empty_folders(path, known)
    return DeletedFiles(deleted=deleted, skipped=skipped, bytes=freed)
