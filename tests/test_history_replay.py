"""How past replies are shown to the chat model: their real tool calls, their wording now, and direct media as notes."""

import json

import pytest
from fastapi.testclient import TestClient

import web.chat as chat_pkg
from tests import jsonpath as jp
from tests.chat_fixtures import SETTINGS, ConversationOut, png_bytes, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeImages, FakeStream
from web.core.metadata import MetadataDB
from web.providers import openrouter
from web.types import JsonValue

pytest_plugins = ["tests.chat_fixtures"]

_IMAGE: dict[str, JsonValue] = {
    "id": "a",
    "kind": "image",
    "source": "generated",
    "status": "done",
    "file": "x.png",
    "prompt": "card prompt",
}


def _sent(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch, mode: str = "auto"
) -> list[dict[str, JsonValue]]:
    """The messages the chat model gets for a new prompt."""
    stream = FakeStream(text_chunks("ok"))
    monkeypatch.setattr(openrouter, "stream_chat", stream)
    sse_events(
        client.post(
            f"/api/chat/conversations/{conv['id']}/messages", json={"content": "next", "mode": mode, **SETTINGS}
        )
    )
    return stream.calls[0].messages


class TestReplay:
    """Tests for the replayed history."""

    def _reply_with_transcript(self, db: MetadataDB, conv: ConversationOut, chat: None) -> int:
        (chat_pkg.conversation_dir(conv["id"]) / "x.png").write_bytes(png_bytes())
        db.add_chat_message(conv["id"], "user", "draw a fox", mode="auto")
        reply = db.add_chat_message(conv["id"], "assistant", "Text B", media=[_IMAGE], mode="auto")
        transcript = [
            {
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "generate_image", "arguments": '{"prompt": "a fox, 16:9, golden hour"}'},
                    }
                ],
                "results": ['{"ok": true, "result": "Image generated", "reference_images": 2}'],
            }
        ]
        db.update_chat_message(reply.id, transcript_json=json.dumps(transcript))
        return reply.id

    def test_the_real_calls_go_with_the_wording_shown(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that the call is replayed as the model sent it, with the reply's current wording."""
        reply_id = self._reply_with_transcript(db, conv, chat)
        msgs = _sent(client, conv, monkeypatch)
        call = jp.obj(msgs[2], "tool_calls", 0)
        assert msgs[2]["content"] == "Text B"
        assert jp.text(call, "function", "arguments") == '{"prompt": "a fox, 16:9, golden hour"}'
        assert call["id"] == f"m{reply_id}_c1"
        assert msgs[3] == {
            "role": "tool",
            "tool_call_id": f"m{reply_id}_c1",
            "content": '{"ok": true, "result": "Image generated", "reference_images": 2}',
        }

    def test_chat_mode_sees_the_same_history_as_auto(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that switching to Chat mode keeps the tool-call history, so the request starts the same (cached)."""
        self._reply_with_transcript(db, conv, chat)
        auto = _sent(client, conv, monkeypatch, "auto")
        text = _sent(client, conv, monkeypatch, "text")
        assert text[:4] == auto[:4]

    def test_image_mode_media_is_a_note_not_a_call(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a picture made straight from the user's message isn't shown as the chat model's tool call."""
        db.add_chat_message(conv["id"], "user", "a fox in the snow", mode="image")
        db.add_chat_message(
            conv["id"], "assistant", "", media=[{**_IMAGE, "prompt": "a fox in the snow"}], mode="image"
        )
        msgs = _sent(client, conv, monkeypatch)
        assert not any("tool_calls" in m for m in msgs)
        assert "straight from the user's message: a fox in the snow" in jp.text(msgs[2], "content")


def test_each_version_keeps_the_call_that_made_it(
    client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that a picture keeps the chat model's call that asked for it and the result that call got."""
    stream = FakeStream(tool_chunks("generate_image", {"prompt": "a cat"}, text="A cat."))
    monkeypatch.setattr(openrouter, "stream_chat", stream)
    monkeypatch.setattr(openrouter, "generate_image", FakeImages())
    ev = sse_events(
        client.post(f"/api/chat/conversations/{conv['id']}/messages", json={"content": "a cat", **SETTINGS})
    )
    reply = db.get_chat_message(jp.integer(ev[-1], "message", "id"))
    assert reply is not None
    (card,) = reply.media
    assert jp.text(card, "call", "name") == "generate_image"
    assert json.loads(jp.text(card, "call", "arguments")) == {"prompt": "a cat"}
    assert json.loads(jp.text(card, "call_result"))["ok"] is True
