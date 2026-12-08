"""Conversation (chat thread) CRUD, listing, search, forks and deletion."""

import re
import uuid
from datetime import datetime

from web.core.clock import local_now
from web.core.metadata._base import DBBase, set_fields
from web.core.metadata.models import ChatConversation, ChatImportSkip, ChatLibraryItem, ChatMessage, KeptChatFolder
from web.types import JsonValue


def _finished(media: list[dict[str, JsonValue]], kind: str) -> str | None:
    """The first finished file of this kind among a message's media."""
    for item in media:
        file = item.get("file")
        if item.get("kind") == kind and item.get("status") == "done" and isinstance(file, str):
            return file
    return None


class ConversationMixin(DBBase):
    """Provide conversation creation, lookup, search, and deletion operations."""

    def create_conversation(self, title: str = "New chat", **fields: JsonValue) -> ChatConversation:
        """Create a conversation with a generated id."""
        with self.write_session() as session:
            conv = ChatConversation(id=uuid.uuid4().hex, title=title, **fields)
            session.add(conv)
            session.commit()
            session.refresh(conv)
            session.expunge(conv)
            return conv

    def conversation_titles(self) -> dict[str, str]:
        """Return conversation titles keyed by id.

        Used to label media and characters with the chat they came from.
        """
        return {c.id: c.title for c in self.list_conversations(limit=None)}

    def get_conversation(self, conv_id: str) -> ChatConversation | None:
        """Return a conversation by id, or ``None`` if it does not exist."""
        with self.read_session() as session:
            conv = session.get(ChatConversation, conv_id)
            if conv:
                session.expunge(conv)
            return conv

    def keep_chat_folder(self, conv_id: str) -> None:
        """Record that the signed-in user's deleted chat left its files behind, so they stay theirs to see."""
        with self.write_session() as session:
            session.merge(KeptChatFolder(conversation_id=conv_id))
            session.commit()

    def kept_chat_folders(self) -> list[str]:
        """The ids of the user's deleted chats whose files were kept."""
        with self.read_session() as session:
            return [row[0] for row in session.query(KeptChatFolder.conversation_id).all()]

    def is_kept_chat_folder(self, conv_id: str) -> bool:
        """Whether this is one of the user's deleted chats whose files were kept."""
        with self.read_session() as session:
            return session.get(KeptChatFolder, conv_id) is not None

    def list_conversations(self, limit: int | None = 200) -> list[ChatConversation]:
        """Return pinned conversations first, then recently active ones.

        Pass ``limit=None`` to return every conversation.
        """
        with self.read_session() as session:
            query = session.query(ChatConversation).order_by(
                ChatConversation.pinned.desc(), ChatConversation.updated_at.desc()
            )
            convs = (query.limit(limit) if limit is not None else query).all()
            for c in convs:
                session.expunge(c)
            return convs

    def conversation_thumbs(self, conv_ids: list[str]) -> dict[str, str]:
        """Return each conversation's newest finished image file, or failing that its newest video.

        Conversations with neither are omitted; all ids are queried together.
        """
        images: dict[str, str] = {}
        videos: dict[str, str] = {}
        if not conv_ids:
            return images
        with self.read_session() as session:
            rows = (
                session.query(ChatMessage)
                .filter(ChatMessage.conversation_id.in_(conv_ids), ChatMessage.media_json.isnot(None))
                .order_by(ChatMessage.id.desc())
            )
            for msg in rows:
                if msg.conversation_id in images:
                    continue
                if image := _finished(msg.media, "image"):
                    images[msg.conversation_id] = image
                elif video := _finished(msg.media, "video"):
                    videos.setdefault(msg.conversation_id, video)
        return videos | images

    def search_conversations(self, query: str, limit: int = 100) -> list[tuple[ChatConversation, str | None]]:
        """Find conversations whose title or messages contain a query.

        Searches all branches without regard to case, returning most recently
        active conversations first with the first matching message's text (or
        ``None`` when only the title matched).
        """
        pattern = "%" + re.sub(r"([\\%_])", r"\\\1", query) + "%"
        with self.read_session() as session:
            snippets: dict[str, str] = {}
            for msg in (
                session.query(ChatMessage)
                .filter(ChatMessage.content.ilike(pattern, escape="\\"))
                .order_by(ChatMessage.id)
            ):
                snippets.setdefault(msg.conversation_id, msg.content)
            convs = (
                session.query(ChatConversation)
                .filter(
                    ChatConversation.title.ilike(pattern, escape="\\") | ChatConversation.id.in_(list(snippets)),
                )
                .order_by(ChatConversation.updated_at.desc())
                .limit(limit)
                .all()
            )
            for c in convs:
                session.expunge(c)
            return [(c, None if query.lower() in c.title.lower() else snippets.get(c.id)) for c in convs]

    def list_conversation_forks(self, conv_id: str) -> list[ChatConversation]:
        """Chats branched off this one, oldest first."""
        with self.read_session() as session:
            convs = (
                session.query(ChatConversation)
                .filter(ChatConversation.forked_from_id == conv_id)
                .order_by(ChatConversation.created_at)
                .all()
            )
            for c in convs:
                session.expunge(c)
            return convs

    def set_conversation_pinned(self, conv_id: str, *, pinned: bool) -> None:
        """Pin or unpin. Not an edit, so the chat keeps its place among the rest."""
        with self.write_session() as session:
            session.query(ChatConversation).filter(ChatConversation.id == conv_id).update(
                {ChatConversation.pinned: pinned, ChatConversation.updated_at: ChatConversation.updated_at}
            )
            session.commit()

    def update_conversation(self, conv_id: str, **fields: JsonValue | datetime) -> ChatConversation | None:
        """Update supported conversation fields, or return ``None`` if missing."""
        with self.write_session() as session:
            conv = session.get(ChatConversation, conv_id)
            if not conv:
                return None
            set_fields(conv, fields)
            conv.updated_at = local_now()
            session.commit()
            session.refresh(conv)
            session.expunge(conv)
            return conv

    def delete_conversation(self, conv_id: str) -> bool:
        """Delete a conversation and its messages and library items."""
        with self.write_session() as session:
            conv = session.get(ChatConversation, conv_id)
            if not conv:
                return False
            if conv.import_source and conv.import_id:
                session.merge(ChatImportSkip(source=conv.import_source, import_id=conv.import_id))
            # In bulk: the cascade would load and delete each message on its own
            for model in (ChatMessage, ChatLibraryItem):
                session.query(model).filter(model.conversation_id == conv_id).delete(synchronize_session=False)
            session.delete(conv)
            session.commit()
            return True
