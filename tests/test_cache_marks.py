"""Prompt caching: the cache mark for the OpenRouter models that need one, and the chat's routing key."""

from collections.abc import Generator, Iterator
from contextlib import contextmanager

import pytest

from tests.jsonpath import dig
from web.providers import StreamOptions, cache_marks, openrouter
from web.types import JsonValue

pytest_plugins = ["tests.chat_fixtures"]


class TestCacheMark:
    """Tests for cache_marks."""

    def test_only_the_models_that_need_it(self) -> None:
        """Test that Claude, Qwen and Gemini are marked and the self-caching models are not."""
        assert cache_marks.needs_mark("anthropic/claude-sonnet-5.5")
        assert cache_marks.needs_mark("qwen/qwen3-max")
        assert cache_marks.needs_mark("google/gemini-3-flash")
        assert not cache_marks.needs_mark("openai/gpt-6")
        assert not cache_marks.needs_mark("deepseek/deepseek-v4")

    def test_the_newest_user_message_is_marked_on_a_copy(self) -> None:
        """Test that the mark goes on the last part of the last user message, leaving the input untouched."""
        messages: list[dict[str, JsonValue]] = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "a"},
            {"role": "user", "content": [{"type": "text", "text": "note"}, {"type": "text", "text": "new"}]},
            {"role": "tool", "content": "{}", "tool_call_id": "c"},
        ]
        marked = cache_marks.with_cache_mark(messages)
        assert dig(marked, 3, "content", 1) == {"type": "text", "text": "new", "cache_control": {"type": "ephemeral"}}
        assert dig(marked, 3, "content", 0, "cache_control") is None
        assert marked[1] == {"role": "user", "content": "old"}
        assert dig(messages, 3, "content", 1, "cache_control") is None  # the caller's list is unchanged

    def test_text_content_becomes_a_marked_part(self) -> None:
        """Test that a plain-text user message is turned into one marked text part."""
        marked = cache_marks.with_cache_mark([{"role": "user", "content": "hi"}])
        assert marked == [
            {"role": "user", "content": [{"type": "text", "text": "hi", "cache_control": {"type": "ephemeral"}}]}
        ]


class _Stream:
    status_code = 200

    def iter_lines(self) -> Iterator[str]:
        yield "data: [DONE]"


def _sent_body(monkeypatch: pytest.MonkeyPatch, model: str) -> dict[str, JsonValue]:
    sent: dict[str, JsonValue] = {}

    @contextmanager
    def stream(method: str, url: str, *, json: dict[str, JsonValue], **_: object) -> Generator[_Stream]:
        sent.update(json)
        yield _Stream()

    monkeypatch.setattr(openrouter.http_client, "stream", stream)
    list(openrouter.stream_chat(model, [{"role": "user", "content": "hi"}], StreamOptions(session_id="c1")))
    return sent


class TestOpenRouterRequest:
    """Tests for what OpenRouter is sent."""

    def test_claude_is_marked_and_kept_on_one_host(self, chat: None, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that a Claude request carries the cache mark and the chat's session id."""
        body = _sent_body(monkeypatch, "anthropic/claude-sonnet-5.5")
        assert dig(body, "messages", 0, "content", 0, "cache_control") == {"type": "ephemeral"}
        assert body["session_id"] == "c1"

    def test_a_self_caching_model_is_sent_as_is(self, chat: None, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that a model that caches by itself gets no mark."""
        body = _sent_body(monkeypatch, "openai/gpt-6")
        assert dig(body, "messages", 0) == {"role": "user", "content": "hi"}
