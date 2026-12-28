"""Tests for web.chat.turn_review: the chat model looks at its picture and asks if something is off."""

import json
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from tests.chat_fixtures import SETTINGS, ConversationOut, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeImages, FakeStream, NopeError
from tests.jsonpath import dig, must, seq, text
from tests.stubs import stub
from web.chat import catalogue as chat_catalogue
from web.core.metadata import MediaItem, MetadataDB
from web.providers import StreamOptions, openrouter
from web.types import ChatChunk, JsonValue, ModelEntry

pytest_plugins = ["tests.chat_fixtures"]


@pytest.fixture
def allowed(client: TestClient, chat: None) -> None:
    """The setting, switched on."""
    assert dig(client.put("/api/chat/settings/check-pictures", json={"check_pictures": True}), "check_pictures") is True


def _draw(prompt: str, *references: str) -> list[ChatChunk]:
    args: dict[str, JsonValue] = {"prompt": prompt}
    if references:
        args["references"] = list[JsonValue](references)
    return list(tool_chunks("generate_image", args))


def _send(client: TestClient, conv: ConversationOut) -> None:
    body = {"content": "two arms", "mode": "auto", **SETTINGS}
    sse_events(client.post(f"/api/chat/conversations/{conv['id']}/messages", json=body))


def _reply(db: MetadataDB, conv: ConversationOut) -> tuple[str, MediaItem]:
    msg = db.get_chat_messages(conv["id"])[-1]
    assert msg.status == "done", msg.error
    (card,) = msg.media
    return msg.content, card


def _ask() -> list[ChatChunk]:
    options: list[JsonValue] = [{"label": "Try again"}, {"label": "Keep it"}]
    return list(tool_chunks("ask_user", {"question": "One arm.", "options": options}))


def _answer(client: TestClient, conv: ConversationOut, db: MetadataDB, answer: str) -> None:
    body = {"message_id": db.get_chat_messages(conv["id"])[-1].id, "answer": answer, "mode": "auto", **SETTINGS}
    reply = client.post(f"/api/chat/conversations/{conv['id']}/answer", json=body)
    assert reply.status_code == 200, reply.text
    sse_events(reply)


class _Live:
    """Stands in for ``openrouter.stream_chat`` with replies made when they are asked for."""

    def __init__(self, turns: Iterator[Callable[[], list[ChatChunk]]]) -> None:
        self._turns = turns
        self.calls: list[list[dict[str, JsonValue]]] = []

    def __call__(
        self, model: str, messages: list[dict[str, JsonValue]], options: StreamOptions | None = None
    ) -> Iterator[ChatChunk]:
        self.calls.append([*messages])  # as sent: the turn adds to its list
        return iter(next(self._turns)())


@pytest.mark.usefixtures("allowed")
class TestAllowed:
    """With the setting on."""

    def test_a_second_picture_waits_for_the_user(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The model asks; after "Try again" it knows its picture, and both tries stay until one is picked."""
        made = ""

        def again() -> list[ChatChunk]:
            return _draw("two arms", made)

        turns = iter([lambda: _draw("arms"), _ask, again, lambda: list(text_chunks("Both arms now."))])
        stream = _Live(turns)
        images = FakeImages()
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        monkeypatch.setattr(openrouter, "generate_image", images)
        _send(client, conv)
        words, card = _reply(db, conv)
        assert (words, len(images.calls)) == ("One arm.", 1)
        assert dig(seq(stream.calls[1][-1], "content")[1], "type") == "image_url"
        made = card["id"]
        first_file = card.get("file")

        _answer(client, conv, db, "Try again")
        words, card = _reply(db, conv)
        assert words == "One arm.\n\nBoth arms now."
        assert [c.prompt for c in images.calls] == ["arms", "two arms"]
        (first,) = must(card.get("versions"))
        assert (first.get("prompt"), card.get("prompt"), card.get("tries_from")) == ("arms", "two arms", 0)
        assert must(card.get("params"))["refs"] == [first_file]
        resumed = stream.calls[2]
        assert [m["role"] for m in resumed[-5:]] == ["assistant", "tool", "assistant", "tool", "user"]
        assert text(seq(resumed[-5], "tool_calls")[0], "function", "name") == "generate_image"
        assert "Try again" in text(resumed[-2], "content")
        assert text(seq(resumed[-1], "content")[0], "text") == f"[picture id: {made}]"

        message = db.get_chat_messages(conv["id"])[-1].id
        client.post(f"/api/chat/messages/{message}/media/{card['id']}/version", json={"index": 0})
        picked = _reply(db, conv)[1]
        assert (picked.get("prompt"), picked.get("tries_from")) == ("arms", None)

    def test_a_kept_picture_is_told_of_once(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Later turns replay the picture's call before the question, not again after it."""
        stream = FakeStream(_draw("arms"), _ask(), text_chunks("Kept."), text_chunks("Hello."))
        images = FakeImages()
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        monkeypatch.setattr(openrouter, "generate_image", images)
        _send(client, conv)
        _answer(client, conv, db, "Keep it")
        assert (_reply(db, conv)[0], len(images.calls)) == ("One arm.\n\nKept.", 1)
        body = {"content": "thanks", "mode": "text", **SETTINGS}
        sse_events(client.post(f"/api/chat/conversations/{conv['id']}/messages", json=body))
        called = [
            text(c, "function", "name")
            for m in stream.calls[3].messages
            if m.get("tool_calls")
            for c in seq(m, "tool_calls")
        ]
        assert called == ["generate_image", "ask_user"]

    def test_a_picture_called_for_without_asking_is_not_made(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The reply is written instead."""
        monkeypatch.setattr(
            openrouter, "stream_chat", FakeStream(_draw("arms"), _draw("two arms"), text_chunks("Here."))
        )
        images = FakeImages()
        monkeypatch.setattr(openrouter, "generate_image", images)
        _send(client, conv)
        assert (_reply(db, conv)[0], len(images.calls)) == ("Here.", 1)

    def test_a_failed_second_try_shows(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The user asked for it, so its failure is in view, with the first picture a step back."""
        stream = FakeStream(_draw("arms"), _ask(), _draw("two arms"), text_chunks("It failed."))
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        monkeypatch.setattr(openrouter, "generate_image", FakeImages(fail_from=1))
        _send(client, conv)
        _answer(client, conv, db, "Try again")
        words, card = _reply(db, conv)
        assert (words, card.get("status")) == ("One arm.\n\nIt failed.", "error")
        assert [v.get("prompt") for v in must(card.get("versions"))] == ["arms"]

    def test_a_right_picture_is_not_made_again(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No second call: its words are the reply, and there is nothing to pick."""
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(_draw("arms"), text_chunks("Here.")))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        _send(client, conv)
        words, card = _reply(db, conv)
        assert (words, card.get("tries_from"), card.get("versions")) == ("Here.", None, None)

    @pytest.mark.parametrize(("answer", "words"), [("OK", "Drawing."), ("One arm.", "Drawing.\n\nOne arm.")])
    def test_words_already_written_are_only_added_to_when_there_is_something_to_say(
        self,
        client: TestClient,
        conv: ConversationOut,
        db: MetadataDB,
        monkeypatch: pytest.MonkeyPatch,
        answer: str,
        words: str,
    ) -> None:
        """A bare OK is not shown."""
        both = [*text_chunks("Drawing."), *_draw("arms")]
        monkeypatch.setattr(openrouter, "stream_chat", FakeStream(both, text_chunks(answer)))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        _send(client, conv)
        assert _reply(db, conv)[0] == words

    def test_a_look_that_fails_does_not_break_the_reply(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The reply is written as it is without the setting."""
        turns = iter([_draw("arms"), None, list(text_chunks("Here."))])

        def stream() -> Iterator[ChatChunk]:
            chunks = next(turns)
            if chunks is None:
                raise NopeError
            return iter(chunks)

        monkeypatch.setattr(openrouter, "stream_chat", stub(stream))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        _send(client, conv)
        assert _reply(db, conv)[0] == "Here."

    @pytest.mark.parametrize("model", [{"input_modalities": ["text"]}, {"max_images": 2}])
    def test_a_model_that_cannot_take_the_pictures_is_not_shown_them(
        self,
        client: TestClient,
        conv: ConversationOut,
        db: MetadataDB,
        monkeypatch: pytest.MonkeyPatch,
        model: ModelEntry,
    ) -> None:
        """One without vision, or with room for too few, replies as before."""
        entry: ModelEntry = {
            "id": SETTINGS["text_model"],
            "supports_tools": True,
            "input_modalities": ["text", "image"],
            **model,
        }
        chat_catalogue.seed_models({"text": [entry], "image": [], "video": []})
        stream = FakeStream(_draw("arms"), text_chunks("Here."))
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        _send(client, conv)
        assert _reply(db, conv)[0] == "Here."
        assert "the picture you just made" not in json.dumps(stream.calls[1].messages)


def test_off_by_default(
    client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model isn't shown its picture, and a call it makes after it isn't run."""
    stream = FakeStream(_draw("arms"), [*text_chunks("Here."), *_draw("two arms")])
    images = FakeImages()
    monkeypatch.setattr(openrouter, "stream_chat", stream)
    monkeypatch.setattr(openrouter, "generate_image", images)
    _send(client, conv)
    assert _reply(db, conv)[0] == "Here."
    assert len(images.calls) == 1
    assert "the picture you just made" not in json.dumps(stream.calls[1].messages)
