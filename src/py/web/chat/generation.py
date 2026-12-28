"""Building the model request and running generation.

Covers the chat-title helper, conversation and history shaping, picture tags, moderation handling, and
the image and video submit primitives shared by turns and media retries.
"""

import json
import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path

from web import characters, providers
from web.chat import context_fit
from web.chat.catalogue import auto_ratio, model_info
from web.chat.constants import CHAT_PREVIEW_SIZE, IMAGE_EXTS, TITLE_SECONDS
from web.chat.errors import EmptyPromptError
from web.chat.helpers import branch_to, conversation_dir, effective_ids
from web.chat.tools import AUDIO_TOOL_RESULT, IMAGE_TOOL_RESULT, TITLE_PROMPT, VIDEO_TOOL_RESULT
from web.core import request_log
from web.core.metadata import MediaFields, MediaItem, get_db
from web.core.metadata.models import Character, ChatMessage
from web.jsonutil import as_list, as_object, as_objects
from web.media import scrub, thumbs
from web.providers import ImageRequest, StreamOptions, VideoRequest, openrouter, pollo, stream_chat
from web.types import JsonValue, VideoJob
from web.uploads.files import file_to_data_url, is_blank_image

DIRECT_MODES = ("image", "video", "audio")  # the composer modes that make media without the chat model
_MAX_TITLE_LINE = 80  # a model reply longer than this is not a title
IMAGE_MODEL_CONTEXT = 32_000  # tokens of chat a conversational image model gets when its window isn't listed

# Chat APIs don't accept images inside assistant messages, so images the
# model generated ride along with the next user message, after this label
CARRIED_LABEL: dict[str, JsonValue] = {
    "type": "text",
    "text": "[The images from the previous reply, attached so you can see them]",
}


def picture_tag(item_id: str) -> str:
    """How a picture is named to the chat model: it passes the id in `references` to use the picture."""
    return f"[picture id: {item_id}]"


# Reasoning models wrap their thinking in these; it is never part of the answer.
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _ask(model: str, prompt: str | list[JsonValue], max_seconds: float) -> tuple[str, float]:
    """One short, non-streamed-to-the-UI completion: (the whole reply, its cost in USD).

    For the asides a turn makes on its own — naming a chat, rewriting
    a prompt — not for the chat itself, which streams (see Turn._stream_round). `prompt` is text, or text and
    pictures as message parts.
    """
    text, cost = "", 0.0
    messages: list[dict[str, JsonValue]] = [{"role": "user", "content": prompt}]
    for chunk in stream_chat(model, messages, StreamOptions(max_seconds=max_seconds)):
        usage = chunk.get("usage")
        chunk_cost = usage.get("cost") if usage else None
        if isinstance(chunk_cost, int | float | str) and not isinstance(chunk_cost, bool):
            cost += float(chunk_cost)
        for choice in chunk.get("choices") or []:
            content = (choice.get("delta") or {}).get("content")
            text += content if isinstance(content, str) else ""
    return text, cost


def generate_title(model: str, prompt: str) -> tuple[str | None, float]:
    """(a short title for a chat starting with `prompt`, its cost in USD)."""
    text, cost = _ask(model, TITLE_PROMPT.format(prompt=prompt[:2000]), TITLE_SECONDS)
    return clean_title(text), cost


ENHANCE_SECONDS = 45
ENHANCE_PROMPT = (
    "Rewrite the user's {kind} prompt into a richer, more specific one for an {kind} generation model: "
    "keep their intent, subjects and any style they named, and add concrete detail about composition, "
    "lighting, setting and mood. Tags like [@image1] or [@c2] stand for attached pictures and characters: keep each "
    "exactly as written. Reply with ONLY the improved prompt - no preamble, quotes or notes.\n\n"
    "Prompt: {prompt}"
)


def enhance_prompt(model: str, prompt: str, kind: str) -> tuple[str, float]:
    """Rewrite a media prompt and return its cost.

    Returns:
        The rewritten prompt and its cost in USD.

    Raises:
        ValueError: If the model returns no usable prompt.
    """
    text, cost = _ask(model, ENHANCE_PROMPT.format(kind=kind, prompt=prompt[:4000]), ENHANCE_SECONDS)
    text = _THINK.sub("", text).strip().strip("\"'`").strip()
    if not text:
        raise EmptyPromptError
    return text, cost


DESCRIBE_SECONDS = 60
_STORY_CHARS = 24_000  # the end of the story the describer reads (about 6k tokens)
DESCRIBE_PROMPT = (
    "Write the appearance description of a character called {name} for an AI picture and video app. It is used "
    "in every scene they appear in, so it must hold in all of them.\n\n"
    "Describe only what stays the same: face, hair, eyes, skin, build, apparent age, art style, and anything the "
    "story says they always have (a scar, a locket, a uniform they always wear). Leave out what they wear or carry "
    "in one scene, their pose, expression, the background and what they are doing: those belong to each scene.\n\n"
    "Use the story for what the pictures can't show and the pictures for how they look. Reply with ONLY the "
    "description: one to three sentences of comma-separated detail, without their name or any preamble.\n\n"
    "The story so far:\n{story}"
)


def story_text(conv_id: str) -> str:
    """The end of a chat's story as plain text (the shown branch, words only)."""
    db = get_db()
    shown = branch_to(db.get_chat_messages(conv_id), db.get_chat_leaf_id(conv_id))
    lines = [f"{'User' if m.role == 'user' else 'Story'}: {m.content.strip()}" for m in shown if m.content.strip()]
    return "\n\n".join(lines)[-_STORY_CHARS:]


def describe_character(model: str, name: str, story: str, pictures: list[str]) -> tuple[str, float]:
    """A lasting-looks description of a character from the story and their pictures (data URLs), and its cost.

    Raises:
        EmptyPromptError: If the model returns no description.
    """
    text = DESCRIBE_PROMPT.format(name=name or "this character", story=story or "(none yet)")
    parts: list[JsonValue] = [{"type": "text", "text": text}]
    parts += [{"type": "image_url", "image_url": {"url": url}} for url in pictures]
    reply, cost = _ask(model, parts if pictures else text, DESCRIBE_SECONDS)
    reply = _THINK.sub("", reply).strip().strip("\"'`").strip()
    if not reply:
        raise EmptyPromptError
    return reply, cost


def clean_title(text: str) -> str | None:
    """Normalize a model reply into a short chat title.

    Return None if no usable title remains after cleanup.
    """
    text = _THINK.sub("", text)
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    line = re.sub(r"^(?:\*\*)?title(?:\*\*)?\s*:\s*", "", line, flags=re.IGNORECASE)
    # Model-generated titles may wrap text in curly quotes; remove them too.
    line = line.strip(" \t\"'`*#_\u201c\u201d\u2018\u2019").rstrip(".").strip()
    if not line or len(line) > _MAX_TITLE_LINE:
        return None
    return line


def character_picture_id(char: Character, n: int) -> str:
    """The id the chat model knows a character's nth picture by (from 1)."""
    return f"c{char.id}-{n}"


def character_pictures(char: Character) -> list[tuple[str, str]]:
    """A character's pictures that exist: (the id the chat model knows it by, its reference)."""
    return [
        (character_picture_id(char, n), characters.image_ref(char.id, f))
        for n, f in enumerate(char.images, 1)
        if (characters.char_dir(char.id) / f).is_file()
    ]


def characters_parts(
    attached: list[Character], *, vision: bool, max_images: int | None = None
) -> list[dict[str, JsonValue]]:
    """What the chat model is told about the attached characters: who they are, and their tagged pictures.

    The first `max_images` pictures go as pixels; any more are named by their tag alone.
    """
    if not attached:
        return []
    parts: list[dict[str, JsonValue]] = [
        {"type": "text", "text": "Characters in this chat:\n" + characters.cast_list(attached)}
    ]
    shown = 0
    for char in attached:
        for pid, ref in character_pictures(char):
            parts.append({"type": "text", "text": f"{picture_tag(pid)} {char.name}"})
            path = characters.ref_path(ref)
            if vision and path and (max_images is None or shown < max_images):
                shown += 1
                picture = thumbs.make_thumb(path, CHAT_PREVIEW_SIZE) or path
                parts.append({"type": "image_url", "image_url": {"url": file_to_data_url(picture)}})
    return parts


def _ref_file(conv_id: str, ref: str) -> Path:
    """A reference image's file: a character image ("char:…") or a file in the chat."""
    return characters.ref_path(ref) or conversation_dir(conv_id) / ref


@dataclass(frozen=True)
class Window:
    """How much of a chat a model takes: tokens of it, and pictures (None: no set number)."""

    context_length: int | None = None
    max_images: int | None = None


def conversation(
    conv_id: str,
    history: list[ChatMessage],
    *,
    vision: bool,
    window: Window | None = None,
    as_tool_calls: bool = False,
) -> list[dict[str, JsonValue]]:
    """Convert chat history into OpenRouter messages.

    The newest messages that fit `context_length` go (see `context_fit`), every image in them as a picture
    where it appears, so the request only grows at its end and providers can cache the rest. A model that takes
    only `window.max_images` pictures gets the newest as pixels; the older ones stay in as their tag alone.
    Shared by the chat model and conversational image models.

    `as_tool_calls` (only when tools are offered — providers reject tool
    calls otherwise) records generated media as the tool calls and results
    that produced it; without it, media is summarised in bracketed notes.
    """
    window = window or Window()
    history = context_fit.fit(history, window.context_length, vision=vision)
    pixels = _pixels_for(conversation_dir(conv_id), _image_keys(history, window.max_images) if vision else set())
    messages: list[dict[str, JsonValue]] = []
    carried: list[dict[str, JsonValue]] = []
    for msg in history:
        if msg.role == "user":
            parts: list[dict[str, JsonValue]] = ([CARRIED_LABEL, *carried] if carried else []) + _user_parts(
                msg, pixels
            )
            carried = []
            if parts:
                messages.append({"role": "user", "content": parts})
        elif msg.role == "assistant":
            carried += [
                p
                for i in msg.shown_media
                if i.get("kind") == "image"
                for p in _tagged(i, pixels(i)) or (_not_shown(i) if vision else [])
            ]
            messages += _assistant_messages(msg, as_tool_calls=as_tool_calls)
    if carried:  # history ended on an assistant message
        messages.append({"role": "user", "content": [CARRIED_LABEL, *carried]})
    return messages


def _image_key(item: MediaItem) -> str | None:
    """What names one picture in a request: its id (the same file can be two pictures)."""
    return item.get("id") or item.get("file")


def _image_keys(history: list[ChatMessage], limit: int | None) -> set[str | None]:
    """The finished images in the history, uploaded or generated, that go over as pictures: the newest `limit`."""
    keys = [
        _image_key(item)
        for msg in history
        for item in msg.shown_media
        if item.get("kind") == "image" and item.get("file") and item.get("status") == "done"
    ]
    return set(keys if limit is None else keys[max(len(keys) - limit, 0) :])


def _pixels_for(conv_dir: Path, keys: set[str | None]) -> Callable[[MediaItem], dict[str, JsonValue] | None]:
    """A function giving an image item's pixels as a message part (None if it doesn't go as pixels)."""

    def pixels(item: MediaItem) -> dict[str, JsonValue] | None:
        f = item.get("file")
        if not (f and _image_key(item) in keys and (conv_dir / f).is_file()):
            return None
        # The chat's preview size: fewer tokens, and the same bytes every time, so it stays cacheable
        picture = thumbs.make_thumb(conv_dir / f, CHAT_PREVIEW_SIZE) or conv_dir / f
        return {"type": "image_url", "image_url": {"url": file_to_data_url(picture)}}

    return pixels


def _not_shown(item: MediaItem) -> list[dict[str, JsonValue]]:
    """A finished picture that isn't sent as pixels: its tag, so it can still be named."""
    if item.get("status") != "done":
        return []
    return [{"type": "text", "text": f"{picture_tag(item['id'])} [picture not shown]"}]


def _tagged(item: MediaItem, picture: dict[str, JsonValue] | None) -> list[dict[str, JsonValue]]:
    """A picture's pixels with its tag in front (nothing when it doesn't go as pixels)."""
    return [{"type": "text", "text": picture_tag(item["id"])}, picture] if picture else []


def _user_parts(
    msg: ChatMessage, pixels: Callable[[MediaItem], dict[str, JsonValue] | None]
) -> list[dict[str, JsonValue]]:
    parts: list[dict[str, JsonValue]] = [{"type": "text", "text": msg.content}] if msg.content else []
    for item in msg.media:
        parts += _tagged(item, pixels(item)) or [{"type": "text", "text": _unseen(item)}]
    return parts


def _unseen(item: MediaItem) -> str:
    """An attachment that doesn't go as pixels, said in words (a picture keeps its tag, so it can still be named)."""
    if item.get("kind") == "image":
        return f"{picture_tag(item['id'])} [user attached an image]"
    return f"[user attached a {item.get('kind') or 'file'}]"


def _assistant_messages(msg: ChatMessage, *, as_tool_calls: bool) -> list[dict[str, JsonValue]]:
    """A reply as messages: the tool calls it really made, or (older replies) ones rebuilt from its media, or notes.

    Media made straight from the user's message (Image / Video / Audio mode) is a note, never a call the model
    didn't make. Media set aside by a redo that made none leaves only the words.
    """
    if msg.media_set_aside:
        return [{"role": "assistant", "content": msg.content}] if msg.content else []
    called = [i for i in msg.media if i.get("call")]
    if as_tool_calls and called:
        return _replayed_versions(msg, called)
    if as_tool_calls and msg.transcript:
        return _replayed(msg)
    generated = [i for i in msg.media if i.get("source") == "generated" and i.get("prompt")]
    if as_tool_calls and generated and msg.mode not in DIRECT_MODES:
        # Record what actually happened: the model's tool calls and the
        # results it got back — not text it could imitate
        return [
            {
                "role": "assistant",
                "content": msg.content or None,
                "tool_calls": [_history_tool_call(i) for i in generated],
            },
            *(
                {"role": "tool", "tool_call_id": f"call_{i['id']}", "content": json.dumps(_history_tool_result(i))}
                for i in generated
            ),
        ]
    notes = (_direct_note(item) if msg.mode in DIRECT_MODES else _media_note(item) for item in msg.media)
    text = "\n\n".join(filter(None, [msg.content or "", "\n".join(notes)]))
    return [{"role": "assistant", "content": text}] if text else []


def _replayed_versions(msg: ChatMessage, called: list[MediaItem]) -> list[dict[str, JsonValue]]:
    """The reply as the calls behind the versions showing now, each with what it got back, and its words.

    Whichever version of each card is showing is the one the model hears about, as it was asked for.
    """
    calls: list[JsonValue] = []
    results: list[dict[str, JsonValue]] = []
    for item in called:
        call = item.get("call") or {}
        call_id = f"m{msg.id}_{item['id']}"
        calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {"name": call.get("name"), "arguments": call.get("arguments")},
            }
        )
        results.append({"role": "tool", "tool_call_id": call_id, "content": item.get("call_result") or "{}"})
    return [{"role": "assistant", "content": msg.content or None, "tool_calls": calls}, *results]


def _replayed(msg: ChatMessage) -> list[dict[str, JsonValue]]:
    """The reply's tool rounds as they were sent, its words (the wording shown now) with the first.

    Call ids get the message's id in front, so two replies' calls never share one.
    """
    out: list[dict[str, JsonValue]] = []
    for n, round_ in enumerate(msg.transcript):
        calls = [{**c, "id": f"m{msg.id}_{c.get('id')}"} for c in as_objects(round_.get("tool_calls"))]
        results = as_list(round_.get("results"))
        out.append({"role": "assistant", "content": (msg.content or None) if n == 0 else None, "tool_calls": calls})
        out += [
            {"role": "tool", "tool_call_id": c["id"], "content": r if isinstance(r, str) else json.dumps(r)}
            for c, r in zip(calls, results, strict=False)
        ]
    if not out and msg.content:
        out.append({"role": "assistant", "content": msg.content})
    return out


def _direct_note(item: MediaItem) -> str:
    kind = item.get("kind") or "file"
    return f"[{kind} made by the {kind} model straight from the user's message: {item.get('prompt') or ''}]"


def _tool_call_turn(conv_id: str, reply_text: str, prompt: str, refs: list[str]) -> list[dict[str, JsonValue]]:
    """The assistant's reply and a user turn (prompt + reference images) for a tool call."""
    messages: list[dict[str, JsonValue]] = []
    if reply_text.strip():
        messages.append({"role": "assistant", "content": reply_text.strip()})
    parts: list[dict[str, JsonValue]] = [{"type": "text", "text": prompt}]
    for path in (_ref_file(conv_id, f) for f in refs):
        if path.is_file():
            image_url: dict[str, JsonValue] = {"url": file_to_data_url(path)}
            parts.append({"type": "image_url", "image_url": image_url})
    messages.append({"role": "user", "content": parts})
    return messages


@dataclass(frozen=True)
class ImageAsk:
    """What is asked of an image model: the reply so far, the prompt (None in Image mode) and the references."""

    reply_text: str
    prompt: str | None
    refs: list[str]


def image_context(
    conv_id: str,
    history: list[ChatMessage],
    ask: ImageAsk,
    instructions: str | None = None,
    *,
    image_model: str | None,
) -> list[dict[str, JsonValue]]:
    """Build the conversation context sent to an image model.

    For tool calls, append the chat reply, the prompt and the references the chat model chose.
    In Image mode (`ask.prompt` is None), the user's message is already last.
    """
    reply_text, prompt, refs = ask.reply_text, ask.prompt, ask.refs
    info = model_info("image", image_model) or {}
    window = info.get("context_length") or IMAGE_MODEL_CONTEXT
    messages = conversation(conv_id, history, vision=True, window=Window(window))
    if instructions:
        messages.insert(0, {"role": "system", "content": instructions})
    if prompt is not None:
        messages.extend(_tool_call_turn(conv_id, reply_text, prompt, refs))
    return messages


def conversation_instructions(conv_id: str) -> str | None:
    """Return the chat's active instructions as text for the model.

    Group snippets precede individual snippets; each is included once.
    Return None when no attached instruction has content.
    """
    db = get_db()
    conv = db.get_conversation(conv_id)
    if not conv:
        return None
    # Paused snippets/groups stay attached but are left out of what's sent
    paused = conv.paused_instructions
    paused_groups, paused_snippets = set(paused["instruction_group"]), set(paused["instruction"])
    snippet_ids: list[int] = []
    for gid in effective_ids(conv, "instruction_group"):
        if gid in paused_groups:
            continue
        group = db.get_instruction_group(gid)
        if group:
            snippet_ids += group.snippet_ids
    snippet_ids += [sid for sid in effective_ids(conv, "instruction") if sid not in paused_snippets]
    snippet_ids = list(dict.fromkeys(snippet_ids))  # a snippet in several groups is sent once
    parts = [s.content.strip() for s in db.get_instructions(snippet_ids) if s.content.strip()]
    return "\n\n".join(parts) or None


def is_conversational(image_model: str | None) -> bool:
    """Return whether the selected image model accepts conversation context."""
    info = model_info("image", image_model)
    return bool(info and info.get("conversational"))


def dedupe(files: list[str]) -> list[str]:
    """Remove duplicate filenames while preserving their original order."""
    return list(dict.fromkeys(files))


def _history_tool_call(item: MediaItem) -> dict[str, JsonValue]:
    params = item.get("params") or {}
    args: dict[str, JsonValue] = {"prompt": item.get("prompt") or ""}
    if params.get("aspect_ratio"):
        args["aspect_ratio"] = params["aspect_ratio"]
    return {
        "id": f"call_{item['id']}",
        "type": "function",
        "function": {
            "name": f"generate_{item.get('kind', 'video')}",
            "arguments": json.dumps(args),
        },
    }


_TOOL_RESULTS = {"image": IMAGE_TOOL_RESULT, "audio": AUDIO_TOOL_RESULT}


def _history_tool_result(item: MediaItem) -> dict[str, JsonValue]:
    if item.get("status") == "error":
        return {"ok": False, "error": item.get("error") or "failed"}
    kind = item.get("kind") or "video"
    result: dict[str, JsonValue] = {"ok": True, "result": _TOOL_RESULTS.get(kind, VIDEO_TOOL_RESULT)}
    refs = (item.get("params") or {}).get("refs")
    if kind == "image" and isinstance(refs, list):
        result["reference_images"] = len(refs)
    return result


def _media_note(item: MediaItem) -> str:
    kind = item.get("kind") or "file"
    if item.get("source") == "upload":
        return f"[user attached a {kind}]"
    states = {"done": f"generated {kind}", "pending": f"{kind} rendering", "error": f"{kind} failed"}
    state = states.get(item.get("status") or "done", f"generated {kind}")
    return f"[{state}: {item.get('prompt') or ''}]"


MODERATION = re.compile(
    r"moderat|flagged|content[ _-]?polic|safety|nsfw|sexual|prohibited|violat|inappropriate|"
    r"sensitive content|not allowed|blocked",
    re.IGNORECASE,
)


def is_moderation_error(e: openrouter.OpenRouterError) -> bool:
    """Identify provider errors that represent a content moderation refusal.

    OpenRouter moderation returns 403. Pollo uses 403 for disabled models, so
    its error message must match the moderation terms instead.
    """
    if isinstance(e, pollo.PolloError):
        return bool(MODERATION.search(str(e)))
    return e.status == HTTPStatus.FORBIDDEN or bool(MODERATION.search(str(e)))


def failure_fields(e: openrouter.OpenRouterError) -> MediaFields:
    """A failed media item's fields.

    Called right after the generation call,
    on its thread: what it sent and got back comes from the error, or — when
    the call itself worked but the result didn't (a Pollo task that failed, a
    black image) — from the request log.
    """
    entry = request_log.entry_of(e) or request_log.take_last()
    return {"status": "error", "error": str(e), "moderated": is_moderation_error(e), **exchange_fields(entry)}


def exchange_fields(entry: Mapping[str, JsonValue] | None) -> MediaFields:
    """A request-log entry as media item fields.

    The body sent to the provider and what it answered, for the UI's "Request" view.
    """
    if not entry:
        return {}
    request, response = entry.get("request"), entry.get("response")
    return {
        "request": as_object(request) if isinstance(request, Mapping) else None,
        "response": as_object(response) if isinstance(response, Mapping) else None,
    }


def take_log(result: dict[str, JsonValue]) -> tuple[dict[str, JsonValue], MediaFields]:
    """(a generation's settings/job, minus its request-log entry; that entry as media item fields)."""
    result = dict(result)
    entry = result.pop("log", None)
    return result, exchange_fields(entry if isinstance(entry, Mapping) else None)


BLACK_IMAGE_ERROR = (
    "Blocked by the model's content filter: it sent back a black image. "
    "Try again, soften the prompt, or pick another model (🔒 private or 🔞 uncensored ones "
    "don't filter like this)"
)


# Saved file names, cost (USD), credits, and the parameters actually sent
type ImageResult = tuple[list[str], float | None, float | None, dict[str, JsonValue]]


def run_image_generation(
    conv_id: str,
    model: str,
    prompt: str,
    params: dict[str, JsonValue],
    context: list[dict[str, JsonValue]] | None = None,
) -> ImageResult:
    """Generate images and return saved files, cost, credits, and sent parameters.

    Conversational models receive `context`; other providers receive the prompt
    and any reference images.
    """
    conv_dir = conversation_dir(conv_id)
    ref_values = params.get("refs")
    ref_names = [ref for ref in ref_values if isinstance(ref, str)] if isinstance(ref_values, list) else []
    refs = [path for path in (_ref_file(conv_id, ref) for ref in ref_names) if path.is_file()]
    request_log.forget_last()
    # An unset ratio ("Ratio: auto") becomes the model's own auto value when it
    # has one, so it stays automatic instead of falling back to 16:9.
    ratio = params.get("aspect_ratio")
    aspect_ratio = ratio if isinstance(ratio, str) else auto_ratio("image", model)
    resolution = params.get("resolution")
    camera = params.get("camera")
    request = ImageRequest(
        model,
        prompt,
        aspect_ratio=aspect_ratio,
        resolution=resolution if isinstance(resolution, str) else None,
        ref_paths=refs,
        context=context,
        session_id=conv_id,
        camera=dict(camera) if isinstance(camera, Mapping) else None,
        seed=_int_param(params, "seed"),
        quality=_text_param(params, "quality"),
        mode=_text_param(params, "mode"),
    )
    images, cost, credit_cost, sent = providers.generate_image(request)
    kept = [(data, media_type) for data, media_type in images if not is_blank_image(data)]
    if images and not kept:
        raise openrouter.OpenRouterError(BLACK_IMAGE_ERROR)
    names: list[str] = []
    for data, media_type in kept:
        name = f"img_{uuid.uuid4().hex[:12]}{IMAGE_EXTS.get(media_type, '.png')}"
        (conv_dir / name).write_bytes(scrub.clean_bytes(data))
        names.append(name)
    return names, cost, credit_cost, {**sent, "log": request_log.take_last()}


def submit_video_generation(conv_id: str, model: str, prompt: str, params: dict[str, JsonValue]) -> VideoJob:
    """Start a video job on the model's provider.

    Returns the job plus
    "log": what was sent and answered (from the request log).
    """
    request_log.forget_last()
    return {**_submit_video(conv_id, model, prompt, params), "log": request_log.take_last()}


def _text_param(params: Mapping[str, JsonValue], key: str) -> str | None:
    """A parameter's non-empty string value, else None."""
    value = params.get(key)
    return value if isinstance(value, str) and value else None


def _int_param(params: Mapping[str, JsonValue], key: str) -> int | None:
    """A parameter's whole-number value, else None."""
    value = params.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _submit_video(conv_id: str, model: str, prompt: str, params: dict[str, JsonValue]) -> VideoJob:
    first_frame = _text_param(params, "first_frame")
    frame = _ref_file(conv_id, first_frame) if first_frame else None
    # An unset ratio uses the model's own auto value when it has one (matching
    # the image path); animating an image still derives the ratio from the frame.
    aspect_ratio = _text_param(params, "aspect_ratio") or (None if frame else auto_ratio("video", model))
    conv_dir = conversation_dir(conv_id)
    duration = params.get("duration")
    generate_audio = params.get("generate_audio")
    last_frame = _text_param(params, "last_frame")
    source_video = _text_param(params, "source_video")
    source_audio = _text_param(params, "source_audio")
    ref_values = params.get("refs")
    refs = [ref for ref in ref_values if isinstance(ref, str)] if isinstance(ref_values, list) else []
    item_values = params.get("ref_items")
    items = [item for item in item_values if isinstance(item, Mapping)] if isinstance(item_values, list) else []
    request = VideoRequest(
        model,
        prompt,
        duration=duration if isinstance(duration, int) and not isinstance(duration, bool) else None,
        aspect_ratio=aspect_ratio,
        resolution=_text_param(params, "resolution"),
        generate_audio=generate_audio if isinstance(generate_audio, bool) else None,
        first_frame=frame,
        last_frame=_ref_file(conv_id, last_frame) if last_frame else None,
        source_video=conv_dir / source_video if source_video else None,
        source_audio=conv_dir / source_audio if source_audio else None,
        mode=_text_param(params, "mode"),
        seed=_int_param(params, "seed"),
        refs=[_ref_file(conv_id, r) for r in refs],
        # Reference-to-video: named image/video/audio refs the prompt mentions
        # as [@name] (resolve each file to a path; keep its name and type).
        ref_items=[
            {"path": _ref_file(conv_id, str(r.get("file") or "")), "name": r.get("name"), "type": r.get("type")}
            for r in items
        ],
        session_id=conv_id,
    )
    return providers.submit_video(request)
