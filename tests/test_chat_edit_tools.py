"""The chat model's tools for changing this chat's own characters and instructions."""

import json
from collections.abc import Iterator
from typing import cast

import pytest
from fastapi.testclient import TestClient

import web.chat as chat_pkg
from tests.chat_fixtures import SETTINGS, ConversationOut, png_bytes, sse_events, text_chunks, tool_chunks
from tests.jsonpath import dig, must, rows, text
from web.core.metadata import MetadataDB
from web.jsonutil import as_object
from web.providers import StreamOptions, openrouter
from web.types import ChatChunk, JsonValue

pytest_plugins = ["tests.chat_fixtures"]

type Results = list[dict[str, JsonValue]]


def _run(
    client: TestClient,
    conv: ConversationOut,
    monkeypatch: pytest.MonkeyPatch,
    *calls: Iterator[ChatChunk],
) -> tuple[Results, list[dict[str, JsonValue]]]:
    """Send a message whose reply makes these tool calls; the tool results the model saw, and the stream events."""
    replies = iter([*calls, text_chunks("Done.")])
    results: Results = []

    def stream(
        model: str, messages: list[dict[str, JsonValue]], options: StreamOptions | None = None
    ) -> Iterator[ChatChunk]:
        results.clear()
        results.extend(
            as_object(cast("object", json.loads(text(m, "content")))) for m in messages if dig(m, "role") == "tool"
        )
        return next(replies)

    monkeypatch.setattr(openrouter, "stream_chat", stream)
    events = sse_events(
        client.post(
            f"/api/chat/conversations/{conv['id']}/messages", json={"content": "go", "mode": "auto", **SETTINGS}
        )
    )
    return results, events


def _chat_image(conv: ConversationOut, db: MetadataDB) -> None:
    (chat_pkg.conversation_dir(conv["id"]) / "g.png").write_bytes(png_bytes())
    db.add_chat_message(conv["id"], "user", "draw a girl")
    db.add_chat_message(
        conv["id"],
        "assistant",
        "Here.",
        media=[{"id": "g", "kind": "image", "source": "generated", "status": "done", "file": "g.png"}],
    )


class TestInstructions:
    """Instructions: chat-only by default, and the model can list, edit and remove them."""

    def _attach(self, db: MetadataDB, conv: ConversationOut, *, chat_only: bool, name: str = "Rules") -> int:
        item = db.save_instruction(name=name, content="old", conversation_id=conv["id"] if chat_only else None)
        db.update_conversation(
            conv["id"], instruction_ids=[*must(db.get_conversation(conv["id"])).instruction_ids, item.id]
        )
        return item.id

    def test_list_shows_text_and_scope(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The model reads back each instruction's full text and whether it is chat-only."""
        self._attach(db, conv, chat_only=True, name="Mine")
        self._attach(db, conv, chat_only=False, name="Shared")
        results, _ = _run(client, conv, monkeypatch, tool_chunks("list_instructions", {}))
        listed = {text(i, "name"): text(i, "scope") for i in rows(results[0], "instructions")}
        assert listed == {"Mine": "this chat", "Shared": "library"}

    def test_update_changes_a_chat_only_instruction_in_place(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that update changes a chat-only instruction in place."""
        iid = self._attach(db, conv, chat_only=True)
        _, ev = _run(client, conv, monkeypatch, tool_chunks("update_instruction", {"name": "rules", "content": "new"}))
        assert must(db.get_instruction(iid)).content == "new"
        assert len(db.list_instructions()) == 1
        assert [e["instruction_ids"] for e in ev if e["type"] == "instructions"] == [[iid]]

    def test_update_of_a_library_instruction_makes_a_chat_copy(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The library one stays as it is for other chats; this chat gets its own edited copy."""
        iid = self._attach(db, conv, chat_only=False)
        _run(client, conv, monkeypatch, tool_chunks("update_instruction", {"name": "Rules", "content": "new"}))
        assert must(db.get_instruction(iid)).content == "old"
        copy = next(i for i in db.list_instructions() if i.id != iid)
        assert (copy.content, copy.conversation_id) == ("new", conv["id"])
        assert must(db.get_conversation(conv["id"])).instruction_ids == [copy.id]

    def test_delete_removes_chat_only_but_only_detaches_library(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that delete removes chat-only but only detaches library."""
        mine = self._attach(db, conv, chat_only=True, name="Mine")
        shared = self._attach(db, conv, chat_only=False, name="Shared")
        _run(
            client,
            conv,
            monkeypatch,
            tool_chunks("delete_instruction", {"name": "Mine"}),
            tool_chunks("delete_instruction", {"name": "Shared"}, call_id="c2"),
        )
        assert db.get_instruction(mine) is None
        assert db.get_instruction(shared) is not None
        assert must(db.get_conversation(conv["id"])).instruction_ids == []

    def test_unknown_name_lists_the_chats_instructions(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that unknown name lists the chats instructions."""
        self._attach(db, conv, chat_only=True)
        results, _ = _run(client, conv, monkeypatch, tool_chunks("delete_instruction", {"name": "Nope"}))
        assert "This chat's instructions: Rules" in text(results[0], "error")

    def test_deleting_the_chat_deletes_its_chat_only_instructions(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that deleting the chat deletes its chat-only instructions."""
        self._attach(db, conv, chat_only=True, name="Mine")
        self._attach(db, conv, chat_only=False, name="Shared")
        client.delete(f"/api/chat/conversations/{conv['id']}")
        assert [i.name for i in db.list_instructions()] == ["Shared"]

    def test_promote_makes_it_a_library_instruction(
        self, client: TestClient, conv: ConversationOut, db: MetadataDB
    ) -> None:
        """Test that promote makes it a library instruction."""
        iid = self._attach(db, conv, chat_only=True)
        reply = client.post(f"/api/chat/instructions/{iid}/promote")
        assert reply.json()["chat_only"] is False
        assert must(db.get_instruction(iid)).conversation_id is None


class TestCharacters:
    """Characters: the model can revise and remove this chat's own, but not library ones."""

    def test_update_changes_name_description_and_images(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that update changes name description and images."""
        _chat_image(conv, db)
        char = db.create_character("Silver", "old look", conv["id"])
        db.update_conversation(conv["id"], character_ids=[char.id])
        results, ev = _run(
            client,
            conv,
            monkeypatch,
            tool_chunks(
                "update_character",
                {"name": "silver", "new_name": "Silverstreak", "description": "new look", "images": 1},
            ),
        )
        assert must(db.get_character(char.id)).name == "Silverstreak"
        assert must(db.get_character(char.id)).description == "new look"
        assert len(must(db.get_character(char.id)).images) == 1
        assert any(e["type"] == "characters" for e in ev)
        assert results[0]["ok"]

    def test_update_of_a_library_character_makes_a_chat_copy(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The library character is unchanged for other chats; this chat gets its own edited copy."""
        lib = db.create_character("Linh", "x")
        db.update_conversation(conv["id"], character_ids=[lib.id])
        _run(client, conv, monkeypatch, tool_chunks("update_character", {"name": "Linh", "description": "y"}))
        assert must(db.get_character(lib.id)).description == "x"
        copy = next(c for c in db.list_characters() if c.id != lib.id)
        assert (copy.description, copy.conversation_id) == ("y", conv["id"])
        assert must(db.get_conversation(conv["id"])).character_ids == [copy.id]

    def test_delete_of_a_library_character_only_detaches_it(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that delete of a library character only detaches it."""
        lib = db.create_character("Linh", "x")
        db.update_conversation(conv["id"], character_ids=[lib.id])
        _run(client, conv, monkeypatch, tool_chunks("delete_character", {"name": "Linh"}))
        assert db.get_character(lib.id) is not None
        assert must(db.get_conversation(conv["id"])).character_ids == []

    def test_delete_removes_the_chats_character(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that delete removes the chats character."""
        char = db.create_character("Silver", "x", conv["id"])
        db.update_conversation(conv["id"], character_ids=[char.id])
        _run(client, conv, monkeypatch, tool_chunks("delete_character", {"name": "Silver"}))
        assert db.get_character(char.id) is None
        assert must(db.get_conversation(conv["id"])).character_ids == []
