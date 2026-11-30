"""The per-request spend list: each reply's total, the calls and files it is made of, and its kept request."""

import json

import pytest
from fastapi.testclient import TestClient

from tests import jsonpath as jp
from tests.chat_fixtures import SETTINGS, ConversationOut, sse_events, tool_chunks
from tests.chat_support import FakeImages, FakeStream
from tests.jsonpath import dig, rows, seq
from web.core.metadata import MetadataDB
from web.providers import openrouter
from web.types import ChatChunk, JsonValue

pytest_plugins = ["tests.chat_fixtures"]


def _usage_chunks(cost: float, reasoning: int) -> list[ChatChunk]:
    usage: dict[str, JsonValue] = {
        "prompt_tokens": 100,
        "prompt_tokens_details": {"cached_tokens": 80, "cache_write_tokens": 15},
        "completion_tokens": reasoning + 5,
        "completion_tokens_details": {"reasoning_tokens": reasoning},
        "cost": cost,
    }
    return [
        {"choices": [{"delta": {"content": "Hi"}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": usage},
    ]


class TestSpendRequests:
    """Tests for the requests list."""

    def test_a_reply_lists_its_calls_files_and_leftover(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that a reply's total is split into its calls, its paid files and the rest."""
        user = db.add_chat_message(conv["id"], "user", "draw a cat")
        calls = json.dumps(
            [
                {
                    "model": "m/x",
                    "usd": 0.05,
                    "seconds": 12.5,
                    "prompt_tokens": 90,
                    "completion_tokens": 400,
                    "reasoning_tokens": 380,
                    "tools": ["generate_image"],
                    "complete": True,
                }
            ]
        )
        reply = db.add_chat_message(
            conv["id"],
            "assistant",
            "here",
            parent_id=user.id,
            model="m/x",
            media=[{"id": "a", "kind": "image", "status": "done", "model": "i/y", "cost": 0.04}],
        )
        db.update_chat_message(reply.id, cost=0.1, calls_json=calls)

        body = client.get("/api/chat/spend/requests")
        (request,) = rows(body, "requests")
        assert request["prompt"] == "draw a cat"
        assert request["total_usd"] == 0.1
        assert request["incomplete"] is False
        kinds = [p["kind"] for p in rows(request, "parts")]
        assert kinds == ["chat", "media", "other"]
        chat_part = rows(request, "parts")[0]
        assert chat_part["reasoning_tokens"] == 380
        assert chat_part["tools"] == ["generate_image"]
        assert rows(request, "parts")[2]["usd"] == pytest.approx(0.01)

    def test_a_call_with_no_usage_flags_the_request(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that a call that never reported usage marks the request as possibly under-counted."""
        reply = db.add_chat_message(conv["id"], "assistant", "x")
        db.update_chat_message(reply.id, calls_json='[{"model": "m/x", "usd": 0, "complete": false}]')
        assert rows(client.get("/api/chat/spend/requests"), "requests")[0]["incomplete"] is True

    def test_replies_that_cost_nothing_are_left_out(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that a free reply is not listed."""
        db.add_chat_message(conv["id"], "assistant", "free")
        assert seq(client.get("/api/chat/spend/requests"), "requests") == []

    def test_a_turn_records_its_chat_calls(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that running a tool turn stores one call per round, with tokens and cost."""
        first = tool_chunks("generate_image", {"prompt": "a cat", "aspect_ratio": "16:9"})
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(first, _usage_chunks(0.02, 300)))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        ev = sse_events(
            client.post(
                f"/api/chat/conversations/{conv['id']}/messages", json={"content": "a cat", "mode": "auto", **SETTINGS}
            )
        )
        assert jp.text(ev[-1], "message", "status") == "done"
        (request,) = rows(client.get("/api/chat/spend/requests"), "requests")
        chat_parts = [p for p in rows(request, "parts") if p["kind"] == "chat"]
        assert chat_parts
        assert all(p["complete"] for p in chat_parts)
        last = chat_parts[-1]
        assert (last["cached_tokens"], last["cache_write_tokens"]) == (80, 15)
        assert sum(float(str(dig(p, "usd"))) for p in chat_parts) == pytest.approx(0.003 + 0.02, abs=0.0005)

    def test_message_request_is_404_when_none_was_kept(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that an older reply has no request to show."""
        reply = db.add_chat_message(conv["id"], "assistant", "old")
        assert client.get(f"/api/chat/messages/{reply.id}/request").status_code == 404
        assert dig(client.get(f"/api/chat/messages/{reply.id}"), "has_request") is False

    def test_message_request_returns_the_last_call(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that the kept request is the last call's, with how many calls there were."""
        reply = db.add_chat_message(conv["id"], "assistant", "x")
        calls = '[{"request": {"n": 1}, "response": null}, {"request": {"n": 2}, "response": {"content": "ok"}}]'
        db.update_chat_message(reply.id, calls_json=calls)
        got = client.get(f"/api/chat/messages/{reply.id}/request")
        assert dig(got, "request", "n") == 2
        assert dig(got, "calls") == 2
        assert dig(client.get(f"/api/chat/messages/{reply.id}"), "has_request") is True
