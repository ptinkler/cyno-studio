"""The per-request spend list: what each reply cost, and the calls and media it was made of."""

from datetime import datetime
from typing import TypedDict

from sqlalchemy import or_
from sqlalchemy.orm import Session

from web.core.metadata._base import DBBase
from web.core.metadata.media_item import MediaItem
from web.core.metadata.messages import item_charge
from web.core.metadata.models import ChatConversation, ChatMessage
from web.jsonutil import as_number, as_str
from web.types import JsonValue

_EPSILON = 0.000001  # below this a leftover is rounding, not a charge


class SpendPart(TypedDict):
    """One charge inside a request: a chat-model call, a generated file, or what is left over."""

    kind: str  # "chat" | "media" | "other"
    label: str
    model: str | None
    usd: float
    credits: float
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    cached_tokens: int
    cache_write_tokens: int
    seconds: float
    tools: list[str]
    complete: bool  # False: the call ended before the provider reported usage, so its cost is not known


class SpendRequest(TypedDict):
    """One reply with its total cost and the parts it adds up from."""

    message_id: int
    conversation_id: str
    title: str
    at: datetime
    prompt: str
    model: str | None
    status: str
    usd: float
    credits: float
    parts: list[SpendPart]


def _part(kind: str, label: str, model: str | None, usd: float = 0.0, credit_cost: float = 0.0) -> SpendPart:
    return {
        "kind": kind,
        "label": label,
        "model": model,
        "usd": usd,
        "credits": credit_cost,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "reasoning_tokens": 0,
        "cached_tokens": 0,
        "cache_write_tokens": 0,
        "seconds": 0.0,
        "tools": [],
        "complete": True,
    }


def _call_part(call: dict[str, JsonValue]) -> SpendPart:
    model = as_str(call.get("model"))
    part = _part("chat", "Chat model", model, usd=as_number(call.get("usd")) or 0.0)
    part["prompt_tokens"] = int(as_number(call.get("prompt_tokens")) or 0)
    part["completion_tokens"] = int(as_number(call.get("completion_tokens")) or 0)
    part["reasoning_tokens"] = int(as_number(call.get("reasoning_tokens")) or 0)
    part["cached_tokens"] = int(as_number(call.get("cached_tokens")) or 0)
    part["cache_write_tokens"] = int(as_number(call.get("cache_write_tokens")) or 0)
    part["seconds"] = as_number(call.get("seconds")) or 0.0
    tools = call.get("tools")
    part["tools"] = [t for t in tools if isinstance(t, str)] if isinstance(tools, list) else []
    part["complete"] = call.get("complete") is not False
    return part


def _media_part(item: MediaItem) -> SpendPart | None:
    usd, credit_cost = item_charge(item, "cost"), item_charge(item, "credits")
    if not usd and not credit_cost:
        return None
    return _part("media", f"Generated {item.get('kind') or 'image'}", item.get("model"), usd, credit_cost)


def parts_of(msg: ChatMessage) -> list[SpendPart]:
    """A reply's charges: each chat call, each paid file, and what is left of its cost (title, prompt rewrite...)."""
    parts = [_call_part(c) for c in msg.calls]
    parts += [p for item in msg.media if (p := _media_part(item))]
    counted = sum(p["usd"] for p in parts)
    rest = (msg.cost or 0.0) - counted
    if rest > _EPSILON:
        parts.append(_part("other", "Other (title, prompt rewrite, earlier replies)", None, round(rest, 6)))
    return parts


class RequestSpendMixin(DBBase):
    """Provide the per-request spend list."""

    def spend_requests(
        self, conversation_ids: list[str], since: datetime | None = None, limit: int = 100
    ) -> list[SpendRequest]:
        """Return the newest replies that cost something across the given chats, newest first."""
        if not conversation_ids:
            return []
        with self.read_session() as session:
            query = session.query(ChatMessage).filter(
                ChatMessage.conversation_id.in_(conversation_ids),
                ChatMessage.role == "assistant",
                or_(
                    ChatMessage.cost.isnot(None), ChatMessage.media_json.isnot(None), ChatMessage.calls_json.isnot(None)
                ),
            )
            if since:
                query = query.filter(ChatMessage.created_at >= since)
            rows: list[tuple[ChatMessage, list[SpendPart]]] = []
            for msg in query.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()):
                parts = parts_of(msg)
                if parts:
                    rows.append((msg, parts))
                if len(rows) >= limit:
                    break
            prompts = self._prompts_of([m for m, _ in rows], session)
            titles = {
                c.id: c.title
                for c in session.query(ChatConversation).filter(
                    ChatConversation.id.in_({m.conversation_id for m, _ in rows})
                )
            }
            return [
                {
                    "message_id": msg.id,
                    "conversation_id": msg.conversation_id,
                    "title": titles.get(msg.conversation_id, ""),
                    "at": msg.created_at,
                    "prompt": prompts.get(msg.parent_id or -1, ""),
                    "model": msg.model,
                    "status": msg.status,
                    "usd": round(sum(p["usd"] for p in parts), 6),
                    "credits": round(sum(p["credits"] for p in parts), 2),
                    "parts": parts,
                }
                for msg, parts in rows
            ]

    @staticmethod
    def _prompts_of(msgs: list[ChatMessage], session: Session) -> dict[int, str]:
        """The text of the user message each reply answers, by that message's id."""
        ids = {m.parent_id for m in msgs if m.parent_id}
        found = session.query(ChatMessage).filter(ChatMessage.id.in_(ids)).all() if ids else []
        return {m.id: m.content for m in found}
