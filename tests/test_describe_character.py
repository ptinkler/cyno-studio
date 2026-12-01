"""The character editor's Describe button: a description from the chat's story and the pictures, saved by nobody."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tests.chat_fixtures import ConversationOut
from tests.jsonpath import dig
from web.chat import catalogue as chat_catalogue
from web.core.metadata import MetadataDB
from web.providers import StreamOptions, openrouter
from web.types import ChatChunk, JsonValue

pytest_plugins = ["tests.chat_fixtures"]

PIXEL = "data:image/png;base64,iVBORw0KGgo="


def _ask(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, **body: JsonValue
) -> tuple[int, list[dict[str, JsonValue]]]:
    sent: list[dict[str, JsonValue]] = []

    def stream(
        model: str, messages: list[dict[str, JsonValue]], options: StreamOptions | None = None
    ) -> Iterator[ChatChunk]:
        sent.extend(messages)
        yield {
            "choices": [{"delta": {"content": "Long wavy red hair, green eyes, freckles"}}],
            "usage": {"cost": 0.002},
        }

    monkeypatch.setattr(openrouter, "stream_chat", stream)
    r = client.post("/api/chat/describe-character", json={"model": "t/model", "name": "Charlotte", **body})
    return r.status_code, sent


def test_it_reads_the_story_and_the_pictures(
    client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that the chat's story and the pictures go to the model, and the description comes back unsaved."""
    db.add_chat_message(conv["id"], "user", "Charlotte always wears her mother's locket.")
    status, sent = _ask(client, monkeypatch, conversation_id=conv["id"], pictures=[PIXEL, "not a picture"])
    assert status == 200
    parts = dig(sent, 0, "content")
    assert isinstance(parts, list)
    assert "mother's locket" in str(dig(parts, 0, "text"))
    assert "Leave out what they wear" in str(dig(parts, 0, "text"))
    assert [dig(p, "image_url", "url") for p in parts[1:]] == [PIXEL]  # only real pictures


def test_a_model_that_cant_see_writes_from_the_story(
    client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that pictures aren't sent to a text-only model."""
    db.add_chat_message(conv["id"], "user", "Linh has a scar over one eye.")
    chat_catalogue.seed_models({"image": [], "video": [], "text": [{"id": "t/model", "input_modalities": ["text"]}]})
    status, sent = _ask(client, monkeypatch, conversation_id=conv["id"], pictures=[PIXEL])
    assert status == 200
    assert isinstance(dig(sent, 0, "content"), str)


def test_the_description_is_returned_with_its_cost(
    client: TestClient, chat: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test the reply: the description and what it cost (no chat: from the picture alone)."""
    sent: list[dict[str, JsonValue]] = []

    def stream(
        model: str, messages: list[dict[str, JsonValue]], options: StreamOptions | None = None
    ) -> Iterator[ChatChunk]:
        sent.extend(messages)
        yield {"choices": [{"delta": {"content": "Short black hair"}}], "usage": {"cost": 0.002}}

    monkeypatch.setattr(openrouter, "stream_chat", stream)
    picture = "data:image/jpeg;base64,AAAA"
    r = client.post("/api/chat/describe-character", json={"model": "t/model", "name": "Linh", "pictures": [picture]})
    assert dig(r) == {"description": "Short black hair", "cost": 0.002}
    assert "(none yet)" in str(dig(sent, 0, "content"))


def test_nothing_to_go_on_is_refused(client: TestClient, chat: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that with no pictures and no chat the model isn't asked at all (it could only invent someone)."""
    asked: list[str] = []

    def stream(model: str, messages: object, options: object = None) -> Iterator[ChatChunk]:
        asked.append(model)
        yield {"choices": [{"delta": {"content": "made up"}}]}

    monkeypatch.setattr(openrouter, "stream_chat", stream)
    r = client.post("/api/chat/describe-character", json={"model": "t/model", "name": "Annie"})
    assert r.status_code == 400
    assert asked == []
