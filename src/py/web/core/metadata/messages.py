"""Manage chat messages and their media.

Operations cover branch trees, spend totals, truncation, and whole-turn
deletion.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import TypedDict, Unpack, cast

from sqlalchemy import func
from sqlalchemy.orm import Session

from web.core.clock import local_now
from web.core.metadata._base import DBBase, set_fields
from web.core.metadata.models import ChatConversation, ChatLibraryItem, ChatMessage
from web.types import JsonValue


class SpendRow(TypedDict):
    """Represent one item in a chat's spend breakdown."""

    conversation_id: str
    at: datetime
    model: str | None
    kind: str
    usd: float
    credits: int


class _ChatExchangePlan(TypedDict):
    prompt: ChatMessage
    msgs: dict[int, ChatMessage]
    doomed: list[int]
    kept_next: list[int]
    other_versions: int
    other_messages: int


_ROUNDING = 0.000001  # a leftover below this is rounding, not a charge


def _number(value: JsonValue) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _charge(item: Mapping[str, JsonValue]) -> tuple[float, float]:
    """One generation's charge as (usd, credits): credits OR dollars, never both.

    Pollo bills in credits (its `costUsd` is the same charge converted at a
    fixed rate, and the usage page converts credits itself), so an item with
    credits counts only those; anything else counts its dollar `cost`.
    """
    credit_cost = _number(item.get("credits"))
    return (0.0, credit_cost) if credit_cost else (_number(item.get("cost")), 0.0)


def item_charge(item: dict[str, JsonValue], key: str) -> float:
    """An item's dollars (`key="cost"`) or credits, plus those of the pictures it replaced.

    A replaced picture (Edit / Redo on a card) moves into `versions` and was
    paid for, so it still counts. Failed generations aren't billed, so a failed
    item or version counts nothing — nor do the failed attempts kept in `spent`
    (older records stored a reported-but-unbilled Pollo price on them).
    """
    replaced = item.get("versions")
    earlier = [v for v in (replaced if isinstance(replaced, list) else []) if isinstance(v, dict)]
    paid = [v for v in [item, *earlier] if v.get("status") != "error"]
    charges = [_charge(v) for v in paid]
    return sum(usd if key == "cost" else credit_cost for usd, credit_cost in charges)


# add_chat_message's default parent: continue the branch being shown
class _AppendParent:
    """Sentinel for appending to the currently shown branch."""


_APPEND = _AppendParent()


class NewMessage(TypedDict, total=False):
    """The optional fields of `add_chat_message`."""

    media: list[dict[str, JsonValue]] | None
    model: str | None
    status: str  # "done" unless given
    parent_id: int | _AppendParent | None
    mode: str | None
    lane: str | None


def _media_row(conv_id: str, at: datetime, item: dict[str, JsonValue]) -> SpendRow:
    model = item.get("model")
    kind = item.get("kind")
    return {
        "conversation_id": conv_id,
        "at": at,
        "model": model if isinstance(model, str) else None,
        "kind": kind if isinstance(kind, str) else "image",
        "usd": item_charge(item, "cost"),
        "credits": int(item_charge(item, "credits")),
    }


def _prompt_of(msg: ChatMessage, msgs: dict[int, ChatMessage]) -> ChatMessage | None:
    """The user prompt a message belongs to: itself, or the user message above a reply; None if there is none."""
    if msg.role == "user":
        return msg
    parent = msgs.get(msg.parent_id) if msg.parent_id else None
    return parent if parent and parent.role == "user" else None


def _move_media_to_library(session: Session, msg: ChatMessage) -> list[dict[str, JsonValue]]:
    """Keep a doomed message's generated media as library items; returns what was kept.

    Uploads are the user's own inputs and are not kept, nor are cards that never got a file or a job.
    """
    kept = [i for i in msg.media if i.get("source") != "upload" and (i.get("file") or i.get("job_id"))]
    for item in kept:
        session.add(
            ChatLibraryItem(
                media_id=item["id"],
                conversation_id=msg.conversation_id,
                item_json=json.dumps(item),
                created_at=msg.created_at,
            )
        )
    return kept


class MessageMixin(DBBase):
    """Provide message, branch, and chat-media operations."""

    def add_chat_message(
        self, conversation_id: str, role: str, content: str = "", **fields: Unpack[NewMessage]
    ) -> ChatMessage:
        """Add a message and make it the shown branch's last message.

        By default it continues the shown branch; pass ``parent_id`` (``None``
        for a first message) to start a new branch beside an existing message.
        A ``lane`` message starts its own standalone exchange and never joins
        or moves the shown branch.
        """
        media = fields.get("media")
        parent_id = fields.get("parent_id", _APPEND)
        lane = fields.get("lane")
        with self.write_session() as session:
            conv = session.get(ChatConversation, conversation_id)
            if parent_id is _APPEND:
                parent_id = None if lane else (self._chat_leaf_id(session, conv) if conv else None)
            msg = ChatMessage(
                conversation_id=conversation_id,
                parent_id=parent_id,
                role=role,
                content=content,
                media_json=json.dumps(media) if media else None,
                model=fields.get("model"),
                mode=fields.get("mode"),
                lane=lane,
                status=fields.get("status", "done"),
            )
            session.add(msg)
            session.flush()
            if conv:
                conv.updated_at = local_now()
                if not lane:
                    conv.current_leaf_id = msg.id
            session.commit()
            session.refresh(msg)
            session.expunge(msg)
            return msg

    def add_chat_branch(self, conversation_id: str, rows: list[dict[str, object]]) -> None:
        """Add a message branch in one transaction and show it.

        The first row starts the chat. Each row contains ``ChatMessage`` fields with ``media`` as a list;
        batching avoids one commit per message.
        """
        with self.write_session() as session:
            conv = session.get(ChatConversation, conversation_id)
            parent_id = None
            for row in rows:
                fields = {**row, "media_json": json.dumps(row["media"]) if row.get("media") else None}
                fields.pop("media", None)
                msg = ChatMessage(conversation_id=conversation_id, parent_id=parent_id, **fields)
                session.add(msg)
                session.flush()
                parent_id = msg.id
            if conv and parent_id is not None:
                conv.current_leaf_id = parent_id
                conv.updated_at = local_now()
            session.commit()

    @staticmethod
    def _chat_leaf_id(session: Session, conv: ChatConversation) -> int | None:
        """The shown branch's last message, falling back to the newest one."""
        if conv.current_leaf_id and session.get(ChatMessage, conv.current_leaf_id):
            return conv.current_leaf_id
        return cast(
            "int | None",
            session.query(func.max(ChatMessage.id))
            .filter(ChatMessage.conversation_id == conv.id, ChatMessage.lane.is_(None))
            .scalar(),
        )

    def get_chat_leaf_id(self, conversation_id: str) -> int | None:
        """Return the shown branch's last message id, if available."""
        with self.read_session() as session:
            conv = session.get(ChatConversation, conversation_id)
            return self._chat_leaf_id(session, conv) if conv else None

    def set_chat_leaf(self, conversation_id: str, leaf_id: int) -> None:
        """Show another branch. Not an edit, so the chat keeps its place in the list."""
        with self.write_session() as session:
            session.query(ChatConversation).filter(ChatConversation.id == conversation_id).update(
                {ChatConversation.current_leaf_id: leaf_id, ChatConversation.updated_at: ChatConversation.updated_at}
            )
            session.commit()

    def get_chat_sibling_ids(self, conversation_id: str, parent_id: int | None, lane: str | None = None) -> list[int]:
        """Return ids for versions of a turn, oldest first.

        Versions share a parent and lane.
        """
        with self.read_session() as session:
            rows = (
                session.query(ChatMessage.id)
                .filter(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.parent_id == parent_id,
                    ChatMessage.lane.is_(None) if lane is None else ChatMessage.lane == lane,
                )
                .order_by(ChatMessage.id)
                .all()
            )
            return [r[0] for r in rows]

    def update_chat_message(
        self,
        message_id: int,
        media: list[dict[str, JsonValue]] | None = None,
        **fields: JsonValue,
    ) -> ChatMessage | None:
        """Update a message's fields and optional media, or return ``None``."""
        with self.write_session() as session:
            msg = session.get(ChatMessage, message_id)
            if not msg:
                return None
            set_fields(msg, fields)
            if media is not None:
                msg.media_json = json.dumps(media) if media else None
            session.commit()
            session.refresh(msg)
            session.expunge(msg)
            return msg

    def update_chat_media_item(self, message_id: int, media_id: str, **fields: JsonValue) -> ChatMessage | None:
        """Atomically merge `fields` into one media item.

        Looks in the message first, then the library (the message may have
        been removed by an edit/retry while a video was still rendering).
        Returns the message if the item was updated there, else None.
        Background video pollers update items while the chat stream may be
        appending others, so the read-modify-write must happen under one lock.
        """
        with self.write_session() as session:
            msg = session.get(ChatMessage, message_id)
            if msg:
                media = msg.media
                for item in media:
                    if item.get("id") == media_id:
                        item.update(fields)
                        msg.media_json = json.dumps(media)
                        session.commit()
                        session.refresh(msg)
                        session.expunge(msg)
                        return msg
            lib = session.query(ChatLibraryItem).filter(ChatLibraryItem.media_id == media_id).first()
            if lib:
                lib.item_json = json.dumps({**lib.item, **fields})
                session.commit()
            return None

    def find_chat_media_item(self, message_id: int, media_id: str) -> dict[str, JsonValue] | None:
        """The media item's current state, wherever it lives (message or library)."""
        with self.read_session() as session:
            msg = session.get(ChatMessage, message_id)
            if msg:
                item = next((i for i in msg.media if i.get("id") == media_id), None)
                if item:
                    return item
            lib = session.query(ChatLibraryItem).filter(ChatLibraryItem.media_id == media_id).first()
            return lib.item if lib else None

    def edit_chat_media(
        self, message_id: int, change: Callable[[list[dict[str, JsonValue]]], list[dict[str, JsonValue]]]
    ) -> ChatMessage | None:
        """Atomically replace a message's media with `change(media)` (read and write under one lock)."""
        with self.write_session() as session:
            msg = session.get(ChatMessage, message_id)
            if not msg:
                return None
            msg.media_json = json.dumps(change(msg.media))
            session.commit()
            session.refresh(msg)
            session.expunge(msg)
            return msg

    def append_chat_media_item(self, message_id: int, item: dict[str, JsonValue]) -> ChatMessage | None:
        """Atomically append one media item to a message."""
        with self.write_session() as session:
            msg = session.get(ChatMessage, message_id)
            if not msg:
                return None
            msg.media_json = json.dumps([*msg.media, item])
            session.commit()
            session.refresh(msg)
            session.expunge(msg)
            return msg

    def get_chat_messages_by_status(self, status: str) -> list[ChatMessage]:
        """Return messages with the requested status."""
        with self.read_session() as session:
            msgs = session.query(ChatMessage).filter(ChatMessage.status == status).all()
            for m in msgs:
                session.expunge(m)
            return msgs

    def get_chat_message(self, message_id: int) -> ChatMessage | None:
        """Return a message by id, or ``None`` if it does not exist."""
        with self.read_session() as session:
            msg = session.get(ChatMessage, message_id)
            if msg:
                session.expunge(msg)
            return msg

    def get_chat_spend(self, conversation_id: str) -> tuple[float, int]:
        """Return a chat's total dollars and Pollo credits across all branches.

        A reply's dollar cost includes its media, and detached library media
        remains included even after its message is gone.
        """
        with self.read_session() as session:
            usd, credit_cost = 0.0, 0
            for msg in session.query(ChatMessage).filter(ChatMessage.conversation_id == conversation_id):
                usd += msg.cost or 0
                for item in msg.media:
                    credit_cost += int(item_charge(item, "credits"))
            for lib in session.query(ChatLibraryItem).filter(ChatLibraryItem.conversation_id == conversation_id):
                usd += item_charge(lib.item, "cost")
                credit_cost += int(item_charge(lib.item, "credits"))
            return round(usd, 6), int(credit_cost)

    def spend_rows(self, conversation_ids: list[str]) -> list[SpendRow]:
        """Return one usage-breakdown row per charge across the given chats.

        Rows have ``conversation_id``, ``at``, ``model``, ``kind``, ``usd``,
        and ``credits`` keys. Each paid media item contributes one row (under
        its own model and kind); a message's dollar cost, less its media's,
        contributes one chat row. Detached library media remains included.
        """
        rows: list[SpendRow] = []
        if not conversation_ids:
            return rows
        with self.read_session() as session:
            msgs = session.query(ChatMessage).filter(ChatMessage.conversation_id.in_(conversation_ids))
            for msg in msgs:
                # A reply's dollar cost includes its generated files: they get their own rows (their own model and
                # kind), and the chat model keeps only what is left
                media = [item for item in msg.media if item_charge(item, "credits") or item_charge(item, "cost")]
                rows.extend(_media_row(msg.conversation_id, msg.created_at, item) for item in media)
                chat_usd = (msg.cost or 0) - sum(item_charge(item, "cost") for item in media)
                if chat_usd > _ROUNDING:
                    rows.append(
                        {
                            "conversation_id": msg.conversation_id,
                            "at": msg.created_at,
                            "model": msg.model,
                            "kind": "chat",
                            "usd": chat_usd,
                            "credits": 0,
                        }
                    )
            libs = session.query(ChatLibraryItem).filter(ChatLibraryItem.conversation_id.in_(conversation_ids))
            rows.extend(
                _media_row(lib.conversation_id, lib.created_at, lib.item)
                for lib in libs
                if item_charge(lib.item, "credits") or item_charge(lib.item, "cost")
            )
        return rows

    def get_chat_messages(self, conversation_id: str) -> list[ChatMessage]:
        """Return a conversation's messages ordered by id."""
        with self.read_session() as session:
            msgs = (
                session.query(ChatMessage)
                .filter(ChatMessage.conversation_id == conversation_id)
                .order_by(ChatMessage.id)
                .all()
            )
            for m in msgs:
                session.expunge(m)
            return msgs

    def truncate_chat(self, conversation_id: str, after_id: int) -> list[dict[str, JsonValue]]:
        """Delete messages after ``after_id`` and preserve generated media.

        Their generated media is moved to the library first. Uploaded
        attachments are user inputs and are not retained; earlier library
        items from before chat branches were introduced remain.

        Returns the detached media items.
        """
        with self.write_session() as session:
            msgs = (
                session.query(ChatMessage)
                .filter(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.id > after_id,
                )
                .all()
            )
            detached: list[dict[str, JsonValue]] = []
            for msg in msgs:
                detached += _move_media_to_library(session, msg)
                session.delete(msg)
            session.commit()
            return detached

    def _chat_exchange_plan(
        self, session: Session, conversation_id: str, user_message_id: int
    ) -> _ChatExchangePlan | None:
        """What deleting a message's turn removes and keeps (see delete_chat_exchange).

        Given a prompt, that is its whole turn. Given a reply, it is its prompt's turn; a reply with no user prompt
        above it (imported or migrated) is deleted alone, and what followed it moves up to what came before.
        """
        prompt = session.get(ChatMessage, user_message_id)
        if not prompt or prompt.conversation_id != conversation_id:
            return None
        msgs = {
            m.id: m for m in session.query(ChatMessage).filter(ChatMessage.conversation_id == conversation_id).all()
        }
        if (turn_prompt := _prompt_of(prompt, msgs)) is None:
            return self._lone_reply_plan(prompt, msgs)
        prompt = turn_prompt
        if prompt.lane:
            # A standalone exchange: just the prompt and its replies
            doomed = [prompt.id] + [m.id for m in msgs.values() if m.parent_id == prompt.id]
            return {
                "prompt": prompt,
                "msgs": msgs,
                "doomed": doomed,
                "kept_next": [],
                "other_versions": 0,
                "other_messages": 0,
            }
        msgs = {i: m for i, m in msgs.items() if not m.lane}
        children: dict[int | None, list[int]] = {}
        for m in msgs.values():
            children.setdefault(m.parent_id, []).append(m.id)
        # The turn: every version of the prompt, and every reply to any of them
        versions = [i for i in children.get(prompt.parent_id, []) if msgs[i].role == "user"]
        replies = [r for v in versions for r in children.get(v, [])]
        # The shown branch's reply in this turn: what follows it is kept
        conv = session.get(ChatConversation, conversation_id)
        path: set[int] = set()
        node = self._chat_leaf_id(session, conv) if conv else None
        while node is not None and node in msgs and node not in path:
            path.add(node)
            node = msgs[node].parent_id
        kept_reply = next((r for r in replies if r in path), None)
        kept_next = children.get(kept_reply, []) if kept_reply else []
        # Everything else under the turn goes: the turn itself plus what grew
        # from its other versions/replies
        doomed: list[int] = []
        stack = list(versions)
        while stack:
            mid = stack.pop()
            doomed.append(mid)
            stack += [c for c in children.get(mid, []) if c not in kept_next]
        turn = set(versions) | set(replies)
        return {
            "prompt": prompt,
            "msgs": msgs,
            "doomed": doomed,
            "kept_next": kept_next,
            "other_versions": len(versions) - 1,
            "other_messages": len([d for d in doomed if d not in turn]),
        }

    @staticmethod
    def _lone_reply_plan(reply: ChatMessage, msgs: dict[int, ChatMessage]) -> _ChatExchangePlan:
        """A reply with no user prompt: just itself goes, and its followers re-attach (``prompt`` is the reply)."""
        return {
            "prompt": reply,
            "msgs": msgs,
            "doomed": [reply.id],
            "kept_next": [m.id for m in msgs.values() if m.parent_id == reply.id],
            "other_versions": 0,
            "other_messages": 0,
        }

    def chat_exchange_delete_info(
        self, conversation_id: str, user_message_id: int
    ) -> dict[str, int | dict[str, int]] | None:
        """Summarize what deleting a prompt's turn would remove.

        The result counts other messages and generated media by kind for the
        confirmation dialog. Turns without successful generated files have no
        media to report.
        """
        with self.read_session() as session:
            plan = self._chat_exchange_plan(session, conversation_id, user_message_id)
            if not plan:
                return None
            return {
                "other_versions": plan["other_versions"],
                "other_messages": plan["other_messages"],
                "media": _generated_counts(plan["msgs"][mid] for mid in plan["doomed"]),
            }

    @staticmethod
    def _below(session: Session, conversation_id: str, message_id: int) -> list[ChatMessage] | None:
        """Every message under this one in the chat (all its branches; gallery exchanges stand alone)."""
        msg = session.get(ChatMessage, message_id)
        if not msg or msg.conversation_id != conversation_id:
            return None
        children: dict[int | None, list[ChatMessage]] = {}
        for m in session.query(ChatMessage).filter(ChatMessage.conversation_id == conversation_id).all():
            if not m.lane:
                children.setdefault(m.parent_id, []).append(m)
        below: list[ChatMessage] = []
        stack = list(children.get(message_id, []))
        while stack:
            m = stack.pop()
            below.append(m)
            stack += children.get(m.id, [])
        return below

    def chat_below_info(self, conversation_id: str, message_id: int) -> dict[str, int | dict[str, int]] | None:
        """How many messages are under this one, and the generated files they hold, by kind."""
        with self.read_session() as session:
            below = self._below(session, conversation_id, message_id)
            if below is None:
                return None
            return {"messages": len(below), "media": _generated_counts(below)}

    def delete_chat_below(self, conversation_id: str, message_id: int) -> list[dict[str, JsonValue]]:
        """Delete every message under this one, generated media moved to the library; the branch ends here.

        Returns the detached media items.
        """
        with self.write_session() as session:
            below = self._below(session, conversation_id, message_id) or []
            detached: list[dict[str, JsonValue]] = []
            for msg in below:
                detached += _move_media_to_library(session, msg)
                session.delete(msg)
            conv = session.get(ChatConversation, conversation_id)
            if conv and conv.current_leaf_id in {m.id for m in below}:
                conv.current_leaf_id = message_id
            session.commit()
            return detached

    def delete_chat_exchange(self, conversation_id: str, user_message_id: int) -> list[dict[str, JsonValue]]:
        """Delete a prompt's whole turn and preserve generated media.

        Every prompt version and its replies are deleted, with generated media
        moved to the library. What follows the shown branch's reply is kept and
        re-attached to the message before the prompt. Content from other
        versions is deleted along with its media.

        Returns the detached media items.
        """
        with self.write_session() as session:
            plan = self._chat_exchange_plan(session, conversation_id, user_message_id)
            if not plan:
                return []
            prompt, msgs = plan["prompt"], plan["msgs"]
            for mid in plan["kept_next"]:
                msgs[mid].parent_id = prompt.parent_id
            detached: list[dict[str, JsonValue]] = []
            for mid in plan["doomed"]:
                msg = msgs[mid]
                detached += _move_media_to_library(session, msg)
                session.delete(msg)
            conv = session.get(ChatConversation, conversation_id)
            if conv and conv.current_leaf_id in set(plan["doomed"]):
                conv.current_leaf_id = prompt.parent_id  # the branch now ends before the turn
            session.commit()
            return detached

    def get_chat_messages_with_media(self) -> list[ChatMessage]:
        """Return messages that have media attached, newest first."""
        with self.read_session() as session:
            msgs = (
                session.query(ChatMessage)
                .filter(ChatMessage.media_json.isnot(None))
                .order_by(ChatMessage.id.desc())
                .all()
            )
            for m in msgs:
                session.expunge(m)
            return msgs

    def get_chat_messages_with_pending_media(self) -> list[ChatMessage]:
        """Return messages whose media JSON contains a pending item."""
        with self.read_session() as session:
            msgs = session.query(ChatMessage).filter(ChatMessage.media_json.contains('"status": "pending"')).all()
            for m in msgs:
                session.expunge(m)
            return msgs

    def get_chat_messages_by_ids(self, ids: list[int]) -> list[ChatMessage]:
        """Return messages matching the provided ids."""
        if not ids:
            return []
        with self.read_session() as session:
            msgs = session.query(ChatMessage).filter(ChatMessage.id.in_(ids)).all()
            for m in msgs:
                session.expunge(m)
            return msgs


def _generated_counts(msgs: Iterable[ChatMessage]) -> dict[str, int]:
    """The generated files these messages hold, by kind (uploads and failed generations aside)."""
    media: dict[str, int] = {}
    for msg in msgs:
        for item in msg.media or []:
            if item.get("source") == "upload" or not item.get("file"):
                continue
            kind = item.get("kind")
            key = kind if isinstance(kind, str) else "file"
            media[key] = media.get(key, 0) + 1
    return media
