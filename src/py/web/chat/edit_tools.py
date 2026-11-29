"""Tool definitions for editing this chat's own characters and instructions."""

from web.types import JsonValue


def _tool(name: str, description: str, properties: dict[str, JsonValue], required: list[str]) -> dict[str, JsonValue]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


_NAME = {"type": "string", "description": "The character's current name, as listed."}

TOOLS_UPDATE_CHARACTER = _tool(
    "update_character",
    "Change one of this chat's characters: rename it, replace its description, or replace its reference images "
    "with the most recent image(s). Send only what changes. Use this, not create_character, to revise an "
    "existing character. A character marked 'This chat' is changed in place; a saved library one stays as it "
    "is for other chats and this chat gets its own edited copy.",
    {
        "name": _NAME,
        "new_name": {"type": "string", "description": "A new name."},
        "description": {
            "type": "string",
            "description": "The complete new description; it replaces the old one, so keep what still holds.",
        },
        "images": {
            "type": "integer",
            "minimum": 1,
            "maximum": 4,
            "description": "Replace the reference images with this many of the most recent images in the chat.",
        },
    },
    ["name"],
)

TOOLS_DELETE_CHARACTER = _tool(
    "delete_character",
    "Remove one of this chat's characters. A character marked 'This chat' is deleted with its reference "
    "images; a saved library one is only taken off this chat and stays in the library.",
    {"name": _NAME},
    ["name"],
)

_INSTRUCTION_NAME = {"type": "string", "description": "The instruction's current name, as listed."}

TOOLS_LIST_INSTRUCTIONS = _tool(
    "list_instructions",
    "List the instructions applied to this chat, each with its name, full text and whether it is 'this chat' "
    "only or from the library. Call it before changing or removing one.",
    {},
    [],
)

TOOLS_UPDATE_INSTRUCTION = _tool(
    "update_instruction",
    "Edit one of this chat's instructions: rename it or replace its text. A 'this chat' instruction is changed "
    "in place. A library one stays as it is for other chats: this chat gets its own edited copy instead. "
    "Takes effect from your next reply.",
    {
        "name": _INSTRUCTION_NAME,
        "new_name": {"type": "string", "description": "A new name."},
        "content": {
            "type": "string",
            "description": "The complete new text; it replaces the old text, so keep what still holds.",
        },
    },
    ["name"],
)

TOOLS_DELETE_INSTRUCTION = _tool(
    "delete_instruction",
    "Remove one of this chat's instructions. A 'this chat' instruction is deleted; a library one is only taken "
    "off this chat and stays in the library. Takes effect from your next reply.",
    {"name": _INSTRUCTION_NAME},
    ["name"],
)
