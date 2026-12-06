"""Pollo's voice list: read from inside Pollo's {code, message, data} envelope, or bare as the spec shows it."""

import httpx2
import pytest

import web.providers.pollo as pollo
from web.providers.pollo import catalogue as pollo_catalogue
from web.types import JsonValue

VOICE: dict[str, JsonValue] = {"voiceId": "v1", "voiceName": "Ada", "language": "en", "coverUrl": "x.png"}


def _serve(monkeypatch: pytest.MonkeyPatch, body: dict[str, JsonValue]) -> None:
    def fake_get(url: str, **_kw: object) -> httpx2.Response:
        return httpx2.Response(200, json=body, request=httpx2.Request("GET", url))

    monkeypatch.setattr(pollo_catalogue.httpx2, "get", fake_get)


@pytest.mark.parametrize(
    "body",
    [
        {"code": "SUCCESS", "message": "success", "data": {"data": [VOICE], "total": 41}},
        {"data": [VOICE], "total": 41},
    ],
    ids=["enveloped", "bare"],
)
def test_voices_are_found_in_either_shape(monkeypatch: pytest.MonkeyPatch, body: dict[str, JsonValue]) -> None:
    """The voices and their total come back however the page is wrapped; only the fields the picker uses are kept."""
    _serve(monkeypatch, body)
    got = pollo.list_voices()
    assert got["total"] == 41
    assert got["voices"] == [
        {
            "voiceId": "v1",
            "voiceName": "Ada",
            "sampleAudio": None,
            "language": "en",
            "gender": None,
            "age": None,
            "voiceStyle": None,
            "accent": None,
            "engineCode": None,
        }
    ]
