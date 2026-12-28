"""The chat model's look at the picture it just made (the "Check pictures" setting).

If something is off it asks the user before anything else is made. A second try is shown beside the first until the
user picks one (`tries_from`). The look is an extra: when it can't be had, the reply is finished as without the setting.
"""

import logging
from typing import Literal, override

from web.chat import slots
from web.chat.tools import ASK_USER
from web.chat.turn_tools import ToolCall, ToolsTurn
from web.core.metadata import MediaItem
from web.providers import openrouter
from web.types import JsonValue

log = logging.getLogger(__name__)

RIGHT = "OK"
LOOK = (
    "[Added by the app: the picture you just made, which the user sees too. Nothing more is made in this reply unless "
    'the user asks for it: if the picture is not what they asked for, ask_user can say what is off and offer "Try '
    'again" and "Keep it".] '
)
LOOK_THEN_WRITE = LOOK + "Otherwise write your reply."
LOOK_AFTER_WORDS = LOOK + f"Otherwise answer only {RIGHT}: the user already has your words above."


class ReviewTurn(ToolsTurn):
    """A turn whose chat model may look at its picture and ask whether to try again."""

    @override
    def _add_media(self, item: MediaItem) -> None:
        if self.before and item.get("kind") == "image":
            item["tries_from"] = slots.all_versions(self.before)[1]
        super()._add_media(item)

    @override
    def _finish_media(
        self,
        model: str,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]] | None,
        after: Literal["done", "write"],
    ) -> None:
        picture = next((m for m in reversed(self.made) if m.get("kind") == "image" and m.get("status") == "done"), None)
        said = after == "done"
        found = None
        if picture and self._reviews():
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
        # Only a question is acted on: another picture waits for the user's answer
        if ask := next((c for c in calls if c["function"]["name"] == ASK_USER), None):
            self._run_tool(ask)
        if not (said or self.asked or text.strip()):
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
