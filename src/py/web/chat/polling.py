"""Background video polling.

Starts a poller thread for a submitted job and polls it to completion (downloading the finished file), and at
startup resumes unfinished jobs and warms missing thumbnails.
"""

import logging
import threading
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast
from urllib.parse import urlsplit

from web.chat.constants import CHAT_PREVIEW_SIZE, VIDEO_MAX_POLL_ERRORS, VIDEO_POLL_INTERVAL, VIDEO_POLL_TIMEOUT
from web.chat.generation import MODERATION
from web.chat.helpers import add_message_cost, chat_root, conversation_dir
from web.chat.workers import with_owner_keys
from web.core.metadata import MetadataDB, get_db
from web.jsonutil import as_objects
from web.media import scrub
from web.media.index import remember_message_media
from web.media.kinds import AUDIO_SUFFIXES, IMAGE_SUFFIXES, VIDEO_SUFFIXES
from web.media.srt import to_srt
from web.media.thumbs import THUMB_SIZE, make_thumb
from web.providers import provider_for_job
from web.types import JsonValue

log = logging.getLogger(__name__)

_RESULT_EXTS = VIDEO_SUFFIXES | AUDIO_SUFFIXES


class _VideoProvider(Protocol):
    def get_video(self, job_id: str) -> Mapping[str, JsonValue]: ...

    def download_video(self, job_id: str, dest: Path) -> None: ...


def _result_name(kind: str | None, job: Mapping[str, JsonValue]) -> str:
    """A fresh file name for a finished job's result.

    The extension follows the result's URL (tools return .webm / .mov, speech may be .wav), else .mp3 for audio
    and .mp4 for video.
    """
    audio = kind == "audio"
    urls = job.get("urls")
    url = urls[0] if isinstance(urls, list) and urls and isinstance(urls[0], str) else ""
    ext = Path(urlsplit(url).path).suffix.lower()
    if ext not in _RESULT_EXTS:
        ext = ".mp3" if audio else ".mp4"
    return f"{'aud' if audio else 'vid'}_{uuid.uuid4().hex[:12]}{ext}"


def start_video_poller(conv_id: str, message_id: int, media_id: str, job_id: str) -> None:
    """Start a background poller for a submitted media job."""
    threading.Thread(
        target=poll_video, args=(conv_id, message_id, media_id, job_id), daemon=True, name=f"chat-video-{media_id}"
    ).start()


@dataclass(frozen=True)
class _PollTarget:
    """The chat media card a poller is working for."""

    conv_id: str
    message_id: int
    media_id: str
    job_id: str


def _record_completed(
    db: MetadataDB,
    source: _VideoProvider,
    target: _PollTarget,
    item: dict[str, JsonValue],
    job: Mapping[str, JsonValue],
) -> None:
    """Download a finished job's file and mark its card done (or errored if the download fails)."""
    transcript = job.get("transcript")
    if isinstance(transcript, Mapping):
        _record_transcript(db, target, transcript, job.get("credits"))
        return
    kind = item.get("kind")
    name = _result_name(kind if isinstance(kind, str) else None, job)
    try:
        source.download_video(target.job_id, conversation_dir(target.conv_id) / name)
        scrub.clean_file(conversation_dir(target.conv_id) / name)
    except Exception as e:  # convert download failures into a terminal media state
        log.exception("video %s: download failed", target.job_id)
        db.update_chat_media_item(target.message_id, target.media_id, status="error", error=f"Download failed: {e}")
        return
    usage = job.get("usage")
    cost = usage.get("cost") if isinstance(usage, Mapping) else None
    cost = float(cost) if isinstance(cost, int | float) and not isinstance(cost, bool) else None
    msg = db.update_chat_media_item(
        target.message_id, target.media_id, status="done", file=name, cost=cost, credits=job.get("credits")
    )
    if msg:
        add_message_cost(target.message_id, cost)
        remember_message_media(msg)  # in the media list now, not after its rebuild
    log.info("video %s saved as %s", target.job_id, name)


def _record_transcript(
    db: MetadataDB, target: _PollTarget, transcript: Mapping[str, JsonValue], charged: JsonValue
) -> None:
    """Save a transcript as an .srt beside the chat's files, and put its words on the card."""
    text = transcript.get("text")
    text = text if isinstance(text, str) else ""
    name = f"stt_{uuid.uuid4().hex[:12]}.srt"
    (conversation_dir(target.conv_id) / name).write_text(to_srt(as_objects(transcript.get("cues")), text), "utf-8")
    db.update_chat_media_item(target.message_id, target.media_id, status="done", file=name, text=text, credits=charged)
    log.info("transcript %s saved as %s", target.job_id, name)


def _record_failed(
    db: MetadataDB, target: _PollTarget, item: dict[str, JsonValue], job: Mapping[str, JsonValue]
) -> None:
    """Mark a card errored with the provider's verdict (failed / cancelled / expired)."""
    kind = item.get("kind")
    kind_name = kind if isinstance(kind, str) else "video"
    error_value = job.get("error")
    error = error_value if isinstance(error_value, str) else f"{kind_name.title()} {job.get('status')}"
    # A provider that charges for a failed job says so here; record it so
    # the charge shows up in the usage breakdown like any other. The
    # verdict replaces the submit reply as the stored response, so the
    # request view doesn't still read "accepted".
    extra = {k: job[k] for k in ("credits", "response") if job.get(k) is not None}
    db.update_chat_media_item(
        target.message_id,
        target.media_id,
        status="error",
        error=error,
        moderated=bool(MODERATION.search(error)),
        **extra,
    )


def _settle(
    db: MetadataDB,
    source: _VideoProvider,
    target: _PollTarget,
    item: dict[str, JsonValue],
    job: Mapping[str, JsonValue],
) -> bool:
    """Record a finished job on its card; False while it is still running."""
    status = job.get("status")
    if status == "completed":
        _record_completed(db, source, target, item, job)
        return True
    if status in ("failed", "cancelled", "expired"):
        _record_failed(db, target, item, job)
        return True
    return False


@with_owner_keys
def poll_video(conv_id: str, message_id: int, media_id: str, job_id: str) -> None:
    """Follow a video job until it finishes, then record the result (or the error) on its card."""
    db = get_db()
    source = cast("_VideoProvider", provider_for_job(job_id))
    target = _PollTarget(conv_id, message_id, media_id, job_id)
    deadline = time.time() + VIDEO_POLL_TIMEOUT
    errors = 0
    while time.time() < deadline:
        time.sleep(VIDEO_POLL_INTERVAL)
        item = db.find_chat_media_item(message_id, media_id)
        if not item:
            return  # conversation deleted (items detached to the library are still updated)
        try:
            job = source.get_video(job_id)
            errors = 0
        except Exception as e:  # provider adapters may raise transport-specific errors
            errors += 1
            log.warning("video %s: poll error %d/%d", job_id, errors, VIDEO_MAX_POLL_ERRORS, exc_info=True)
            if errors >= VIDEO_MAX_POLL_ERRORS:
                db.update_chat_media_item(message_id, media_id, status="error", error=f"Polling failed: {e}")
                return
            continue
        if _settle(db, source, target, item, job):
            return
    db.update_chat_media_item(message_id, media_id, status="error", error="Timed out waiting for the file")


def _resume_message_media(db: MetadataDB) -> int:
    """Restart pollers for pending media on messages; fail the ones that can't be resumed."""
    resumed = 0
    for msg in db.get_chat_messages_with_pending_media():
        for item in msg.media:
            if item.get("status") != "pending":
                continue
            media_id, job_id = item.get("id"), item.get("job_id")
            if isinstance(media_id, str) and isinstance(job_id, str):
                start_video_poller(msg.conversation_id, msg.id, media_id, job_id)
                resumed += 1
            elif isinstance(media_id, str):
                db.update_chat_media_item(msg.id, media_id, status="error", error="Interrupted by server restart")
    return resumed


def _resume_library_media(db: MetadataDB) -> int:
    """Restart pollers for pending media that has been detached to the library."""
    resumed = 0
    for lib in db.list_chat_library():
        item = lib.item
        media_id, job_id = item.get("id"), item.get("job_id")
        if item.get("status") == "pending" and isinstance(media_id, str) and isinstance(job_id, str):
            # message_id 0 never exists, so updates go straight to the library row
            start_video_poller(lib.conversation_id, 0, media_id, job_id)
            resumed += 1
    return resumed


def startup_resume_chat() -> None:
    """Resume video pollers and fail turns orphaned by a restart."""
    db = get_db()
    resumed = _resume_message_media(db) + _resume_library_media(db)
    for msg in db.get_chat_messages_by_status("streaming"):
        db.update_chat_message(msg.id, status="error", error="Interrupted by server restart")
    if resumed:
        log.info("resumed polling for %d unfinished generation(s)", resumed)
    threading.Thread(target=warm_missing_thumbnails, daemon=True).start()


def warm_missing_thumbnails() -> None:
    """Create missing grid thumbnails and chat previews for stored images.

    Existing thumbnails are skipped; images are processed in the background.
    """
    root = chat_root()
    if not root.is_dir():
        return
    for folder in root.iterdir():
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        for path in folder.iterdir():
            if path.suffix.lower() in IMAGE_SUFFIXES - {".svg"}:
                for size in (THUMB_SIZE, CHAT_PREVIEW_SIZE):
                    make_thumb(path, size)
