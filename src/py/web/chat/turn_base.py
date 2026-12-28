"""The state every layer of a chat turn shares: the conversation, settings, message row and cost."""

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Unpack

from web import characters
from web.chat import slots
from web.chat.catalogue import model_info
from web.chat.generation import (
    conversation_instructions,
)
from web.chat.helpers import branch_to, effective_ids
from web.chat.models import TurnSettings
from web.chat.schemas import DeltaEvent, MediaCard, MediaEvent, TurnEvent
from web.core.metadata import MediaFields, MediaItem, get_db
from web.core.metadata.models import Character, ChatMessage
from web.media.index import remember_message_media

if TYPE_CHECKING:
    from web.types import JsonValue

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TurnLink:
    """How a running turn talks to whoever started it: events out (`emit`), cancellation in (`cancel`)."""

    emit: Callable[[TurnEvent], None]
    cancel: threading.Event


@dataclass(frozen=True)
class Reword:
    """A reply whose words are being written again, rather than a new reply.

    `spent` is what the reply already cost (its pictures, and the words being replaced), so the total stays
    right. `rewrite` is (the reply's current words, how to change them): the chat model sees its reply and
    the instruction, and writes it again; None = write them afresh from the conversation alone. `kept` is the start of
    the reply that stays (up to its last answered question): the new words go after it. `media` is what the reply had
    made when it goes on from an answer. `after` is for
    the stream that runs the turn, not the turn: it runs once the turn has saved, and a message it returns goes
    out as a final "done".
    """

    spent: float = 0.0
    rewrite: tuple[str, str] | None = None
    after: Callable[[], ChatMessage | None] | None = None
    kept: str = ""
    media: tuple[MediaItem, ...] = ()


class TurnBase:
    """The state every layer of a chat turn shares: the conversation, settings, message row and cost."""

    def __init__(
        self,
        conv_id: str,
        settings: TurnSettings,
        message_id: int,
        link: TurnLink,
        reword: Reword | None = None,
    ) -> None:
        """Set up the turn: which conversation, which settings, which message row.

        `reword` is given when only the reply's words are being generated again.
        """
        self.conv_id = conv_id
        self.s = settings
        self.message_id = message_id
        self.emit = link.emit
        self.cancel = link.cancel
        self.db = get_db()
        self.check_pictures = self.db.get_settings().check_pictures
        # Only this reply's own branch — other versions of earlier turns aren't context
        self.history = branch_to(self.db.get_chat_messages(conv_id), message_id)[:-1]
        self.instructions = conversation_instructions(conv_id)
        conv = self.db.get_conversation(conv_id)
        # Attached to the chat (or by its defaults). Only the chat model sees them; it decides how to use them.
        # Image, Video and Audio mode send just what the user wrote and attached.
        self.characters: list[Character] = []
        if self.s.mode not in ("image", "video", "audio"):
            self.characters = characters.load(effective_ids(conv, "character"), self.db)
        self.kept: str = reword.kept if reword else ""
        self.content: str = self.kept
        self.questions: list[dict[str, JsonValue]] = []  # those the reply has asked, with their answers
        # What this reply has already cost (its pictures, when only the words
        # are being generated again), so the total stays right.
        self.cost: float = reword.spent if reword else 0.0
        # The chat-model calls this reply makes (a reworded reply keeps the ones it already made)
        self.calls: list[dict[str, JsonValue]] = []
        # The tool rounds of a reply made before each version kept its own call (read only; kept when reworded)
        self.transcript: list[dict[str, JsonValue]] = []
        if reword and (old := self.db.get_chat_message(message_id)):
            self.calls = old.calls
            self.questions = old.questions
            self.transcript = old.transcript  # new words, the same pictures and calls
        self.media: list[MediaItem] = list(reword.media) if reword else []
        # The picture the reply had when it asked: one made after the answer is another try at it
        self.before: MediaItem | None = next(
            (
                m
                for m in self.media
                if m.get("kind") == "image" and m.get("status") == "done" and m.get("source") == "generated"
            ),
            None,
        )
        self.rewrite = reword.rewrite if reword else None
        # Generation calls already run this turn: a model that repeats the
        # exact same call (same tool, same arguments) isn't charged twice
        self._calls_made: set[str] = set()
        # The wording of the prompt this turn answers, so each version it makes remembers it
        prompt = next((m for m in reversed(self.history) if m.role == "user"), None)
        self.prompt_version: int = prompt.prompt_version or 0 if prompt else 0
        # The media this turn made, in order (each tool call notes what it made, to keep the call with it)
        self.made: list[MediaItem] = []

    def _save_spend(self) -> None:
        """Store the calls and cost so far, so a server restart mid-reply doesn't lose them."""
        self.db.update_chat_message(
            self.message_id,
            cost=round(self.cost, 6) if self.cost else None,
            calls_json=json.dumps(self.calls) if self.calls else None,
        )

    def _append(self, text: str) -> None:
        self.content += text
        self.emit(DeltaEvent(type="delta", text=text))

    def _new_paragraph(self) -> None:
        if self.content and not self.content.endswith("\n\n"):
            self._append("\n\n")

    def _say(self, text: str) -> None:
        """Add words to the reply, as a paragraph of their own."""
        if text.strip():
            self._new_paragraph()
            self._append(text.strip())

    def _add_media(self, item: MediaItem) -> None:
        """Put a new generation in the response: the newest version of its kind's card, or that kind's first card.

        `item` is updated in place to the card it became (its id is the card's), so later updates find it.
        """
        item["prompt_version"] = self.prompt_version
        placed: MediaItem = item

        def change(media: list[MediaItem]) -> list[MediaItem]:
            nonlocal placed
            at = slots.slot_of(media, item.get("kind"))
            # A card still rendering keeps its place: its poller writes to it by id
            if at is None or media[at].get("status") == "pending":
                return [*media, item]
            placed = slots.into_slot(media[at], item)
            return [*media[:at], placed, *media[at + 1 :]]

        self.db.edit_chat_media(self.message_id, change)
        if placed is not item:
            item.update(placed)  # placed has every key item has
        self.media = [m for m in self.media if m.get("id") != item["id"]]
        self.media.append(item)
        self.made.append(item)
        self._list_if_done(item)
        self._emit_media(item)

    def _update_media(self, item: MediaItem, **fields: Unpack[MediaFields]) -> None:
        item.update(**fields)
        self.db.update_chat_media_item(self.message_id, item["id"], **fields)
        self._list_if_done(item)
        self._emit_media(item)

    def _list_if_done(self, item: MediaItem) -> None:
        """Put a finished file in the media list now, not after its rebuild."""
        if item.get("status") == "done" and (msg := self.db.get_chat_message(self.message_id)):
            remember_message_media(msg)

    def _emit_media(self, item: MediaItem) -> None:
        self.emit(MediaEvent(type="media", message_id=self.message_id, item=MediaCard.model_validate(item)))

    def _accepts_refs(self) -> bool:
        info = model_info("image", self.s.image_model)
        return not info or "image" in (info.get("input_modalities") or [])

    def _max_refs(self) -> int | None:
        """How many reference images the image model takes (None = unknown)."""
        return (model_info("image", self.s.image_model) or {}).get("max_refs")
