"""One chat-model call as the spend list shows it: model, tokens, seconds, cost."""

import time

from web.jsonutil import as_number, as_object
from web.types import ChatChunk, JsonValue


class ChatCall:
    """A streamed chat completion, noted as it arrives so one that stops early is still counted."""

    def __init__(self, model: str) -> None:
        """Start timing a call to `model`."""
        self.model = model
        self.tools: list[str] = []
        self.usd = 0.0
        self.usage: dict[str, JsonValue] | None = None
        self.exchange: dict[str, JsonValue] | None = (
            None  # the request sent and what came back (the request log's entry)
        )
        self._start = time.monotonic()

    def add(self, chunk: ChatChunk, usd: float) -> None:
        """Take in a chunk: the usage it carries, and the cost it reported."""
        usage = chunk.get("usage")
        if usage:
            self.usage = as_object(usage)
        self.usd += usd

    def as_json(self) -> dict[str, JsonValue]:
        """The call as stored; `complete` is False when no usage came, so its cost is unknown."""
        usage = self.usage or {}
        details = as_object(usage.get("completion_tokens_details"))
        # OpenRouter and Venice both report the prompt cache here; prompt_tokens includes these
        prompt_details = as_object(usage.get("prompt_tokens_details"))
        sent = (
            {"request": self.exchange.get("request"), "response": self.exchange.get("response")}
            if self.exchange
            else {}
        )
        return {
            **sent,
            "model": self.model,
            "seconds": round(time.monotonic() - self._start, 1),
            "usd": round(self.usd, 6),
            "prompt_tokens": int(as_number(usage.get("prompt_tokens")) or 0),
            "completion_tokens": int(as_number(usage.get("completion_tokens")) or 0),
            "reasoning_tokens": int(as_number(details.get("reasoning_tokens")) or 0),
            "cached_tokens": int(as_number(prompt_details.get("cached_tokens")) or 0),
            "cache_write_tokens": int(as_number(prompt_details.get("cache_write_tokens")) or 0),
            "tools": list(self.tools),
            "complete": self.usage is not None,
        }
