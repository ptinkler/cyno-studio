"""Actions on a chat's media cards: pin, favourite, regenerate, switch version, and active generations."""

import logging
from dataclasses import dataclass

from fastapi import HTTPException
from pydantic import BaseModel

from web.chat import polling, slots
from web.chat.audio import AudioJob, submit_audio_generation
from web.chat.catalogue import fit_video_params
from web.chat.deps import router, start_lock
from web.chat.errors import InvalidMediaItemError
from web.chat.generation import (
    ImageAsk,
    conversation_instructions,
    exchange_fields,
    failure_fields,
    image_context,
    is_conversational,
    run_image_generation,
    submit_video_generation,
    take_log,
)
from web.chat.helpers import (
    add_message_cost,
    branch_to,
    find_media,
    saved_media,
    shown_message,
)
from web.chat.regen_refs import checked_refs, regeneration_params
from web.chat.schemas import ActiveGenerations, Generation, ShownMessage
from web.chat.workers import with_owner_keys
from web.core.metadata import MediaFields, MediaItem, get_db, iso
from web.core.metadata.models import ChatMessage
from web.core.threads import start_thread
from web.jsonutil import as_int, as_list, as_str
from web.media.index import remember_message_media
from web.providers import openrouter
from web.types import JsonValue, VideoJob

log = logging.getLogger(__name__)


def _require_message(msg: ChatMessage | None) -> ChatMessage:
    """The message, or 404 when it has gone."""
    if msg is None:
        raise HTTPException(404, "Message not found")
    return msg


class FavouriteMedia(BaseModel):
    """Requested favourite state for a media item."""

    favourite: bool


@router.post("/messages/{message_id}/media/{media_id}/favourite")
def api_favourite_media(message_id: int, media_id: str, data: FavouriteMedia) -> ShownMessage:
    """Star/un-star a generation.

    Unlike pinning (which re-sends an image as a
    reference with every new generation), a favourite is just a bookmark: it
    surfaces the item in the cross-thread Favourites gallery. Works for images
    and videos.
    """
    db = get_db()
    msg = db.get_chat_message(message_id)
    item = find_media(msg, media_id)
    if not item or not item.get("file") or item.get("status") != "done":
        raise HTTPException(404, "Generation not found")
    return shown_message(_require_message(db.update_chat_media_item(message_id, media_id, favourite=data.favourite)))


class RegenerateMedia(BaseModel):
    """Optional model, prompt, and replacement behavior for a media retry."""

    model: str | None = None  # None = same model as the failed attempt
    prompt: str | None = None  # None = the prompt it was made with
    # Edit: send the image itself back as the reference, so the model changes
    # this picture instead of making a new one from the prompt alone.
    edit: bool = False
    # The chat's pictures the new run is given as references (None = as the item had them; an edit
    # always leads with the picture itself). Taken as the whole set, so leaving one out drops it.
    refs: list[str] | None = None
    # The shape, size and length to remake it at (None = as the item had them)
    aspect_ratio: str | None = None
    resolution: str | None = None
    duration: int | None = None


@router.post("/messages/{message_id}/media/{media_id}/regenerate")
def api_regenerate_media(message_id: int, media_id: str, data: RegenerateMedia) -> ShownMessage:
    """Retry or re-roll a generated image or video.

    The retry runs in the background while the UI polls the message.
    """
    with start_lock:
        return _regenerate_media(message_id, media_id, data)


# A redo clears what the last run left: its result, and anything said about it
_CLEARED: MediaFields = {
    "file": None,
    "cost": None,
    "credits": None,
    "error": None,
    "job_id": None,
    "request": None,
    "response": None,
}


def _regenerable_item(message_id: int, media_id: str) -> MediaItem:
    """The generated item a regenerate request targets, or the HTTP error saying why it can't be."""
    msg = get_db().get_chat_message(message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    if msg.status == "streaming":
        raise HTTPException(409, "Wait for the reply to finish first")
    item = find_media(msg, media_id)
    if not item or item.get("source") != "generated":
        raise HTTPException(404, "Media not found")
    if item.get("status") not in ("error", "done"):
        raise HTTPException(400, "Wait for the generation to finish first")
    return item


@dataclass(frozen=True)
class _Rerun:
    """What a regenerated item is run with."""

    model: str
    prompt: str
    params: dict[str, JsonValue]


def _with_overrides(params: dict[str, JsonValue], data: RegenerateMedia) -> dict[str, JsonValue]:
    """The item's params with the shape, size and length the redo asked for (unset: as they were)."""
    asked: dict[str, JsonValue] = {
        "aspect_ratio": data.aspect_ratio,
        "resolution": data.resolution,
        "duration": data.duration,
    }
    return {**params, **{k: v for k, v in asked.items() if v is not None}}


def _regeneration_inputs(message_id: int, media_id: str, data: RegenerateMedia) -> tuple[MediaItem, _Rerun]:
    """Validate a regenerate request; the item, and the model, prompt and params to run it with."""
    item = _regenerable_item(message_id, media_id)
    prompt = (data.prompt or "").strip() or item.get("prompt")
    if not prompt:
        raise HTTPException(400, "This item has no stored prompt to retry")
    file = item.get("file")
    if data.edit and not file:
        raise HTTPException(400, "There is no picture here to edit yet")
    model = data.model or item.get("model")
    if not model:
        raise HTTPException(400, "This item has no stored model to retry")
    params = _with_overrides(item.get("params") or {}, data)
    if data.edit and file:
        # The picture being edited leads the reference list; the references it
        # was itself made from are dropped, so the model edits this one image.
        params["refs"] = [file, *(r for r in as_list(params.get("refs")) if str(r).startswith("char:"))]
    if data.refs is not None:
        conv_id = _require_message(get_db().get_chat_message(message_id)).conversation_id
        picked = checked_refs(conv_id, data.refs)
        lead = [file] if data.edit and file else []
        params = regeneration_params(item.get("kind"), model, prompt, params, [*lead, *picked])
    return item, _Rerun(model, prompt, params)


def _regenerate_media(message_id: int, media_id: str, data: RegenerateMedia) -> ShownMessage:
    item, rerun = _regeneration_inputs(message_id, media_id, data)
    model = rerun.model
    # Always a new version of this card: what it had (a failed attempt too) is kept to step back to
    item, msg = _replace_item(message_id, media_id, item, rerun)
    if msg is None:
        raise HTTPException(404, "Message not found")
    conv_id = msg.conversation_id
    start_thread(lambda: _regenerate_worker(conv_id, message_id, item, model), name=f"chat-regen-{media_id}")
    return shown_message(msg)


def _replace_item(
    message_id: int, media_id: str, item: MediaItem, rerun: _Rerun
) -> tuple[MediaItem, ChatMessage | None]:
    """Keep what the card looked like before as a version, then clear its result fields.

    The worker fills them in on the same item. The new one goes last, whichever was showing.
    """
    versions, _ = slots.all_versions(item)
    rerunning: MediaFields = {
        **_CLEARED,
        "status": "pending",
        "model": rerun.model,
        "prompt": rerun.prompt,
        "params": rerun.params,
        "versions": versions,
        "version_shown": len(versions),
    }
    stored: MediaFields = {**rerunning, "moderated": False, "hidden": None, "call": None, "call_result": None}
    msg = get_db().update_chat_media_item(message_id, media_id, **stored)
    return {**item, **rerunning}, msg


class ShowMediaVersion(BaseModel):
    """Which of a card's pictures to make the live one (0 = the first)."""

    index: int


@router.post("/messages/{message_id}/media/{media_id}/version")
def api_show_media_version(message_id: int, media_id: str, data: ShowMediaVersion) -> ShownMessage:
    """Make one of a card's pictures the real one.

    It becomes the item's file, prompt, model and settings — what the chat
    sends from then on — and the one that was live becomes a version. Nothing
    is generated; what each cost stays counted.
    """
    with start_lock:
        db = get_db()
        msg = db.get_chat_message(message_id)
        if not msg:
            raise HTTPException(404, "Message not found")
        if msg.status == "streaming":
            raise HTTPException(409, "Wait for the reply to finish first")
        item = find_media(msg, media_id)
        if not item:
            raise HTTPException(404, "Media not found")
        if item.get("status") == "pending":
            raise HTTPException(409, "Wait for the generation to finish first")
        versions, _ = slots.all_versions(item)
        if not 0 <= data.index < len(versions):
            raise HTTPException(400, "No such version")
        chosen = versions.pop(data.index)
        live: MediaFields = {
            **slots.as_live(chosen),
            "moderated": bool(chosen.get("moderated")),
            "versions": versions,
            "version_shown": data.index,
        }
        updated = db.update_chat_media_item(message_id, media_id, **live)
        if not updated:
            raise HTTPException(404, "Message not found")
        return shown_message(updated)


class HideMediaVersion(BaseModel):
    """Which of a card's versions to hide or show again (counted as the arrows count them, 0 = the first)."""

    index: int
    hidden: bool = True


@router.post("/messages/{message_id}/media/{media_id}/hide")
def api_hide_media_version(message_id: int, media_id: str, data: HideMediaVersion) -> ShownMessage:
    """Dismiss one of a card's versions (a failed attempt, say), or bring it back; nothing is deleted."""
    with start_lock:
        db = get_db()
        item = find_media(_require_message(db.get_chat_message(message_id)), media_id)
        if not item:
            raise HTTPException(404, "Media not found")
        fields = slots.with_hidden(item, data.index, hidden=data.hidden)
        if fields is None:
            raise HTTPException(400, "No such version")
        return shown_message(_require_message(db.update_chat_media_item(message_id, media_id, **fields)))


class ActiveQuery(BaseModel):
    """Message IDs whose generation state the client still tracks."""

    # Message ids the client is already tracking, so finished/failed ones get
    # their final status back even though they've dropped out of the pending set.
    known: list[int] = []


def _gen_descriptor(msg: ChatMessage, item: MediaItem, title: str) -> Generation:
    return Generation.model_validate(
        {
            "media_id": item["id"],
            "message_id": msg.id,
            "conversation_id": msg.conversation_id,
            "conversation_title": title,
            "kind": item.get("kind"),
            "prompt": item.get("prompt"),
            "model": item.get("model") or msg.model,
            "status": item.get("status"),
            "file": item.get("file"),
            "error": item.get("error"),
            "moderated": bool(item.get("moderated")),
            "created_at": iso(msg.created_at),
        }
    )


@router.post("/generations/active")
def api_active_generations(data: ActiveQuery) -> ActiveGenerations:
    """List pending generations and the final states of tracked messages.

    Results cover all of the signed-in user's conversations. `known` IDs let
    the client resolve completions that have left the pending set.
    """
    db = get_db()
    msgs: dict[int, ChatMessage] = {m.id: m for m in db.get_chat_messages_with_pending_media()}
    for m in db.get_chat_messages_by_ids([i for i in data.known if i not in msgs]):
        msgs.setdefault(m.id, m)
    titles: dict[str, str] = {}
    items: list[Generation] = []
    seen: set[str] = set()
    for m in msgs.values():
        for item in m.media:
            if item.get("source") != "generated" or item.get("kind") not in ("image", "video", "audio"):
                continue
            item_id = as_str(item.get("id"))
            if item_id is None or item_id in seen:
                continue
            seen.add(item_id)
            cid = m.conversation_id
            if cid not in titles:
                conv = db.get_conversation(cid)
                titles[cid] = conv.title if conv else ""
            items.append(_gen_descriptor(m, item, titles[cid]))
    return ActiveGenerations(items=items)


@dataclass
class _Regen:
    """One media card being regenerated, and what to regenerate it with."""

    conv_id: str
    message_id: int
    media_id: str
    model: str
    prompt: str
    params: dict[str, JsonValue]


def _regen_image_context(r: _Regen) -> list[dict[str, JsonValue]] | None:
    """The conversation sent to a conversational image model, or None for a lone prompt."""
    if not is_conversational(r.model):
        return None
    msg = get_db().get_chat_message(r.message_id)
    history = branch_to(get_db().get_chat_messages(r.conv_id), r.message_id)[:-1]
    refs = r.params.get("refs")
    ask = ImageAsk(
        msg.content if msg else "",
        None if r.params.get("direct") is True else r.prompt,
        [ref for ref in refs if isinstance(ref, str)] if isinstance(refs, list) else [],
    )
    return image_context(r.conv_id, history, ask, conversation_instructions(r.conv_id), image_model=r.model)


def _regen_image(r: _Regen) -> None:
    """Regenerate an image card; extra images the model returns become further cards."""
    db = get_db()
    context = _regen_image_context(r)
    r.params["context"] = context is not None
    names, cost, credit_cost, sent = run_image_generation(r.conv_id, r.model, r.prompt, r.params, context)
    sent, exchange = take_log(sent)
    done: MediaFields = {
        "status": "done",
        "file": names[0],
        "cost": cost,
        "credits": credit_cost,
        "params": {**r.params, **sent},
        **exchange,
    }
    db.update_chat_media_item(r.message_id, r.media_id, **done)
    for extra in names[1:]:
        db.append_chat_media_item(
            r.message_id, saved_media("image", "generated", extra, prompt=r.prompt, model=r.model)
        )
    if msg := db.get_chat_message(r.message_id):
        remember_message_media(msg)  # in the media list now, not after its rebuild
    add_message_cost(r.message_id, cost)


def _record_job(r: _Regen, job: VideoJob | AudioJob) -> None:
    """Store a submitted job on its card and start polling it."""
    submitted: MediaFields = {
        "job_id": job["id"],
        "params": {**r.params, **job.get("params", {})},
        **exchange_fields(job.get("log")),
    }
    get_db().update_chat_media_item(r.message_id, r.media_id, **submitted)
    polling.start_video_poller(r.conv_id, r.message_id, r.media_id, job["id"])


def _regen_video(r: _Regen) -> None:
    """Regenerate a video card; a different model may support different durations/ratios."""
    params = r.params
    params["duration"], params["aspect_ratio"], params["resolution"] = fit_video_params(
        r.model,
        as_int(params.get("duration")),
        as_str(params.get("aspect_ratio")),
        as_str(params.get("resolution")),
    )
    _record_job(r, submit_video_generation(r.conv_id, r.model, r.prompt, params))


@with_owner_keys
def _regenerate_worker(conv_id: str, message_id: int, item: MediaItem, model: str) -> None:
    db = get_db()
    media_id, prompt, kind = item["id"], item.get("prompt"), item.get("kind")
    if not prompt or not kind:
        raise InvalidMediaItemError
    params = dict(item.get("params") or {})
    r = _Regen(conv_id, message_id, media_id, model, prompt, params)
    try:
        if kind == "image":
            _regen_image(r)
        elif kind == "audio":
            _record_job(r, submit_audio_generation(conv_id, model, prompt, params))
        else:
            _regen_video(r)
    except openrouter.OpenRouterError as e:
        db.update_chat_media_item(message_id, media_id, **failure_fields(e))
    except Exception as e:  # never leave the card stuck on "pending"
        log.exception("regeneration of media %s on message %s failed", media_id, message_id)
        db.update_chat_media_item(
            message_id, media_id, status="error", error=f"{type(e).__name__}: {e}", moderated=False
        )
