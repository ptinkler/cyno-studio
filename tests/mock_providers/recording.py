"""Noting each request a mock provider gets, for the control API."""

import json

from fastapi import Request

from tests.mock_providers.state import Recorded, state
from web.jsonutil import as_object
from web.types import JsonValue


async def record(request: Request, provider: str) -> dict[str, JsonValue]:
    """Note the request and return its JSON body ({} when it has none)."""
    raw = await request.body()
    body: JsonValue = json.loads(raw) if raw else None
    state.requests.append(Recorded(provider, request.method, request.url.path, body, dict(request.query_params)))
    return as_object(body)
