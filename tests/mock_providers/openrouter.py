"""A mock OpenRouter API (``/openrouter/api/v1``): catalogues, credits, chat and the Images API.

text   mock/router-chat (echoes, the same stream as Venice's mock-chat)
image  mock/router-image (a picture through the Images API, as JSON with base64 data)
"""

import base64

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from tests.mock_providers import media
from tests.mock_providers.recording import record
from tests.mock_providers.state import state
from tests.mock_providers.venice import reply_chunks, stream
from web.jsonutil import as_list, as_str
from web.types import JsonValue

router = APIRouter(prefix="/openrouter/api/v1")

_TEXT: list[JsonValue] = [
    {
        "id": "mock/router-chat",
        "name": "Mock Router Chat",
        "context_length": 32000,
        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
        "pricing": {"prompt": "0.000001", "completion": "0.000002"},
        "supported_parameters": ["tools"],
        "endpoints": ["/api/v1/chat/completions"],
    }
]
_IMAGE: list[JsonValue] = [
    {
        "id": "mock/router-image",
        "name": "Mock Router Image",
        "architecture": {"input_modalities": ["text", "image"]},
        "supported_parameters": {"aspect_ratio": {"values": ["1:1", "16:9"]}},
    }
]


@router.get("/credits")
async def credit_totals(request: Request) -> JSONResponse:
    """The account's credits and what has been used."""
    await record(request, "openrouter")
    s = state.settings
    return JSONResponse({"data": {"total_credits": s.openrouter_total, "total_usage": s.openrouter_used}})


@router.get("/models")
async def models(request: Request) -> JSONResponse:
    """Chat models (``output_modalities=text``); no chat-style image models."""
    await record(request, "openrouter")
    return JSONResponse({"data": _TEXT if request.query_params.get("output_modalities") == "text" else []})


@router.get("/images/models")
async def image_models(request: Request) -> JSONResponse:
    """The Images API's models."""
    await record(request, "openrouter")
    return JSONResponse({"data": _IMAGE})


@router.get("/videos/models")
async def video_models(request: Request) -> JSONResponse:
    """No video models."""
    await record(request, "openrouter")
    return JSONResponse({"data": []})


@router.post("/chat/completions")
async def chat(request: Request) -> StreamingResponse:
    """A streamed chat reply."""
    body = await record(request, "openrouter")
    chunks = reply_chunks(as_str(body.get("model")) or "", as_list(body.get("messages")), as_list(body.get("tools")))
    return StreamingResponse(stream(chunks, drop=False), media_type="text/event-stream")


@router.post("/images")
async def images(request: Request) -> JSONResponse:
    """A picture, as plain JSON (the app takes this when the answer isn't a stream)."""
    await record(request, "openrouter")
    data = base64.b64encode(media.png("gold")).decode()
    return JSONResponse({"data": [{"b64_json": data, "media_type": "image/png"}], "usage": {"cost": 0.02}})
