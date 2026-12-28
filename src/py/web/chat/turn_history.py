"""What a turn looks up in the chat so far: latest media, the pictures it can name, instructions, characters."""

import logging
from datetime import datetime

from web.chat import questions
from web.chat.cast import cast_parts, picture_refs
from web.chat.catalogue import RefMode, model_info
from web.chat.constants import CHAT_PREVIEW_SIZE
from web.chat.generation import Window, conversation, picture_tag
from web.chat.helpers import conversation_dir
from web.chat.tools import (
    SYSTEM_PROMPT,
)
from web.chat.turn_base import TurnBase
from web.core.metadata import MediaItem
from web.core.metadata.models import ChatMessage
from web.media import thumbs
from web.types import JsonValue
from web.uploads.files import file_to_data_url

log = logging.getLogger(__name__)

REVIEW_PICTURES = 2  # both tries of a picture, when the chat model may look at what it made
MADE_LABEL = "[The picture this reply made, added here by the app]"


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

    def _reviews(self) -> bool:
        """Whether the chat model looks at a picture it made: the setting is on, and it can take the pictures."""
        info = model_info("text", self.s.text_model)
        limit = (info or {}).get("max_images")
        sees = info is None or "image" in (info.get("input_modalities") or [])
        return self.check_pictures and sees and (limit is None or limit > REVIEW_PICTURES)

    def pictures(self) -> dict[str, str]:
        """Every picture the chat model can name, by its id: the chat's (the version showing) and the characters'."""
        return {**self._chat_pictures(), **picture_refs(self.characters)}

    def _chat_pictures(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for item in [*(i for m in self.history for i in m.shown_media), *self.media]:
            if item.get("kind") == "image" and (file := item.get("file")):
                found[item["id"]] = file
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
        for item in [*reversed(self.media), *(i for m in reversed(self.history) for i in reversed(m.shown_media))]:
            if item.get("kind") in kinds and item.get("status") == "done" and (file := item.get("file")):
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
        if limit and as_tool_calls and self._reviews():
            limit -= REVIEW_PICTURES
        cast = cast_parts(self.characters, vision=vision, max_images=limit)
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
        messages += self._so_far(as_tool_calls=as_tool_calls)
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

    def _so_far(self, *, as_tool_calls: bool) -> list[dict[str, JsonValue]]:
        """The start of this reply when it goes on from there: what it asked and the answers."""
        if not self.kept:
            return []
        if as_tool_calls:
            calls = questions.as_calls(self.message_id, self.kept, self.questions)
            return [*calls, self._shown(self.before, MADE_LABEL)] if self.before and self._reviews() else calls
        said: dict[str, JsonValue] = {"role": "assistant", "content": questions.as_text(self.kept, self.questions)}
        return [said] if self.rewrite else [said, {"role": "user", "content": "[your reply goes on from here]"}]

    def _shown(self, picture: MediaItem, words: str) -> dict[str, JsonValue]:
        """A picture this reply made, as the chat model gets to see it, with `words` after it."""
        path = conversation_dir(self.conv_id) / (picture.get("file") or "")
        preview = thumbs.make_thumb(path, CHAT_PREVIEW_SIZE) or path
        return {
            "role": "user",
            "content": [
                {"type": "text", "text": picture_tag(picture["id"])},
                {"type": "image_url", "image_url": {"url": file_to_data_url(preview)}},
                {"type": "text", "text": words},
            ],
        }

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
