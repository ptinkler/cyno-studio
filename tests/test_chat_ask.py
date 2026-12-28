"""The chat model's ask_user tool: a question with options, answered by the user's next message."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.chat_fixtures import SETTINGS, ConversationOut, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeImages, FakeStream
from tests.jsonpath import dig, integer, rows, seq, text
from web.chat.tools import ASK_RESULT
from web.core.metadata import MetadataDB
from web.providers import openrouter
from web.types import ChatChunk, JsonValue

pytest_plugins = ["tests.chat_fixtures"]

pytestmark = pytest.mark.usefixtures("chat")

ASK: dict[str, JsonValue] = {
    "question": "Which scene?",
    "options": [{"label": "The side view", "picture": "g0"}, {"label": "The latest"}],
}


def _send(client: TestClient, conv: ConversationOut, content: str = "move the arms") -> JsonValue:
    body = {"content": content, "mode": "auto", **SETTINGS}
    return sse_events(client.post(f"/api/chat/conversations/{conv['id']}/messages", json=body))[-1]


def _picture(db: MetadataDB, conv: ConversationOut) -> None:
    db.add_chat_message(conv["id"], "user", "a robot")
    db.add_chat_message(
        conv["id"], "assistant", media=[{"id": "g0", "kind": "image", "status": "done", "file": "g0.png"}]
    )


def _stream(monkeypatch: pytest.MonkeyPatch, *replies: list[ChatChunk]) -> FakeStream:
    stream = FakeStream(*replies)
    monkeypatch.setattr(openrouter, "stream_chat", stream)
    return stream


def test_a_question_ends_the_reply_and_its_answer_goes_back_with_it(
    client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The question is the reply's words, its options name their pictures, and the model sees what it asked."""
    _picture(db, conv)
    asked = list(tool_chunks("ask_user", ASK, text="I can do that."))
    stream = _stream(monkeypatch, asked, list(text_chunks("Moving them.")))
    done = _send(client, conv)
    assert len(stream.calls) == 1
    assert text(done, "message", "content") == "I can do that.\n\nWhich scene?"
    assert dig(done, "message", "question") == {
        "question": "Which scene?",
        "options": [{"label": "The side view", "file": "g0.png"}, {"label": "The latest", "file": None}],
    }

    _send(client, conv, "The side view")
    call, result, answer = stream.calls[1].messages[-3:]
    assert call["content"] == "I can do that."
    assert json.loads(text(seq(call, "tool_calls")[0], "function", "arguments")) == ASK
    assert result["content"] == ASK_RESULT
    assert text(seq(answer, "content")[-1], "text") == "The side view"


def test_nothing_called_beside_a_question_is_made(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A picture asked for in the same breath waits for the answer, whichever call came first."""
    images = FakeImages()
    monkeypatch.setattr(openrouter, "generate_image", images)
    pieces: list[ChatChunk] = [
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": i, "id": f"c{i}", "function": {"name": name, "arguments": json.dumps(args)}}
                            for i, (name, args) in enumerate((("generate_image", {"prompt": "x"}), ("ask_user", ASK)))
                        ]
                    }
                }
            ]
        }
    ]
    _stream(monkeypatch, pieces)
    done = _send(client, conv)
    assert images.calls == []
    assert text(done, "message", "question", "question") == "Which scene?"


def test_a_question_written_out_as_well_shows_once(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Options given as plain strings work too."""
    args: dict[str, JsonValue] = {"question": "Which scene?", "options": ["Side", "Front"]}
    _stream(monkeypatch, list(tool_chunks("ask_user", args, text="Which scene?")))
    done = _send(client, conv)
    assert text(done, "message", "content") == "Which scene?"
    assert [text(o, "label") for o in rows(done, "message", "question", "options")] == ["Side", "Front"]


def test_an_empty_question_goes_back_to_the_model(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It hears why, and can carry on."""
    stream = _stream(monkeypatch, list(tool_chunks("ask_user", {"options": []})), list(text_chunks("Never mind.")))
    done = _send(client, conv)
    assert "question is required" in text(stream.calls[1].messages[-1], "content")
    assert text(done, "message", "content") == "Never mind."
    assert dig(done, "message", "question") is None


def test_the_options_go_with_the_wording_that_asks(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A redo that answers instead has none; stepping back to the question brings them back, and a branch has them."""
    _stream(monkeypatch, list(tool_chunks("ask_user", ASK)), list(text_chunks("Done.")))
    message_id = integer(_send(client, conv), "message", "id")
    url = f"/api/chat/conversations/{conv['id']}"
    redone = sse_events(client.post(f"{url}/retry", json={"message_id": message_id, "mode": "auto", **SETTINGS}))[-1]
    assert dig(redone, "message", "question") is None
    back = client.post(f"/api/chat/messages/{message_id}/text-version", json={"index": 0})
    assert back.status_code == 200, back.text
    assert text(rows(client.get(url), "messages")[-1], "question", "question") == "Which scene?"
    fork = client.post(f"{url}/fork", json={"message_id": message_id})
    assert fork.status_code == 200, fork.text
    copied = client.get(f"/api/chat/conversations/{text(fork, 'id')}")
    assert text(rows(copied, "messages")[-1], "question", "question") == "Which scene?"
