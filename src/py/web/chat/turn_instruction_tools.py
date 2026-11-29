"""The chat model's instruction tools: make, change and remove instructions (saved ones too, if the user OKs)."""

from collections.abc import Mapping

from web.chat.schemas import Instruction as SchemaInstruction
from web.chat.schemas import InstructionsEvent
from web.chat.turn_edit_base import EditBase, Result, fail, preview, text_arg, wants_library
from web.core.metadata.models import ChatInstruction
from web.types import JsonValue

_NAME_LIMIT = 255
_CONTENT_LIMIT = 20000


class InstructionTools(EditBase):
    """Instructions the chat model manages."""

    def _own_instruction(self, args: Mapping[str, JsonValue]) -> ChatInstruction | str:
        """The instruction applied to this chat that `args` names, or the reason there isn't one."""
        name = text_arg(args, "name", _NAME_LIMIT)
        applied = self._chat_instructions()
        item = next((i for i in applied if i.name.strip().lower() == name.lower()), None) if name else None
        if item is None:
            listed = ", ".join(i.name for i in applied) or "none"
            return f"No instruction called {name or '(no name)'} on this chat. This chat's instructions: {listed}"
        return item

    def _library_instructions(self) -> list[ChatInstruction]:
        return [i for i in self.db.list_instructions() if i.conversation_id is None]

    def _library_instruction(self, args: Mapping[str, JsonValue]) -> ChatInstruction | str:
        """The saved library instruction that `args` names, or the reason there isn't one."""
        name = text_arg(args, "name", _NAME_LIMIT)
        found = [i for i in self._library_instructions() if i.name.strip().lower() == name.lower()] if name else []
        if not found:
            return f"No saved library instruction called {name or '(no name)'}"
        if len(found) > 1:
            return f"The library has {len(found)} instructions called {name}; ask the user which one they mean"
        return found[0]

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

    def _create_instruction(self, args: Mapping[str, JsonValue]) -> Result:
        """Save a chat-only instruction and attach it; it applies from the next reply (this turn's prompt is built)."""
        name = text_arg(args, "name", _NAME_LIMIT)
        content = text_arg(args, "content", _CONTENT_LIMIT)
        if not name:
            return fail("name is required")
        if not content:
            return fail("content is required")
        # Only an instruction already applied to this chat stops it; the same
        # name elsewhere in the library is a separate instruction.
        if any(i.name.strip().lower() == name.lower() for i in self._chat_instructions()):
            return fail(f"This chat already has an instruction called {name}; use update_instruction to change it.")
        item = self.db.save_instruction(name=name, content=content, conversation_id=self.conv_id)
        self._set_attached(add=item)
        self._emit_instructions(item)
        return {
            "ok": True,
            "result": f"Instruction “{name}” saved for this chat only; it applies from your next reply. "
            f"The user can save it to their library from the Instructions panel.",
        }

    def _list_instructions(self, _args: Mapping[str, JsonValue]) -> Result:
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

    def _update_instruction(self, args: Mapping[str, JsonValue]) -> Result:
        return self._update_library_instruction(args) if wants_library(args) else self._update_chat_instruction(args)

    @staticmethod
    def _instruction_edit(
        found: ChatInstruction, args: Mapping[str, JsonValue], others: list[ChatInstruction]
    ) -> tuple[str, str] | str:
        """The new name and text an update_instruction call gives, or why it can't."""
        name = text_arg(args, "new_name", _NAME_LIMIT) or found.name
        content = text_arg(args, "content", _CONTENT_LIMIT) or found.content
        if name == found.name and content == found.content:
            return "Nothing to change: give new_name or content"
        if any(i.id != found.id and i.name.strip().lower() == name.lower() for i in others):
            return f"There is already an instruction called {name}"
        return name, content

    def _update_library_instruction(self, args: Mapping[str, JsonValue]) -> Result:
        """Change a saved instruction in place, everywhere it is used, once the user approves."""
        found = self._library_instruction(args)
        if isinstance(found, str):
            return fail(found)
        edit = self._instruction_edit(found, args, self._library_instructions())
        if isinstance(edit, str):
            return fail(edit)
        name, content = edit
        parts = [f"rename to “{name}”"] if name != found.name else []
        if content != found.content:
            parts.append(f"new text: {preview(content)}")
        if not self._approved(action="update", kind="instruction", name=found.name, summary="; ".join(parts)):
            return self._declined()
        saved = self.db.save_instruction(found.id, name=name, content=content)
        if saved is None:
            return fail(f"{found.name} no longer exists")
        self._emit_instructions(saved)
        return {
            "ok": True,
            "result": f"Saved instruction “{name}” updated everywhere it is used; it applies from your next reply.",
        }

    def _update_chat_instruction(self, args: Mapping[str, JsonValue]) -> Result:
        """Change one of this chat's instructions; a saved one is copied into the chat first."""
        found = self._own_instruction(args)
        if isinstance(found, str):
            return fail(found)
        edit = self._instruction_edit(found, args, self._chat_instructions())
        if isinstance(edit, str):
            return fail(edit)
        name, content = edit
        if found.conversation_id == self.conv_id:
            saved = self.db.save_instruction(found.id, name=name, content=content)
            if saved is None:
                return fail(f"{found.name} no longer exists")
            result = f"Instruction “{name}” updated; it applies from your next reply."
        else:
            # A library instruction is shared: this chat gets its own edited copy in its place
            saved = self.db.save_instruction(name=name, content=content, conversation_id=self.conv_id)
            if error := self._set_attached(add=saved, remove=found):
                self.db.delete_instruction(saved.id)
                return fail(error)
            result = (
                f"The library instruction “{found.name}” is unchanged for other chats; this chat now has its own "
                f"edited copy, “{name}”, from your next reply."
            )
        self._emit_instructions(saved)
        return {"ok": True, "result": result}

    def _delete_instruction(self, args: Mapping[str, JsonValue]) -> Result:
        library = wants_library(args)
        found = self._library_instruction(args) if library else self._own_instruction(args)
        if isinstance(found, str):
            return fail(found)
        if library:
            summary = "Delete the saved instruction. Every chat, group and default that uses it loses it."
            if not self._approved(action="delete", kind="instruction", name=found.name, summary=summary):
                return self._declined()
            self.db.delete_instruction(found.id)
            result = f"Saved instruction “{found.name}” deleted from the library and every chat."
        elif found.conversation_id == self.conv_id:
            self.db.delete_instruction(found.id)
            result = f"Instruction “{found.name}” deleted; it no longer applies from your next reply."
        elif error := self._set_attached(remove=found):
            return fail(error)
        else:
            result = f"Instruction “{found.name}” taken off this chat (it stays in the library)."
        self._emit_instructions()
        return {"ok": True, "result": result}
