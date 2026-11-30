"""The chat model's character tools: make, change and remove a chat's characters (and, if the user OKs, saved ones)."""

from collections.abc import Mapping
from pathlib import Path

from web import characters
from web.characters import CharacterInfo
from web.chat.helpers import conversation_dir
from web.chat.schemas import CharactersEvent
from web.chat.turn_edit_base import EditBase, Result, fail, preview, text_arg, wants_library
from web.core.metadata.models import Character
from web.types import JsonValue

_NAME_LIMIT = 100
_DESCRIPTION_LIMIT = 4000
_MAX_IMAGES = 4

type _Edit = tuple[dict[str, JsonValue], list[Path] | None]


def _summary(fields: Mapping[str, JsonValue], files: list[Path] | None) -> str:
    """What an update changes, in words for the user."""
    parts = [f"rename to “{fields['name']}”"] if "name" in fields else []
    if "description" in fields:
        parts.append(f"new description: {preview(str(fields['description']))}")
    if files:
        parts.append(f"replace the reference images with {len(files)} from this chat")
    return "; ".join(parts)


class CharacterTools(EditBase):
    """Characters the chat model manages."""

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

    def _own_character(self, args: Mapping[str, JsonValue]) -> Character | str:
        """The character in this chat that `args` names, or the reason there isn't one."""
        name = text_arg(args, "name", _NAME_LIMIT)
        char = next((c for c in self.characters if c.name.strip().lower() == name.lower()), None) if name else None
        if char is None:
            listed = ", ".join(c.name for c in self.characters) or "none"
            return f"No character called {name or '(no name)'} in this chat. This chat's characters: {listed}"
        return char

    def _library_characters(self) -> list[Character]:
        return [c for c in self.db.list_characters() if c.conversation_id is None]

    def _library_character(self, args: Mapping[str, JsonValue]) -> Character | str:
        """The saved library character that `args` names, or the reason there isn't one."""
        name = text_arg(args, "name", _NAME_LIMIT)
        found = [c for c in self._library_characters() if c.name.strip().lower() == name.lower()] if name else []
        if not found:
            return f"No saved library character called {name or '(no name)'}"
        if len(found) > 1:
            return f"The library has {len(found)} characters called {name}; ask the user which one they mean"
        return found[0]

    def _create_character(self, args: Mapping[str, JsonValue]) -> Result:
        name = text_arg(args, "name", _NAME_LIMIT)
        if not name:
            return fail("name is required")
        # Names needn't be unique: only one already in this chat stops it. A
        # library character of the same name that isn't attached is someone
        # else — this chat gets its own.
        if any(c.name.strip().lower() == name.lower() for c in self.characters):
            return fail(f"{name} is already one of this chat's characters; use update_character to change them")
        files = self._image_files(args.get("images"))
        if not files:
            return fail("There is no image in the conversation to make the character from")
        char = characters.create_from_files(
            name, text_arg(args, "description", _DESCRIPTION_LIMIT), files, self.conv_id, self.db
        )
        self._attach([char])
        return {
            "ok": True,
            "result": f"Character {name} saved with {len(files)} reference image(s) and attached "
            f"to this chat. Name them in generate_image's `characters` to use them.",
        }

    def _list_characters(self, _args: Mapping[str, JsonValue]) -> Result:
        return {
            "ok": True,
            "characters": [
                {
                    "name": c.name,
                    "description": c.description,
                    "images": len(c.images),
                    "scope": "this chat" if c.conversation_id else "library",
                }
                for c in self.characters
            ],
        }

    def _character_edit(self, found: Character, args: Mapping[str, JsonValue], others: list[Character]) -> _Edit | str:
        """What an update_character call changes: fields and new image files; or why it can't."""
        fields: dict[str, JsonValue] = {}
        new_name = text_arg(args, "new_name", _NAME_LIMIT)
        if new_name:
            if any(c.id != found.id and c.name.strip().lower() == new_name.lower() for c in others):
                return f"There is already a character called {new_name}"
            fields["name"] = new_name
        if description := text_arg(args, "description", _DESCRIPTION_LIMIT):
            fields["description"] = description
        files = self._image_files(args.get("images")) if args.get("images") is not None else None
        if files is not None and not files:
            return "There is no image in the conversation to use"
        if not fields and files is None:
            return "Nothing to change: give new_name, description or images"
        return fields, files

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

    def _update_character(self, args: Mapping[str, JsonValue]) -> Result:
        return self._update_library_character(args) if wants_library(args) else self._update_chat_character(args)

    def _update_library_character(self, args: Mapping[str, JsonValue]) -> Result:
        """Change a saved character in place, everywhere it is used, once the user approves."""
        found = self._library_character(args)
        if isinstance(found, str):
            return fail(found)
        edit = self._character_edit(found, args, self._library_characters())
        if isinstance(edit, str):
            return fail(edit)
        fields, files = edit
        if not self._approved(action="update", kind="character", name=found.name, summary=_summary(fields, files)):
            return self._declined()
        return self._apply_character(found, fields, files, " The saved character is changed everywhere it is used.")

    def _update_chat_character(self, args: Mapping[str, JsonValue]) -> Result:
        """Change one of this chat's characters; a saved one is copied into the chat first."""
        found = self._own_character(args)
        if isinstance(found, str):
            return fail(found)
        edit = self._character_edit(found, args, self.characters)
        if isinstance(edit, str):
            return fail(edit)
        mine = self._chat_copy(found)
        if isinstance(mine, str):
            return fail(mine)
        note = "" if mine is found else " The library one is unchanged for other chats; this chat has its own copy."
        return self._apply_character(mine, *edit, note)

    def _apply_character(
        self, char: Character, fields: dict[str, JsonValue], files: list[Path] | None, note: str
    ) -> Result:
        """Save the changes to `char` and tell the UI."""
        updated = self.db.update_character(char.id, **fields) if fields else char
        if updated is not None and files:
            updated = characters.replace_images(updated, files, self.db)
        if updated is None:
            return fail(f"{char.name} no longer exists")
        self.characters = [updated if c.id == updated.id else c for c in self.characters]
        self._announce_characters()
        return {
            "ok": True,
            "result": f"Character {updated.name} updated. Their new look applies to later images.{note}",
        }

    def _delete_character(self, args: Mapping[str, JsonValue]) -> Result:
        library = wants_library(args)
        found = self._library_character(args) if library else self._own_character(args)
        if isinstance(found, str):
            return fail(found)
        if library:
            summary = "Delete the saved character and its reference images. Every chat that uses them loses them."
            if not self._approved(action="delete", kind="character", name=found.name, summary=summary):
                return self._declined()
            characters.delete(found.id, self.db)
            result = f"Saved character {found.name} deleted from the library and every chat."
        elif found.conversation_id == self.conv_id:
            characters.delete(found.id, self.db)
            result = f"Character {found.name} deleted from this chat."
        elif self._swap_attached("character", remove=found.id):
            result = f"Character {found.name} taken off this chat (it stays in the library)."
        else:
            return fail(f"{found.name} comes from a group or default of this chat, so it can't be removed from chat")
        self.characters = [c for c in self.characters if c.id != found.id]
        self._announce_characters()
        return {"ok": True, "result": result}
