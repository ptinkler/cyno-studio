"""A response is one block per prompt: one card per kind, each with every version it has had, and retry in place."""

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tests import jsonpath as jp
from tests.chat_fixtures import SETTINGS, ConversationOut, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeImages, FakeStream
from web.core.metadata import MetadataDB
from web.providers import openrouter
from web.types import ChatChunk, ToolCallDelta

pytest_plugins = ["tests.chat_fixtures"]


def _two_pictures() -> list[Iterator[ChatChunk]]:
    """One round asking for two pictures at once, then the words."""
    calls: list[ToolCallDelta] = [
        {"index": i, "id": f"c{i}", "function": {"name": "generate_image", "arguments": json.dumps({"prompt": p})}}
        for i, p in enumerate(("first", "second"))
    ]
    both: list[ChatChunk] = [
        {"choices": [{"delta": {"content": "Story."}}]},
        {"choices": [{"delta": {"tool_calls": calls}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}], "usage": {"cost": 0.001}},
    ]
    return [iter(both), text_chunks("Done.")]


def _send(client: TestClient, conv: ConversationOut, content: str = "story and a picture") -> int:
    ev = sse_events(
        client.post(f"/api/chat/conversations/{conv['id']}/messages", json={"content": content, **SETTINGS})
    )
    return jp.integer(ev[-1], "message", "id")


class TestOneCardPerKind:
    """Tests for the image slot."""

    def test_two_pictures_in_one_turn_are_versions_of_one_card(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a second picture in the same turn is the card's newest version, each with its own call."""
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(*_two_pictures()))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        reply = jp.must(db.get_chat_message(_send(client, conv)))
        (card,) = reply.media
        assert card.get("prompt") == "second"
        assert json.loads(jp.text(card, "call", "arguments")) == {"prompt": "second"}
        (older,) = jp.rows(card, "versions")
        assert older["prompt"] == "first"
        assert json.loads(jp.text(older, "call", "arguments")) == {"prompt": "first"}

    def test_the_history_replays_the_call_behind_the_version_showing(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that stepping the card back makes the model hear about that version's call, not the newer one."""
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(*_two_pictures()))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        reply_id = _send(client, conv)
        client.post(
            f"/api/chat/messages/{reply_id}/media/{jp.must(db.get_chat_message(reply_id)).media[0]['id']}/version",
            json={"index": 0},
        )
        nxt = FakeStream(text_chunks("ok"))
        monkeypatch.setattr(openrouter, "stream_chat", nxt)
        _send(client, conv, "next")
        calls = [c for m in nxt.calls[0].messages if "tool_calls" in m for c in jp.seq(m, "tool_calls")]
        assert [json.loads(jp.text(c, "function", "arguments")) for c in calls] == [{"prompt": "first"}]

    def test_a_version_can_be_hidden_and_shown_again(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that hiding marks one version (nothing is deleted) and showing it again clears the mark."""
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(*_two_pictures()))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        reply_id = _send(client, conv)
        card_id = jp.must(db.get_chat_message(reply_id)).media[0]["id"]
        url = f"/api/chat/messages/{reply_id}/media/{card_id}/hide"
        hidden = client.post(url, json={"index": 0})
        assert jp.dig(hidden, "media", 0, "versions", 0, "hidden") is True
        shown = client.post(url, json={"index": 0, "hidden": False})
        assert jp.dig(shown, "media", 0, "versions", 0, "hidden") is None
        assert client.post(url, json={"index": 5}).status_code == 400


class TestRetryInPlace:
    """Tests for retrying the whole response."""

    def test_retry_adds_a_version_of_the_words_and_of_the_picture(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a retry keeps the response (same id, no branch) with the old words and picture as versions."""
        first = [tool_chunks("generate_image", {"prompt": "a cat"}, text="Old words."), text_chunks("")]
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(*first))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        reply_id = _send(client, conv)
        again = [tool_chunks("generate_image", {"prompt": "a cat, again"}, text="New words."), text_chunks("")]
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(*again))
        ev = sse_events(
            client.post(f"/api/chat/conversations/{conv['id']}/retry", json={"message_id": reply_id, **SETTINGS})
        )
        done = jp.obj(ev[-1], "message")
        assert done["id"] == reply_id
        assert done["siblings"] == [reply_id]
        assert done["content"] == "New words."
        assert done["text_versions"] == 2
        (card,) = jp.rows(done, "media")
        assert (card["prompt"], jp.text(card, "versions", 0, "prompt")) == ("a cat, again", "a cat")
        assert len(db.get_chat_messages(conv["id"])) == 2  # the prompt and its one response


class TestSetAsidePictures:
    """A redo that made no picture sets the earlier one aside: off the screen and out of what the model gets."""

    @pytest.fixture
    def reply_id(self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch) -> int:
        """A reply that made a picture, then was redone with words only."""
        first = [tool_chunks("generate_image", {"prompt": "a cat"}, text="Old words."), text_chunks("")]
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(*first))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        reply_id = _send(client, conv)
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(text_chunks("Only words.")))
        self._again(client, conv, "retry", reply_id)
        return reply_id

    @staticmethod
    def _again(client: TestClient, conv: ConversationOut, how: str, reply_id: int) -> None:
        sse_events(
            client.post(f"/api/chat/conversations/{conv['id']}/{how}", json={"message_id": reply_id, **SETTINGS})
        )

    @staticmethod
    def _next_request(client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch) -> str:
        """What the chat model is sent with the next prompt."""
        stream = FakeStream(text_chunks("ok"))
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        _send(client, conv, "next")
        return json.dumps(stream.calls[0].messages)

    def test_the_model_does_not_get_them(
        self, client: TestClient, conv: ConversationOut, reply_id: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that neither the picture, its tag nor the call that made it is sent; the words are."""
        sent = self._next_request(client, conv, monkeypatch)
        assert "Only words." in sent
        for gone in ("image_url", "picture id: ", "a cat"):
            assert gone not in sent.split("Only words.")[1]

    def test_new_words_leave_them_aside(
        self, client: TestClient, conv: ConversationOut, reply_id: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that writing only the words again doesn't bring the picture back."""
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(text_chunks("Other words.")))
        self._again(client, conv, "reword", reply_id)
        assert "image_url" not in self._next_request(client, conv, monkeypatch)

    def test_showing_them_again_sends_them_again(
        self,
        client: TestClient,
        conv: ConversationOut,
        reply_id: int,
        db: MetadataDB,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test that the show button brings the picture back for good, on screen and for the model."""
        shown = client.post(f"/api/chat/messages/{reply_id}/show-media")
        assert jp.dig(shown, "media_set_aside") is False
        assert jp.dig(shown, "content") == "Only words."
        assert jp.must(db.get_chat_message(reply_id)).media_set_aside is False
        assert "image_url" in self._next_request(client, conv, monkeypatch)

    def test_showing_media_of_no_message_is_a_404(self, client: TestClient) -> None:
        """Test that an unknown message is reported."""
        assert client.post("/api/chat/messages/999999/show-media").status_code == 404
