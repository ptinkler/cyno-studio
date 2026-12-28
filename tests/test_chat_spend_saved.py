"""What the chat model is told of the image model, and that a reply's calls and cost are stored as it goes."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tests.chat_fixtures import SETTINGS, ConversationOut, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeImages, FakeStream
from tests.jsonpath import number, text
from web.chat import catalogue as chat_catalogue
from web.chat.tools import IMAGE_MODEL_SEES
from web.core.metadata import MetadataDB
from web.providers import openrouter
from web.types import ChatChunk

pytest_plugins = ["tests.chat_fixtures"]

pytestmark = pytest.mark.usefixtures("chat")


def _send(client: TestClient, conv: ConversationOut) -> None:
    body = {"content": "a fox", "mode": "auto", **SETTINGS}
    sse_events(client.post(f"/api/chat/conversations/{conv['id']}/messages", json=body))


def test_finished_calls_and_pictures_are_stored_before_the_reply_ends(
    client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While the second call runs, the first call and the picture are already on record: a restart keeps them."""
    seen: list[tuple[str, int, float | None]] = []

    def second() -> Iterator[ChatChunk]:
        msg = db.get_chat_messages(conv["id"])[-1]
        seen.append((msg.status, len(msg.calls), msg.cost))
        yield from text_chunks("Here.")

    monkeypatch.setattr(openrouter, "stream_chat", FakeStream(tool_chunks("generate_image", {"prompt": "x"}), second()))
    monkeypatch.setattr(openrouter, "generate_image", FakeImages(cost=0.04))
    _send(client, conv)
    assert seen == [("streaming", 1, 0.043)]  # the call's 0.003 and the picture


@pytest.mark.parametrize("conversational", [False, True])
def test_the_chat_model_is_told_what_the_image_model_sees(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch, *, conversational: bool
) -> None:
    """An image model that is sent the whole chat isn't described as one that isn't."""
    chat_catalogue.seed_models(
        {
            "text": [],
            "video": [],
            "image": [{"id": "i/model", "input_modalities": ["text", "image"], "conversational": conversational}],
        }
    )
    stream = FakeStream(text_chunks("ok"))
    monkeypatch.setattr(openrouter, "stream_chat", stream)
    _send(client, conv)
    told = IMAGE_MODEL_SEES in text((stream.calls[0].tools or [])[0], "function", "description")
    assert told is not conversational


def test_a_redo_keeps_the_text_cost_before_it_apart(
    client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """From its first moment, for a reply with no words too: what it cost before isn't the new text's."""
    during: list[float | None] = []

    def redo() -> Iterator[ChatChunk]:
        during.append(db.get_chat_messages(conv["id"])[-1].text_cost)
        yield from tool_chunks("generate_image", {"prompt": "y"})

    stream = FakeStream(tool_chunks("generate_image", {"prompt": "x"}), [], redo(), [])
    monkeypatch.setattr(openrouter, "stream_chat", stream)
    monkeypatch.setattr(openrouter, "generate_image", FakeImages(cost=0.04))
    _send(client, conv)
    first = db.get_chat_messages(conv["id"])[-1]
    assert (first.content, first.text_cost) == ("", None)

    body = {"message_id": first.id, "mode": "auto", **SETTINGS}
    events = sse_events(client.post(f"/api/chat/conversations/{conv['id']}/retry", json=body))
    assert number(events[0], "assistant_message", "text_cost") == 0
    assert during == [0]
    done = db.get_chat_messages(conv["id"])[-1]
    assert done.text_cost == pytest.approx(0.003)
    assert done.cost == pytest.approx(0.086)


def test_a_failed_redo_is_not_the_cost_of_the_words_that_stay(
    client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old words come back with their own cost."""
    said: list[ChatChunk] = [*text_chunks("Hello."), {"choices": [], "usage": {"cost": 0.02}}]
    silent: list[ChatChunk] = [{"choices": [], "usage": {"cost": 0.01}}]
    monkeypatch.setattr(openrouter, "stream_chat", FakeStream(said, silent))
    _send(client, conv)
    first = db.get_chat_messages(conv["id"])[-1]
    body = {"message_id": first.id, "mode": "auto", **SETTINGS}
    sse_events(client.post(f"/api/chat/conversations/{conv['id']}/retry", json=body))
    after = db.get_chat_messages(conv["id"])[-1]
    assert after.content == "Hello."
    assert after.text_cost == pytest.approx((first.cost or 0) if first.cost else 0)
    assert (after.cost or 0) - (after.text_cost or 0) == pytest.approx(0.01)
