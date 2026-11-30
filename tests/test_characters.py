"""Tests for web.characters — characters shared by chat and generations."""

import itertools
import json
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import TypedDict, cast

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

import web.characters as characters_mod
import web.chat as chat_pkg
import web.core.config as config
from tests.chat_fixtures import SETTINGS, ConversationOut, png_bytes, sse_events, text_chunks, tool_chunks
from tests.jsonpath import dig, flag, integer, must, obj, seq, text
from tests.stubs import stub
from web.chat import catalogue as chat_catalogue
from web.chat import generation as chat_generation
from web.chat import turn_base as chat_turn_base
from web.core.metadata import MetadataDB
from web.jsonutil import as_object
from web.providers import ImageRequest, StreamOptions, VideoRequest, openrouter
from web.types import ChatChunk, JsonValue, VideoJob
from web.uploads.files import file_to_data_url

pytest_plugins = ["tests.chat_fixtures"]

type Messages = list[dict[str, JsonValue]]
type Tools = list[dict[str, JsonValue]] | None
type Events = list[dict[str, JsonValue]]


class CharacterOut(TypedDict):
    """A character as the API returns it (the keys the tests read)."""

    id: int
    name: str
    images: list[str]
    adhoc: bool


@dataclass
class ImageCapture:
    """What the stubbed image generator was last asked for."""

    sent_prompt: str | None = None
    input_images: list[str] | None = None

    @property
    def prompt(self) -> str:
        """The prompt it received (fails the test if it was never called)."""
        return must(self.sent_prompt)


@dataclass
class ChatCapture:
    """What the stubbed chat stream was last asked for."""

    messages: Messages = field(default_factory=list)
    tools: Tools = None


_colours = itertools.count()


def _next_colour() -> str:
    """A colour no earlier image had, so no two test pictures are the same bytes."""
    n = next(_colours) + 1
    return f"rgb({n % 256},{n // 256 % 256},7)"


def _make(
    client: TestClient,
    name: str = "Linh",
    description: str = "Short black hair, red scarf",
    images: int = 1,
    **extra: JsonValue,
) -> CharacterOut:
    """Create a character through the API and add ``images`` reference images to it."""
    reply: Response = client.post("/api/characters", json={"name": name, "description": description, **extra})
    for i in range(images):
        reply = client.post(
            f"/api/characters/{integer(reply, 'id')}/images",
            files={"file": (f"{i}.png", png_bytes(color=_next_colour()), "image/png")},
        )
    return CharacterOut(
        id=integer(reply, "id"),
        name=text(reply, "name"),
        images=[text(image) for image in seq(reply, "images")],
        adhoc=flag(reply, "adhoc"),
    )


def _capture_images(monkeypatch: pytest.MonkeyPatch) -> ImageCapture:
    """Replace image generation with a stub that records the prompt and reference images."""
    got = ImageCapture()

    def generate_image(req: ImageRequest) -> tuple[list[tuple[bytes, str]], float | None]:
        got.sent_prompt = req.prompt
        got.input_images = [file_to_data_url(p) for p in req.ref_paths] or None
        return [(png_bytes(), "image/png")], None

    monkeypatch.setattr(openrouter, "generate_image", generate_image)
    return got


def _capture_chat(monkeypatch: pytest.MonkeyPatch) -> ChatCapture:
    """Replace the chat stream with a stub that records messages and tools and answers "Hi"."""
    seen = ChatCapture()

    def stream_chat(model: str, messages: Messages, options: StreamOptions | None = None) -> Iterator[ChatChunk]:
        seen.messages = messages
        seen.tools = options.tools if options else None
        return text_chunks("Hi")

    monkeypatch.setattr(openrouter, "stream_chat", stream_chat)
    return seen


def _system_texts(seen: ChatCapture) -> list[str]:
    """The text the chat model was sent besides the history: its system messages and the newest message's text."""
    system = [str(dig(m, "content")) for m in seen.messages if dig(m, "role") == "system"]
    newest = seen.messages[-1] if seen.messages else {}
    parts = dig(newest, "content")
    return system + ([str(dig(p, "text")) for p in parts if isinstance(p, dict)] if isinstance(parts, list) else [])


def _item(ev: Events) -> dict[str, JsonValue]:
    """The first media item of the last event's message."""
    return obj(ev[-1], "message", "media", 0)


def _params(ev: Events) -> dict[str, JsonValue]:
    """The generation params of the first media item of the last event's message."""
    return obj(_item(ev), "params")


def _find_tool(tools: Tools, name: str) -> dict[str, JsonValue]:
    """The tool definition called ``name``."""
    return next(t for t in must(tools) if dig(t, "function", "name") == name)


def _post(client: TestClient, conv: ConversationOut, content: str, **extra: JsonValue) -> Response:
    """Send a chat message in the conversation."""
    return client.post(f"/api/chat/conversations/{conv['id']}/messages", json={"content": content, **SETTINGS, **extra})


class TestManagement:
    """Tests for management."""

    def test_crud(self, client: TestClient) -> None:
        """Test that crud."""
        c = _make(client, images=2)
        assert c["name"] == "Linh"
        assert len(c["images"]) == 2
        assert c["adhoc"] is False
        img = client.get(f"/api/characters/{c['id']}/images/{c['images'][0]}")
        assert img.status_code == 200
        assert img.headers["content-type"] == "image/png"

        r = client.patch(f"/api/characters/{c['id']}", json={"name": " Linh Tran ", "images": [c["images"][1]]})
        assert text(r, "name") == "Linh Tran"
        assert dig(r, "images") == [c["images"][1]]
        # The dropped image's file is gone
        assert client.get(f"/api/characters/{c['id']}/images/{c['images'][0]}").status_code == 404

        assert client.delete(f"/api/characters/{c['id']}").status_code == 200
        assert client.get(f"/api/characters/{c['id']}").status_code == 404

    def test_unknown_image_in_reorder_is_rejected(self, client: TestClient) -> None:
        """Test that unknown image in reorder is rejected."""
        c = _make(client)
        assert client.patch(f"/api/characters/{c['id']}", json={"images": ["nope.png"]}).status_code == 400

    def test_image_limit(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that image limit."""
        monkeypatch.setattr(characters_mod, "MAX_IMAGES", 1)
        c = _make(client)
        r = client.post(f"/api/characters/{c['id']}/images", files={"file": ("a.png", png_bytes(), "image/png")})
        assert r.status_code == 400

    def test_copy_image_from_chat(self, client: TestClient, conv: ConversationOut, chat: None) -> None:
        """Test that copy image from chat."""
        (chat_pkg.conversation_dir(conv["id"]) / "g.png").write_bytes(png_bytes())
        c = _make(client, images=0)
        r = client.post(
            f"/api/characters/{c['id']}/images/from-chat", json={"conversation_id": conv["id"], "file": "g.png"}
        )
        assert len(seq(r, "images")) == 1
        bad = client.post(
            f"/api/characters/{c['id']}/images/from-chat", json={"conversation_id": conv["id"], "file": "../x.png"}
        )
        assert bad.status_code == 400

    def test_adhoc_characters_belong_to_their_chat(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that adhoc characters belong to their chat."""
        other_id = text(client.post("/api/chat/conversations", json={}), "id")
        saved = _make(client, name="Saved", images=0)
        adhoc = _make(client, name="Adhoc", images=0, conversation_id=conv["id"])
        assert adhoc["adhoc"] is True
        # Created in a chat = attached to it
        assert must(db.get_conversation(conv["id"])).character_ids == [adhoc["id"]]

        def names(q: str) -> list[str]:
            return [text(c, "name") for c in seq(client.get(f"/api/characters{q}"), "characters")]

        assert names(f"?conversation_id={conv['id']}") == ["Adhoc", "Saved"]
        assert names(f"?conversation_id={other_id}") == ["Saved"]
        assert names("?include_adhoc=true") == ["Adhoc", "Saved"]
        assert saved["adhoc"] is False

    def test_promote(self, client: TestClient, conv: ConversationOut) -> None:
        """Test that promote."""
        adhoc = _make(client, images=0, conversation_id=conv["id"])
        r = client.post(f"/api/characters/{adhoc['id']}/promote")
        assert flag(r, "adhoc") is False
        assert dig(r, "conversation_id") is None
        # Promoted characters survive their chat
        client.delete(f"/api/chat/conversations/{conv['id']}")
        assert client.get(f"/api/characters/{adhoc['id']}").status_code == 200

    def test_deleting_a_chat_deletes_its_adhoc_characters(self, client: TestClient, conv: ConversationOut) -> None:
        """Test that deleting a chat deletes its adhoc characters."""
        adhoc = _make(client, conversation_id=conv["id"])
        client.delete(f"/api/chat/conversations/{conv['id']}")
        assert client.get(f"/api/characters/{adhoc['id']}").status_code == 404

    def test_attach_to_chat(self, client: TestClient, conv: ConversationOut) -> None:
        """Test that attach to chat."""
        c = _make(client, images=0)
        r = client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [c["id"]]})
        assert dig(r, "character_ids") == [c["id"]]
        assert client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [999]}).status_code == 400
        # Deleting a character detaches it
        client.delete(f"/api/characters/{c['id']}")
        assert dig(client.get(f"/api/chat/conversations/{conv['id']}"), "conversation", "character_ids") == []


class TestInChat:
    """Tests for in chat."""

    def _attach(self, client: TestClient, conv: ConversationOut, *chars: CharacterOut) -> None:
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [c["id"] for c in chars]})

    def test_chat_model_is_told_the_cast_and_the_tool_takes_no_names(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that the chat model reads the attached characters and generate_image has no characters argument."""
        linh = _make(client)
        self._attach(client, conv, linh)
        seen = _capture_chat(monkeypatch)
        sse_events(_post(client, conv, "hi"))
        system = " ".join(_system_texts(seen))
        assert "Linh: Short black hair, red scarf" in system
        image_tool = _find_tool(seen.tools, "generate_image")
        assert dig(image_tool, "function", "parameters", "properties", "characters") is None

    def test_a_switched_off_character_is_not_in_the_note(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a character switched off for this prompt is left out of what the chat model reads."""
        linh, bao = _make(client), _make(client, name="Bao", description="Tall", images=1)
        self._attach(client, conv, linh, bao)
        seen = _capture_chat(monkeypatch)
        sse_events(_post(client, conv, "hi", ref_choices={"on": [], "off": [], "characters_off": [linh["id"]]}))
        system = " ".join(_system_texts(seen))
        assert "Short black hair" not in system
        assert "Tall" in system

    def test_every_attached_character_goes_with_the_image(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that every attached character's images go without the model naming anyone, and no pasted description."""
        linh, bao = _make(client, images=2), _make(client, name="Bao", description="Tall", images=1)
        self._attach(client, conv, linh, bao)
        replies = iter([tool_chunks("generate_image", {"prompt": "A beach"}, text="Here."), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        item = _item(sse_events(_post(client, conv, "go")))
        assert item["prompt"] == "A beach"  # stored as the model wrote it
        # Their photos show them: no description pasted on, just who is in which picture (mains first)
        assert got.prompt == "A beach\n\nReference images: Linh = 1, 3; Bao = 2"
        assert dig(item, "params", "characters") == [linh["id"], bao["id"]]
        assert len(must(got.input_images)) == 3

    def test_a_switched_off_character_does_not_go(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a character switched off for this prompt sends neither images nor description."""
        linh, bao = _make(client, images=2), _make(client, name="Bao", description="Tall", images=1)
        self._attach(client, conv, linh, bao)
        replies = iter([tool_chunks("generate_image", {"prompt": "A beach"}), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        choices = {"on": [], "off": [], "characters_off": [linh["id"]]}
        item = _item(sse_events(_post(client, conv, "go", ref_choices=choices)))
        assert "Linh" not in got.prompt
        assert got.prompt == "A beach\n\nReference images: Bao = 1"  # his photo goes, so no description
        assert dig(item, "params", "characters") == [bao["id"]]
        assert dig(item, "params", "refs") == [f"char:{bao['id']}/{f}" for f in bao["images"]]

    def test_the_model_has_no_say_over_the_references(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a leftover no_references argument changes nothing: what is sent is the user's choice."""
        linh = _make(client, images=2)
        self._attach(client, conv, linh)
        args = {"prompt": "Linh at the beach", "source_image": "no_references"}
        replies = iter([tool_chunks("generate_image", args), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        item = _item(sse_events(_post(client, conv, "Linh at the beach")))
        assert dig(item, "params", "refs") == [f"char:{linh['id']}/{f}" for f in linh["images"]]
        assert len(must(got.input_images)) == 2

    def test_image_mode_uses_every_attached_character(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that image mode uses every attached character."""
        linh, bao = _make(client), _make(client, name="Bao", images=1)
        self._attach(client, conv, linh, bao)
        got = _capture_images(monkeypatch)
        ev = sse_events(_post(client, conv, "both at the park", mode="image"))
        assert _params(ev)["refs"] == [
            f"char:{linh['id']}/{linh['images'][0]}",
            f"char:{bao['id']}/{bao['images'][0]}",
        ]
        assert got.prompt == "both at the park\n\nReference images: Linh = 1; Bao = 2"  # their photos go

    def test_chosen_images_come_before_the_character_mains(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An image the user switched on leads the characters' mains (see TestReferenceCaps for fewer slots)."""
        linh = _make(client)
        self._attach(client, conv, linh)
        (chat_pkg.conversation_dir(conv["id"]) / "g.png").write_bytes(png_bytes(color="blue"))
        db.add_chat_message(conv["id"], "user", "x")
        db.add_chat_message(
            conv["id"],
            "assistant",
            "",
            media=[
                {"id": "g", "kind": "image", "source": "generated", "status": "done", "file": "g.png", "prompt": "p"}
            ],
        )
        replies = iter([tool_chunks("generate_image", {"prompt": "Linh"}), text_chunks("ok")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        _capture_images(monkeypatch)
        ev = sse_events(_post(client, conv, "go", ref_choices={"on": ["g.png"], "off": []}))
        assert _params(ev)["refs"] == ["g.png", f"char:{linh['id']}/{linh['images'][0]}"]

    def test_character_refs_are_shared_round_robin(self, chat: None, client: TestClient) -> None:
        """Test that character refs are shared round robin."""
        a, b = _make(client, name="A", images=3), _make(client, name="B", images=3)

        refs = characters_mod.reference_refs(characters_mod.load([a["id"], b["id"]]), 3)
        assert refs == [
            f"char:{a['id']}/{a['images'][0]}",
            f"char:{b['id']}/{b['images'][0]}",
            f"char:{a['id']}/{a['images'][1]}",
        ]

    def test_video_mode_does_not_use_characters(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that video mode does not use characters."""
        linh = _make(client)
        self._attach(client, conv, linh)
        sent: list[str] = []

        def submit_video(req: VideoRequest) -> VideoJob:
            sent.append(req.prompt)
            return {"id": "job1"}

        monkeypatch.setattr(openrouter, "submit_video", submit_video)
        sse_events(_post(client, conv, "Linh dancing", mode="video"))
        assert sent[-1] == "Linh dancing"

    def test_image_model_without_references_does_not_use_characters(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that image model without references does not use characters."""
        chat_catalogue.seed_models(
            {"text": [], "video": [], "image": [{"id": "i/model", "input_modalities": ["text"]}]}
        )
        linh = _make(client)
        self._attach(client, conv, linh)
        got = _capture_images(monkeypatch)
        sse_events(_post(client, conv, "Linh on a bike", mode="image"))
        assert got.prompt == "Linh on a bike"
        # Still attached, for when a model that can use it is picked again
        assert must(db.get_conversation(conv["id"])).character_ids == [linh["id"]]

    def test_chat_model_without_tools_is_not_told_in_auto(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that chat model without tools is not told in auto."""
        chat_catalogue.seed_models(
            {
                "image": [],
                "video": [],
                "text": [{"id": "t/model", "supports_tools": False, "input_modalities": ["text"]}],
            },
        )
        self._attach(client, conv, _make(client))
        seen = _capture_chat(monkeypatch)
        sse_events(_post(client, conv, "hi"))
        assert not any("Linh" in system for system in _system_texts(seen))

    def test_chat_mode_tells_the_chat_model(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that chat mode tells the chat model."""
        self._attach(client, conv, _make(client))
        seen = _capture_chat(monkeypatch)
        sse_events(_post(client, conv, "hi", mode="text"))
        assert any("Linh: Short black hair" in system for system in _system_texts(seen))


class TestUseByName:
    """Only characters the user attached are used — a name coming up never attaches one."""

    def test_model_is_not_told_about_unattached_characters(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that model is not told about unattached characters."""
        _make(client, name="Linh")
        seen = _capture_chat(monkeypatch)
        sse_events(_post(client, conv, "hi"))
        assert "Linh" not in json.dumps(seen.messages)
        assert "Linh" not in json.dumps(seen.tools)

    def test_naming_an_unattached_character_neither_uses_nor_attaches_it(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that naming an unattached character neither uses nor attaches it."""
        _make(client)
        replies = iter(
            [
                tool_chunks("generate_image", {"prompt": "Linh at the beach"}),
                text_chunks("Here she is."),
            ]
        )
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        ev = sse_events(_post(client, conv, "use Linh, at the beach"))
        assert "Short black hair" not in got.prompt
        assert not got.input_images
        assert not any(dig(e, "type") == "characters" for e in ev)
        assert must(db.get_conversation(conv["id"])).character_ids == []

    def test_image_mode_ignores_unattached_names(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that image mode ignores unattached names."""
        _make(client)
        _capture_images(monkeypatch)
        ev = sse_events(_post(client, conv, "linh on a bike", mode="image"))
        assert "characters" not in _params(ev)
        assert must(db.get_conversation(conv["id"])).character_ids == []

    def test_an_attached_character_goes_without_being_named(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that an attached character goes with the image though the prompt never names her."""
        linh = _make(client)
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [linh["id"]]})
        replies = iter([tool_chunks("generate_image", {"prompt": "A woman reading in a café"}), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        _capture_images(monkeypatch)
        ev = sse_events(_post(client, conv, "go"))
        assert _params(ev)["characters"] == [linh["id"]]

    def test_create_character_from_the_latest_image_then_draw_them(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that create character from the latest image then draw them."""
        (chat_pkg.conversation_dir(conv["id"]) / "g.png").write_bytes(png_bytes())
        db.add_chat_message(conv["id"], "user", "draw a girl")
        db.add_chat_message(
            conv["id"],
            "assistant",
            "Here.",
            media=[
                {
                    "id": "g",
                    "kind": "image",
                    "source": "generated",
                    "status": "done",
                    "file": "g.png",
                    "prompt": "a girl",
                }
            ],
        )
        replies = iter(
            [
                tool_chunks("create_character", {"name": "Mai", "description": "Freckles, yellow raincoat"}),
                tool_chunks("generate_image", {"prompt": "Mai in the rain"}, call_id="c2"),
                text_chunks("Here's Mai again."),
            ]
        )
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        ev = sse_events(_post(client, conv, "make her a character called Mai and draw her in the rain"))
        mai = next(c for c in db.list_characters() if c.name == "Mai")
        assert mai.conversation_id == conv["id"]
        assert len(mai.images) == 1
        assert got.prompt == "Mai in the rain\n\nReference images: Mai = 1"  # her photo goes
        # Her image is the chat's latest picture (she was made from it), so it goes once
        assert _params(ev)["refs"] == [f"char:{mai.id}/{mai.images[0]}"]

    def _chat_image(self, chat: None, conv: ConversationOut, db: MetadataDB) -> None:
        (chat_pkg.conversation_dir(conv["id"]) / "g.png").write_bytes(png_bytes())
        db.add_chat_message(conv["id"], "user", "draw a girl")
        db.add_chat_message(
            conv["id"],
            "assistant",
            "Here.",
            media=[{"id": "g", "kind": "image", "source": "generated", "status": "done", "file": "g.png"}],
        )

    def _run(
        self, client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch, *calls: Iterator[ChatChunk]
    ) -> list[dict[str, JsonValue]]:
        replies = iter([*calls, text_chunks("Done.")])
        results: list[dict[str, JsonValue]] = []

        def stream(model: str, messages: Messages, options: StreamOptions | None = None) -> Iterator[ChatChunk]:
            results.extend(
                as_object(cast("object", json.loads(text(m, "content")))) for m in messages if dig(m, "role") == "tool"
            )
            return next(replies)

        monkeypatch.setattr(openrouter, "stream_chat", stream)
        sse_events(_post(client, conv, "go"))
        return results

    def test_create_character_needs_an_image(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that create character needs an image."""
        results = self._run(client, conv, monkeypatch, tool_chunks("create_character", {"name": "Mai"}))
        assert "no image" in text(results[0], "error")

    def test_a_library_name_doesnt_stop_a_chat_making_its_own(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Names needn't be unique: a library Linh not in this chat is someone else."""
        library = _make(client, name="Linh")
        self._chat_image(chat, conv, db)
        results = self._run(client, conv, monkeypatch, tool_chunks("create_character", {"name": "Linh"}))
        assert results[0]["ok"]
        linhs = [c for c in db.list_characters() if c.name == "Linh"]
        assert len(linhs) == 2
        own = next(c for c in linhs if c.id != library["id"])
        assert own.conversation_id == conv["id"]

    def test_a_name_already_in_this_chat_is_used_not_made_again(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that the model is told to use the chat's Linh rather than making another."""
        linh = _make(client, name="Linh")
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [linh["id"]]})
        self._chat_image(chat, conv, db)
        results = self._run(client, conv, monkeypatch, tool_chunks("create_character", {"name": "linh"}))
        assert "already one of this chat's characters" in text(results[0], "error")
        assert len([c for c in db.list_characters() if c.name == "Linh"]) == 1


def _pin_media(n: int) -> list[dict[str, JsonValue]]:
    """``n`` generated-image media items, p0 to p{n-1}."""
    return [
        {
            "id": f"p{i}",
            "kind": "image",
            "source": "generated",
            "status": "done",
            "file": f"p{i}.png",
            "prompt": "x",
        }
        for i in range(n)
    ]


class TestReferenceCaps:
    """What the user picked and the characters all go, in priority order; only the image model's maximum trims it."""

    def test_chosen_images_and_characters_all_go_mains_first(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that with no model maximum every chosen image and character image goes, the mains early."""
        linh, bao = _make(client, images=5), _make(client, name="Bao", images=4)
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [linh["id"], bao["id"]]})
        # 4 chosen chat images and 9 character images: the slider's number go in all
        db.add_chat_message(conv["id"], "user", "pics")
        for i in range(8):
            (chat_pkg.conversation_dir(conv["id"]) / f"p{i}.png").write_bytes(png_bytes(color=f"rgb({i * 20},90,90)"))
        db.add_chat_message(conv["id"], "assistant", "ok", media=_pin_media(8))
        got = _capture_images(monkeypatch)
        choices = {"on": [f"p{i}.png" for i in range(4)], "off": []}
        ev = sse_events(_post(client, conv, "both", mode="image", ref_choices=choices))
        refs = [text(r) for r in seq(_params(ev), "refs")]
        assert len(refs) == 4 + 5 + 4
        assert refs[:4] == ["p0.png", "p1.png", "p2.png", "p3.png"]
        assert refs[4:6] == [
            f"char:{linh['id']}/{linh['images'][0]}",
            f"char:{bao['id']}/{bao['images'][0]}",
        ]  # the mains
        assert len(must(got.input_images)) == len(refs)

    def test_every_chosen_chat_image_goes(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that images switched on are not capped (only the recent ones that go by themselves are)."""
        db.add_chat_message(conv["id"], "user", "pics")
        for i in range(8):
            (chat_pkg.conversation_dir(conv["id"]) / f"p{i}.png").write_bytes(png_bytes(color=f"rgb({i * 20},90,90)"))
        db.add_chat_message(conv["id"], "assistant", "ok", media=_pin_media(8))
        monkeypatch.setattr(openrouter, "generate_image", stub(lambda: ([(png_bytes(), "image/png")], None)))
        choices = {"on": [f"p{i}.png" for i in range(8)], "off": []}
        ev = sse_events(_post(client, conv, "go", mode="image", ref_choices=choices))
        assert len(seq(_params(ev), "refs")) == 8

    def _pins(self, chat: None, db: MetadataDB, conv: ConversationOut, n: int) -> None:
        db.add_chat_message(conv["id"], "user", "pics")
        for i in range(n):
            (chat_pkg.conversation_dir(conv["id"]) / f"p{i}.png").write_bytes(png_bytes(color=f"rgb({i * 20},90,90)"))
        db.add_chat_message(conv["id"], "assistant", "ok", media=_pin_media(n))

    def _send_image(
        self,
        client: TestClient,
        conv: ConversationOut,
        chat: None,
        monkeypatch: pytest.MonkeyPatch,
        max_refs: int,
        **settings: JsonValue,
    ) -> dict[str, JsonValue]:
        real = chat_catalogue.model_info

        def fake_info(kind: str, mid: str | None) -> chat_catalogue.ModelInfo | None:
            if kind == "image":
                return {"input_modalities": ["text", "image"], "max_refs": max_refs}
            return real(kind, mid)

        # model_info is read in both the turn (ref caps) and generation (modality) modules
        monkeypatch.setattr(chat_turn_base, "model_info", fake_info)
        monkeypatch.setattr(chat_generation, "model_info", fake_info)
        monkeypatch.setattr(openrouter, "generate_image", stub(lambda: ([(png_bytes(), "image/png")], None)))
        return _params(sse_events(_post(client, conv, "go", mode="image", **settings)))

    def test_a_model_maximum_keeps_room_for_chat_images(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Chosen chat images first, then each character's main image, then their other images."""
        a, b = _make(client, name="A", images=3), _make(client, name="B", images=3)
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [a["id"], b["id"]]})
        self._pins(chat, db, conv, 2)
        chosen: dict[str, JsonValue] = {"on": ["p0.png", "p1.png"], "off": []}
        params = self._send_image(client, conv, chat, monkeypatch, max_refs=4, ref_choices=chosen)

        def ref(c: CharacterOut, i: int) -> str:
            return f"char:{c['id']}/{c['images'][i]}"

        assert params["refs"] == ["p0.png", "p1.png", ref(a, 0), ref(b, 0)]
        assert params["refs_dropped"] == [ref(a, 1), ref(b, 1), ref(a, 2), ref(b, 2)]

    def test_composer_picks_switch_references_on_and_off(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that composer picks switch references on and off."""
        a = _make(client, name="A", images=3)
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [a["id"]]})
        self._pins(chat, db, conv, 2)

        def ref(i: int) -> str:
            return f"char:{a['id']}/{a['images'][i]}"

        choices: dict[str, JsonValue] = {
            "on": [ref(2), "p0.png", "p1.png", "not-a-candidate.png"],
            "off": [ref(0), "p1.png"],
        }
        params = self._send_image(client, conv, chat, monkeypatch, max_refs=2, ref_choices=choices)
        # The ones switched on go first; switched-off ones never go
        assert params["refs"] == [ref(2), "p0.png"]
        assert params["refs_dropped"] == [ref(1)]
        # Per prompt: not kept with the chat
        assert (
            dig(client.get(f"/api/chat/conversations/{conv['id']}"), "conversation", "settings", "ref_choices") is None
        )


class TestNoDuplicateImages:
    """A character keeps one copy of a picture, and a picture taken from a chat is linked, not copied."""

    def test_the_same_picture_twice_is_added_once(self, client: TestClient, chat: None) -> None:
        """Uploading a reference image the character already has changes nothing."""
        linh = _make(client)
        files = {"file": ("a.png", png_bytes(color="rgb(1,1,1)"), "image/png")}
        first = client.post(f"/api/characters/{linh['id']}/images", files=files)
        assert len(seq(first, "images")) == 2
        files = {"file": ("b.png", png_bytes(color="rgb(1,1,1)"), "image/png")}
        same = client.post(f"/api/characters/{linh['id']}/images", files=files)
        assert len(seq(same, "images")) == 2  # the second upload was the same picture

    def test_deleting_a_chat_keeps_the_image_a_saved_character_took_from_it(
        self, client: TestClient, conv: ConversationOut, chat: None
    ) -> None:
        """The character has its own name for the picture, so the chat's files going leaves it."""
        linh = _make(client, images=0)
        (chat_pkg.conversation_dir(conv["id"]) / "g.png").write_bytes(png_bytes(color="rgb(9,9,9)"))
        taken = client.post(
            f"/api/characters/{linh['id']}/images/from-chat", json={"conversation_id": conv["id"], "file": "g.png"}
        )
        kept = characters_mod.char_dir(linh["id"]) / text(seq(taken, "images")[0])
        assert client.delete(f"/api/chat/conversations/{conv['id']}?delete_media=true").status_code == 200
        gone = config.ROOT_DIR / "chat" / f".deleting-{conv['id']}"
        deadline = time.monotonic() + 5
        while gone.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not (config.ROOT_DIR / "chat" / conv["id"]).exists()
        assert kept.read_bytes() == png_bytes(color="rgb(9,9,9)")

    def test_the_delete_dialog_names_the_characters_that_go_with_the_chat(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB, chat: None
    ) -> None:
        """Characters made in the chat and not saved are listed; a saved one is not."""
        db.create_character("Throwaway", conversation_id=conv["id"])
        db.create_character("Saved")
        info = client.get(f"/api/chat/conversations/{conv['id']}/delete-info")
        assert dig(info, "characters") == ["Throwaway"]


class TestDescriptionOnlyWithoutPhotos:
    """A character's description is pasted onto the prompt only when no photo of theirs goes with it."""

    def test_images_switched_off_send_the_description(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that with her images switched off her description goes instead, and only hers."""
        linh, bao = _make(client, images=1), _make(client, name="Bao", description="Tall", images=1)
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [linh["id"], bao["id"]]})
        replies = iter([tool_chunks("generate_image", {"prompt": "A beach"}), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        off = [f"char:{linh['id']}/{f}" for f in linh["images"]]
        sse_events(_post(client, conv, "go", ref_choices={"on": [], "off": off}))
        assert "Linh: Short black hair" in got.prompt
        assert "Reference images: Bao = 1" in got.prompt  # his photo goes: labelled, not described
        assert "Bao: Tall" not in got.prompt

    def test_the_chat_model_is_told_the_cast_as_plain_information(self, chat: None, db: MetadataDB) -> None:
        """Test that the chat model's note lists the cast without the image model's instructions."""
        linh = db.create_character("Linh", "Short black hair, red scarf")
        note = chat_generation.characters_note([linh])
        assert note == "Characters in this chat:\n- Linh: Short black hair, red scarf"


def test_photo_labels_number_the_pictures_as_sent(chat: None, db: MetadataDB) -> None:
    """Test that each character is matched to the numbers of their pictures, counting every reference sent."""
    linh, bao = db.create_character("Linh"), db.create_character("Bao")
    refs = ["scene.png", f"char:{linh.id}/a.png", f"char:{bao.id}/b.png", f"char:{linh.id}/c.png"]
    assert characters_mod.photo_labels([linh, bao], refs) == "Reference images: Linh = 2, 4; Bao = 3"
    assert characters_mod.photo_labels([linh, bao], ["scene.png"]) == ""
