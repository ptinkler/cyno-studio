"""Tests for web.characters — characters shared by chat and generations."""

import itertools
import json
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import TypedDict

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image

import web.characters as characters_mod
import web.chat as chat_pkg
import web.core.config as config
from tests.chat_fixtures import SETTINGS, ConversationOut, png_bytes, sse_events, text_chunks, tool_chunks
from tests.chat_support import FakeStream, loads_object
from tests.jsonpath import dig, flag, integer, must, obj, seq, text
from tests.stubs import stub
from web.chat import catalogue as chat_catalogue
from web.core.metadata import MediaItem, MetadataDB
from web.providers import ImageRequest, StreamOptions, VideoRequest, openrouter
from web.types import ChatChunk, JsonValue, ModelEntry, VideoJob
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
    """Only the chat model sees the attached characters; it names the pictures it wants by id."""

    def _attach(self, client: TestClient, conv: ConversationOut, *chars: CharacterOut) -> None:
        client.patch(f"/api/chat/conversations/{conv['id']}", json={"character_ids": [c["id"] for c in chars]})

    def test_chat_model_sees_each_character_and_their_tagged_pictures(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The cast and one grid each, tagged with its ids, lead the first message; the tool takes ids."""
        linh = _make(client, images=2)
        self._attach(client, conv, linh)
        seen = _capture_chat(monkeypatch)
        sse_events(_post(client, conv, "hi"))
        first = next(m for m in seen.messages if dig(m, "role") == "user")
        parts = seq(first, "content")
        texts = [dig(p, "text") for p in parts]
        assert texts[0] == "Characters in this chat:\n- Linh: Short black hair, red scarf"
        grid = f"c{linh['id']}"
        assert must(texts[1]) == (
            f"[picture id: {grid}] Linh, a grid of 2 pictures: {grid}-1 left, {grid}-2 right. Reference {grid} "
            "(the whole grid) unless one picture alone suits the shot better; then use that one's id."
        )
        assert [dig(p, "type") for p in parts] == ["text", "text", "image_url", "text"]
        assert texts[-1] == "hi"
        image_tool = _find_tool(seen.tools, "generate_image")
        assert dig(image_tool, "function", "parameters", "properties", "references", "type") == "array"
        assert dig(image_tool, "function", "parameters", "properties", "characters") is None

    def test_the_pictures_the_model_names_go_in_its_order_with_its_prompt(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A chat picture and a character's picture, by id: both go, in that order, and nothing is added."""
        linh = _make(client, images=2)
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
        args = {"prompt": "A beach", "references": ["g", f"c{linh['id']}-2"]}
        replies = iter([tool_chunks("generate_image", args), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        item = _item(sse_events(_post(client, conv, "go")))
        assert got.prompt == "A beach"
        assert dig(item, "params", "refs") == ["g.png", f"char:{linh['id']}/{linh['images'][1]}"]
        assert "characters" not in obj(item, "params")
        assert len(must(got.input_images)) == 2

    def _asked(
        self, client: TestClient, conv: ConversationOut, monkeypatch: pytest.MonkeyPatch, tool: str, refs: list[str]
    ) -> dict[str, JsonValue]:
        """The settings on the card made when the chat model calls `tool` with these picture ids."""
        replies = iter([tool_chunks(tool, {"prompt": "A beach", "references": list(refs)}), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        return obj(_item(sse_events(_post(client, conv, "go"))), "params")

    @pytest.mark.parametrize("named", [["c{}"], ["c{}-1", "c{}-2"], ["c{}", "c{}-2"]])
    def test_the_grid_goes_as_one_picture_and_outlives_the_look(
        self,
        client: TestClient,
        conv: ConversationOut,
        chat: None,
        monkeypatch: pytest.MonkeyPatch,
        named: list[str],
    ) -> None:
        """The grid, or several pictures of one character, is one file in the chat, kept when the look changes."""
        linh = _make(client, images=3)
        self._attach(client, conv, linh)
        got = _capture_images(monkeypatch)
        params = self._asked(client, conv, monkeypatch, "generate_image", [n.format(linh["id"]) for n in named])
        assert len(must(got.input_images)) == 1
        (ref,) = seq(params, "refs")
        client.delete(f"/api/characters/{linh['id']}")
        with Image.open(chat_pkg.conversation_dir(conv["id"]) / str(ref)) as grid:
            assert grid.width == grid.height == 2048

    def test_each_character_sends_one_picture(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """One character's single picture and another's grid go side by side; a lone picture is its own grid."""
        linh, bao, kim = _make(client, images=2), _make(client, name="Bao", images=2), _make(client, "Kim", images=1)
        self._attach(client, conv, linh, bao, kim)
        _capture_images(monkeypatch)
        ids = [f"c{linh['id']}-2", f"c{bao['id']}", f"c{kim['id']}"]
        refs = seq(self._asked(client, conv, monkeypatch, "generate_image", ids), "refs")
        assert refs[0] == f"char:{linh['id']}/{linh['images'][1]}"
        assert str(refs[1]).startswith("up_")
        assert refs[2] == f"char:{kim['id']}/{kim['images'][0]}"

    @pytest.mark.parametrize(
        ("model", "grid"),
        [
            ({"frame_images": ["first_frame"]}, False),
            ({"frame_images": ["first_frame"], "reference_images": True}, False),
            ({"frame_images": [], "reference_images": True}, True),
        ],
    )
    def test_a_video_never_opens_on_the_grid(
        self,
        client: TestClient,
        conv: ConversationOut,
        chat: None,
        monkeypatch: pytest.MonkeyPatch,
        model: ModelEntry,
        *,
        grid: bool,
    ) -> None:
        """An opening frame is the character's main picture; a model that only looks at pictures takes the grid."""
        entry: ModelEntry = {"id": SETTINGS["video_model"], **model}
        chat_catalogue.seed_models({"text": [], "image": [], "video": [entry]})
        linh = _make(client, images=2)
        self._attach(client, conv, linh)
        monkeypatch.setattr(openrouter, "submit_video", stub(lambda: {"id": "job1"}))
        params = self._asked(client, conv, monkeypatch, "generate_video", [f"c{linh['id']}"])
        main = f"char:{linh['id']}/{linh['images'][0]}"
        assert (params["first_frame"] != main) is grid

    @pytest.mark.parametrize(
        ("prompt", "sent"),
        [
            ("Linh waves, then Linh sits", "Linh [@image1] waves, then Linh sits"),
            ("A woman waves", "A woman waves\nLinh: [@image1]"),
        ],
    )
    @pytest.mark.parametrize("images", [1, 2])
    def test_a_video_model_with_references_gets_the_character_as_one(
        self,
        client: TestClient,
        conv: ConversationOut,
        chat: None,
        monkeypatch: pytest.MonkeyPatch,
        prompt: str,
        sent: str,
        images: int,
    ) -> None:
        """Not as its opening frame: a named reference, its mention put by the character's name."""
        entry: ModelEntry = {
            "id": SETTINGS["video_model"],
            "frame_images": ["first_frame", "last_frame"],
            "ref_mode": {"types": ["image"], "max": 4},
        }
        chat_catalogue.seed_models({"text": [], "image": [], "video": [entry]})
        linh = _make(client, name="Linh", images=images)
        self._attach(client, conv, linh)
        monkeypatch.setattr(openrouter, "submit_video", stub(lambda: {"id": "job1"}))
        call: dict[str, JsonValue] = {"prompt": prompt, "references": [f"c{linh['id']}"]}
        replies = iter([tool_chunks("generate_video", call), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        item = _item(sse_events(_post(client, conv, "go")))
        assert dig(item, "prompt") == sent
        assert dig(item, "params", "first_frame") is None
        (ref,) = seq(item, "params", "ref_items")
        assert (dig(ref, "name"), dig(ref, "type")) == ("image1", "image")
        assert text(ref, "file").startswith("up_")

    def test_no_references_sends_no_pictures(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Attached characters go nowhere by themselves: the model didn't name any picture."""
        self._attach(client, conv, _make(client, images=2))
        replies = iter([tool_chunks("generate_image", {"prompt": "A beach"}), text_chunks("Done.")])
        monkeypatch.setattr(openrouter, "stream_chat", stub(lambda: next(replies)))
        got = _capture_images(monkeypatch)
        item = _item(sse_events(_post(client, conv, "go")))
        assert got.prompt == "A beach"
        assert got.input_images is None
        assert dig(item, "params", "refs") == []

    @pytest.mark.parametrize(
        ("references", "error"),
        [
            (["nope"], "No picture with id nope in this chat"),
            ("g", "references must be a list of picture ids"),
            (["g", "h"], "The selected model takes at most 1 pictures; 2 were named"),
        ],
    )
    def test_a_bad_reference_is_an_error_the_model_reads(
        self,
        client: TestClient,
        conv: ConversationOut,
        chat: None,
        db: MetadataDB,
        monkeypatch: pytest.MonkeyPatch,
        references: JsonValue,
        error: str,
    ) -> None:
        """Nothing is made, and the tool's answer says why, as it is."""
        chat_catalogue.seed_models(
            {
                "text": [],
                "video": [],
                "image": [{"id": "i/model", "input_modalities": ["text", "image"], "max_refs": 1}],
            }
        )
        for name in ("g", "h"):
            (chat_pkg.conversation_dir(conv["id"]) / f"{name}.png").write_bytes(png_bytes(color=_next_colour()))
        db.add_chat_message(conv["id"], "user", "x")
        media: list[MediaItem] = [
            {"id": n, "kind": "image", "source": "generated", "status": "done", "file": f"{n}.png", "prompt": "p"}
            for n in ("g", "h")
        ]
        db.add_chat_message(conv["id"], "assistant", "", media=media)
        stream = FakeStream(
            tool_chunks("generate_image", {"prompt": "A beach", "references": references}), text_chunks("Sorry.")
        )
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        got = _capture_images(monkeypatch)
        sse_events(_post(client, conv, "go"))
        assert got.sent_prompt is None
        answer = stream.calls[1].messages[-1]
        assert dig(answer, "role") == "tool"
        assert dig(loads_object(text(answer, "content")), "error") == error

    def test_the_tool_tells_the_model_the_new_pictures_id(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """So the model can name a picture it just made in its next call."""
        stream = FakeStream(tool_chunks("generate_image", {"prompt": "A beach"}), text_chunks("Done."))
        monkeypatch.setattr(openrouter, "stream_chat", stream)
        _capture_images(monkeypatch)
        item = _item(sse_events(_post(client, conv, "go")))
        answer = loads_object(text(stream.calls[1].messages[-1], "content"))
        assert dig(answer, "picture_id") == item["id"]

    def test_image_mode_sends_only_what_is_attached(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No model in between: attached characters don't go, and the prompt is the user's words."""
        self._attach(client, conv, _make(client), _make(client, name="Bao", images=1))
        got = _capture_images(monkeypatch)
        ev = sse_events(_post(client, conv, "both at the park", mode="image"))
        assert got.prompt == "both at the park"
        assert got.input_images is None
        assert "characters" not in _params(ev)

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

    def test_an_image_model_without_references_gets_no_references_argument(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A model that takes no pictures is not offered any to name."""
        chat_catalogue.seed_models(
            {"text": [], "video": [], "image": [{"id": "i/model", "input_modalities": ["text"]}]}
        )
        self._attach(client, conv, _make(client))
        seen = _capture_chat(monkeypatch)
        sse_events(_post(client, conv, "hi"))
        image_tool = _find_tool(seen.tools, "generate_image")
        assert dig(image_tool, "function", "parameters", "properties", "references") is None

    def test_chat_mode_tells_the_chat_model(
        self, client: TestClient, conv: ConversationOut, chat: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Words only (Redo text) still knows the cast."""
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
