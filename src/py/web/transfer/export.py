"""Exporting chats as a zip that this app's importer reads back.

For moving chats between servers (production → a test instance) or keeping a
copy. The Import dialog takes the zip back in (importer.py). Inside it:

    cyno-chats.json          {"format": "cyno-chats", "version": 1,
                               "exported_at", "conversations": [...]}: each
                              chat's settings, every message on every branch
                              (with its media items, versions and costs) and
                              its detached library media
    chats/<chat id>/<file>    the chat's media files, as stored

The character images a card was made from do travel, as plain files of the chat (see
character_refs.py).

What doesn't travel: attached characters and instructions (their ids belong to
the exporting server) and forks' links to the chat they came from. A chat's space goes by
name, made if the importing server hasn't one by that name.

Importing again only adds what's new: chats remember the id they had on the
exporting server, messages theirs, unchanged chats are skipped, and chats
deleted here stay deleted.
"""

import json
import logging
import tempfile
import zipfile
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from web.auth.users import require_user
from web.chat import conversation_dir
from web.core.clock import local_now
from web.core.metadata import as_json, get_db, iso
from web.core.metadata.models import ChatConversation
from web.transfer.character_refs import snapshot_card
from web.transfer.schemas import ExportableChat, ExportableChats
from web.types import JsonValue
from web.uploads.files import safe_filename

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat/export", dependencies=[Depends(require_user)])

MANIFEST = "cyno-chats.json"
FORMAT = "cyno-chats"
VERSION = 1


def _space_names() -> dict[int, str]:
    return {s.id: s.name for s in get_db().list_spaces()}


def _conversation_out(
    conv: ChatConversation, spaces: Mapping[int, str], taken: dict[str, Path]
) -> dict[str, JsonValue]:
    """One chat for the manifest. `taken` collects character images its cards used (see character_refs)."""
    db = get_db()
    return {
        "id": conv.id,
        "title": conv.title,
        "kind": conv.kind,
        "text_model": conv.text_model,
        "image_model": conv.image_model,
        "video_model": conv.video_model,
        "settings": conv.settings,
        "pinned": conv.pinned,
        "space": spaces.get(conv.space_id) if conv.space_id is not None else None,
        "current_leaf_id": conv.current_leaf_id,
        "inherited_cost": conv.inherited_cost,
        "inherited_credits": conv.inherited_credits,
        "created_at": iso(conv.created_at),
        "updated_at": iso(conv.updated_at),
        "messages": [
            {
                "id": m.id,
                "parent_id": m.parent_id,
                "role": m.role,
                "content": m.content,
                "media": [as_json(snapshot_card(item, taken)) for item in m.media],
                "model": m.model,
                "mode": m.mode,
                "lane": m.lane,
                "status": m.status,
                "error": m.error,
                "cost": m.cost,
                "text_versions_json": m.text_versions_json,
                "questions_json": m.questions_json,
                "created_at": iso(m.created_at),
            }
            for m in db.get_chat_messages(conv.id)
        ],
        "library": [
            {
                "media_id": lib.media_id,
                "item": as_json(snapshot_card(lib.item, taken)),
                "created_at": iso(lib.created_at),
                "detached_at": iso(lib.detached_at),
            }
            for lib in db.list_chat_library()
            if lib.conversation_id == conv.id
        ],
    }


def _chat_files(conv_id: str) -> list[Path]:
    folder = conversation_dir(conv_id)
    return sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))


def write_export(conv_ids: list[str], out: Path) -> int:
    """Write the chats to a zip at `out`; returns how many were written (unknown ids are skipped)."""
    db = get_db()
    spaces = _space_names()
    chats: list[JsonValue] = []
    # Media is already compressed: stored as is, only the JSON is deflated
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for conv_id in dict.fromkeys(conv_ids):
            conv = db.get_conversation(conv_id)
            if not conv:
                continue
            taken: dict[str, Path] = {}
            chats.append(_conversation_out(conv, spaces, taken))
            files = _chat_files(conv.id)
            for path in files:
                zf.write(path, f"chats/{conv.id}/{path.name}")
            for name, path in taken.items():
                if name not in {f.name for f in files}:
                    zf.write(path, f"chats/{conv.id}/{name}")
        manifest = {
            "format": FORMAT,
            "version": VERSION,
            "exported_at": iso(local_now()),
            "conversations": chats,
        }
        zf.writestr(MANIFEST, json.dumps(manifest), compress_type=zipfile.ZIP_DEFLATED)
    return len(chats)


@router.get("/chats")
def api_export_list() -> ExportableChats:
    """Every chat, for picking which to export."""
    spaces = _space_names()
    return ExportableChats(
        chats=[
            ExportableChat(
                id=c.id,
                title=c.title,
                kind=c.kind,
                space=spaces.get(c.space_id) if c.space_id is not None else None,
                updated_at=iso(c.updated_at),
            )
            for c in get_db().list_conversations(limit=None)
        ]
    )


@router.get("")
def api_export(
    ids: Annotated[str, Query(description="Comma-separated chat ids; empty = every chat")] = "",
) -> FileResponse:
    """Download chats as a zip the Import dialog (here or on another server) reads back."""
    wanted = [i for i in ids.split(",") if i] or [c.id for c in get_db().list_conversations(limit=None)]
    with tempfile.NamedTemporaryFile(prefix="chat-export-", suffix=".zip", delete=False) as tmp:
        out = Path(tmp.name)
    try:
        count = write_export(wanted, out)
    except Exception:
        out.unlink(missing_ok=True)
        raise
    if not count:
        out.unlink(missing_ok=True)
        raise HTTPException(404, "No such chats")
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M")
    filename = f"chats-{count}-{stamp}.zip"
    if count == 1:
        conv = get_db().get_conversation(wanted[0])
        title = safe_filename((conv.title if conv else "") or "chat").replace(" ", "_")[:60] or "chat"
        filename = f"{title}-{stamp}.zip"
    return FileResponse(
        out,
        media_type="application/zip",
        filename=filename,
        background=BackgroundTask(lambda: out.unlink(missing_ok=True)),
    )
