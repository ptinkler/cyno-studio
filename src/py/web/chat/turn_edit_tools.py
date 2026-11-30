"""The chat model's tools for characters and instructions: create, change, remove."""

from collections.abc import Callable, Mapping

from web.chat.turn_character_tools import CharacterTools
from web.chat.turn_edit_base import Result
from web.chat.turn_instruction_tools import InstructionTools
from web.types import JsonValue


class EditTurn(CharacterTools, InstructionTools):
    """Dispatches the model's character and instruction tool calls."""

    def _run_edit_tool(self, name: str, args: Mapping[str, JsonValue]) -> Result | None:
        """Run a character / instruction tool; None when `name` is some other tool."""
        handlers: dict[str, Callable[[Mapping[str, JsonValue]], Result]] = {
            "create_character": self._create_character,
            "list_characters": self._list_characters,
            "update_character": self._update_character,
            "delete_character": self._delete_character,
            "create_instruction": self._create_instruction,
            "list_instructions": self._list_instructions,
            "update_instruction": self._update_instruction,
            "delete_instruction": self._delete_instruction,
        }
        handler = handlers.get(name)
        return handler(args) if handler else None
