"""HTTP routes for running turns and managing generated media.

Turn, retry, and edit responses stream events from a worker; the engine lives
in `turn.py` and generation helpers live in `generation.py`.
"""

import logging
import queue
import threading
from collections.abc import Callable, Iterator

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from web.chat import questions, wordings
from web.chat.audio import audio_params
from web.chat.catalogue import fit_video_params, model_info
from web.chat.deps import router, start_lock
from web.chat.generation import (
    describe_character,
    enhance_prompt,
    story_text,
)
from web.chat.helpers import (
    branch_to,
    remember_settings,
    require_conv,
    require_idle,
    require_text_provider,
    saved_media,
    shown_message,
)
from web.chat.models import (
    AnswerQuestion,
    DescribeCharacter,
    EditMessage,
    EnhancePrompt,
    EstimateRequest,
    RetryMessage,
    SendMessage,
    TurnSettings,
)
from web.chat.schemas import (
    TURN_STREAM,
    Cancelled,
    Described,
    DoneEvent,
    Enhanced,
    Estimate,
    ShownMessage,
    StartEvent,
    TurnEvent,
    VideoStyleList,
    VoiceList,
)
from web.chat.turn import Turn
from web.chat.turn_base import Reword, TurnLink
from web.core.metadata import MediaItem, get_db
from web.core.metadata.models import ChatConversation, ChatMessage
from web.core.resets import on_reset
from web.core.threads import start_as_caller
from web.media.kinds import kind_of
from web.media.paths import chat_file
from web.providers import openrouter, pollo, venice
from web.providers.specs import CostQuery
from web.providers.venice import quote as venice_quote
from web.types import JsonValue

log = logging.getLogger(__name__)

# Live turns' cancel flags, keyed by the assistant message id (set by the
# cancel route, checked by the running Turn).
_cancel_events: dict[int, threading.Event] = {}


@on_reset
def _forget_cancels() -> None:
    _cancel_events.clear()


@router.post("/describe-character")
def api_describe_character(data: DescribeCharacter) -> Described:
    """Write a character's description from the chat's story and their pictures, with the chat model.

    Only ever called by the user's Describe button; nothing is saved: the editor shows it to be changed or kept.
    """
    pictures = [p for p in data.pictures if p.startswith("data:image/")]
    info = model_info("text", data.model) or {}
    if info and "image" not in (info.get("input_modalities") or []):
        pictures = []  # a model that can't see pictures writes from the story alone
    story = story_text(require_conv(data.conversation_id).id) if data.conversation_id else ""
    if not pictures and not story.strip():
        # With neither pictures it can see nor a story, the model could only make someone up
        raise HTTPException(400, "Nothing to describe them from: add a picture of them, or describe them from a chat")
    try:
        description, cost = describe_character(data.model, data.name.strip(), story, pictures)
    except (openrouter.OpenRouterError, ValueError) as e:
        raise HTTPException(502, str(e)) from e
    return Described(description=description, cost=cost)


@router.post("/enhance-prompt")
def api_enhance_prompt(data: EnhancePrompt) -> Enhanced:
    """Rewrite a prompt with the chat model.

    Only ever called by the user's
    Enhance button — generations themselves always use the prompt as written.
    """
    try:
        prompt, cost = enhance_prompt(data.model, data.prompt, "video" if data.kind == "video" else "image")
    except (openrouter.OpenRouterError, ValueError) as e:
        raise HTTPException(502, str(e)) from e
    return Enhanced(prompt=prompt, cost=cost)


@router.post("/estimate")
def api_estimate(data: EstimateRequest) -> Estimate:
    """Price a generation for the composer, fresh each time: Pollo's credits or Venice's USD.

    Returns nothing for other providers or when the provider cannot price it.
    """
    if venice.is_venice(data.model):
        return Estimate(usd=_venice_usd(data))
    if not pollo.is_pollo(data.model):
        return Estimate()
    duration, ratio, resolution = data.duration, data.aspect_ratio, data.resolution
    if data.kind == "video":
        duration, ratio, resolution = fit_video_params(data.model, duration, ratio, resolution)
    return Estimate(
        estimate=pollo.estimate_cost(
            data.model,
            CostQuery(
                data.kind if data.kind in ("video", "audio") else "image",
                duration,
                ratio,
                resolution,
                generate_audio=data.generate_audio,
                n_images=data.n_images,
                prompt=data.prompt,
                audio=audio_params(data.audio_options),
                quality=data.quality,
                mode=data.mode,
            ),
        )
    )


def _venice_usd(data: EstimateRequest) -> float | None:
    query = CostQuery(
        data.kind,
        data.duration,
        data.aspect_ratio,
        data.resolution,
        generate_audio=data.generate_audio,
        n_images=data.n_images,
    )
    if data.kind == "video":
        return venice_quote.quote_video(data.model, query)
    return venice_quote.quote_image(data.model, query) if data.kind == "image" else None


@router.get("/audio/voices")
def api_audio_voices(page: int = 1, page_size: int = 50, language: str = "", gender: str = "") -> VoiceList:
    """Pollo's official TTS voices, for the speech models' voice picker."""
    if not pollo.is_configured():
        raise HTTPException(503, "No Pollo API key set — add one in Settings → Keys")
    try:
        return VoiceList.model_validate(pollo.list_voices(page, min(page_size, 100), language=language, gender=gender))
    except openrouter.OpenRouterError as e:
        raise HTTPException(502, str(e)) from e


@router.get("/video/styles")
def api_video_styles() -> VideoStyleList:
    """Pollo's video-to-video styles, for the Style picker."""
    if not pollo.is_configured():
        raise HTTPException(503, "No Pollo API key set — add one in Settings → Keys")
    try:
        return VideoStyleList.model_validate({"styles": pollo.list_video_styles()})
    except openrouter.OpenRouterError as e:
        raise HTTPException(502, str(e)) from e


@router.post("/messages/{message_id}/cancel")
def api_cancel_message(message_id: int) -> Cancelled:
    """Request cancellation of a running assistant message."""
    ev = _cancel_events.get(message_id)
    if ev:
        ev.set()
    return Cancelled(cancelled=bool(ev))


def _prompt_optional(settings: TurnSettings) -> bool:
    """Tools take a source file and no prompt (e.g. upscale the chat's latest video)."""
    if settings.mode == "image":
        return bool((model_info("image", settings.image_model) or {}).get("no_prompt"))
    if settings.mode == "video":
        return bool((model_info("video", settings.video_model) or {}).get("no_prompt"))
    return False


@router.post("/conversations/{conv_id}/messages", responses=TURN_STREAM)
def api_send_message(conv_id: str, data: SendMessage) -> StreamingResponse:
    """Create a user message and stream its assistant turn."""
    require_text_provider(data.mode)
    conv = require_conv(conv_id)
    content = data.content.strip()
    if not content and not data.attachments and not _prompt_optional(data):
        raise HTTPException(400, "Message is empty")

    media: list[MediaItem] = []
    for name in data.attachments[:8]:
        if not chat_file(conv_id, name).is_file():
            raise HTTPException(400, "Attachment not found: remove it and add it again")
        # audio here is a lip-sync track, driven onto a portrait
        media.append(saved_media(kind_of(name) or "image", "upload", name))

    db = get_db()
    lane = "gallery" if data.lane == "gallery" else None
    with start_lock:
        # One reply at a time in the chat (gallery exchanges run side by side):
        # a second send while one streams would be a double charge, and its
        # reply would be written against a half-finished history.
        require_idle(conv_id, lane)
        user_msg = db.add_chat_message(conv_id, "user", content, media=media, mode=data.mode, lane=lane)
        remember_settings(conv, data)
        return _start_turn(conv_id, data, user_msg, parent_id=user_msg.id, lane=lane)


@router.post("/conversations/{conv_id}/retry", responses=TURN_STREAM)
def api_retry(conv_id: str, data: RetryMessage) -> StreamingResponse:
    """Generate the whole response again, in place: a new version of its words and of each picture / video / audio.

    Nothing branches: every earlier version stays on its slot to step back to, so new words can go with an
    older picture.
    """
    require_text_provider(data.mode)
    conv = require_conv(conv_id)
    db = get_db()
    msg = _require_rewordable(db.get_chat_message(data.message_id), conv_id, "")
    parent = db.get_chat_message(msg.parent_id) if msg.parent_id else None
    with start_lock:
        require_idle(conv_id, msg.lane)
        return _rerun_in_place(conv, data, msg, None, (parent.prompt_version or 0) if parent else 0)


def _rerun_in_place(
    conv: ChatConversation, data: TurnSettings, msg: ChatMessage, prompt: ChatMessage | None, answered: int
) -> StreamingResponse:
    """Run a response's turn again on the same message (under `start_lock`); `prompt` is sent when it was edited.

    `answered` is the prompt wording the response's words answer now.
    """
    db = get_db()
    if (db.get_chat_message(msg.id) or msg).status == "streaming":
        raise HTTPException(409, "Wait for the reply to finish first")
    previous = msg.content or ""
    parent = db.get_chat_message(msg.parent_id) if msg.parent_id else None
    items = msg.text_versions[0] or ([wordings.first(msg, answered)] if previous.strip() else [])
    after = _reword_finisher(
        msg, items, (data.text_model, parent.prompt_version or 0 if parent else 0), pictures=msg.media
    )
    # The rerun goes in the mode selected now; the prompt's mode tag follows it
    if parent:
        db.update_chat_message(parent.id, mode=data.mode)
    remember_settings(conv, data)
    msg = (
        db.update_chat_message(
            msg.id,
            content="",
            status="streaming",
            error=None,
            mode=data.mode,
            questions_json=None,
            calls_json=wordings.calls_json(msg.calls),
        )
        or msg
    )
    start = StartEvent(
        type="start",
        user_message=shown_message(prompt) if prompt else None,
        assistant_message=shown_message(msg).model_copy(update={"content": "", "status": "streaming"}),
        replaces=msg.id,
    )
    return _stream_turn(conv.id, data, msg.id, start, Reword(msg.cost or 0.0, None, after))


@router.post("/conversations/{conv_id}/edit", responses=TURN_STREAM)
def api_edit(conv_id: str, data: EditMessage) -> StreamingResponse:
    """Change a prompt's words in place and answer it again: its response gets new versions, nothing branches.

    The earlier wording is kept in the prompt's history, and each version of the response remembers the wording
    it was made from.
    """
    require_text_provider(data.mode)
    conv = require_conv(conv_id)
    db = get_db()
    msg = db.get_chat_message(data.message_id)
    if not msg or msg.conversation_id != conv_id or msg.role != "user":
        raise HTTPException(400, "Can only edit a user message in this conversation")
    content = data.content.strip()
    if not content and not msg.media:
        raise HTTPException(400, "Message is empty")
    with start_lock:
        require_idle(conv_id, msg.lane)
        prompt = _with_wording(msg, content)
        reply = _response_to(prompt)
        if reply:
            _require_rewordable(reply, conv_id, "")
            return _rerun_in_place(conv, data, reply, prompt, msg.prompt_version or 0)
        remember_settings(conv, data)
        return _start_turn(conv_id, data, prompt, parent_id=prompt.id, lane=prompt.lane)


def _with_wording(msg: ChatMessage, content: str) -> ChatMessage:
    """The prompt with `content` as its wording now, the earlier ones kept in its history (unchanged: as it is)."""
    if content == (msg.content or ""):
        return msg
    earlier: list[dict[str, JsonValue]] = msg.text_versions[0] or [{"content": msg.content or ""}]
    items: list[dict[str, JsonValue]] = [*earlier, {"content": content}]
    updated = get_db().update_chat_message(
        msg.id, content=content, text_versions_json=wordings.versions_json(items, len(items) - 1)
    )
    return updated or msg


def _response_to(prompt: ChatMessage) -> ChatMessage | None:
    """The response to a prompt on the branch being shown (None: it has none)."""
    db = get_db()
    messages = db.get_chat_messages(prompt.conversation_id)
    shown = {m.id for m in branch_to(messages, db.get_chat_leaf_id(prompt.conversation_id))}
    replies = [m for m in messages if m.parent_id == prompt.id and m.lane == prompt.lane and m.role == "assistant"]
    return next((m for m in replies if m.id in shown), replies[-1] if replies else None)


def _sse(event: TurnEvent) -> str:
    return f"data: {event.model_dump_json()}\n\n"


def _start_turn(
    conv_id: str, settings: TurnSettings, user_msg: ChatMessage | None, parent_id: int | None, lane: str | None = None
) -> StreamingResponse:
    model = {"image": settings.image_model, "video": settings.video_model, "audio": settings.audio_model}.get(
        settings.mode, settings.text_model
    )
    assistant = get_db().add_chat_message(
        conv_id, "assistant", "", model=model, status="streaming", parent_id=parent_id, mode=settings.mode, lane=lane
    )
    start = StartEvent(
        type="start",
        user_message=shown_message(user_msg) if user_msg else None,
        assistant_message=shown_message(assistant),
    )
    return _stream_turn(conv_id, settings, assistant.id, start)


def _stream_turn(
    conv_id: str,
    settings: TurnSettings,
    assistant_id: int,
    start: StartEvent,
    reword: Reword | None = None,
) -> StreamingResponse:
    """Run a Turn against `assistant_id` and stream its events as SSE.

    Used
    both for a brand-new reply and for generating an existing one again.

    A `reword` has an `after` that runs once the Turn has finished and saved; if it returns a message
    that goes out as a final "done", so the UI ends on its state.
    """
    events: queue.Queue[TurnEvent | None] = queue.Queue()
    cancel = threading.Event()
    _cancel_events[assistant_id] = cancel

    def worker() -> None:
        try:
            Turn(conv_id, settings, assistant_id, TurnLink(events.put, cancel), reword).run()
            if reword and reword.after and (msg := reword.after()):
                events.put(DoneEvent(type="done", message=shown_message(msg)))
        finally:
            _cancel_events.pop(assistant_id, None)
            events.put(None)

    start_as_caller(worker, name=f"chat-turn-{assistant_id}")

    def stream() -> Iterator[str]:
        yield _sse(start)
        while True:
            try:
                ev = events.get(timeout=15)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if ev is None:
                return
            yield _sse(ev)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


class RewordMessage(TurnSettings):
    """Turn settings and assistant message ID for regenerating only its text."""

    message_id: int  # the assistant reply whose words to generate again
    # Edit text: how to change the words ("shorter", "make it rhyme"). Empty =
    # Redo text: write them again from the conversation alone.
    instruction: str = ""


def _require_rewordable(msg: ChatMessage | None, conv_id: str, instruction: str) -> ChatMessage:
    """The assistant message to reword, or the HTTP error saying why it can't be."""
    if not msg or msg.conversation_id != conv_id or msg.role != "assistant":
        raise HTTPException(400, "Can only reword an assistant message in this conversation")
    if msg.status == "streaming":
        raise HTTPException(409, "Wait for the reply to finish first")
    if any(i.get("status") == "pending" for i in msg.media):
        raise HTTPException(409, "Wait for this reply's media to finish first")
    if instruction and not (msg.content or "").strip():
        raise HTTPException(400, "This reply has no words to edit yet")
    return msg


def _reword_finisher(
    msg: ChatMessage,
    items: list[dict[str, JsonValue]],
    made: tuple[str | None, int],
    pictures: list[MediaItem] | None = None,
    kept: str = "",
) -> Callable[[], ChatMessage | None]:
    """A callback that files the new words as the latest version (or restores the old ones).

    `msg` is the reply before the turn. `made` is the chat model that writes them and the wording of the prompt
    they answer. `pictures`: the media to set aside if the turn makes none of its own; the new words are then
    marked to show without them. `kept`: the start of the reply that stays.
    """
    text_model, prompt_version = made
    message_id, previous, calls_before = msg.id, msg.content or "", len(msg.calls)

    def after() -> ChatMessage | None:
        """File the new words as the latest version — or, if none came, put the old ones back."""
        db = get_db()
        done = db.get_chat_message(message_id)
        if not done:
            return None
        if (done.content or "").strip() == kept.strip():
            if not previous.strip():
                return done
            # The old words stay, so it is the calls of this failed redo that aren't behind them
            return db.update_chat_message(
                message_id,
                content=previous,
                questions_json=msg.questions_json,
                calls_json=wordings.calls_json(done.calls[calls_before:], msg.calls),
            )
        newest: dict[str, JsonValue] = {
            "content": done.content,
            "model": text_model,
            "prompt_version": prompt_version,
            "usd": wordings.words_usd(done.calls[calls_before:]),
            "questions": list[JsonValue](done.questions),
        }
        if pictures and done.media == pictures:
            newest["no_media"] = True  # this redo made no picture: the old ones are not its pictures
        versions: list[dict[str, JsonValue]] = [*items, newest]
        filed = wordings.versions_json(versions, len(versions) - 1)
        return db.update_chat_message(message_id, text_versions_json=filed)

    return after


@router.post("/conversations/{conv_id}/reword", responses=TURN_STREAM)
def api_reword(conv_id: str, data: RewordMessage) -> StreamingResponse:
    """Write this reply's words again, keeping the pictures it already made.

    Unlike Retry, which starts a whole new turn on a new branch (new words AND
    new media), this re-runs only the chat model, with its tools withheld, and
    overwrites the text on the same message. The media items are left exactly
    as they are, so a reply whose picture is right but whose words aren't can
    be fixed without paying for the picture again.
    """
    require_text_provider("text")
    conv = require_conv(conv_id)
    db = get_db()
    instruction = data.instruction.strip()
    msg = _require_rewordable(db.get_chat_message(data.message_id), conv_id, instruction)
    # What the user answered stays, and only what was written after it is written again
    kept, asked = questions.answered(msg.content, msg.questions)
    previous = msg.content[len(kept) :].strip() or msg.content
    # Only the words are generated again, whatever mode the composer is in.
    settings = data.model_copy(update={"mode": "text"})
    # The words being replaced were paid for too (and stay as a version you
    # can switch back to), so the reply's cost keeps everything spent on it.
    spent = msg.cost or 0.0
    message_id = msg.id
    parent = db.get_chat_message(msg.parent_id) if msg.parent_id else None
    items: list[dict[str, JsonValue]] = msg.text_versions[0]
    if not items:  # first rewrite: the words it has become version 1
        items = [wordings.first(msg, (parent.prompt_version or 0) if parent else 0)]
    after = _reword_finisher(
        msg,
        items,
        (settings.text_model, parent.prompt_version or 0 if parent else 0),
        pictures=msg.media if msg.media_set_aside else None,  # new words don't bring them back
        kept=kept,
    )

    with start_lock:
        require_idle(conv_id, msg.lane)
        if (db.get_chat_message(message_id) or msg).status == "streaming":
            raise HTTPException(409, "Wait for the reply to finish first")
        remember_settings(conv, data)
        calls_json = wordings.calls_json(msg.calls)
        msg = (
            db.update_chat_message(
                message_id,
                content=kept,
                status="streaming",
                error=None,
                questions_json=wordings.questions_json(asked),
                calls_json=calls_json,
            )
            or msg
        )
        start = StartEvent(
            type="start",
            user_message=None,
            assistant_message=shown_message(msg),
            replaces=msg.id,
        )
        reword = Reword(spent, (previous, instruction) if instruction else None, after, kept)
        return _stream_turn(conv_id, settings, message_id, start, reword)


@router.post("/conversations/{conv_id}/answer", responses=TURN_STREAM)
def api_answer(conv_id: str, data: AnswerQuestion) -> StreamingResponse:
    """Answer the question a reply stopped at: the same reply carries on from there."""
    require_text_provider("auto")
    require_conv(conv_id)
    db = get_db()
    _require_rewordable(db.get_chat_message(data.message_id), conv_id, "")
    with start_lock:
        require_idle(conv_id, None)
        msg = db.get_chat_message(data.message_id)
        asked = questions.pending(msg.content, msg.questions) if msg else None
        if not msg or not asked:
            raise HTTPException(409, "This question has been answered")
        if db.get_chat_leaf_id(conv_id) != msg.id:
            raise HTTPException(409, "The chat has gone on since this question")
        told = [{**q, "answer": data.answer.strip()} if q == asked else q for q in msg.questions]
        going = db.update_chat_message(
            msg.id, status="streaming", error=None, questions_json=wordings.questions_json(told)
        )

        def after() -> ChatMessage | None:
            done = db.get_chat_message(msg.id)
            if not done:
                return None
            return db.update_chat_message(msg.id, text_versions_json=wordings.carried_on(done, msg))

        start = StartEvent(
            type="start", user_message=None, assistant_message=shown_message(going or msg), replaces=msg.id
        )
        # The chat model asked, so it gets the answer, whatever mode the composer is in
        settings = data.model_copy(update={"mode": "auto"})
        reword = Reword(msg.cost or 0.0, None, after, msg.content, tuple(msg.shown_media))
        return _stream_turn(conv_id, settings, msg.id, start, reword)


class ShowTextVersion(BaseModel):
    """Which of a reply's wordings to show (0 = the first)."""

    index: int


@router.post("/messages/{message_id}/text-version")
def api_show_text_version(message_id: int, data: ShowTextVersion) -> ShownMessage:
    """Switch a reply, or a prompt, to one of its earlier (or later) wordings.

    The chosen words become its text: what's shown and what the chat model sees from then on (for a prompt, what
    its next redo answers). Pictures are untouched; nothing is generated.
    """
    db = get_db()
    msg = db.get_chat_message(message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    if msg.status == "streaming":
        raise HTTPException(409, "Wait for the reply to finish first")
    items, _ = msg.text_versions
    if not 0 <= data.index < len(items):
        raise HTTPException(400, "No such version")
    show = wordings.showing(items, data.index)
    updated = db.update_chat_message(
        message_id,
        content=show["content"],
        questions_json=show["questions_json"],
        text_versions_json=show["text_versions_json"],
    )
    if not updated:
        raise HTTPException(404, "Message not found")
    return shown_message(updated)


@router.post("/messages/{message_id}/show-media")
def api_show_set_aside_media(message_id: int) -> ShownMessage:
    """Bring back the pictures a redo set aside: they show with the words again, and the chat model gets them again."""
    db = get_db()
    msg = db.get_chat_message(message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    if msg.status == "streaming":
        raise HTTPException(409, "Wait for the reply to finish first")
    items, shown = msg.text_versions
    if msg.media_set_aside:
        items[shown] = {k: v for k, v in items[shown].items() if k != "no_media"}
        msg = db.update_chat_message(message_id, text_versions_json=wordings.versions_json(items, shown))
    if not msg:
        raise HTTPException(404, "Message not found")
    return shown_message(msg)
