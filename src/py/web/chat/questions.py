"""The questions inside a reply, and the answers they got.

A reply's `questions` are {"question", "options": [{"label", "picture", "file"}], "answer"} in the order it asked them.
Each question's text is also in the reply's words, where it was asked; the words after it were written with its answer.
One asked after media was made has `made`: the calls that made it, [{"call": {"name", "arguments"}, "result"}].
"""

import json
from collections.abc import Sequence
from typing import NamedTuple

from web.chat.tools import ASK_SKIPPED, ASK_USER
from web.jsonutil import as_objects, as_str
from web.types import JsonValue

type Question = dict[str, JsonValue]


class _Asked(NamedTuple):
    words: str  # what the reply said before it
    question: Question
    end: int  # where the words after it start


def _asked(content: str, questions: Sequence[Question]) -> list[_Asked]:
    found: list[_Asked] = []
    at = 0
    for question in questions:
        text = as_str(question.get("question")) or ""
        start = content.find(text, at)
        if start >= 0:
            found.append(_Asked(content[at:start].strip(), question, start + len(text)))
            at = start + len(text)
    return found


def pending(content: str, questions: Sequence[Question]) -> Question | None:
    """The question the reply stopped at, still to be answered."""
    asked = _asked(content, questions)
    if not asked or asked[-1].question.get("answer") is not None or content[asked[-1].end :].strip():
        return None
    return asked[-1].question


def answered(content: str, questions: Sequence[Question]) -> tuple[str, list[Question]]:
    """The reply up to its last answered question, and the answered questions."""
    done = [a for a in _asked(content, questions) if a.question.get("answer") is not None]
    return (content[: done[-1].end] if done else ""), [a.question for a in done]


def after(content: str, questions: Sequence[Question]) -> str:
    """The words after the last question (all of them when it asked none)."""
    asked = _asked(content, questions)
    return content[asked[-1].end :].strip() if asked else content


def as_text(content: str, questions: Sequence[Question]) -> str:
    """The reply's words with the answers noted where they were given."""
    asked = _asked(content, questions)
    if not asked:
        return content
    parts: list[str] = []
    for words, question, _ in asked:
        parts += [words, as_str(question.get("question")) or ""]
        if answer := as_str(question.get("answer")):
            parts.append(f"[the user answered: {answer}]")
    return "\n\n".join(p for p in [*parts, content[asked[-1].end :].strip()] if p)


def as_calls(message_id: int, content: str, questions: Sequence[Question]) -> list[dict[str, JsonValue]]:
    """The questions as the calls the model made, each with the answer it got, after the media calls before it."""
    out: list[dict[str, JsonValue]] = []
    for n, (words, question, _) in enumerate(_asked(content, questions)):
        call_id = f"m{message_id}_ask{n}"
        made = as_objects(question.get("made"))
        if made:
            out += _made(call_id, words, made)
        options = as_objects(question.get("options"))
        shown = [{k: o[k] for k in ("label", "picture") if o.get(k)} for o in options]
        arguments = json.dumps({"question": question.get("question"), "options": shown})
        call: dict[str, JsonValue] = {
            "id": call_id,
            "type": "function",
            "function": {"name": ASK_USER, "arguments": arguments},
        }
        out.append({"role": "assistant", "content": None if made else words or None, "tool_calls": [call]})
        out.append({"role": "tool", "tool_call_id": call_id, "content": _result(question, options)})
    return out


def made_calls(questions: Sequence[Question]) -> list[JsonValue]:
    """The media calls `as_calls` already tells of."""
    return [m.get("call") for q in questions for m in as_objects(q.get("made"))]


def _made(call_id: str, words: str, made: list[dict[str, JsonValue]]) -> list[dict[str, JsonValue]]:
    """The media calls made before a question, and what each got back."""
    calls: list[JsonValue] = [
        {"id": f"{call_id}_made{i}", "type": "function", "function": m.get("call")} for i, m in enumerate(made)
    ]
    results: list[dict[str, JsonValue]] = [
        {"role": "tool", "tool_call_id": f"{call_id}_made{i}", "content": as_str(m.get("result")) or "{}"}
        for i, m in enumerate(made)
    ]
    return [{"role": "assistant", "content": words or None, "tool_calls": calls}, *results]


def _result(question: Question, options: list[dict[str, JsonValue]]) -> str:
    answer = question.get("answer")
    if answer is None:
        return ASK_SKIPPED
    picture = next((o.get("picture") for o in options if o.get("label") == answer), None)
    return json.dumps({"answer": answer, **({"picture": picture} if picture else {})})
