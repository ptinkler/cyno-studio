"""The chat model's look at the picture it just made, and its one more try (the "Allow retries" setting).

Both tries stay on the card, shown side by side until the user picks one (`tries_from`). The look is an extra: when
it can't be had, the reply is finished as it is without the setting.
"""

import json
import logging
from typing import Literal, override

from web.chat import slots
from web.chat.constants import CHAT_PREVIEW_SIZE
from web.chat.generation import picture_tag
from web.chat.helpers import conversation_dir
from web.chat.turn_tools import ToolCall, ToolsTurn, as_json
from web.core.metadata import MediaItem
from web.media import thumbs
from web.providers import openrouter
from web.types import JsonValue
from web.uploads.files import file_to_data_url

log = logging.getLogger(__name__)

RIGHT = "OK"
LOOK = (
    "This is the picture you just made. Check it against what the user asked for and the pictures you referenced. "
    "If something they asked for is clearly wrong or missing, call generate_image once more: you can reference this "
    "picture, the ones before it, or both, saying in the prompt what to keep from each. The user will see both tries. "
)
LOOK_THEN_WRITE = LOOK + "If it is right, don't call it: write your reply."
LOOK_AFTER_WORDS = LOOK + f"If it is right, answer only {RIGHT}: the user already has your words above."
SECOND_TRY = (
    "This is your second try. The user sees both and picks one; there are no more tries. Tell them briefly what "
    "differs between the two and what is still not as they asked. Don't repeat what you already wrote."
)
SECOND_FAILED = "The second try could not be made, so the first picture stays. Tell the user briefly what is off in it."


class ReviewTurn(ToolsTurn):
    """A turn whose chat model may look at its picture and try once more."""

    _first_try: int | None = None  # while trying again: which version of the card the first try is

    @override
    def _add_media(self, item: MediaItem) -> None:
        if self._first_try is not None and item.get("kind") == "image":
            item["tries_from"] = self._first_try
        super()._add_media(item)

    @override
    def _finish_media(
        self,
        model: str,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]] | None,
        after: Literal["done", "write"],
    ) -> None:
        picture = self._newest_picture(0)
        if picture is None or not self._reviews():
            super()._finish_media(model, messages, tools, after)
            return
        said = after == "done"
        look = [*messages, self._shown(picture, LOOK_AFTER_WORDS if said else LOOK_THEN_WRITE)]
        found = self._look(model, look, tools, quiet=said)
        if found is None:
            super()._finish_media(model, messages, tools, after)
            return
        text, calls = found
        if self.cancel.is_set():
            return
        if said and text.strip().rstrip(".") != RIGHT:
            self._say(text)
        call = next((c for c in calls if c["function"]["name"] == "generate_image"), None)
        if call:
            self._try_again(model, look, tools, (picture, text, call))
        elif not said and not text.strip():
            self._stream_round(model, messages, tools, may_call=False)

    def _look(
        self,
        model: str,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]] | None,
        *,
        quiet: bool,
    ) -> tuple[str, list[ToolCall]] | None:
        """What the model says of its picture, and the calls it makes (None: it couldn't be asked)."""
        before = self.content
        try:
            return self._stream_round(model, messages, tools, may_call=True, quiet=quiet)
        except openrouter.OpenRouterError as e:
            if self.content.strip() != before.strip():
                raise  # part of the reply is out: it stopped, as any reply can
            log.warning("msg %s: couldn't look at the picture: %s", self.message_id, e)
            return None

    def _try_again(
        self,
        model: str,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]] | None,
        asked: tuple[MediaItem, str, ToolCall],
    ) -> None:
        """Make the second try and let the model say how the two compare."""
        picture, text, call = asked
        made = len(self.made)
        self._first_try = slots.all_versions(picture)[1]
        try:
            result = self._run_tool(call)
        finally:
            second = self._newest_picture(made)
            if second is None and len(self.made) > made:
                self._back_to(self.made[made], self._first_try)
            self._first_try = None
        if self.cancel.is_set():
            return
        asked_again: dict[str, JsonValue] = {
            "role": "assistant",
            "content": text or None,
            "tool_calls": as_json([call]),
        }
        answer: dict[str, JsonValue] = {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)}
        failed: dict[str, JsonValue] = {"role": "user", "content": SECOND_FAILED}
        compare = self._shown(second, SECOND_TRY) if second else failed
        self._write_after_media(model, [*messages, asked_again, answer, compare], tools)

    def _newest_picture(self, since: int) -> MediaItem | None:
        """The last finished picture this turn made, from its `since`th media on."""
        done = [m for m in self.made[since:] if m.get("kind") == "image" and m.get("status") == "done"]
        return done[-1] if done else None

    def _back_to(self, failed: MediaItem, index: int) -> None:
        """Show the first try again: the failed one stays behind the arrows."""
        if fields := slots.showing(failed, index):
            self._update_media(failed, **fields)

    def _shown(self, picture: MediaItem, words: str) -> dict[str, JsonValue]:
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
