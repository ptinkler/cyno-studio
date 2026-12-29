"""A mock Venice API (``/venice/api/v1``): catalogue, chat (with tool calls), images, videos and the balance.

The model picks the behaviour:

text   mock-chat (echoes), mock-artist (asks for an image through generate_image), mock-fixer (the same, and asks
       whether to try again when shown its picture), mock-asker (asks which picture is
       meant, then draws the answer), mock-director (a video of the character Mira), mock-chat-drop (cuts the
       stream)
image  mock-image (+ its edit twin), mock-image-slow, mock-image-drop (connection cut, like the VPN's 60 s idle cut),
       mock-image-filtered (content filter), mock-image-rejected (HTTP 400 with Venice's message)
video  mock-text-to-video / mock-image-to-video (one entry), mock-reference-to-video, mock-broken-text-to-video
       (the job fails)
"""

import asyncio
import base64
import json
import re
import uuid
from collections.abc import AsyncIterator, Mapping

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from tests.mock_providers import media
from tests.mock_providers.recording import record
from tests.mock_providers.state import state
from web.jsonutil import as_list, as_object, as_str
from web.providers.venice.video_spec import BRACKET_NAMES, RefLimits, Variant, VideoModel
from web.types import JsonValue

router = APIRouter(prefix="/venice/api/v1")


class CutOnPurposeError(ConnectionAbortedError):
    """Raised mid-response so the server drops the connection, as a flaky network would."""

    def __init__(self) -> None:
        """Build the fixed message."""
        super().__init__("mock: connection cut on purpose")


def _text(value: JsonValue) -> str:
    return as_str(value) or ""


MODELS: dict[str, list[dict[str, JsonValue]]] = {
    "text": [
        {
            "id": "mock-chat",
            "model_spec": {
                "name": "Mock Chat",
                "pricing": {"input": {"usd": 0.1}, "output": {"usd": 0.2}},
                "capabilities": {"supportsVision": True},
            },
        },
        {
            "id": "mock-artist",
            "model_spec": {
                "name": "Mock Artist",
                "pricing": {"input": {"usd": 0.1}, "output": {"usd": 0.2}},
                "capabilities": {"supportsVision": True, "supportsFunctionCalling": True},
            },
        },
        {
            "id": "mock-fixer",
            "model_spec": {
                "name": "Mock Fixer",
                "pricing": {"input": {"usd": 0.1}, "output": {"usd": 0.2}},
                "capabilities": {"supportsVision": True, "supportsFunctionCalling": True},
            },
        },
        {
            "id": "mock-asker",
            "model_spec": {
                "name": "Mock Asker",
                "pricing": {"input": {"usd": 0.1}, "output": {"usd": 0.2}},
                "capabilities": {"supportsVision": True, "supportsFunctionCalling": True},
            },
        },
        {
            "id": "mock-director",
            "model_spec": {
                "name": "Mock Director",
                "pricing": {"input": {"usd": 0.1}, "output": {"usd": 0.2}},
                "capabilities": {"supportsVision": True, "supportsFunctionCalling": True},
            },
        },
        {"id": "mock-chat-drop", "model_spec": {"name": "Mock Chat (drops)", "capabilities": {}}},
    ],
    "image": [
        {
            "id": f"mock-image{suffix}",
            "model_spec": {
                "name": f"Mock Image{label}",
                "pricing": {"generation": {"usd": 0.01}},
                "constraints": {"aspectRatios": ["1:1", "16:9"], "resolutions": ["1K"]},
            },
        }
        for suffix, label in (
            ("", ""),
            ("-slow", " (slow)"),
            ("-drop", " (drops)"),
            ("-filtered", " (filtered)"),
            ("-rejected", " (rejected)"),
        )
    ],
    "inpaint": [
        {
            "id": "mock-image-edit",
            "model_spec": {
                "name": "Mock Image Edit",
                "pricing": {"inpaint": {"usd": 0.02}},
                "constraints": {"maxInputImages": 3},
            },
        }
    ],
}

# The app's Venice video models are rows in code; scripts/e2e_server.py swaps in these


def _variant(model_id: str) -> Variant:
    return Variant(model_id, ("5s", "10s"), ("720p",), ("16:9", "9:16"))


VIDEO_MODELS: tuple[VideoModel, ...] = (
    VideoModel(
        "Mock Video",
        "standard",
        text=_variant("mock-text-to-video"),
        image=_variant("mock-image-to-video"),
    ),
    VideoModel(
        "Mock Ref Video",
        "reference",
        image=_variant("mock-reference-to-video"),
        refs=RefLimits(image=10, video=2, audio=2, names=BRACKET_NAMES),
    ),
    VideoModel("Mock Broken Video", "standard", text=_variant("mock-broken-text-to-video")),
)


async def _record(request: Request) -> dict[str, JsonValue]:
    return await record(request, "venice")


def _balance_headers() -> dict[str, str]:
    return {"x-venice-balance-usd": str(state.settings.venice_usd)}


async def _cut_after(seconds: float) -> AsyncIterator[bytes]:
    """Send headers, wait, then drop the connection without a body: the client sees RemoteProtocolError."""
    await asyncio.sleep(seconds)
    raise CutOnPurposeError
    yield b""  # makes this a generator


def _dropped(seconds: float) -> StreamingResponse:
    return StreamingResponse(_cut_after(seconds), media_type="application/json")


@router.get("/models")
async def models(request: Request) -> JSONResponse:
    """The catalogue of one kind (text / image / inpaint)."""
    await _record(request)
    return JSONResponse({"data": MODELS.get(request.query_params.get("type", ""), [])}, headers=_balance_headers())


@router.get("/api_keys/rate_limits")
async def rate_limits(request: Request) -> JSONResponse:
    """The key's balances."""
    await _record(request)
    s = state.settings
    return JSONResponse(
        {"data": {"balances": {"USD": s.venice_usd, "BUNDLED_CREDITS": s.venice_credits, "DIEM": s.venice_diem}}}
    )


def _last_text(messages: list[JsonValue]) -> str:
    """The last user message's text (its text parts, when it has images too)."""
    for message in reversed(messages):
        m = as_object(message)
        if m.get("role") != "user":
            continue
        content = m.get("content")
        if isinstance(content, str):
            return content
        parts = [as_object(p) for p in as_list(content)]
        return " ".join(_text(p.get("text")) for p in parts if p.get("type") == "text")
    return ""


def _sse(chunk: Mapping[str, JsonValue]) -> bytes:
    return f"data: {json.dumps(chunk)}\n\n".encode()


def _call_chunks(
    name: str, arguments: Mapping[str, JsonValue], usage: dict[str, JsonValue]
) -> list[dict[str, JsonValue]]:
    call = {
        "index": 0,
        "id": f"call_{uuid.uuid4().hex[:8]}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }
    return [
        {"choices": [{"delta": {"tool_calls": [call]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}], "usage": usage},
    ]


def _which_picture(messages: list[JsonValue]) -> dict[str, JsonValue]:
    """A question offering the chat's first two pictures and an answer in words alone."""
    ids = list(dict.fromkeys(m[1] for m in re.finditer(r"\[picture id: (\w+)\]", json.dumps(messages))))[:2]
    options: list[JsonValue] = [{"label": f"Picture {n}", "picture": i} for n, i in enumerate(ids, 1)]
    return {"question": "Which picture should I start from?", "options": [*options, {"label": "Start afresh"}]}


def reply_chunks(model: str, messages: list[JsonValue], tools: list[JsonValue]) -> list[dict[str, JsonValue]]:
    """The streamed chunks of a reply: text, or (mock-artist and mock-fixer) a tool call."""
    usage: dict[str, JsonValue] = {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0001}
    asked = sum(as_object(m).get("role") == "tool" for m in messages)
    asked_tool = asked > 0
    if model == "mock-fixer" and asked == 1 and "the picture you just made" in _last_text(messages):
        options: list[JsonValue] = [{"label": "Try again"}, {"label": "Keep it"}]
        return _call_chunks("ask_user", {"question": "One arm is missing.", "options": options}, usage)
    again = asked == 2 and '"answer": "Try again"' in _text(as_object(messages[-2]).get("content"))
    draws = (model in ("mock-artist", "mock-fixer") and not asked_tool) or (model == "mock-fixer" and again)
    if draws and tools:
        return _call_chunks("generate_image", {"prompt": _last_text(messages)}, usage)
    if model == "mock-director" and not asked_tool:
        cast: list[JsonValue] = [*dict.fromkeys(re.findall(r"\[picture id: (c\d+)\]", json.dumps(messages)))]
        return _call_chunks("generate_video", {"prompt": "Mira waves", "references": cast}, usage)
    if model == "mock-asker":
        last = as_object(messages[-1])
        if last.get("role") != "tool":
            return _call_chunks("ask_user", _which_picture(messages), usage)
        if '"answer"' in _text(last.get("content")):
            return _call_chunks("generate_image", {"prompt": _text(last.get("content"))}, usage)
    text = "Here it is." if asked_tool else f"You said: {_last_text(messages)}"
    words = [f"{w} " for w in text.split(" ")]
    return [
        *({"choices": [{"delta": {"content": w}}]} for w in words),
        {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": usage},
    ]


async def stream(chunks: list[dict[str, JsonValue]], *, drop: bool) -> AsyncIterator[bytes]:
    """Send the chunks as server-sent events (cut after the first when `drop`), then [DONE]."""
    for i, chunk in enumerate(chunks):
        if drop and i == 1:
            raise CutOnPurposeError
        yield _sse(chunk)
        await asyncio.sleep(0.02)
    yield b"data: [DONE]\n\n"


@router.post("/chat/completions")
async def chat(request: Request) -> StreamingResponse:
    """A streamed chat reply."""
    body = await _record(request)
    model = _text(body.get("model"))
    chunks = reply_chunks(model, as_list(body.get("messages")), as_list(body.get("tools")))
    return StreamingResponse(stream(chunks, drop=model == "mock-chat-drop"), media_type="text/event-stream")


async def _image_response(model: str, color: str) -> Response:
    s = state.settings
    if model == "mock-image-drop":
        return _dropped(s.drop_after_seconds)
    if model == "mock-image-rejected":
        return JSONResponse({"error": "Mock: this prompt is rejected"}, status_code=400)
    if model == "mock-image-slow":
        await asyncio.sleep(s.slow_seconds)
    headers = {"x-venice-is-content-violation": "true"} if model == "mock-image-filtered" else {}
    return Response(media.png(color), media_type="image/png", headers={**headers, **_balance_headers()})


@router.post("/image/generate")
async def generate_image(request: Request) -> Response:
    """A new picture: JSON with base64 images, like Venice."""
    body = await _record(request)
    answer = await _image_response(_text(body.get("model")), "teal")
    if answer.media_type != "image/png" or answer.headers.get("x-venice-is-content-violation"):
        return answer  # a failure, or a filtered picture (Venice sends those as bytes with the flag)
    return JSONResponse({"images": [base64.b64encode(media.png("teal")).decode()]}, headers=_balance_headers())


@router.post("/image/multi-edit")
async def edit_image(request: Request) -> Response:
    """An edit of the reference images: the picture's bytes, like Venice."""
    body = await _record(request)
    return await _image_response(_text(body.get("model")).removesuffix("-edit"), "orange")


@router.post("/video/quote")
async def quote(request: Request) -> JSONResponse:
    """The price of a video."""
    await _record(request)
    return JSONResponse({"quote": 0.25})


@router.post("/video/queue")
async def queue(request: Request) -> JSONResponse:
    """Start a video job."""
    await _record(request)
    queue_id = uuid.uuid4().hex
    state.video_checks[queue_id] = 0
    return JSONResponse({"queue_id": queue_id})


@router.post("/video/retrieve")
async def retrieve(request: Request) -> Response:
    """A job's status, or the finished video's bytes."""
    body = await _record(request)
    queue_id = _text(body.get("queue_id"))
    if _text(body.get("model")).startswith("mock-broken"):
        return JSONResponse({"status": "FAILED", "error": "Mock: render failed"})
    checks = state.video_checks.get(queue_id, 0) + 1
    state.video_checks[queue_id] = checks
    if checks <= state.settings.video_polls:
        return JSONResponse({"status": "PROCESSING"})
    return Response(media.mp4(), media_type="video/mp4")
