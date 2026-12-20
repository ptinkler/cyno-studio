"""restore archived projects: Generate-page projects that never became threads become gallery threads.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-20

0018 folded each Generate-page project into a thread but skipped archived ones, and the project pages went away,
so those projects could no longer be reached. Each project not yet a thread becomes a gallery thread of its
finished jobs: one gallery exchange per job (its prompt, and a reply with the job's files). The files are
hard-linked into the thread's folder (a copy across filesystems), so the originals stay where they are. A job whose
files are gone is left out, and a project with none left gets no thread. The legacy tables are only read.
"""

import json
import os
import shutil
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import sqlalchemy as sa
from alembic import op

from web.core import config

revision: str = "0048"
down_revision: str | Sequence[str] | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IMPORT_SOURCE = "archived-project"
MOVED_SOURCES = ("migrated-project", IMPORT_SOURCE)
DONE_STATUSES = {"done", "completed", "success", "succeeded"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

type Row = dict[str, object]


def _resolve(stored: object, folder: str) -> Path | None:
    """The file a stored path names: as stored, else the same name in the project's assets folder."""
    if not isinstance(stored, str) or not stored:
        return None
    path = Path(stored)
    if path.is_file():
        return path
    candidate = config.ROOT_DIR / "assets" / folder / path.name
    return candidate if candidate.is_file() else None


def _outputs(conn: sa.Connection, job: Row, folder: str) -> list[tuple[Path, str]]:
    """A job's files and their kind: from its download rows, else its own video or image path."""
    rows = cast(
        "list[tuple[str | None, str | None]]",
        conn.execute(
            sa.text("SELECT local_path, file_type FROM downloads WHERE task_id = :t"), {"t": job["task_id"] or ""}
        ).all(),
    )
    found: dict[Path, str] = {}
    for local_path, file_type in rows:
        if path := _resolve(local_path, folder):
            found.setdefault(path, "image" if str(file_type or "").startswith("image") else "video")
    if found:
        return list(found.items())
    path = _resolve(job["video_path"], folder) or _resolve(job["image_url"], folder)
    if not path:
        return []
    return [(path, "image" if job["job_type"] == "image" or path.suffix.lower() in IMAGE_EXTS else "video")]


def _link(src: Path, dst: Path) -> None:
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _card(src: Path, kind: str, job: Row, favourites: set[str]) -> dict[str, object]:
    """The media card of one of a job's files."""
    settings = ("aspect_ratio", "resolution", "length", "generate_audio")
    params = {k: bool(job[k]) if k == "generate_audio" else job[k] for k in settings if job[k] is not None}
    card: dict[str, object] = {
        "id": uuid.uuid4().hex[:8],
        "kind": kind,
        "source": "generated",
        "status": "done",
        "file": src.name,
        "prompt": job["prompt"] or "",
        "model": job["model"],
        "params": params,
    }
    if job["credits_used"] is not None:
        card["credits"] = job["credits_used"]
    if src.name in favourites:
        card["favourite"] = True
    return card


def _add_exchange(conn: sa.Connection, conv: Row, job: Row, cards: list[dict[str, object]]) -> None:
    """One gallery exchange: the job's prompt, and a reply holding its files."""
    mode = "image" if all(c["kind"] == "image" for c in cards) else "video"
    values = {"c": conv["id"], "u": conv["user_id"], "mode": mode, "when": job["created_at"] or conv["created_at"]}
    prompt_id = cast(
        "int",
        conn.execute(
            sa.text(
                "INSERT INTO chat_messages (conversation_id, user_id, parent_id, role, content, mode, lane, status,"
                " created_at) VALUES (:c, :u, NULL, 'user', :text, :mode, 'gallery', 'done', :when) RETURNING id"
            ),
            {**values, "text": job["prompt"] or ""},
        ).scalar_one(),
    )
    conn.execute(
        sa.text(
            "INSERT INTO chat_messages (conversation_id, user_id, parent_id, role, content, media_json, model, mode,"
            " lane, status, created_at) VALUES (:c, :u, :p, 'assistant', '', :media, :model, :mode, 'gallery',"
            " 'done', :when)"
        ),
        {**values, "p": prompt_id, "media": json.dumps(cards), "model": job["model"]},
    )


def _restore(conn: sa.Connection, project: Row, favourites: set[str]) -> None:
    """Turn one project into a gallery thread of its finished jobs (none if no job has files left)."""
    folder = str(project["assets_folder"])
    conv: Row = {"id": uuid.uuid4().hex, "user_id": project["user_id"], "created_at": project["created_at"]}
    jobs = conn.execute(
        sa.text(
            "SELECT task_id, model, prompt, job_type, video_path, image_url, status, aspect_ratio, resolution, length,"
            " generate_audio, credits_used, created_at FROM jobs WHERE project = :p ORDER BY created_at"
        ),
        {"p": project["slug"]},
    ).mappings()
    made = False
    for job in (dict(j) for j in jobs.all()):
        outputs = _outputs(conn, job, folder) if str(job["status"] or "").lower() in DONE_STATUSES else []
        if not outputs:
            continue
        if not made:
            conn.execute(
                sa.text(
                    "INSERT INTO chat_conversations (id, user_id, title, kind, pinned, import_source, import_id,"
                    " created_at, updated_at) VALUES (:id, :u, :title, 'gallery', 0, :src, :slug, :c, :up)"
                ),
                {
                    "id": conv["id"],
                    "u": conv["user_id"],
                    "title": project["name"],
                    "src": IMPORT_SOURCE,
                    "slug": project["slug"],
                    "c": project["created_at"],
                    "up": project["updated_at"] or project["created_at"],
                },
            )
            made = True
        for src, _kind in outputs:
            _link(src, config.ROOT_DIR / "chat" / str(conv["id"]) / src.name)
        cards = [_card(src, kind, job, favourites) for src, kind in outputs]
        _add_exchange(conn, conv, job, cards)


def upgrade() -> None:
    """Turn every project that is not yet a thread into a gallery thread."""
    conn = op.get_bind()
    if not sa.inspect(conn).has_table("projects"):
        return
    moved = set(
        conn.execute(
            sa.text("SELECT import_id FROM chat_conversations WHERE import_source IN :s").bindparams(
                sa.bindparam("s", expanding=True)
            ),
            {"s": list(MOVED_SOURCES)},
        ).scalars()
    )
    favourites = set(conn.execute(sa.text("SELECT filename FROM generation_favourites")).scalars())
    projects = conn.execute(
        sa.text("SELECT slug, name, assets_folder, user_id, created_at, updated_at FROM projects ORDER BY created_at")
    ).mappings()
    for project in (dict(p) for p in projects.all()):
        if project["slug"] not in moved:
            _restore(conn, project, favourites)


def downgrade() -> None:
    """Remove the restored threads and their messages (the linked files stay)."""
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "DELETE FROM chat_messages WHERE conversation_id IN"
            " (SELECT id FROM chat_conversations WHERE import_source = :s)"
        ),
        {"s": IMPORT_SOURCE},
    )
    conn.execute(sa.text("DELETE FROM chat_conversations WHERE import_source = :s"), {"s": IMPORT_SOURCE})
