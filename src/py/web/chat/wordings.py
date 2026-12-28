"""A reply's (or prompt's) wordings: each with its questions and what it cost, and the fields that show one of them."""

import json
from typing import TypedDict

from web.core.metadata.models import ChatMessage
from web.jsonutil import as_list, as_number, as_str
from web.types import JsonValue

type Wording = dict[str, JsonValue]


class Shown(TypedDict):
    """The message fields that show one of its wordings."""

    content: str
    questions_json: str | None
    text_versions_json: str


def versions_json(items: list[Wording], shown: int) -> str:
    """The wordings as they are stored."""
    return json.dumps({"items": items, "shown": shown})


def calls_json(earlier: list[dict[str, JsonValue]], now: list[dict[str, JsonValue]] | None = None) -> str | None:
    """A reply's calls, those not behind what it shows (or is about to show) marked `earlier`."""
    calls: list[dict[str, JsonValue]] = [*(now or []), *({**c, "earlier": True} for c in earlier)]
    return json.dumps(calls) if calls else None


def questions_json(questions: list[dict[str, JsonValue]]) -> str | None:
    """A reply's questions as they are stored."""
    return json.dumps(questions) if questions else None


def words_usd(calls: list[dict[str, JsonValue]]) -> float | None:
    """What the chat model calls behind some words cost together (None: none were noted)."""
    return round(sum(as_number(c.get("usd")) or 0 for c in calls), 6) if calls else None


def first(msg: ChatMessage, answers: int) -> Wording:
    """The words a reply has before it is first written again, as its first version (`answers`: the prompt wording)."""
    return {
        "content": msg.content or "",
        "model": msg.model,
        "prompt_version": answers,
        "usd": words_usd([c for c in msg.calls if not c.get("earlier")]),
        "questions": list[JsonValue](msg.questions),
    }


def showing(items: list[Wording], index: int) -> Shown:
    """The message fields that show one of its wordings."""
    item = items[index]
    questions = as_list(item.get("questions"))
    return {
        "content": as_str(item.get("content")) or "",
        "questions_json": json.dumps(questions) if questions else None,
        "text_versions_json": versions_json(items, index),
    }


def carried_on(msg: ChatMessage, before: ChatMessage) -> str | None:
    """The reply's wordings, with what an answered question led to in the one that asked (None: it has only one)."""
    items, shown = msg.text_versions
    if not items:
        return None
    spent = (as_number(items[shown].get("usd")) or 0) + (words_usd(msg.calls[len(before.calls) :]) or 0)
    now: Wording = {
        **items[shown],
        "content": msg.content,
        "questions": list[JsonValue](msg.questions),
        "usd": round(spent, 6),
    }
    if msg.media != before.media:
        now.pop("no_media", None)  # it made a picture after all
    items[shown] = now
    return versions_json(items, shown)
