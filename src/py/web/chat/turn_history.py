"""What a turn looks up in the chat so far: latest media, chosen images, instructions, references, characters."""

import logging
from datetime import datetime

from fastapi import HTTPException

from web import characters
from web.characters import CharacterInfo
from web.chat.catalogue import RefMode, model_info
from web.chat.constants import AUTO_REFS
from web.chat.generation import (
    RefLimits,
    characters_note,
    conversation,
    dedupe,
    is_conversational,
    plan_refs,
    ref_key,
)
from web.chat.helpers import effective_ids
from web.chat.schemas import CharactersEvent
from web.chat.tools import (
    SYSTEM_PROMPT,
)
from web.chat.turn_base import TurnBase
from web.core.metadata.models import Character, ChatInstruction, ChatMessage
from web.media.paths import chat_file
from web.types import JsonValue

log = logging.getLogger(__name__)


def _with_note(messages: list[dict[str, JsonValue]], note: str) -> None:
    """Put `note` at the start of the newest user message (or after everything when the last isn't one)."""
    part: dict[str, JsonValue] = {"type": "text", "text": note}
    last = messages[-1] if messages else None
    content = last.get("content") if last and last.get("role") == "user" else None
    if isinstance(content, list):
        content.insert(0, part)
    else:
        messages.append({"role": "user", "content": [part]})


class HistoryTurn(TurnBase):
    """What a turn looks up in the chat so far: latest media, chosen images, instructions, references, characters."""

    def _last_user(self) -> ChatMessage | None:
        return next((m for m in reversed(self.history) if m.role == "user"), None)

    def _latest_images(self, n: int | None) -> list[str]:
        """The n most recent finished images (None = all), this turn first, then history."""

        def done_images(media: list[dict[str, JsonValue]]) -> list[str]:
            return [
                file
                for item in reversed(media)
                if item["kind"] == "image"
                and item.get("status") == "done"
                and isinstance((file := item.get("file")), str)
            ]

        found = done_images(self.media)
        for msg in reversed(self.history):
            found.extend(done_images(msg.media))
        return found if n is None else found[:n]

    def _chosen_images(self) -> list[str]:
        """The chat's images the user switched on in the composer's References bar."""
        return [f for f in self.s.ref_choices.on if not f.startswith(characters.REF_PREFIX) and self._in_chat(f)]

    def _in_chat(self, file: str) -> bool:
        """Whether this chat's folder has the file (a name with directories in it never does)."""
        try:
            return chat_file(self.conv_id, file).is_file()
        except HTTPException:
            return False

    def _latest_video(self) -> str | None:
        """The most recent finished video (this turn first, then history)."""
        return self._latest_media_file("video")

    def _latest_audio(self) -> str | None:
        """The most recent audio attachment (this turn first, then history).

        It is the uploaded track a lip-sync model drives a portrait with.
        """
        return self._latest_media_file("audio")

    def _latest_media_file(self, kind: str) -> str | None:
        for item in [*reversed(self.media), *(i for m in reversed(self.history) for i in reversed(m.media))]:
            if item["kind"] == kind and item.get("status") == "done" and isinstance((file := item.get("file")), str):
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
        window = (model_info("text", self.s.text_model) or {}).get("context_length")
        messages += conversation(
            self.conv_id, self.history, vision=vision, context_length=window, as_tool_calls=as_tool_calls
        )
        # The cast can change from one prompt to the next, so it goes with the newest message, not at the top,
        # where it would change the start of the request and lose the provider's cache
        note = characters_note(self.cast)
        if note:
            _with_note(messages, note)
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

    def _image_refs(self, chars: list[Character]) -> tuple[list[str], list[str]]:
        """Choose reference images for image generation and report any omitted.

        Priority is the images chosen in the References bar, selected characters, then the AUTO_REFS most
        recent chat images (`plan_refs`); switch an image off to keep it out.
        """
        if not self._accepts_refs():
            return [], []  # this image model can't take references
        chosen = self._chosen_images()
        # A conversational model already has the chat's images in its context, as pixels
        recent = [] if is_conversational(self.s.image_model) else self._latest_images(AUTO_REFS)
        recent = [f for f in recent if f not in chosen]
        chat_refs = dedupe(chosen + recent)
        limits = RefLimits(
            after=0,
            max_refs=self._max_refs(),
            choices=self.s.ref_choices,
            key=ref_key(self.conv_id),
        )
        return plan_refs(chat_refs, chars, limits)

    def _attach(self, chars: list[Character]) -> None:
        """Attach characters to the chat (they stay for later turns) and tell the UI."""
        new = [c for c in chars if c.id not in {a.id for a in self.characters}]
        if not new:
            return
        self.characters += new
        conv = self.db.get_conversation(self.conv_id)
        own = conv.character_ids if conv else []
        own = [*own, *(c.id for c in new if c.id not in own)]  # the chat's own; its defaults' stay inherited
        self.db.update_conversation(self.conv_id, character_ids=own)
        self.emit(
            CharactersEvent(
                type="characters",
                character_ids=own,
                characters=[CharacterInfo.of(c) for c in self.characters],
            )
        )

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
