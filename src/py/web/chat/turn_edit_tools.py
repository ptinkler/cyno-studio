"""The chat model's tools for this chat's own characters and instructions: create, change, remove."""

from collections.abc import Callable, Mapping
from pathlib import Path

from web import characters
from web.characters import CharacterInfo
from web.chat.helpers import conversation_dir, inherited_ids
from web.chat.schemas import CharactersEvent, InstructionsEvent
from web.chat.schemas import Instruction as SchemaInstruction
from web.chat.turn_generation import GenerationTurn
from web.core.metadata.models import Character, ChatInstruction
from web.types import JsonValue

_Result = dict[str, JsonValue]
_NAME_LIMIT = 100
_DESCRIPTION_LIMIT = 4000
_MAX_IMAGES = 4


def _fail(error: str) -> _Result:
    return {"ok": False, "error": error}


def _text(args: Mapping[str, JsonValue], key: str, limit: int) -> str:
    value = args.get(key)
    return value.strip()[:limit] if isinstance(value, str) else ""


class EditTurn(GenerationTurn):
    """Characters and instructions the chat model manages for the chat it is in."""

    def _run_edit_tool(self, name: str, args: Mapping[str, JsonValue]) -> _Result | None:
        """Run a character / instruction tool; None when `name` is some other tool."""
        handlers: dict[str, Callable[[Mapping[str, JsonValue]], _Result]] = {
            "create_character": self._create_character,
            "update_character": self._update_character,
            "delete_character": self._delete_character,
            "create_instruction": self._create_instruction,
            "list_instructions": self._list_instructions,
            "update_instruction": self._update_instruction,
            "delete_instruction": self._delete_instruction,
        }
        handler = handlers.get(name)
        return handler(args) if handler else None

    # Characters

    def _image_files(self, count: object) -> list[Path]:
        """The files of the `count` most recent images in the chat (1 unless given)."""
        try:
            n = max(1, min(_MAX_IMAGES, int(count or 1))) if isinstance(count, str | int | float) else 1
        except (TypeError, ValueError):
            n = 1
        return [p for p in (conversation_dir(self.conv_id) / f for f in self._latest_images(n)) if p.is_file()]

    def _announce_characters(self) -> None:
        """Tell the UI which characters the chat has now."""
        conv = self.db.get_conversation(self.conv_id)
        self.emit(
            CharactersEvent(
                type="characters",
                character_ids=conv.character_ids if conv else [],
                characters=[CharacterInfo.of(c) for c in self.characters],
            )
        )

    def _swap_attached(self, kind: str, *, add: int | None = None, remove: int | None = None) -> bool:
        """Attach `add` to the chat and take `remove` off it (a default it inherits is hidden instead).

        False, changing nothing, when `remove` is neither the chat's own nor a default (it comes from a group).
        """
        conv = self.db.get_conversation(self.conv_id)
        if conv is None:
            return False
        own = list(conv.character_ids if kind == "character" else conv.instruction_ids)
        hidden = conv.hidden_defaults
        if remove is not None:
            from_defaults = remove in inherited_ids(conv)[kind]
            if remove not in own and not from_defaults:
                return False
            own = [i for i in own if i != remove]
            if from_defaults:
                hidden = {**hidden, kind: [*hidden.get(kind, []), remove]}
        if add is not None:
            own.append(add)
        field = "character_ids" if kind == "character" else "instruction_ids"
        self.db.update_conversation(self.conv_id, hidden_defaults=hidden, **{field: own})
        return True

    def _own_character(self, args: Mapping[str, JsonValue]) -> Character | str:
        """The character in this chat that `args` names, or the reason there isn't one."""
        name = _text(args, "name", _NAME_LIMIT)
        char = next((c for c in self.characters if c.name.strip().lower() == name.lower()), None) if name else None
        if char is None:
            listed = ", ".join(c.name for c in self.characters) or "none"
            return f"No character called {name or '(no name)'} in this chat. This chat's characters: {listed}"
        return char

    def _create_character(self, args: Mapping[str, JsonValue]) -> _Result:
        name = _text(args, "name", _NAME_LIMIT)
        if not name:
            return _fail("name is required")
        # Names needn't be unique: only one already in this chat stops it. A
        # library character of the same name that isn't attached is someone
        # else — this chat gets its own.
        if any(c.name.strip().lower() == name.lower() for c in self.characters):
            return _fail(f"{name} is already one of this chat's characters; use update_character to change them")
        files = self._image_files(args.get("images"))
        if not files:
            return _fail("There is no image in the conversation to make the character from")
        char = characters.create_from_files(
            name, _text(args, "description", _DESCRIPTION_LIMIT), files, self.conv_id, self.db
        )
        self._attach([char])
        return {
            "ok": True,
            "result": f"Character {name} saved with {len(files)} reference image(s) and attached "
            f"to this chat. Name them in generate_image's `characters` to use them.",
        }

    def _character_changes(self, found: Character, args: Mapping[str, JsonValue]) -> dict[str, JsonValue] | str:
        """The name / description fields `args` change, or why they can't."""
        fields: dict[str, JsonValue] = {}
        new_name = _text(args, "new_name", _NAME_LIMIT)
        if new_name:
            if any(c.id != found.id and c.name.strip().lower() == new_name.lower() for c in self.characters):
                return f"This chat already has a character called {new_name}"
            fields["name"] = new_name
        if description := _text(args, "description", _DESCRIPTION_LIMIT):
            fields["description"] = description
        return fields

    def _chat_copy(self, char: Character) -> Character | str:
        """The chat's own version of `char`: itself, or for a shared library character a copy put in its place."""
        if char.conversation_id == self.conv_id:
            return char
        copy = characters.copy_to_conversation(char, self.conv_id, self.db)
        if not self._swap_attached("character", add=copy.id, remove=char.id):
            characters.delete(copy.id, self.db)
            return f"{char.name} comes from a group or default of this chat, so it can't be changed from chat"
        self.characters = [copy if c.id == char.id else c for c in self.characters]
        return copy

    def _character_edit(
        self, found: Character, args: Mapping[str, JsonValue]
    ) -> tuple[dict[str, JsonValue], list[Path] | None] | str:
        """What an update_character call changes: fields and new image files; or why it can't."""
        fields = self._character_changes(found, args)
        if isinstance(fields, str):
            return fields
        files = self._image_files(args.get("images")) if args.get("images") is not None else None
        if files is not None and not files:
            return "There is no image in the conversation to use"
        if not fields and files is None:
            return "Nothing to change: give new_name, description or images"
        return fields, files

    def _update_character(self, args: Mapping[str, JsonValue]) -> _Result:
        found = self._own_character(args)
        if isinstance(found, str):
            return _fail(found)
        edit = self._character_edit(found, args)
        if isinstance(edit, str):
            return _fail(edit)
        fields, files = edit
        mine = self._chat_copy(found)
        if isinstance(mine, str):
            return _fail(mine)
        char = self.db.update_character(mine.id, **fields) if fields else mine
        if char is not None and files:
            char = characters.replace_images(char, files, self.db)
        if char is None:
            return _fail(f"{found.name} no longer exists")
        self.characters = [char if c.id == char.id else c for c in self.characters]
        self._announce_characters()
        shared = (
            " The library one is unchanged for other chats; this chat has its own copy." if mine is not found else ""
        )
        return {"ok": True, "result": f"Character {char.name} updated. Their new look applies to later images.{shared}"}

    def _delete_character(self, args: Mapping[str, JsonValue]) -> _Result:
        found = self._own_character(args)
        if isinstance(found, str):
            return _fail(found)
        if found.conversation_id == self.conv_id:
            characters.delete(found.id, self.db)
            result = f"Character {found.name} deleted from this chat."
        elif self._swap_attached("character", remove=found.id):
            result = f"Character {found.name} taken off this chat (it stays in the library)."
        else:
            return _fail(f"{found.name} comes from a group or default of this chat, so it can't be removed from chat")
        self.characters = [c for c in self.characters if c.id != found.id]
        self._announce_characters()
        return {"ok": True, "result": result}

    # Instructions

    def _own_instruction(self, args: Mapping[str, JsonValue]) -> ChatInstruction | str:
        """The instruction applied to this chat that `args` names, or the reason there isn't one."""
        name = _text(args, "name", 255)
        applied = self._chat_instructions()
        item = next((i for i in applied if i.name.strip().lower() == name.lower()), None) if name else None
        if item is None:
            listed = ", ".join(i.name for i in applied) or "none"
            return f"No instruction called {name or '(no name)'} on this chat. This chat's instructions: {listed}"
        return item

    def _emit_instructions(self, item: ChatInstruction | None = None) -> None:
        """Tell the UI which instructions the chat has now, and the one just saved."""
        conv = self.db.get_conversation(self.conv_id)
        self.emit(
            InstructionsEvent(
                type="instructions",
                instruction_ids=conv.instruction_ids if conv else [],
                instruction=SchemaInstruction.model_validate(item.to_dict()) if item else None,
            )
        )

    def _set_attached(self, *, add: ChatInstruction | None = None, remove: ChatInstruction | None = None) -> str | None:
        """Attach `add` to the chat and take `remove` off it; the reason it can't be done, else None."""
        if self._swap_attached("instruction", add=add.id if add else None, remove=remove.id if remove else None):
            return None
        who = remove.name if remove else "This"
        return f"{who} comes from an instruction group, so it can't be changed from chat"

    def _create_instruction(self, args: Mapping[str, JsonValue]) -> _Result:
        """Save a chat-only instruction and attach it; it applies from the next reply (this turn's prompt is built)."""
        name = _text(args, "name", 255)
        content = _text(args, "content", 20000)
        if not name:
            return _fail("name is required")
        if not content:
            return _fail("content is required")
        # Only an instruction already applied to this chat stops it; the same
        # name elsewhere in the library is a separate instruction.
        if any(i.name.strip().lower() == name.lower() for i in self._chat_instructions()):
            return _fail(f"This chat already has an instruction called {name}; use update_instruction to change it.")
        item = self.db.save_instruction(name=name, content=content, conversation_id=self.conv_id)
        self._set_attached(add=item)
        self._emit_instructions(item)
        return {
            "ok": True,
            "result": f"Instruction “{name}” saved for this chat only; it applies from your next reply. "
            f"The user can save it to their library from the Instructions panel.",
        }

    def _list_instructions(self, _args: Mapping[str, JsonValue]) -> _Result:
        conv = self.db.get_conversation(self.conv_id)
        paused: set[int] = set(conv.paused_instructions["instruction"]) if conv else set()
        return {
            "ok": True,
            "instructions": [
                {
                    "name": i.name,
                    "content": i.content,
                    "scope": "this chat" if i.conversation_id else "library",
                    "paused": i.id in paused,
                }
                for i in self._chat_instructions()
            ],
        }

    def _update_instruction(self, args: Mapping[str, JsonValue]) -> _Result:
        found = self._own_instruction(args)
        if isinstance(found, str):
            return _fail(found)
        name = _text(args, "new_name", 255) or found.name
        content = _text(args, "content", 20000) or found.content
        if name == found.name and content == found.content:
            return _fail("Nothing to change: give new_name or content")
        if any(i.id != found.id and i.name.strip().lower() == name.lower() for i in self._chat_instructions()):
            return _fail(f"This chat already has an instruction called {name}")
        if found.conversation_id == self.conv_id:
            saved = self.db.save_instruction(found.id, name=name, content=content)
            if saved is None:
                return _fail(f"{found.name} no longer exists")
            result = f"Instruction “{name}” updated; it applies from your next reply."
        else:
            # A library instruction is shared: this chat gets its own edited copy in its place
            saved = self.db.save_instruction(name=name, content=content, conversation_id=self.conv_id)
            if error := self._set_attached(add=saved, remove=found):
                self.db.delete_instruction(saved.id)
                return _fail(error)
            result = (
                f"The library instruction “{found.name}” is unchanged for other chats; this chat now has its own "
                f"edited copy, “{name}”, from your next reply."
            )
        self._emit_instructions(saved)
        return {"ok": True, "result": result}

    def _delete_instruction(self, args: Mapping[str, JsonValue]) -> _Result:
        found = self._own_instruction(args)
        if isinstance(found, str):
            return _fail(found)
        if found.conversation_id == self.conv_id:
            self.db.delete_instruction(found.id)
            result = f"Instruction “{found.name}” deleted; it no longer applies from your next reply."
        elif error := self._set_attached(remove=found):
            return _fail(error)
        else:
            result = f"Instruction “{found.name}” taken off this chat (it stays in the library)."
        self._emit_instructions()
        return {"ok": True, "result": result}
