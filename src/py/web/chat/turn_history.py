"""What a turn looks up in the chat so far: latest media, the pictures it can name, instructions, characters."""

import logging
from datetime import datetime

from web.chat.catalogue import RefMode, model_info
from web.chat.generation import Window, character_pictures, characters_parts, conversation
from web.chat.helpers import effective_ids
from web.chat.tools import (
    SYSTEM_PROMPT,
)
from web.chat.turn_base import TurnBase
from web.core.metadata.models import ChatInstruction, ChatMessage
from web.types import JsonValue

log = logging.getLogger(__name__)


def _with_cast(messages: list[dict[str, JsonValue]], parts: list[dict[str, JsonValue]]) -> None:
    """Put the characters' parts in front of the first user message (a message of their own when there is none)."""
    if not parts:
        return
    first = next((m for m in messages if m.get("role") == "user"), None)
    content = first.get("content") if first else None
    if first and isinstance(content, list):
        first["content"] = [*parts, *content]
    elif first and isinstance(content, str):
        first["content"] = [*parts, {"type": "text", "text": content}]
    else:
        messages.append({"role": "user", "content": list[JsonValue](parts)})


class HistoryTurn(TurnBase):
    """What a turn looks up in the chat so far: latest media, the pictures it can name, instructions, characters."""

    def _last_user(self) -> ChatMessage | None:
        return next((m for m in reversed(self.history) if m.role == "user"), None)

    def pictures(self) -> dict[str, str]:
        """Every picture the chat model can name, by its id: the chat's (the version showing) and the characters'."""
        found: dict[str, str] = {}
        for item in [*(i for m in self.history for i in m.media), *self.media]:
            item_id, file = item.get("id"), item.get("file")
            if item.get("kind") == "image" and isinstance(item_id, str) and isinstance(file, str):
                found[item_id] = file
        for char in self.characters:
            found.update(character_pictures(char))
        return found

    def _latest_video(self) -> str | None:
        """The most recent finished video (this turn first, then history)."""
        return self._latest_media_file("video")

    def _latest_audio(self) -> str | None:
        """The most recent audio attachment (this turn first, then history).

        It is the uploaded track a lip-sync model drives a portrait with.
        """
        return self._latest_media_file("audio")

    def _latest_clip(self) -> str | None:
        """The most recent audio or video (this turn first, then history): the clip speech to text transcribes."""
        return self._latest_media_file("audio", "video")

    def _latest_media_file(self, *kinds: str) -> str | None:
        for item in [*reversed(self.media), *(i for m in reversed(self.history) for i in reversed(m.media))]:
            if item["kind"] in kinds and item.get("status") == "done" and isinstance((file := item.get("file")), str):
                return file
        return None

    def _build_llm_messages(self, *, vision: bool, as_tool_calls: bool = False) -> list[dict[str, JsonValue]]:
        messages: list[dict[str, JsonValue]] = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT.format(today=datetime.now().astimezone().strftime("%A %d %B %Y")),
            }
        ]
        if self.instructions:
            # The user's own custom instructions, verbatim
            messages.append({"role": "system", "content": self.instructions})
        info = model_info("text", self.s.text_model) or {}
        # A model that takes few pictures gets the characters' first, then the chat's newest
        limit = info.get("max_images")
        cast = characters_parts(self.characters, vision=vision, max_images=limit)
        left = None if limit is None else limit - sum(p["type"] == "image_url" for p in cast)
        messages += conversation(
            self.conv_id,
            self.history,
            vision=vision,
            window=Window(info.get("context_length"), left),
            as_tool_calls=as_tool_calls,
        )
        # The characters change only when the chat's cast does, so they go at the start, where they stay cached
        _with_cast(messages, cast)
        if self.rewrite:
            previous, instruction = self.rewrite
            rewrite_turn: list[dict[str, JsonValue]] = [
                {"role": "assistant", "content": previous},
                {
                    "role": "user",
                    "content": (
                        "Rewrite your reply above with this change: "
                        f"{instruction}\n\nReply with the complete rewritten reply only — no preamble, "
                        "no comments on what changed."
                    ),
                },
            ]
            messages += rewrite_turn
        return messages

    def _chat_instructions(self) -> list[ChatInstruction]:
        """The instruction snippets applied to this chat: its own, its defaults', and those in its groups."""
        conv = self.db.get_conversation(self.conv_id)
        ids = set(effective_ids(conv, "instruction"))
        group_ids = set(effective_ids(conv, "instruction_group"))
        for group in self.db.list_instruction_groups():
            if group.id in group_ids:
                ids.update(group.snippet_ids)
        return [i for i in self.db.list_instructions() if i.id in ids]

    def build_ref_items(self, ref_mode: RefMode) -> list[dict[str, str]]:
        """Build the named reference list for a reference-to-video model.

        Supported attachments receive [@name] handles, subject to per-type and
        total limits. Order matches the composer so each handle stays stable.
        """
        user = self._last_user()
        types = set(ref_mode.get("types") or ("image", "video", "audio"))
        limits = ref_mode.get("limits") or {}
        total_max = ref_mode.get("max")
        counts: dict[str, int] = {}
        items: list[dict[str, str]] = []
        for m in user.media if user else []:
            kind = m.get("kind")
            file = m.get("file")
            if not isinstance(kind, str) or not isinstance(file, str) or kind not in types:
                continue
            counts[kind] = counts.get(kind, 0) + 1
            if limits.get(kind) and counts[kind] > limits[kind]:
                continue  # over this type's cap — leave it out (its [@name] won't resolve)
            items.append({"file": file, "name": f"{kind}{counts[kind]}", "type": kind})
            if total_max and len(items) >= total_max:
                break
        return items
