"""Define ORM models and helpers for the metadata database.

The module includes an ISO timestamp helper and descriptors for JSON-backed id
lists and chat defaults.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Self, overload

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from web.types import JsonValue

_JSON_IDS = TypeAdapter(list[int])
_JSON_STRINGS = TypeAdapter(list[str])
_JSON_OBJECT = TypeAdapter(dict[str, JsonValue])
_JSON_ID_GROUPS = TypeAdapter(dict[str, list[int]])
_JSON_STRING_GROUPS = TypeAdapter(dict[str, list[str]])
_JSON_OBJECTS = TypeAdapter(list[dict[str, JsonValue]])
_JSON_MEDIA = TypeAdapter(list[dict[str, JsonValue]])


def iso(dt: datetime | None) -> str | None:
    """Format a stored timestamp as ISO 8601 with its UTC offset.

    Timestamps are saved as naive server-local time (``datetime.now``); without
    an offset, a browser interprets them in its own timezone.
    """
    return dt.astimezone().isoformat() if dt else None


class Base(DeclarativeBase):
    """Base class for metadata SQLAlchemy models."""


class HostedUpload(Base):
    """A public upload URL, kept until the host drops it so it can be scrubbed from stored requests."""

    __tablename__ = "hosted_uploads"
    url: Mapped[str] = mapped_column(String(1000), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class SigninRequest(Base):
    """A sign-in the allow-lists refused, kept so the admin can approve it from Settings.

    Keyed by ``provider:sub`` (an X account has no email to key on). ``approved`` lets that identity in on its
    next attempt; denying deletes the row, and a retry simply asks again.
    """

    __tablename__ = "signin_requests"
    identity: Mapped[str] = mapped_column(String(300), primary_key=True)  # provider:sub
    provider: Mapped[str] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class User(Base):
    """Represent a user account.

    Users may sign in via OAuth or local credentials. Each owns their threads
    and media, and provider API keys are stored per user. The administrator
    controls instance-wide settings such as the VPN.
    """

    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # uuid hex
    # Null for a sign-in that has no email (X): the account is found by (provider, provider_sub), and the
    # email, where there is one, only ever links a second sign-in to the same person.
    email: Mapped[str | None] = mapped_column(String(320), unique=True, index=True, nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    provider: Mapped[str] = mapped_column(String(32))  # google | microsoft | x | local
    provider_sub: Mapped[str] = mapped_column(String(255))  # stable per-provider user id
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Login cookies carry the version they were made at; raising it signs every other device out
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # argon2id hash for a local (email + password) admin account; null for OAuth users
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Per-user provider keys, JSON {"pollo": "...", "venice": "...", "openrouter": "..."}
    api_keys_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Where source media (image/audio/video) is hosted for providers that only
    # take a URL (Pollo). JSON {"primary","backup","expiry_minutes","selfhost_base"};
    # null = fall back to the instance default. See web/uploads/settings.py.
    upload_prefs_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class JsonIds[OwnerT, ItemT]:
    """Store an attribute's list as JSON in its corresponding text column.

    The backing column name appends ``_json`` (for example,
    ``character_ids_json``). Empty or unreadable values return an empty list;
    writes remove duplicates unless ``unique=False``.
    """

    def __init__(self, adapter: TypeAdapter[list[ItemT]], *, unique: bool = True) -> None:
        """Set the JSON list adapter and whether writes drop repeated items."""
        self.adapter = adapter
        self.unique = unique

    def __set_name__(self, owner: type[OwnerT], name: str) -> None:
        """Record the backing column's name, which is the attribute's plus `_json`."""
        self.column = f"{name}_json"

    @overload
    def __get__(self, obj: None, owner: type[OwnerT]) -> Self: ...

    @overload
    def __get__(self, obj: OwnerT, owner: type[OwnerT] | None = None) -> list[ItemT]: ...

    def __get__(self, obj: OwnerT | None, owner: type[OwnerT] | None = None) -> Self | list[ItemT]:
        """Decode the backing column, or [] when it is empty or unreadable."""
        if obj is None:
            return self
        try:
            return self.adapter.validate_json(getattr(obj, self.column) or "[]")
        except ValidationError:
            return []

    def __set__(self, obj: OwnerT, value: list[ItemT] | None) -> None:
        """Encode `value` into the backing column as JSON."""
        items = list(value or [])
        setattr(obj, self.column, json.dumps(list(dict.fromkeys(items)) if self.unique else items))


class DefaultsBucket:
    """Define the default character and instruction lists shared by chat models.

    ``ChatSettings`` holds defaults for every chat, while ``ChatSpace`` holds
    defaults for conversations in one space.
    """

    default_character_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_instruction_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_instruction_group_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_character_ids: JsonIds[DefaultsBucket, int] = JsonIds(_JSON_IDS)
    default_instruction_ids: JsonIds[DefaultsBucket, int] = JsonIds(_JSON_IDS)
    default_instruction_group_ids: JsonIds[DefaultsBucket, int] = JsonIds(_JSON_IDS)

    def defaults_dict(self) -> dict[str, list[int]]:
        """Return the default lists keyed by their public field names."""
        return {
            "default_character_ids": self.default_character_ids,
            "default_instruction_ids": self.default_instruction_ids,
            "default_instruction_group_ids": self.default_instruction_group_ids,
        }


class ChatConversation(Base):
    """Represent a chat conversation and its branch and display settings."""

    __tablename__ = "chat_conversations"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    title: Mapped[str] = mapped_column(String(255), default="New chat")
    text_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    image_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    video_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Instruction snippets attached individually (ChatInstruction.id list, JSON)
    instruction_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Instruction groups attached (ChatInstructionGroup.id list, JSON); each
    # contributes all its snippets. Groups + individual snippets are flattened
    # and de-duped into the instructions sent to the model (see web/chat/generation.py).
    instruction_group_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The space this chat belongs to (ChatSpace.id); null = unfiled. A space is
    # a chat-only grouping that seeds new chats with its default characters and
    # instructions — unrelated to generation Projects.
    space_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # The last message of the branch being shown (messages form a tree: an
    # edit or retry adds a sibling instead of deleting what came after)
    current_leaf_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Characters attached to this chat (Character.id list, JSON)
    character_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # A branch of another chat: the chat and the message it was branched at
    # (the original may since have been deleted)
    forked_from_id: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    forked_from_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What the messages copied into a branch had cost, so the chat's total
    # can say how much was spent before it branched
    inherited_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    inherited_credits: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    # Which view a thread opens on: "chat" or "gallery". Both views (the
    # conversation and the generations gallery) exist on every thread; this
    # only sets the default landing view and the sidebar filter bucket.
    kind: Mapped[str] = mapped_column(String(10), default="chat", server_default="chat")
    # The composer settings last used here (mode, sliders, media options; JSON)
    settings_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Defaults (global or its space's) switched off in this chat only. JSON
    # object keyed by character, instruction or instruction_group, each a list of ids.
    hidden_defaults_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Instruction snippets/groups paused in this chat: still attached (own or
    # inherited) but temporarily not sent to the model, until resumed. JSON
    # object keyed by instruction or instruction_group, each a list of ids.
    paused_instructions_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Imported from another app (web/transfer/chatgpt/): where from, its id
    # there and when it was last changed there, so a later import of the
    # same export only adds what's new
    import_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    import_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    import_updated_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, index=True)
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )
    library_items: Mapped[list[ChatLibraryItem]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict[str, JsonValue]:
        """Serialize the conversation and its public settings."""
        return {
            "id": self.id,
            "title": self.title,
            "text_model": self.text_model,
            "image_model": self.image_model,
            "video_model": self.video_model,
            "instruction_ids": self.instruction_ids,
            "instruction_group_ids": self.instruction_group_ids,
            "space_id": self.space_id,
            "current_leaf_id": self.current_leaf_id,
            "character_ids": self.character_ids,
            "forked_from_id": self.forked_from_id,
            "forked_from_message_id": self.forked_from_message_id,
            "pinned": bool(self.pinned),
            "kind": self.kind or "chat",
            "settings": self.settings,
            "hidden_defaults": self.hidden_defaults,
            "paused_instructions": self.paused_instructions,
            "import_source": self.import_source,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }

    @property
    def hidden_defaults(self) -> dict[str, list[int]]:
        """Return hidden default ids grouped by resource type."""
        try:
            raw = _JSON_ID_GROUPS.validate_json(self.hidden_defaults_json or "{}")
        except ValidationError:
            raw = {}
        return {k: raw.get(k) or [] for k in ("character", "instruction", "instruction_group")}

    @hidden_defaults.setter
    def hidden_defaults(self, value: dict[str, list[int]] | None) -> None:
        """Store non-empty hidden-default lists without duplicate ids."""
        kept = {k: list(dict.fromkeys(ids)) for k, ids in (value or {}).items() if ids}
        self.hidden_defaults_json = json.dumps(kept) if kept else None

    @property
    def paused_instructions(self) -> dict[str, list[int]]:
        """Return paused instruction ids grouped by resource type."""
        try:
            raw = _JSON_ID_GROUPS.validate_json(self.paused_instructions_json or "{}")
        except ValidationError:
            raw = {}
        return {k: raw.get(k) or [] for k in ("instruction", "instruction_group")}

    @paused_instructions.setter
    def paused_instructions(self, value: dict[str, list[int]] | None) -> None:
        """Store non-empty paused-instruction lists without duplicate ids."""
        kept = {k: list(dict.fromkeys(ids)) for k, ids in (value or {}).items() if ids}
        self.paused_instructions_json = json.dumps(kept) if kept else None

    @property
    def settings(self) -> dict[str, JsonValue] | None:
        """Decode composer settings, or return ``None`` if absent or invalid."""
        try:
            return _JSON_OBJECT.validate_json(self.settings_json) if self.settings_json else None
        except ValidationError:
            return None

    @settings.setter
    def settings(self, value: dict[str, JsonValue] | None) -> None:
        """Encode composer settings, clearing the column for an empty value."""
        self.settings_json = json.dumps(value) if value else None

    character_ids: JsonIds[ChatConversation, int] = JsonIds(_JSON_IDS)
    instruction_ids: JsonIds[ChatConversation, int] = JsonIds(_JSON_IDS)
    instruction_group_ids: JsonIds[ChatConversation, int] = JsonIds(_JSON_IDS)


class Character(Base):
    """Represent a reusable character with reference images.

    Image files live under ``<data>/characters/<id>/`` and characters can be
    attached to chats and generations. A non-null ``conversation_id`` marks an
    ad hoc character that belongs to that chat until promoted.
    """

    __tablename__ = "characters"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    images_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    images: JsonIds[Character, str] = JsonIds(_JSON_STRINGS, unique=False)  # in the order shown

    def to_dict(self) -> dict[str, JsonValue]:
        """Serialize the character and its image metadata."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "images": self.images,
            "conversation_id": self.conversation_id,
            "adhoc": self.conversation_id is not None,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class ChatInstruction(Base):
    """Represent a reusable instruction snippet.

    Settings buckets (``ChatSettings`` and ``ChatSpace``) determine which
    snippets new chats start with. A non-null ``conversation_id`` marks a
    chat-only snippet that belongs to that chat until promoted.
    """

    __tablename__ = "chat_instructions"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text, default="")
    conversation_id: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    def to_dict(self) -> dict[str, JsonValue]:
        """Serialize the instruction snippet."""
        return {
            "id": self.id,
            "name": self.name,
            "content": self.content,
            "conversation_id": self.conversation_id,
            "chat_only": self.conversation_id is not None,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class ChatInstructionGroup(Base):
    """Represent a named bundle of instruction snippets.

    Attaching a group contributes its snippets to a chat; duplicate snippets
    are sent only once. Settings buckets determine which groups new chats use.
    """

    __tablename__ = "chat_instruction_groups"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    snippet_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    snippet_ids: JsonIds[ChatInstructionGroup, int] = JsonIds(_JSON_IDS)

    def to_dict(self) -> dict[str, JsonValue]:
        """Serialize the group and its snippet ids."""
        return {
            "id": self.id,
            "name": self.name,
            "snippet_ids": self.snippet_ids,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class ChatSpace(DefaultsBucket, Base):
    """Represent a chat-only grouping of conversations.

    Each conversation uses the space's character and instruction defaults in
    addition to global defaults. Spaces are unrelated to generation projects.
    """

    __tablename__ = "chat_spaces"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    def to_dict(self) -> dict[str, JsonValue]:
        """Serialize the space and its default lists."""
        return {
            "id": self.id,
            "name": self.name,
            **self.defaults_dict(),
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class ChatSettings(DefaultsBucket, Base):
    """Represent the current user's global chat defaults.

    One row stores defaults used by every chat; a space's defaults stack on top
    and remain a separate bucket.
    """

    __tablename__ = "chat_settings"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[int] = mapped_column(primary_key=True)  # always 1
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)
    # The text model that names new chats (None = the chat's own model)
    title_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Starred models per picker kind (text / image / video / audio)
    model_favourites_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The composer's presets (named model + option snapshots); the frontend owns their shape
    presets_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    @property
    def model_favourites(self) -> dict[str, list[str]]:
        """Starred model ids by picker kind; {} when unset or unreadable."""
        try:
            return _JSON_STRING_GROUPS.validate_json(self.model_favourites_json or "{}")
        except ValidationError:
            return {}

    @model_favourites.setter
    def model_favourites(self, value: dict[str, list[str]]) -> None:
        self.model_favourites_json = json.dumps({kind: list(dict.fromkeys(ids)) for kind, ids in value.items()})

    @property
    def presets(self) -> list[dict[str, JsonValue]] | None:
        """The composer's saved presets (opaque to the server); None when never saved."""
        if self.presets_json is None:
            return None
        try:
            return _JSON_OBJECTS.validate_json(self.presets_json)
        except ValidationError:
            return []

    @presets.setter
    def presets(self, value: list[dict[str, JsonValue]]) -> None:
        self.presets_json = json.dumps(value)

    def to_dict(self) -> dict[str, JsonValue]:
        """Serialize the default lists, title model, model favourites and presets."""
        favourites: dict[str, JsonValue] = {kind: list[JsonValue](ids) for kind, ids in self.model_favourites.items()}
        presets = self.presets
        return {
            **self.defaults_dict(),
            "title_model": self.title_model,
            "model_favourites": favourites,
            "presets": None if presets is None else list[JsonValue](presets),
        }


class ChatMessage(Base):
    """Represent one message in a chat branch.

    ``media_json`` stores uploaded or generated media items; see
    ``web/chat/__init__.py`` for their shape. Messages form a tree through
    ``parent_id`` (``None`` starts a branch); siblings are alternative versions
    of the same turn.
    """

    __tablename__ = "chat_messages"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        index=True,
    )
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    role: Mapped[str] = mapped_column(String(20))  # 'user' | 'assistant'
    content: Mapped[str] = mapped_column(Text, default="")
    media_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Earlier wordings of a reply whose text alone was written again (Edit /
    # Redo text): {"items": [{"content", "model"}], "shown": i}. `content` is
    # always items[shown]; None until the text is first written again.
    text_versions_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The composer mode the turn ran in (auto/text/image/video), so an edit or
    # retry reruns it the same way; None on messages from before it was kept
    mode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # None = the chat's branch; 'gallery' = a standalone gallery exchange that
    # sits beside the chat (never its context, branch or version arrows)
    lane: Mapped[str | None] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="done")  # 'streaming' | 'done' | 'error'
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    # The reply's chat-model calls, one per round of the tool loop: model, tokens, seconds, cost
    calls_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The tool calls the reply made and the results they got, round by round, as sent (no text: that is
    # `content`, the wording shown); replayed in later turns' history
    transcript_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The message it was imported from (see ChatConversation.import_id)
    import_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    conversation: Mapped[ChatConversation] = relationship(back_populates="messages")

    @property
    def media(self) -> list[dict[str, JsonValue]]:
        """Decode attached media, returning an empty list for invalid JSON."""
        if not self.media_json:
            return []
        try:
            return _JSON_MEDIA.validate_json(self.media_json)
        except ValidationError:
            return []

    @property
    def calls(self) -> list[dict[str, JsonValue]]:
        """Decode the chat-model calls the reply made, returning an empty list for invalid JSON."""
        if not self.calls_json:
            return []
        try:
            return _JSON_OBJECTS.validate_json(self.calls_json)
        except ValidationError:
            return []

    @property
    def transcript(self) -> list[dict[str, JsonValue]]:
        """Decode the reply's tool rounds, returning an empty list for none or invalid JSON."""
        if not self.transcript_json:
            return []
        try:
            return _JSON_OBJECTS.validate_json(self.transcript_json)
        except ValidationError:
            return []

    @property
    def text_versions(self) -> tuple[list[dict[str, JsonValue]], int]:
        """The reply's wordings (oldest first) and which one is shown; ([], 0) if never rewritten."""
        if not self.text_versions_json:
            return [], 0
        try:
            data = _JSON_OBJECT.validate_json(self.text_versions_json)
        except ValidationError:
            return [], 0
        raw = data.get("items")
        items = [
            i
            for i in (raw if isinstance(raw, list) else [])
            if isinstance(i, dict) and isinstance(i.get("content"), str)
        ]
        if not items:
            return [], 0
        shown = data.get("shown")
        if not isinstance(shown, int) or isinstance(shown, bool) or not 0 <= shown < len(items):
            shown = len(items) - 1
        return items, shown

    @property
    def prompt_version(self) -> int | None:
        """Which wording of the prompt this is about.

        For a prompt: the wording it has now (0 until it's first edited). For a reply: the wording its words
        showing were written from (None for words from before prompts kept their wordings).
        """
        items, shown = self.text_versions
        if self.role == "user":
            return shown if items else 0
        made_from = items[shown].get("prompt_version") if items else None
        return made_from if isinstance(made_from, int) and not isinstance(made_from, bool) else None

    def to_dict(self) -> dict[str, JsonValue]:
        """Serialize the message and its attached media."""
        items = self.text_versions[0]
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "parent_id": self.parent_id,
            "role": self.role,
            "content": self.content,
            "media": self.media,
            "model": self.model,
            "mode": self.mode,
            "lane": self.lane,
            "status": self.status,
            "error": self.error,
            "cost": self.cost,
            "has_request": bool(self.calls_json),  # the request itself is fetched when asked for: it can be large
            # Only the count and position: the words themselves come with each switch
            "text_versions": len(items),
            "text_shown": self.text_versions[1],
            "prompt_version": self.prompt_version,
            # A prompt's earlier wordings, for its history (a reply's are fetched one at a time when switched to)
            "prompt_history": [str(i["content"]) for i in items] if self.role == "user" else [],
            "created_at": iso(self.created_at),
        }


class ChatImportSkip(Base):
    """An imported chat the user deleted, so importing it again doesn't bring it back."""

    __tablename__ = "chat_import_skips"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    source: Mapped[str] = mapped_column(String(20), primary_key=True)
    import_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class ChatLibraryItem(Base):
    """Represent chat media detached from its original message.

    Edits or retries may remove the original message. Media still attached to
    messages lives in ``ChatMessage.media_json``; the library view shows both.
    """

    __tablename__ = "chat_library_items"
    # Tenant owner (multi-tenant isolation); backfilled to the admin in 0020
    user_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    id: Mapped[int] = mapped_column(primary_key=True)
    media_id: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    conversation_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        index=True,
    )
    item_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    detached_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    conversation: Mapped[ChatConversation] = relationship(back_populates="library_items")

    @property
    def item(self) -> dict[str, JsonValue]:
        """Decode the media item, returning an empty mapping for invalid JSON."""
        try:
            return _JSON_OBJECT.validate_json(self.item_json)
        except ValidationError:
            return {}
