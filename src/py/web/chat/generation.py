"""Building the model request and running generation.

Covers the chat-title helper, conversation and history shaping, reference planning, moderation handling, and
the image and video submit primitives shared by turns and media retries.
"""

import json
import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path

from fastapi import HTTPException

from web import characters, providers
from web.chat import context_fit
from web.chat.catalogue import auto_ratio, model_info
from web.chat.constants import CHAT_PREVIEW_SIZE, IMAGE_EXTS, TITLE_SECONDS
from web.chat.errors import EmptyPromptError
from web.chat.helpers import branch_to, conversation_dir, effective_ids
from web.chat.models import RefChoices
from web.chat.tools import AUDIO_TOOL_RESULT, IMAGE_TOOL_RESULT, TITLE_PROMPT, VIDEO_TOOL_RESULT
from web.core import request_log
from web.core.metadata import get_db
from web.core.metadata.models import Character, ChatMessage
from web.jsonutil import as_list, as_object, as_objects
from web.media import thumbs
from web.media.digest import file_digest
from web.media.paths import chat_file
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
    "lighting, setting and mood. Reply with ONLY the improved prompt - no preamble, quotes or notes.\n\n"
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


def characters_note(attached: list[Character]) -> str:
    """What the chat model is told about the attached characters ('' when there are none)."""
    if not attached:
        return ""
    return "Characters in this chat:\n" + characters.cast_list(attached)


@dataclass(frozen=True)
class RefLimits:
    """Which reference images go with a generation, and how many.

    `after` is how many of the leading chat images are attachments and so go first (None = no such lead);
    `max_refs` is what the model takes at most (None = unknown); `choices` are the user's switches from the
    composer.
    """

    after: int | None = None
    max_refs: int | None = None
    choices: RefChoices | None = None
    # A ref's content key: refs with the same key are the same picture and only the first goes (None = by name)
    key: Callable[[str], str] | None = None


def plan_refs(chat_refs: list[str], chars: list[Character], limits: RefLimits) -> tuple[list[str], list[str]]:
    """The reference images to send, and those left out because the model takes fewer (`limits.max_refs`).

    They're sent in priority order, so the model's maximum keeps the important ones: the first `after` chat
    images (attachments), the ones the user switched on in the composer, each character's main image, the other
    chat images (the recent ones), then the characters' other images. Images the user switched off never go.
    """
    after, max_refs, choices = limits.after, limits.max_refs, limits.choices
    key: Callable[[str], str] = limits.key or str
    on: list[str] = choices.on if choices else []
    # Switching one off switches off every copy of the same picture
    off_keys: set[str] = {key(r) for r in choices.off} if choices else set()
    off = {r for r in [*chat_refs, *characters.reference_refs(chars)] if key(r) in off_keys}
    kept = [r for r in dedupe(chat_refs) if r not in off]
    lead = kept if after is None else [r for r in dedupe(chat_refs[:after]) if r not in off]
    split = min(len(lead), len(kept))
    every = characters.reference_refs(chars, skip=off)
    mains = characters.reference_refs(chars, per_character=1, skip=off)
    candidates = set(kept) | set(every)
    ordered = dedupe_by(kept[:split] + [r for r in on if r in candidates] + mains + kept[split:] + every, key)
    if max_refs is None:
        return ordered, []
    return ordered[:max_refs], ordered[max_refs:]


def param_characters(params: Mapping[str, JsonValue]) -> list[Character]:
    """The characters a media item was made with (deleted ones drop out)."""
    ids = as_list(params.get("characters"))
    wanted = [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]
    if not ids or len(wanted) != len(ids):  # anything but whole-number ids means the params are not ours
        return []
    return characters.load(wanted, get_db())


def ref_key(conv_id: str) -> Callable[[str], str]:
    """A reference's content key: one picture has one key, in a chat or in a character."""

    def key(ref: str) -> str:
        try:
            path = characters.ref_path(ref) or chat_file(conv_id, ref)
        except HTTPException:  # not a file name: it stands for itself
            return ref
        return file_digest(path) or ref

    return key


def _ref_file(conv_id: str, ref: str) -> Path:
    """A reference image's file: a character image ("char:…") or a file in the chat."""
    return characters.ref_path(ref) or conversation_dir(conv_id) / ref


def conversation(
    conv_id: str,
    history: list[ChatMessage],
    *,
    vision: bool,
    context_length: int | None = None,
    as_tool_calls: bool = False,
) -> list[dict[str, JsonValue]]:
    """Convert chat history into OpenRouter messages.

    The newest messages that fit `context_length` go (see `context_fit`), every image in them as a picture
    where it appears, so the request only grows at its end and providers can cache the rest.
    Shared by the chat model and conversational image models.

    `as_tool_calls` (only when tools are offered — providers reject tool
    calls otherwise) records generated media as the tool calls and results
    that produced it; without it, media is summarised in bracketed notes.
    """
    history = context_fit.fit(history, context_length, vision=vision)
    pixels = _pixels_for(conversation_dir(conv_id), _image_files(history) if vision else set())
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
            carried += [p for p in (pixels(i) for i in msg.media if i["kind"] == "image") if p]
            messages += _assistant_messages(msg, as_tool_calls=as_tool_calls)
    if carried:  # history ended on an assistant message
        messages.append({"role": "user", "content": [CARRIED_LABEL, *carried]})
    return messages


def _image_files(history: list[ChatMessage]) -> set[str]:
    """Every finished image in the history, uploaded or generated: they go over as pictures."""
    return {
        file
        for msg in history
        for item in msg.media
        if item.get("kind") == "image"
        and isinstance((file := item.get("file")), str)
        and item.get("status", "done") == "done"
    }


def _pixels_for(conv_dir: Path, files: set[str]) -> Callable[[dict[str, JsonValue]], dict[str, JsonValue] | None]:
    """A function giving an image item's pixels as a message part (None if it doesn't go as pixels)."""

    def pixels(item: dict[str, JsonValue]) -> dict[str, JsonValue] | None:
        f = item.get("file")
        if not (isinstance(f, str) and f in files and (conv_dir / f).is_file()):
            return None
        # The chat's preview size: fewer tokens, and the same bytes every time, so it stays cacheable
        picture = thumbs.make_thumb(conv_dir / f, CHAT_PREVIEW_SIZE) or conv_dir / f
        return {"type": "image_url", "image_url": {"url": file_to_data_url(picture)}}

    return pixels


def _user_parts(
    msg: ChatMessage, pixels: Callable[[dict[str, JsonValue]], dict[str, JsonValue] | None]
) -> list[dict[str, JsonValue]]:
    parts: list[dict[str, JsonValue]] = [{"type": "text", "text": msg.content}] if msg.content else []
    return parts + [pixels(item) or {"type": "text", "text": "[user attached an image]"} for item in msg.media]


def _assistant_messages(msg: ChatMessage, *, as_tool_calls: bool) -> list[dict[str, JsonValue]]:
    """A reply as messages: the tool calls it really made, or (older replies) ones rebuilt from its media, or notes.

    Media made straight from the user's message (Image / Video / Audio mode) is a note, never a call the model
    didn't make.
    """
    called = [i for i in msg.media if isinstance(i.get("call"), dict)]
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


def _replayed_versions(msg: ChatMessage, called: list[dict[str, JsonValue]]) -> list[dict[str, JsonValue]]:
    """The reply as the calls behind the versions showing now, each with what it got back, and its words.

    Whichever version of each card is showing is the one the model hears about, as it was asked for.
    """
    calls: list[JsonValue] = []
    results: list[dict[str, JsonValue]] = []
    for item in called:
        call = as_object(item.get("call"))
        call_id = f"m{msg.id}_{item.get('id')}"
        calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {"name": call.get("name"), "arguments": call.get("arguments")},
            }
        )
        result = item.get("call_result")
        results.append(
            {"role": "tool", "tool_call_id": call_id, "content": result if isinstance(result, str) else "{}"}
        )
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


def _direct_note(item: dict[str, JsonValue]) -> str:
    kind = item.get("kind")
    kind = kind if isinstance(kind, str) else "file"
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


def _attach_character_images(messages: list[dict[str, JsonValue]], conv_id: str, refs: list[str]) -> None:
    """Image mode: the user's message is last; their characters' images go with it."""
    paths = [_ref_file(conv_id, f) for f in refs if f.startswith(characters.REF_PREFIX)]
    if not paths or not messages or messages[-1]["role"] != "user":
        return
    content = messages[-1]["content"]
    if isinstance(content, list):
        extra = [{"type": "image_url", "image_url": {"url": file_to_data_url(p)}} for p in paths if p.is_file()]
        messages[-1] = {**messages[-1], "content": [*content, *extra]}


@dataclass(frozen=True)
class ImageAsk:
    """What is asked of an image model: the reply so far, the prompt (None in Image mode), references, characters."""

    reply_text: str
    prompt: str | None
    refs: list[str]
    chars: list[Character] = field(default_factory=list)


def image_context(
    conv_id: str,
    history: list[ChatMessage],
    ask: ImageAsk,
    instructions: str | None = None,
    *,
    image_model: str | None,
) -> list[dict[str, JsonValue]]:
    """Build the conversation context sent to an image model.

    For tool calls, append the chat reply, prompt, and requested references.
    In Image mode (`ask.prompt` is None), the user's message is already last.
    """
    reply_text, prompt, refs, chars = ask.reply_text, ask.prompt, ask.refs, ask.chars
    info = model_info("image", image_model) or {}
    window = info.get("context_length") or IMAGE_MODEL_CONTEXT
    messages = conversation(conv_id, history, vision=True, context_length=window)
    if instructions:
        messages.insert(0, {"role": "system", "content": instructions})
    if prompt is not None:
        messages.extend(_tool_call_turn(conv_id, reply_text, prompt, refs))
    elif chars:
        _attach_character_images(messages, conv_id, refs)
    # Who the photos show, and only the characters whose photos don't go, with the newest message: the start
    # stays cacheable
    shown = [r for r in refs if _ref_file(conv_id, r).is_file()]  # numbered as they're attached
    labels = characters.photo_labels(chars, shown) if prompt is not None else ""
    block = "\n\n".join(b for b in (labels, characters.describe(characters.without_photos(chars, refs))) if b)
    last = messages[-1] if messages else None
    content = last.get("content") if last and last.get("role") == "user" else None
    if block and isinstance(content, list):
        messages[-1] = {**messages[-1], "content": [*content, {"type": "text", "text": block}]}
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


def dedupe_by(refs: list[str], key: Callable[[str], str]) -> list[str]:
    """Keep the first of each picture: refs with the same `key` (content) are one."""
    seen: set[str] = set()
    out: list[str] = []
    for ref in refs:
        k = key(ref)
        if k not in seen:
            seen.add(k)
            out.append(ref)
    return out


def _history_tool_call(item: dict[str, JsonValue]) -> dict[str, JsonValue]:
    params = as_object(item.get("params"))
    prompt = item.get("prompt")
    args: dict[str, JsonValue] = {"prompt": prompt if isinstance(prompt, str) else ""}
    if params.get("aspect_ratio"):
        args["aspect_ratio"] = params["aspect_ratio"]
    return {
        "id": f"call_{item.get('id', '')}",
        "type": "function",
        "function": {
            "name": f"generate_{item.get('kind', 'video')}",
            "arguments": json.dumps(args),
        },
    }


_TOOL_RESULTS = {"image": IMAGE_TOOL_RESULT, "audio": AUDIO_TOOL_RESULT}


def _history_tool_result(item: dict[str, JsonValue]) -> dict[str, JsonValue]:
    if item.get("status") == "error":
        return {"ok": False, "error": item.get("error") or "failed"}
    kind = item.get("kind")
    result: dict[str, JsonValue] = {
        "ok": True,
        "result": _TOOL_RESULTS.get(kind, VIDEO_TOOL_RESULT) if isinstance(kind, str) else VIDEO_TOOL_RESULT,
    }
    params = item.get("params")
    refs = params.get("refs") if isinstance(params, Mapping) else None
    if kind == "image" and isinstance(refs, list):
        result["reference_images"] = len(refs)
    return result


def _media_note(item: dict[str, JsonValue]) -> str:
    kind = item.get("kind")
    kind = kind if isinstance(kind, str) else "file"
    if item.get("source") == "upload":
        return f"[user attached a {kind}]"
    states = {"done": f"generated {kind}", "pending": f"{kind} rendering", "error": f"{kind} failed"}
    status = item.get("status")
    state = states.get(status) if isinstance(status, str) else None
    state = state or f"generated {kind}"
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


def failure_fields(e: openrouter.OpenRouterError) -> dict[str, JsonValue]:
    """A failed media item's fields.

    Called right after the generation call,
    on its thread: what it sent and got back comes from the error, or — when
    the call itself worked but the result didn't (a Pollo task that failed, a
    black image) — from the request log.
    """
    fields: dict[str, JsonValue] = {"status": "error", "error": str(e), "moderated": is_moderation_error(e)}
    entry = request_log.entry_of(e) or request_log.take_last()
    return {**fields, **exchange_fields(entry)}


def exchange_fields(entry: Mapping[str, JsonValue] | None) -> dict[str, JsonValue]:
    """A request-log entry as media item fields.

    The body sent to the provider and what it answered, for the UI's "Request" view.
    """
    return {"request": entry.get("request"), "response": entry.get("response")} if entry else {}


def take_log(result: dict[str, JsonValue]) -> tuple[dict[str, JsonValue], dict[str, JsonValue]]:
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
type ImageResult = tuple[list[str], float | None, int | None, dict[str, JsonValue]]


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
    ref_names = [ref for ref in ref_names if _ref_file(conv_id, ref).is_file()]  # numbered as they're sent
    refs = [_ref_file(conv_id, ref) for ref in ref_names]
    if context is None:
        prompt = characters.with_characters(prompt, param_characters(params), ref_names)
    request_log.forget_last()
    # An unset ratio ("Ratio: auto") becomes the model's own auto value when it
    # has one, so it stays automatic instead of falling back to 16:9.
    ratio = params.get("aspect_ratio")
    aspect_ratio = ratio if isinstance(ratio, str) else auto_ratio("image", model)
    resolution = params.get("resolution")
    request = ImageRequest(
        model,
        prompt,
        aspect_ratio=aspect_ratio,
        resolution=resolution if isinstance(resolution, str) else None,
        ref_paths=refs,
        context=context,
        session_id=conv_id,
    )
    images, cost, credit_cost, sent = providers.generate_image(request)
    kept = [(data, media_type) for data, media_type in images if not is_blank_image(data)]
    if images and not kept:
        raise openrouter.OpenRouterError(BLACK_IMAGE_ERROR)
    names: list[str] = []
    for data, media_type in kept:
        name = f"img_{uuid.uuid4().hex[:12]}{IMAGE_EXTS.get(media_type, '.png')}"
        (conv_dir / name).write_bytes(data)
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


def _submit_video(conv_id: str, model: str, prompt: str, params: dict[str, JsonValue]) -> VideoJob:
    first_frame = _text_param(params, "first_frame")
    frame = _ref_file(conv_id, first_frame) if first_frame else None
    refs = params.get("refs")
    sent = [r for r in refs if isinstance(r, str)] if isinstance(refs, list) else []
    prompt = characters.with_characters(prompt, param_characters(params), sent)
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
