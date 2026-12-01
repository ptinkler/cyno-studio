"""fold old branches into versions: retried replies and edited prompts become versions of one response.

Revision ID: 0040
Revises: 0039
Create Date: 2026-11-30

Retry and prompt edits used to start a branch beside the original; now they make new versions in place. This
folds the branches chats already have, once: replies to the same prompt become one response (their words as
text versions, their pictures / videos / audio as versions of one card per kind), and an edited prompt's other
wordings become its history. What shows stays what showed. A branch that went on (it has messages after it) is
left as it is, so no story is lost. The gallery's standalone exchanges are left alone. It never fails the
migration.
"""

import json
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast

import sqlalchemy as sa
from alembic import op

from web.jsonutil import as_int, as_number, as_object, as_objects, as_str
from web.types import JsonValue

revision: str = "0040"
down_revision: str | Sequence[str] | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger(__name__)

type Item = dict[str, JsonValue]

SIBLINGS = 2  # a group to fold has at least this many

# What a card keeps about each version (as web/chat/slots.py)
VERSION_FIELDS = (
    "file",
    "prompt",
    "model",
    "cost",
    "credits",
    "params",
    "request",
    "response",
    "status",
    "error",
    "moderated",
    "call",
    "call_result",
    "hidden",
    "prompt_version",
)


@dataclass
class Message:
    """The columns of a message the fold reads and writes."""

    id: int
    parent_id: int | None
    role: str
    content: str = ""
    model: str | None = None
    media: list[Item] = field(default_factory=list)
    text_versions: Item | None = None
    cost: float | None = None


def _versions_of(card: Item) -> tuple[list[Item], int]:
    """Every version a card has had, in order, and which one shows."""
    versions = as_objects(card.get("versions"))
    shown = as_int(card.get("version_shown"))
    at = shown if shown is not None and 0 <= shown <= len(versions) else len(versions)
    finished = card.get("file") or card.get("status") == "error"
    live = [{k: card[k] for k in VERSION_FIELDS if card.get(k) is not None}] if finished else []
    return [*versions[:at], *live, *versions[at:]], at


def _slot(media: list[Item], kind: JsonValue) -> Item | None:
    """A message's card of this kind (its first generated, finished one)."""
    usable = (m for m in media if m.get("source") == "generated" and m.get("status") != "pending")
    return next((m for m in usable if m.get("kind") == kind), None)


def _merged_card(group: list[Message], keeper: Message, kind: JsonValue) -> Item | None:
    """One card of `kind` holding every reply's versions, oldest first; what showed still shows."""
    seq: list[Item] = []
    shown: int | None = None
    base: Item | None = None
    for msg in group:
        card = _slot(msg.media, kind)
        if not card:
            continue
        versions, at = _versions_of(card)
        if msg is keeper and versions:
            shown = len(seq) + min(at, len(versions) - 1)
        seq += versions
        if msg is keeper or base is None:
            base = card
    if not seq or base is None:
        return None
    k = len(seq) - 1 if shown is None else shown
    live = {f: seq[k].get(f) for f in VERSION_FIELDS}
    return {**base, **live, "versions": list[JsonValue](seq[:k] + seq[k + 1 :]), "version_shown": k}


def _merged_media(group: list[Message], keeper: Message) -> list[Item]:
    """The keeper's media with every reply's versions of each kind."""
    out = [dict(m) for m in keeper.media]
    generated = [m.get("kind") for msg in group for m in msg.media if m.get("source") == "generated"]
    for kind in dict.fromkeys(generated):
        card = _merged_card(group, keeper, kind)
        if card is None:
            continue
        mine = _slot(out, kind)
        if mine is None:
            out.append(card)
        else:
            out[out.index(mine)] = card
    return out


def _texts(msg: Message) -> tuple[list[Item], int]:
    """A message's wordings and which one shows (just its words when it was never reworded)."""
    data = as_object(msg.text_versions)
    listed = as_objects(data.get("items"))
    if not listed:
        return [{"content": msg.content, "model": msg.model}], 0
    shown = as_int(data.get("shown"))
    return listed, shown if shown is not None and 0 <= shown < len(listed) else len(listed) - 1


def _merged_texts(group: list[Message], keeper: Message) -> Item | None:
    """Every reply's words as versions, oldest first, the keeper's showing (None: only one wording)."""
    items: list[Item] = []
    shown = 0
    for msg in group:
        texts, at = _texts(msg)
        if msg is keeper:
            shown = len(items) + at
        else:
            texts = [t for t in texts if (as_str(t.get("content")) or "").strip()]
        items += texts
    return {"items": list[JsonValue](items), "shown": shown} if len(items) > 1 else None


def _shown_path(rows: dict[int, Message], leaf: int | None) -> set[int]:
    """The ids on the branch being shown: the leaf and its ancestors."""
    path: set[int] = set()
    at = leaf
    while at is not None and at in rows and at not in path:
        path.add(at)
        at = rows[at].parent_id
    return path


def _children(rows: dict[int, Message]) -> dict[int | None, list[int]]:
    out: dict[int | None, list[int]] = defaultdict(list)
    for rid in sorted(rows):
        out[rows[rid].parent_id].append(rid)
    return out


def _keeper(ids: list[int], path: set[int], kids: dict[int | None, list[int]]) -> int:
    """The one that stays: the shown one, else the newest that went on, else the newest."""
    on_path = [i for i in ids if i in path]
    if on_path:
        return on_path[0]
    went_on = [i for i in ids if kids.get(i)]
    return went_on[-1] if went_on else ids[-1]


@dataclass
class _Fold:
    """One chat's messages while it is folded, and what changes."""

    rows: dict[int, Message]
    path: set[int]
    changed: set[int] = field(default_factory=set)
    deleted: set[int] = field(default_factory=set)

    def replies(self) -> None:
        """Sibling replies to one prompt: the ones that didn't go on fold into the keeper."""
        kids = _children(self.rows)
        for parent, ids in list(kids.items()):
            replies = [i for i in ids if self.rows[i].role == "assistant"]
            if parent is None or len(replies) < SIBLINGS:
                continue
            keep = _keeper(replies, self.path, kids)
            folded = [i for i in replies if i != keep and not kids.get(i)]
            if folded:
                self._fold_into(keep, folded)

    def _fold_into(self, keep: int, folded: list[int]) -> None:
        group = [self.rows[i] for i in sorted([keep, *folded])]
        keeper = self.rows[keep]
        keeper.media = _merged_media(group, keeper)
        keeper.text_versions = _merged_texts(group, keeper) or keeper.text_versions
        keeper.cost = round(sum(m.cost or 0.0 for m in group), 6) or None
        self.changed.add(keep)
        self._drop(folded)

    def prompts(self) -> None:
        """Sibling prompts (edits): one whose only follow-up is its reply becomes an earlier wording of the keeper."""
        for ids in list(_children(self.rows).values()):
            prompts = [i for i in ids if self.rows[i].role == "user"]
            if len(prompts) >= SIBLINGS:
                self._fold_prompts(prompts)

    def _fold_prompts(self, prompts: list[int]) -> None:
        kids = _children(self.rows)
        keep = _keeper(prompts, self.path, kids)
        keeper = self.rows[keep]
        for other in (i for i in prompts if i != keep):
            after = kids.get(other, [])
            if len(after) > 1 or any(kids.get(a) for a in after):
                continue  # the edit went on: left as a branch
            wordings, at = _texts(keeper)
            theirs: Item = {"content": self.rows[other].content}
            older = other < keep
            items = [theirs, *wordings] if older else [*wordings, theirs]
            keeper.text_versions = {
                "items": [{"content": w.get("content")} for w in items],
                "shown": at + 1 if older else at,
            }
            for reply in after:
                self.rows[reply].parent_id = keep  # its answer becomes another reply to the keeper (folded next)
                self.changed.add(reply)
            self.changed.add(keep)
            self._drop([other])

    def _drop(self, ids: list[int]) -> None:
        for i in ids:
            self.deleted.add(i)
            del self.rows[i]


def fold(messages: list[Message], leaf: int | None) -> tuple[list[Message], list[int]]:
    """One chat's own messages (no gallery lane): the ones to rewrite and the ids to delete."""
    rows = {m.id: m for m in messages}
    if leaf not in rows:
        leaf = max(rows, default=None)
    state = _Fold(rows, _shown_path(rows, leaf))
    state.prompts()
    state.replies()
    return [rows[i] for i in sorted(state.changed - state.deleted)], sorted(state.deleted)


_MESSAGES = sa.table(
    "chat_messages",
    sa.column("id", sa.Integer()),
    sa.column("conversation_id", sa.String()),
    sa.column("parent_id", sa.Integer()),
    sa.column("role", sa.String()),
    sa.column("content", sa.Text()),
    sa.column("model", sa.String()),
    sa.column("media_json", sa.Text()),
    sa.column("text_versions_json", sa.Text()),
    sa.column("cost", sa.Float()),
    sa.column("lane", sa.String()),
)
_CONVERSATIONS = sa.table(
    "chat_conversations", sa.column("id", sa.String()), sa.column("current_leaf_id", sa.Integer())
)


def _loads(raw: object) -> JsonValue:
    text = as_str(raw)
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _message(row: Mapping[str, object]) -> Message:
    return Message(
        id=as_int(row["id"]) or 0,
        parent_id=as_int(row["parent_id"]),
        role=as_str(row["role"]) or "",
        content=as_str(row["content"]) or "",
        model=as_str(row["model"]),
        media=as_objects(_loads(row["media_json"])),
        text_versions=as_object(_loads(row["text_versions_json"])) or None,
        cost=as_number(row["cost"]),
    )


def fold_all(bind: sa.engine.Connection) -> int:
    """Fold every chat's branches; returns how many messages were folded away."""
    conversations = cast("list[Mapping[str, object]]", bind.execute(sa.select(_CONVERSATIONS)).mappings().all())
    leaves = {str(c["id"]): as_int(c["current_leaf_id"]) for c in conversations}
    by_chat: dict[str, list[Message]] = defaultdict(list)
    own = sa.select(_MESSAGES).where(_MESSAGES.c.lane.is_(None))  # the gallery's exchanges stand alone
    for row in cast("list[Mapping[str, object]]", bind.execute(own).mappings().all()):
        by_chat[str(row["conversation_id"])].append(_message(row))
    gone = 0
    for chat_id, messages in by_chat.items():
        changed, deleted = fold(messages, leaves.get(chat_id))
        for msg in changed:
            bind.execute(
                _MESSAGES.update()
                .where(_MESSAGES.c.id == msg.id)
                .values(
                    parent_id=msg.parent_id,
                    media_json=json.dumps(msg.media) if msg.media else None,
                    text_versions_json=json.dumps(msg.text_versions) if msg.text_versions else None,
                    cost=msg.cost,
                )
            )
        if deleted:
            bind.execute(_MESSAGES.delete().where(_MESSAGES.c.id.in_(deleted)))
            gone += len(deleted)
    return gone


def upgrade() -> None:
    """Fold the branches. Any failure is logged and the migration still succeeds."""
    try:
        gone = fold_all(op.get_bind())
        if gone:
            log.info("folded %d branched message(s) into versions", gone)
    except Exception:  # a failed tidy-up must never stop the server starting
        log.exception("folding old branches failed; they stay as they are")


def downgrade() -> None:
    """Nothing to undo: versions are ordinary data."""
