"""Prompt caching for the OpenRouter models that only cache when asked: Claude, Qwen and Gemini.

The others (OpenAI, Grok, DeepSeek...) cache by themselves. One mark on the newest user message caches everything
up to it; the next request reads that back and only pays full price for what came after.
"""

from web.types import JsonValue

_ASK_TO_CACHE = ("anthropic/", "qwen/", "google/gemini")
CACHE_MARK: dict[str, JsonValue] = {"type": "ephemeral"}


def needs_mark(model: str) -> bool:
    """Whether `model` (an OpenRouter id) caches only with a `cache_control` mark."""
    return model.startswith(_ASK_TO_CACHE)


def with_cache_mark(messages: list[dict[str, JsonValue]]) -> list[dict[str, JsonValue]]:
    """A copy of `messages` with a cache mark on the last part of the newest user message (no user message: as is)."""
    i = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"), None)
    if i is None:
        return messages
    content = messages[i].get("content")
    parts = [{"type": "text", "text": content}] if isinstance(content, str) else content
    if not isinstance(parts, list) or not parts or not isinstance(parts[-1], dict):
        return messages
    marked: list[JsonValue] = [*parts[:-1], {**parts[-1], "cache_control": CACHE_MARK}]
    return [*messages[:i], {**messages[i], "content": marked}, *messages[i + 1 :]]
