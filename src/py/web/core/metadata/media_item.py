"""One media card of a chat message or detached library entry, as stored (ChatMessage.media_json, library item_json).

Every field but the id is optional: older cards lack newer fields. `MediaFields` (no id) is what a write may
change, and what a card keeps of each earlier version. The stored
JSON is not checked against it on read (the shown fields are, by the API's response model); it says what the code
may write, so a misspelt field is a type error.
"""

from typing import Literal, TypedDict, cast

from web.types import JsonValue

type MediaKind = Literal["image", "video", "audio", "transcript"]
type MediaStatus = Literal["pending", "done", "error"]


class MediaFields(TypedDict, total=False):
    """A media card's fields but its id (see web/chat/schemas.py MediaCard for what each one means to the UI)."""

    kind: MediaKind
    source: Literal["upload", "generated"]
    status: MediaStatus
    file: str | None  # under <data>/chat/<conversation_id>/; null until the render lands
    prompt: str | None
    model: str | None
    params: dict[str, JsonValue] | None
    job_id: str | None
    error: str | None
    moderated: bool | None
    cost: float | None  # dollars
    credits: float | None  # Pollo bills in credits instead
    text: str | None  # a transcript's words
    request: dict[str, JsonValue] | None
    response: dict[str, JsonValue] | None
    favourite: bool | None
    hidden: bool | None
    prompt_version: int | None
    versions: "list[MediaFields] | None"  # the card's other versions (VERSION_FIELDS of each)
    version_shown: int | None
    tries_from: int | None  # the versions from here on are one reply's tries, until the user picks one
    call: dict[str, JsonValue] | None  # the chat model's tool call that asked for it
    call_result: str | None  # what that call got back
    import_file: str | None  # the ChatGPT export file it came from
    import_media_id: str | None  # its id on the server it was exported from


class MediaItem(MediaFields):
    """A stored media card: its stable id (the UI upserts by it) and its fields."""

    id: str


def from_json(item: dict[str, JsonValue]) -> MediaItem:
    """A card read from plain JSON (an export of this app), taken as stored cards are: unchecked."""
    return cast("MediaItem", item)


def as_json(item: MediaFields) -> dict[str, JsonValue]:
    """A card as plain JSON (what it is on disk), for code that handles any JSON."""
    return cast("dict[str, JsonValue]", item)
