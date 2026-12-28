"""Reusable characters (name, description, looks: each a set of reference images)."""

import uuid

from sqlalchemy import func

from web.core.clock import local_now
from web.core.metadata._base import DBBase, set_fields
from web.core.metadata.models import Character, ChatConversation, Look
from web.types import JsonValue


def new_look(name: str, images: list[str] | None = None) -> Look:
    """A look with an id of its own."""
    return Look(id=uuid.uuid4().hex[:8], name=name, images=images or [])


class CharacterMixin(DBBase):
    """Provide CRUD operations for reusable and chat-specific characters."""

    def create_character(self, name: str, description: str = "", conversation_id: str | None = None) -> Character:
        """Create a character with one look and no pictures."""
        look = new_look("Look 1")
        with self.write_session() as session:
            char = Character(
                name=name, description=description, conversation_id=conversation_id, looks=[look], look_id=look["id"]
            )
            session.add(char)
            session.commit()
            session.refresh(char)
            session.expunge(char)
            return char

    def get_character(self, character_id: int) -> Character | None:
        """Return a character by id, or ``None`` if it does not exist."""
        with self.read_session() as session:
            char = session.get(Character, character_id)
            if char:
                session.expunge(char)
            return char

    def list_characters(self) -> list[Character]:
        """Return all characters ordered by name and then id."""
        with self.read_session() as session:
            chars = session.query(Character).order_by(func.lower(Character.name), Character.id).all()
            for c in chars:
                session.expunge(c)
            return chars

    def update_character(self, character_id: int, **fields: JsonValue) -> Character | None:
        """Set name / description / look_id / conversation_id."""
        return self._change_character(character_id, fields)

    def set_looks(self, character_id: int, looks: list[Look]) -> Character | None:
        """Replace a character's looks."""
        return self._change_character(character_id, {}, looks)

    def _change_character(
        self, character_id: int, fields: dict[str, JsonValue], looks: list[Look] | None = None
    ) -> Character | None:
        with self.write_session() as session:
            char = session.get(Character, character_id)
            if not char:
                return None
            set_fields(char, fields)
            if looks is not None:
                char.looks = looks
            char.updated_at = local_now()
            session.commit()
            session.refresh(char)
            session.expunge(char)
            return char

    def delete_character(self, character_id: int) -> bool:
        """Delete a character and detach it from chats.

        Returns whether the character existed and was deleted.
        """
        with self.write_session() as session:
            char = session.get(Character, character_id)
            if not char:
                return False
            self._detach_id(
                session, ChatConversation, ChatConversation.character_ids_json, "character_ids", character_id
            )
            session.delete(char)
            session.commit()
            return True
