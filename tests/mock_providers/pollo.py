"""A mock Pollo API (``/pollo/api/platform``): tasks, their status and files, prices, credits and voices.

Every real Pollo model id works here (the app's own model table decides what is offered). A job makes a picture,
video or audio by its endpoint; ``pollo_fail`` (``/__mock/settings``) makes every job fail instead. Videos stay in
progress for ``video_polls`` status checks; pictures finish at the first.
"""

import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from tests.mock_providers import media
from tests.mock_providers.recording import record
from tests.mock_providers.state import state

router = APIRouter(prefix="/pollo/api/platform")

_EXT = {"image": "png", "video": "mp4"}
_CREDIT = {"image": 0.33, "video": 5}  # a picture can cost part of a credit


def _ok(data: dict[str, object]) -> JSONResponse:
    return JSONResponse({"code": "SUCCESS", "message": "success", "data": data})


@router.get("/credit/balance")
async def balance(request: Request) -> JSONResponse:
    """The account's credits."""
    await record(request, "pollo")
    available = state.settings.pollo_credits
    return _ok({"availableCredits": available, "totalCredits": available})


@router.get("/config/voice/items")
async def voices(request: Request) -> JSONResponse:
    """Two text-to-speech voices."""
    await record(request, "pollo")
    items = [
        {"voiceId": "mock-voice-1", "voiceName": "Mock Ada", "language": "English", "gender": "female"},
        {"voiceId": "mock-voice-2", "voiceName": "Mock Bo", "language": "English", "gender": "male"},
    ]
    return JSONResponse({"code": "SUCCESS", "data": items, "total": len(items)})


@router.post("/v1/generation/{endpoint:path}")
async def generate(endpoint: str, request: Request) -> JSONResponse:
    """A price (``…/estimate``), or a new task for any model's endpoint."""
    await record(request, "pollo")
    if endpoint.endswith("/estimate"):
        return _ok({"totalCost": 10, "discountCost": 8})
    task_id = uuid.uuid4().hex
    state.pollo_tasks[task_id] = "image" if endpoint.endswith("/image") else "video"
    state.video_checks[task_id] = 0
    return _ok({"taskId": task_id, "status": "waiting"})


@router.get("/generation/{task_id}/status")
async def status(task_id: str, request: Request) -> JSONResponse:
    """A task's one generation: running, failed, or done with a link to its file."""
    await record(request, "pollo")
    kind = state.pollo_tasks.get(task_id)
    if kind is None:
        return JSONResponse({"code": "NOT_FOUND", "message": "Not found"}, status_code=404)
    if state.settings.pollo_fail:
        return _ok({"generations": [{"status": "failed", "failMsg": "Mock: generation failed", "credit": 5}]})
    checks = state.video_checks[task_id] = state.video_checks.get(task_id, 0) + 1
    if kind == "video" and checks <= state.settings.video_polls:
        return _ok({"generations": [{"status": "processing"}]})
    url = f"{str(request.base_url).rstrip('/')}{router.prefix}/files/{task_id}.{_EXT[kind]}"
    return _ok({"credit": _CREDIT[kind], "generations": [{"status": "succeed", "url": url}]})


@router.get("/files/{name}")
async def file(name: str) -> Response:
    """A finished task's picture or video."""
    ext = name.rsplit(".", 1)[-1]
    if ext == "mp4":
        return Response(media.mp4(), media_type="video/mp4")
    return Response(media.png("purple"), media_type="image/png")
