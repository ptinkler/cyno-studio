"""The chat model's ask_user tool: the reply stops at its question and carries on with the answer."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.chat_fixtures import SETTINGS, ConversationOut, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeImages, FakeStream
from tests.jsonpath import dig, integer, number, rows, seq, text
from web.chat.tools import ASK_SKIPPED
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


def _answer(client: TestClient, conv: ConversationOut, message: JsonValue, answer: str) -> JsonValue:
    body = {"message_id": integer(message, "id"), "answer": answer, "mode": "image", **SETTINGS}
    reply = client.post(f"/api/chat/conversations/{conv['id']}/answer", json=body)
    assert reply.status_code == 200, reply.text
    return sse_events(reply)[-1]


def test_the_same_reply_carries_on_with_the_answer(
    client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model gets the answer as its call's result; the picture, words and cost all land in the one reply."""
    _picture(db, conv)
    asked = list(tool_chunks("ask_user", ASK, text="I can do that."))
    drawn = list(tool_chunks("generate_image", {"prompt": "arms moved"}, text="Moving them."))
    stream = _stream(monkeypatch, asked, drawn, list(text_chunks("You're welcome.")))
    monkeypatch.setattr(openrouter, "generate_image", FakeImages(cost=0.04))
    done = _send(client, conv)
    assert len(stream.calls) == 1
    assert text(done, "message", "content") == "I can do that.\n\nWhich scene?"
    question = {
        "question": "Which scene?",
        "options": [{"label": "The side view", "file": "g0.png"}, {"label": "The latest", "file": None}],
    }
    assert seq(done, "message", "questions") == [{**question, "answer": None}]

    after = _answer(client, conv, dig(done, "message"), "The side view")
    call, result = stream.calls[1].messages[-4:-2]  # what the turn made since is after them
    assert call["content"] == "I can do that."
    assert json.loads(text(seq(call, "tool_calls")[0], "function", "arguments")) == ASK
    assert json.loads(text(result, "content")) == {"answer": "The side view", "picture": "g0"}
    assert text(after, "message", "content") == "I can do that.\n\nWhich scene?\n\nMoving them."
    assert seq(after, "message", "questions") == [{**question, "answer": "The side view"}]
    assert number(after, "message", "cost") == pytest.approx(0.046)
    assert len(rows(after, "message", "media")) == 1
    assert len(db.get_chat_messages(conv["id"])) == 4

    _send(client, conv, "thanks")
    sent = [m["content"] for m in stream.calls[2].messages]
    at = sent.index("I can do that.")
    assert sent[at : at + 3] == ["I can do that.", result["content"], "Moving them."]


def test_a_question_is_answered_once_and_only_while_the_chat_waits(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second answer, or one after the chat went on, is refused; the model hears that it was skipped."""
    ask = list(tool_chunks("ask_user", ASK))
    stream = _stream(monkeypatch, ask, list(text_chunks("Fine.")), ask, list(text_chunks("OK.")))
    url = f"/api/chat/conversations/{conv['id']}/answer"
    first = integer(_send(client, conv), "message", "id")
    body = {"message_id": first, "answer": "x", "mode": "auto", **SETTINGS}
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 409
    second = integer(_send(client, conv), "message", "id")
    _send(client, conv, "never mind")
    assert client.post(url, json={**body, "message_id": second}).status_code == 409
    assert ASK_SKIPPED in [m["content"] for m in stream.calls[3].messages]


def test_redoing_the_text_keeps_what_was_answered(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the words after the last answer are written again; each wording has its own questions."""
    replies = [list(tool_chunks("ask_user", ASK)), list(text_chunks("One.")), list(text_chunks("Two."))]
    stream = _stream(monkeypatch, *replies)
    done = _send(client, conv)
    message_id = integer(done, "message", "id")
    _answer(client, conv, dig(done, "message"), "Both")
    body = {"message_id": message_id, "instruction": "shorter", "mode": "auto", **SETTINGS}
    redone = sse_events(client.post(f"/api/chat/conversations/{conv['id']}/reword", json=body))[-1]
    assert text(redone, "message", "content") == "Which scene?\n\nTwo."
    assert text(rows(redone, "message", "questions")[0], "answer") == "Both"
    assert [m["content"] for m in stream.calls[2].messages if m["role"] == "assistant"] == [None, "One."]
    back = client.post(f"/api/chat/messages/{message_id}/text-version", json={"index": 0})
    assert text(back, "content") == "Which scene?\n\nOne."
    assert text(rows(back, "questions")[0], "answer") == "Both"


def test_an_answer_goes_in_the_wording_that_asked(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A redone reply that asks and is answered keeps that when stepping between its versions."""
    first, ask, last = list(text_chunks("Hello.")), list(tool_chunks("ask_user", ASK)), list(text_chunks("Done."))
    _stream(monkeypatch, first, ask, last)
    message_id = integer(_send(client, conv), "message", "id")
    body = {"message_id": message_id, "mode": "auto", **SETTINGS}
    asked = sse_events(client.post(f"/api/chat/conversations/{conv['id']}/retry", json=body))[-1]
    _answer(client, conv, dig(asked, "message"), "Both")
    url = f"/api/chat/messages/{message_id}/text-version"
    assert dig(client.post(url, json={"index": 0}), "questions") == []
    back = client.post(url, json={"index": 1})
    assert text(back, "content") == "Which scene?\n\nDone."
    assert text(rows(back, "questions")[0], "answer") == "Both"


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
    assert text(rows(done, "message", "questions")[0], "question") == "Which scene?"


def test_a_question_written_out_as_well_shows_once(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Options given as plain strings work too."""
    args: dict[str, JsonValue] = {"question": "Which scene?", "options": ["Side", "Front"]}
    _stream(monkeypatch, list(tool_chunks("ask_user", args, text="Which scene?")))
    done = _send(client, conv)
    assert text(done, "message", "content") == "Which scene?"
    assert [text(o, "label") for o in rows(rows(done, "message", "questions")[0], "options")] == ["Side", "Front"]


def test_an_empty_question_goes_back_to_the_model(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It hears why, and can carry on."""
    stream = _stream(monkeypatch, list(tool_chunks("ask_user", {"options": []})), list(text_chunks("Never mind.")))
    done = _send(client, conv)
    assert "question is required" in text(stream.calls[1].messages[-1], "content")
    assert text(done, "message", "content") == "Never mind."
    assert dig(done, "message", "questions") == []


def test_the_options_go_with_the_wording_that_asks(
    client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A redo that answers instead has none; stepping back to the question brings them back, and a branch has them."""
    _stream(monkeypatch, list(tool_chunks("ask_user", ASK)), list(text_chunks("Done.")))
    message_id = integer(_send(client, conv), "message", "id")
    url = f"/api/chat/conversations/{conv['id']}"
    redone = sse_events(client.post(f"{url}/retry", json={"message_id": message_id, "mode": "auto", **SETTINGS}))[-1]
    assert dig(redone, "message", "questions") == []
    back = client.post(f"/api/chat/messages/{message_id}/text-version", json={"index": 0})
    assert back.status_code == 200, back.text
    assert text(rows(rows(client.get(url), "messages")[-1], "questions")[0], "question") == "Which scene?"
    fork = client.post(f"{url}/fork", json={"message_id": message_id})
    assert fork.status_code == 200, fork.text
    copied = client.get(f"/api/chat/conversations/{text(fork, 'id')}")
    assert text(rows(rows(copied, "messages")[-1], "questions")[0], "question") == "Which scene?"
