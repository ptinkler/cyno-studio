"""The chat model's tools for changing this chat's own characters and instructions."""

import json
import threading
from collections.abc import Iterator
from typing import cast

import pytest
from fastapi.testclient import TestClient

import web.chat as chat_pkg
from tests.chat_fixtures import SETTINGS, ConversationOut, png_bytes, sse_events, text_chunks, tool_chunks
from tests.jsonpath import dig, must, rows, text
from web.chat import approvals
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

    def test_list_shows_description_images_and_scope(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The model reads back each attached character's description, image count and whether it is chat-only."""
        mine = db.create_character("Silver", "grey hair", conv["id"])
        lib = db.create_character("Linh", "short black hair")
        db.update_conversation(conv["id"], character_ids=[mine.id, lib.id])
        results, _ = _run(client, conv, monkeypatch, tool_chunks("list_characters", {}))
        listed = {text(c, "name"): (text(c, "description"), text(c, "scope")) for c in rows(results[0], "characters")}
        assert listed == {"Silver": ("grey hair", "this chat"), "Linh": ("short black hair", "library")}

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


def _user_answers(monkeypatch: pytest.MonkeyPatch, *, approve: bool) -> list[str]:
    """Make the user answer every approval request at once; the statuses the screen was told."""
    real = approvals.ask
    told: list[str] = []

    def ask(conv_id: str, cancel: threading.Event, announce: approvals.Announce, timeout: float) -> bool:
        def answering(approval_id: str, status: approvals.Status) -> None:
            told.append(status)
            announce(approval_id, status)
            if status == "pending":
                approvals.answer(conv_id, approval_id, approve=approve)

        return real(conv_id, cancel, answering, timeout)

    monkeypatch.setattr(approvals, "ask", ask)
    return told


class TestLibraryApproval:
    """Changing a saved original needs scope 'library' and the user's approval."""

    def test_approved_instruction_update_changes_the_original(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that approved instruction update changes the original."""
        item = db.save_instruction(name="Rules", content="old")
        told = _user_answers(monkeypatch, approve=True)
        _, ev = _run(
            client,
            conv,
            monkeypatch,
            tool_chunks("update_instruction", {"name": "rules", "content": "new", "scope": "library"}),
        )
        assert told == ["pending"]
        asked = next(e for e in ev if e["type"] == "approval")
        assert (asked["action"], asked["kind"], asked["name"]) == ("update", "instruction", "Rules")
        assert "new text: new" in text(asked, "summary")
        assert must(db.get_instruction(item.id)).content == "new"
        assert len(db.list_instructions()) == 1  # no chat copy

    def test_declined_instruction_update_changes_nothing(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that declined instruction update changes nothing."""
        item = db.save_instruction(name="Rules", content="old")
        _user_answers(monkeypatch, approve=False)
        results, _ = _run(
            client,
            conv,
            monkeypatch,
            tool_chunks("update_instruction", {"name": "Rules", "content": "new", "scope": "library"}),
        )
        assert must(db.get_instruction(item.id)).content == "old"
        assert "declined" in text(results[0], "error")

    def test_library_scope_finds_items_not_attached_to_the_chat(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The saved original is found by name even when this chat doesn't use it."""
        item = db.save_instruction(name="Elsewhere", content="old")
        _user_answers(monkeypatch, approve=True)
        _run(
            client,
            conv,
            monkeypatch,
            tool_chunks("update_instruction", {"name": "Elsewhere", "new_name": "Renamed", "scope": "library"}),
        )
        assert must(db.get_instruction(item.id)).name == "Renamed"

    def test_approved_library_delete_removes_it_everywhere(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that approved library delete removes it everywhere."""
        item = db.save_instruction(name="Rules", content="old")
        db.update_conversation(conv["id"], instruction_ids=[item.id])
        _user_answers(monkeypatch, approve=True)
        _run(client, conv, monkeypatch, tool_chunks("delete_instruction", {"name": "Rules", "scope": "library"}))
        assert db.get_instruction(item.id) is None
        assert must(db.get_conversation(conv["id"])).instruction_ids == []

    def test_approved_character_update_changes_the_original(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that approved character update changes the original."""
        lib = db.create_character("Linh", "x")
        _user_answers(monkeypatch, approve=True)
        _run(
            client,
            conv,
            monkeypatch,
            tool_chunks("update_character", {"name": "Linh", "description": "y", "scope": "library"}),
        )
        assert must(db.get_character(lib.id)).description == "y"
        assert len(db.list_characters()) == 1

    def test_declined_character_delete_keeps_it(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that declined character delete keeps it."""
        lib = db.create_character("Linh", "x")
        _user_answers(monkeypatch, approve=False)
        _run(client, conv, monkeypatch, tool_chunks("delete_character", {"name": "Linh", "scope": "library"}))
        assert db.get_character(lib.id) is not None

    def test_default_scope_never_asks(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without scope the model edits a chat copy and the user isn't asked."""
        item = db.save_instruction(name="Rules", content="old")
        db.update_conversation(conv["id"], instruction_ids=[item.id])
        told = _user_answers(monkeypatch, approve=True)
        _run(client, conv, monkeypatch, tool_chunks("update_instruction", {"name": "Rules", "content": "new"}))
        assert told == []
        assert must(db.get_instruction(item.id)).content == "old"

    def test_a_missing_library_item_is_reported(
        self, client: TestClient, conv: ConversationOut, chat: None, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a missing library item is reported."""
        db.save_instruction(name="Mine", content="x", conversation_id=conv["id"])
        results, _ = _run(
            client, conv, monkeypatch, tool_chunks("delete_instruction", {"name": "Mine", "scope": "library"})
        )
        assert "No saved library instruction called Mine" in text(results[0], "error")


class TestApprovals:
    """The waiting itself: answering, timing out and stopping."""

    def test_answer_wakes_the_waiting_turn(self, client: TestClient, conv: ConversationOut) -> None:
        """An answer posted to the endpoint reaches the turn that is waiting."""
        ids: list[str] = []
        asked = threading.Event()
        verdict: list[bool] = []

        def announce(approval_id: str, status: approvals.Status) -> None:
            if status == "pending":
                ids.append(approval_id)
                asked.set()

        waiter = threading.Thread(
            target=lambda: verdict.append(approvals.ask(conv["id"], threading.Event(), announce, 10))
        )
        waiter.start()
        assert asked.wait(5)
        reply = client.post(f"/api/chat/conversations/{conv['id']}/approvals/{ids[0]}", json={"approve": True})
        waiter.join(5)
        assert reply.json() == {"answered": True}
        assert verdict == [True]

    def test_unknown_question_is_not_answered(self, client: TestClient, conv: ConversationOut) -> None:
        """Test that unknown question is not answered."""
        reply = client.post(f"/api/chat/conversations/{conv['id']}/approvals/nope", json={"approve": True})
        assert reply.json() == {"answered": False}

    def test_no_answer_in_time_is_a_no(self) -> None:
        """Test that no answer in time is a no."""
        told: list[str] = []
        assert not approvals.ask("c", threading.Event(), lambda _i, status: told.append(status), 0.05)
        assert told == ["pending", "expired"]

    def test_stopping_the_turn_is_a_no(self) -> None:
        """Test that stopping the turn is a no."""
        stopped = threading.Event()
        stopped.set()
        assert not approvals.ask("c", stopped, lambda _i, _s: None, 10)
