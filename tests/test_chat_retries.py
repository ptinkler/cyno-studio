"""Tests for web.chat.turn_review: the chat model looks at its picture and may try once more."""

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tests.chat_fixtures import SETTINGS, ConversationOut, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeImages, FakeStream, NopeError
from tests.jsonpath import dig, must, seq, text
from tests.stubs import stub
from web.chat import catalogue as chat_catalogue
from web.core.metadata import MediaItem, MetadataDB
from web.providers import openrouter
from web.types import ChatChunk, JsonValue, ModelEntry

pytest_plugins = ["tests.chat_fixtures"]


@pytest.fixture
def allowed(client: TestClient, chat: None) -> None:
    """The setting, switched on."""
    assert dig(client.put("/api/chat/settings/allow-retries", json={"allow_retries": True}), "allow_retries") is True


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


def _last_words(messages: list[dict[str, JsonValue]]) -> str:
    return text(seq(messages[-1], "content")[-1], "text")


@pytest.mark.usefixtures("allowed")
class TestAllowed:
    """With the setting on."""

    def test_both_tries_stay_on_the_card_until_one_is_picked(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The model sees its picture, tries again from it, and compares; picking the first makes it the real one."""
        stream = FakeStream(_draw("arms"), _draw("two arms"), text_chunks("The second has both arms."))
        images = FakeImages()
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        monkeypatch.setattr(openrouter, "generate_image", images)
        _send(client, conv)
        words, card = _reply(db, conv)
        assert words == "The second has both arms."
        assert [c.prompt for c in images.calls] == ["arms", "two arms"]
        (first,) = must(card.get("versions"))
        assert (first.get("prompt"), card.get("prompt"), card.get("tries_from")) == ("arms", "two arms", 0)
        look = stream.calls[1].messages
        assert dig(seq(look[-1], "content")[1], "type") == "image_url"
        assert "call generate_image once more" in _last_words(look)
        assert "second try" in _last_words(stream.calls[2].messages)
        message = db.get_chat_messages(conv["id"])[-1].id
        client.post(f"/api/chat/messages/{message}/media/{card['id']}/version", json={"index": 0})
        picked = _reply(db, conv)[1]
        assert (picked.get("prompt"), picked.get("tries_from")) == ("arms", None)

    def test_the_second_try_can_start_from_the_first(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The id it was shown names the first picture's file."""

        def replies() -> list[ChatChunk]:
            made = db.get_chat_messages(conv["id"])[-1].media
            return _draw("two arms", made[0]["id"]) if made else _draw("arms")

        turns = iter([replies, replies, lambda: list(text_chunks("Done."))])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: iter(next(turns)())))
        monkeypatch.setattr(openrouter, "generate_image", FakeImages())
        _send(client, conv)
        card = _reply(db, conv)[1]
        assert must(card.get("params"))["refs"] == [must(card.get("versions"))[0].get("file")]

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

    def test_a_failed_second_try_leaves_the_first_showing(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The failure is kept behind the arrows and the model is told."""
        stream = FakeStream(_draw("arms"), _draw("two arms"), text_chunks("One arm is missing."))
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        monkeypatch.setattr(openrouter, "generate_image", FakeImages(fail_from=1))
        _send(client, conv)
        words, card = _reply(db, conv)
        assert words == "One arm is missing."
        assert (card.get("status"), card.get("prompt"), card.get("tries_from")) == ("done", "arms", None)
        assert [v.get("status") for v in must(card.get("versions"))] == ["error"]
        assert "could not be made" in text(stream.calls[2].messages[-1], "content")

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
        assert "once more" not in json.dumps(stream.calls[1].messages)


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
    assert "once more" not in json.dumps(stream.calls[1].messages)
