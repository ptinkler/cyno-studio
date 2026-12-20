"""HTTP routes for chat settings, conversations, and media.

Turn and SSE routes are in `routes_turns.py`; media-card actions in `routes_media_items.py`.
"""

import shutil
import uuid
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import TypedDict

from fastapi import HTTPException

from web import characters
from web.chat.constants import (
    CONVERSATION_LIST_LIMIT,
    DEFAULT_TITLE,
    PARAM_FILES,
    SNIPPET_CHARS,
    THREAD_KINDS,
)
from web.chat.deps import router
from web.chat.helpers import (
    branch_to,
    chat_root,
    conversation_dir,
    require_conv,
    require_idle,
    shown_branch,
    shown_message,
    spend,
)
from web.chat.models import (
    ConversationCreate,
    ConversationUpdate,
    ForkConversation,
    SwitchBranch,
)
from web.chat.routes_settings import (
    require_instruction_groups,
    require_instructions,
    require_paused,
    require_space,
)
from web.chat.schemas import (
    BelowInfo,
    Conversation,
    ConversationDeleteInfo,
    ConversationList,
    ConversationSummary,
    ConversationThumbs,
    ConversationView,
    DeletedConversation,
    DeleteInfo,
    MessageRequest,
    ShownBranch,
    ShownMessage,
    Spend,
    SpendBreakdown,
    SpendGroup,
    SpendRequest,
    SpendRequests,
)
from web.core import config
from web.core.clock import local_now
from web.core.metadata import MetadataDB, get_db
from web.core.threads import start_thread
from web.jsonutil import as_list, as_object, as_objects, as_str
from web.media.index import remove_unused_file
from web.media.paths import chat_dir, chat_file
from web.safepath import inside
from web.types import JsonValue
from web.uploads.files import safe_filename


class _SpendGroup(TypedDict):
    model: str
    kind: str
    usd: float
    credits: int
    count: int


@router.get("/conversations")
def api_list_conversations(q: str = "") -> ConversationList:
    """Pinned chats, then the most recent (`more` = older ones left out).

    With `q`, chats whose title or messages contain it, each with a snippet
    of the matching message when the title didn't match.
    """
    db = get_db()
    q = q.strip()
    if q:
        return ConversationList(
            conversations=[
                ConversationSummary.model_validate({**c.to_dict(), "snippet": _snippet(text, q) if text else None})
                for c, text in db.search_conversations(q)
            ],
            more=False,
        )
    convs = db.list_conversations(limit=CONVERSATION_LIST_LIMIT + 1)
    return ConversationList(
        conversations=[ConversationSummary.model_validate(c.to_dict()) for c in convs[:CONVERSATION_LIST_LIMIT]],
        more=len(convs) > CONVERSATION_LIST_LIMIT,
    )


@router.get("/conversations/thumbs")
def api_conversation_thumbs(ids: str = "") -> ConversationThumbs:
    """Newest image file per conversation id (comma-separated), for gallery cover thumbnails.

    Declared before /conversations/{conv_id} so "thumbs"
    isn't read as an id.
    """
    conv_ids = [i for i in ids.split(",") if i]
    return ConversationThumbs(thumbs=get_db().conversation_thumbs(conv_ids))


def _snippet(text: str, q: str) -> str:
    """The part of `text` around the first match of `q`, on one line."""
    text = " ".join(text.split())
    i = text.lower().find(q.lower())
    if i == -1 or len(text) <= SNIPPET_CHARS:
        return text[:SNIPPET_CHARS]
    start = max(0, min(i - SNIPPET_CHARS // 3, len(text) - SNIPPET_CHARS))
    return (
        ("…" if start else "")
        + text[start : start + SNIPPET_CHARS].strip()
        + ("…" if start + SNIPPET_CHARS < len(text) else "")
    )


def _clean_kind(kind: str | None) -> str:
    """A thread's landing view: 'chat' or 'gallery' (default 'chat')."""
    return kind if kind in THREAD_KINDS else "chat"


@router.post("/conversations")
def api_create_conversation(data: ConversationCreate) -> Conversation:
    """Create a conversation with validated model and settings references."""
    db = get_db()
    space = require_space(data.space_id) if data.space_id is not None else None
    instruction_ids = require_instructions(data.instruction_ids)
    instruction_group_ids = require_instruction_groups(data.instruction_group_ids)
    characters.require(data.character_ids, db)
    character_ids = list(dict.fromkeys(data.character_ids))
    paused_instructions = require_paused(data.paused_instructions)

    conv = db.create_conversation(
        title=(data.title or DEFAULT_TITLE).strip()[:255] or DEFAULT_TITLE,
        kind=_clean_kind(data.kind),
        text_model=data.text_model,
        image_model=data.image_model,
        video_model=data.video_model,
        space_id=space.id if space else None,
        instruction_ids=instruction_ids,
        instruction_group_ids=instruction_group_ids,
        character_ids=character_ids,
        paused_instructions=paused_instructions,
    )
    return Conversation.model_validate(conv.to_dict())


def _message_id(message: dict[str, JsonValue]) -> int:
    """A shaped message's id."""
    value = message["id"]
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


@router.get("/conversations/{conv_id}")
def api_get_conversation(conv_id: str) -> ConversationView:
    """Return a conversation and its currently shown messages."""
    conv = require_conv(conv_id)
    db = get_db()
    origin = None
    if conv.forked_from_id:
        parent = db.get_conversation(conv.forked_from_id)
        origin = {
            "id": conv.forked_from_id,
            "title": parent.title if parent else None,
            "message_id": conv.forked_from_message_id,
            "exists": parent is not None,
        }
    forks: dict[int, list[dict[str, JsonValue]]] = {}
    for f in db.list_conversation_forks(conv_id):
        if f.forked_from_message_id is None:
            continue
        forks.setdefault(f.forked_from_message_id, []).append({"id": f.id, "title": f.title})
    return ConversationView.model_validate(
        {
            "conversation": {**conv.to_dict(), "forked_from": origin, "spend": spend(conv)},
            "messages": [{**m, "forks": forks.get(_message_id(m), [])} for m in shown_branch(conv_id)],
        }
    )


@router.get("/spend/breakdown")
def api_spend_breakdown(days: int = 0) -> SpendBreakdown:
    """What the user's money went on: per model (and kind) over the last `days` days (0 = all time).

    Pollo's credits are converted to USD at its fixed rate
    so everything adds up in one currency; the credits stay alongside.
    """
    db = get_db()
    cutoff = local_now() - timedelta(days=days) if days > 0 else None
    groups: dict[tuple[str, str], _SpendGroup] = {}
    for r in db.spend_rows([c.id for c in db.list_conversations(limit=None)]):
        if cutoff and r["at"] and r["at"] < cutoff:
            continue
        g = groups.setdefault(
            (r["model"] or "unknown", r["kind"]),
            {
                "model": r["model"] or "unknown",
                "kind": r["kind"],
                "usd": 0.0,
                "credits": 0,
                "count": 0,
            },
        )
        g["usd"] += r["usd"] + r["credits"] * config.POLLO_USD_PER_CREDIT
        g["credits"] += r["credits"]
        g["count"] += 1
    rows = sorted(groups.values(), key=lambda g: -g["usd"])
    for g in rows:
        g["usd"] = round(g["usd"], 4)
    return SpendBreakdown(
        days=days,
        total_usd=round(sum(g["usd"] for g in rows), 4),
        rows=[SpendGroup(**g) for g in rows],
    )


@router.get("/spend/requests")
def api_spend_requests(days: int = 0, limit: int = 100) -> SpendRequests:
    """The newest replies that cost something (over the last `days` days, 0 = all time), newest first.

    Each reply's total covers every chat-model call and generated file it made; `parts` is that split.
    """
    db = get_db()
    since = local_now() - timedelta(days=days) if days > 0 else None
    rows = db.spend_requests([c.id for c in db.list_conversations(limit=None)], since, max(1, min(limit, 1000)))
    return SpendRequests(
        days=days,
        requests=[
            SpendRequest.model_validate(
                {
                    **r,
                    "at": r["at"].isoformat(),
                    "total_usd": round(r["usd"] + r["credits"] * config.POLLO_USD_PER_CREDIT, 6),
                    "incomplete": any(not p["complete"] for p in r["parts"]),
                }
            )
            for r in rows
        ],
    )


@router.get("/conversations/{conv_id}/spend")
def api_conversation_spend(conv_id: str) -> Spend:
    """Return the accumulated spend for one conversation."""
    return Spend.model_validate(spend(require_conv(conv_id)))


@router.post("/conversations/{conv_id}/branch")
def api_switch_branch(conv_id: str, data: SwitchBranch) -> ConversationView:
    """Show the branch through `message_id`, down to its newest message."""
    require_conv(conv_id)
    require_idle(conv_id)
    db = get_db()
    messages = db.get_chat_messages(conv_id)
    if not any(m.id == data.message_id for m in messages):
        raise HTTPException(400, "Message not in this conversation")
    # Children are always newer than their parent, so the newest message
    # under this one is the end of its most recent branch
    below = {data.message_id}
    for m in messages:
        if m.parent_id in below:
            below.add(m.id)
    db.set_chat_leaf(conv_id, max(below))
    return api_get_conversation(conv_id)


@router.post("/conversations/{conv_id}/fork")
def api_fork_conversation(conv_id: str, data: ForkConversation) -> Conversation:
    """Create a conversation branched at a prompt or reply.

    Copy the preceding messages, selected settings, and chat-owned characters.
    Link or copy media files and retain the source conversation reference.
    """
    conv = require_conv(conv_id)
    require_idle(conv_id)
    db = get_db()
    messages = db.get_chat_messages(conv_id)
    at = next((m for m in messages if m.id == data.message_id), None)
    if not at:
        raise HTTPException(400, "Message not in this conversation")
    path = branch_to(messages, at.id)
    replies = [m for m in messages if m.parent_id == at.id] if at.role == "user" else []
    if replies:
        shown = {m.id for m in branch_to(messages, db.get_chat_leaf_id(conv_id))}
        path.append(next((m for m in replies if m.id in shown), replies[-1]))

    new = db.create_conversation(
        title=f"{conv.title} (branch)"[:255],
        text_model=conv.text_model,
        image_model=conv.image_model,
        video_model=conv.video_model,
        space_id=conv.space_id,
        instruction_group_ids=conv.instruction_group_ids,
        settings=conv.settings,
        forked_from_id=conv_id,
        forked_from_message_id=at.id,
        inherited_cost=round(sum(m.cost or 0 for m in path), 6) or None,
        inherited_credits=sum(
            credit_cost
            for msg in path
            for item in msg.media
            if isinstance((credit_cost := item.get("credits")), int) and not isinstance(credit_cost, bool)
        )
        or None,
    )
    # This chat's own characters, attached or used by the copied media, get
    # copies owned by the new chat; saved characters are shared as they are
    used = set(conv.character_ids)
    for msg in path:
        for item in msg.media:
            params = item.get("params")
            if isinstance(params, dict):
                used.update(_media_character_ids(params))
    char_map = {
        c.id: characters.copy_to_conversation(c, new.id, db).id
        for c in characters.load(sorted(used), db)
        if c.conversation_id == conv_id
    }
    db.update_conversation(new.id, character_ids=[char_map.get(i, i) for i in conv.character_ids])
    # Likewise its chat-only instructions: the branch gets its own copies, library ones are shared
    own_copies = {
        i.id: db.save_instruction(name=i.name, content=i.content, conversation_id=new.id).id
        for i in db.chat_instructions(conv_id)
    }
    paused = {
        kind: [own_copies.get(i, i) for i in ids] if kind == "instruction" else ids
        for kind, ids in (conv.paused_instructions or {}).items()
    }
    db.update_conversation(
        new.id,
        instruction_ids=[own_copies.get(i, i) for i in conv.instruction_ids],
        paused_instructions=paused or None,
    )

    fork = _Fork(chat_dir(conv_id), conversation_dir(new.id), char_map)
    db.add_chat_branch(
        new.id,
        [
            {
                "role": msg.role,
                "content": msg.content,
                "media": [fork.media_item(item) for item in msg.media],
                "model": msg.model,
                "status": msg.status,
                "mode": msg.mode,
                "error": msg.error,
                "cost": msg.cost,
                "transcript_json": msg.transcript_json,
                # Every wording too: a reply's other text versions, a prompt's earlier wordings
                "text_versions_json": msg.text_versions_json,
            }
            for msg in path
        ],
    )
    forked = db.get_conversation(new.id)
    if not forked:
        raise HTTPException(500, "Could not load forked conversation")
    return Conversation.model_validate(forked.to_dict())


def _media_character_ids(params: dict[str, JsonValue]) -> set[int]:
    """Characters a media item was made with: by id, or through their images."""
    character_ids = params.get("characters")
    ids: set[int] = set()
    if isinstance(character_ids, Sequence) and not isinstance(character_ids, str):
        ids.update(item for item in character_ids if isinstance(item, int) and not isinstance(item, bool))
    for value in (params.get("refs"), *(params.get(key) for key in PARAM_FILES)):
        refs = value if isinstance(value, Sequence) and not isinstance(value, str) else [value]
        for ref in refs:
            if isinstance(ref, str) and ref.startswith(characters.REF_PREFIX):
                cid = ref[len(characters.REF_PREFIX) :].partition("/")[0]
                if cid.isdigit():
                    ids.add(int(cid))
    return ids


class _Fork:
    """Copies media items into a branched chat.

    Files are linked into its folder under the same names (Media shows each pair once), and references to copied
    characters point at the copies, so regenerating works there.
    """

    def __init__(self, src: Path, dst: Path, char_map: dict[int, int]) -> None:
        self.src, self.dst, self.char_map = src, dst, char_map

    def media_item(self, item: dict[str, JsonValue]) -> dict[str, JsonValue]:
        # The id stays: the chat model knows each picture by it, and the branch's history still names them
        item = {**item, "id": item.get("id") or uuid.uuid4().hex[:8]}
        if item.get("status") == "pending":
            # Its poller keeps updating the original chat only
            return {
                **item,
                "status": "error",
                "error": "Still rendering in the original chat when this one was branched",
            }
        self._carry(item)
        if versions := as_objects(item.get("versions")):
            for version in versions:
                self._carry(version)
            item["versions"] = list[JsonValue](versions)
        return item

    def _carry(self, version: dict[str, JsonValue]) -> None:
        """Link one version's file into the branch and point its settings at the branch (in place).

        Every version comes along, not only the one showing, so the branch's arrows reach them all and deleting the
        original chat loses none of them (the files are links: the bytes stay while any chat still has them).
        """
        if file := as_str(version.get("file")):
            self._link(file)
        if params := as_object(version.get("params")):
            version["params"] = params
            self._remap_params(params)

    def _remap_params(self, params: dict[str, JsonValue]) -> None:
        """Point a copied item's characters, references and param files at the new chat (in place)."""
        if char_ids := as_list(params.get("characters")):
            params["characters"] = [
                self.char_map.get(i, i) if isinstance(i, int) and not isinstance(i, bool) else i for i in char_ids
            ]
        if refs := as_list(params.get("refs")):
            params["refs"] = [self._ref(r) for r in refs if isinstance(r, str)]
        for key in PARAM_FILES:
            if value := as_str(params.get(key)):
                params[key] = self._ref(value)

    def _ref(self, ref: str) -> str:
        """A reference for the new chat: a copied character's image, or a chat file (linked over)."""
        if ref.startswith(characters.REF_PREFIX):
            cid, _, file = ref[len(characters.REF_PREFIX) :].partition("/")
            if cid.isdigit() and int(cid) in self.char_map:
                return characters.image_ref(self.char_map[int(cid)], file)
            return ref
        self._link(ref)
        return ref

    def _link(self, name: str) -> None:
        try:
            src, dst = inside(self.src, safe_filename(name)), inside(self.dst, safe_filename(name))
        except HTTPException:  # a name with directories in it, or a dotfile
            return
        if not src.is_file() or dst.exists():
            return
        try:
            dst.hardlink_to(src)
        except OSError:
            shutil.copy2(src, dst)


def _validate_conv_references(data: ConversationUpdate, fields: dict[str, JsonValue]) -> None:
    """Check that the instructions, space and characters a chat update names exist."""
    if "instruction_ids" in fields:
        fields["instruction_ids"] = require_instructions(data.instruction_ids or [])
    if "instruction_group_ids" in fields:
        fields["instruction_group_ids"] = require_instruction_groups(data.instruction_group_ids or [])
    if data.space_id is not None:
        require_space(data.space_id)
    if "character_ids" in fields:
        characters.require(data.character_ids or [], get_db())


def _clean_conv_update(data: ConversationUpdate, fields: dict[str, JsonValue]) -> None:
    """Normalize and validate the mutable ConversationUpdate fields in place.

    This is everything except `pinned`, which the route handles separately.
    """
    _validate_conv_references(data, fields)
    if "title" in fields:
        fields["title"] = (data.title or "").strip()[:255] or DEFAULT_TITLE
    if "kind" in fields:
        fields["kind"] = _clean_kind(data.kind)
    if "paused_instructions" in fields:
        fields["paused_instructions"] = require_paused(data.paused_instructions)


@router.patch("/conversations/{conv_id}")
def api_update_conversation(conv_id: str, data: ConversationUpdate) -> Conversation:
    """Update a conversation's mutable fields and return its saved record."""
    require_conv(conv_id)
    fields: dict[str, JsonValue] = data.model_dump(exclude_unset=True)
    _clean_conv_update(data, fields)
    if "pinned" in fields:
        # Not an edit: the chat keeps its place among the rest
        get_db().set_conversation_pinned(conv_id, pinned=bool(fields.pop("pinned")))
    if not fields:
        conversation = get_db().get_conversation(conv_id)
        if not conversation:
            raise HTTPException(404, "Conversation not found")
        return Conversation.model_validate(conversation.to_dict())
    conversation = get_db().update_conversation(conv_id, **fields)
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    return Conversation.model_validate(conversation.to_dict())


@router.get("/conversations/{conv_id}/delete-info")
def api_delete_conversation_info(conv_id: str) -> ConversationDeleteInfo:
    """What deleting this chat takes with it besides its messages, for the confirmation.

    Characters made in the chat and never saved go with it; saved characters (and their images) stay.
    """
    require_conv(conv_id)
    return ConversationDeleteInfo(
        characters=[c.name for c in get_db().list_characters() if c.conversation_id == conv_id]
    )


@router.delete("/conversations/{conv_id}")
def api_delete_conversation(conv_id: str, *, delete_media: bool = True) -> DeletedConversation:
    """Delete a chat.

    Its images/videos/uploads go with it unless delete_media=false
    (the files then stay, remembered as this user's, and show up under "Orphaned" in the Media library).
    """
    require_conv(conv_id)
    characters.delete_for_conversation(conv_id, get_db())
    get_db().delete_chat_instructions(conv_id)
    get_db().delete_conversation(conv_id)
    # Its files go in the background: hundreds of images take a while on slow storage
    folder = chat_dir(conv_id)
    if delete_media and folder.exists():
        folder.rename(inside(chat_root(), f".deleting-{conv_id}"))  # out of the way at once
        start_thread(_empty_trash, name="empty-trash")
    elif folder.exists():
        get_db().keep_chat_folder(conv_id)
    return DeletedConversation(deleted=conv_id)


def _empty_trash() -> None:
    """Remove deleted chats' folders (any left by a restart mid-delete too)."""
    for trash in chat_root().glob(".deleting-*"):
        shutil.rmtree(trash, ignore_errors=True)


@router.get("/messages/{message_id}")
def api_get_message(message_id: int) -> ShownMessage:
    """Return one message with its branch siblings."""
    msg = get_db().get_chat_message(message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    return shown_message(msg)


@router.get("/messages/{message_id}/request")
def api_message_request(message_id: int) -> MessageRequest:
    """What the reply's chat model was sent and answered (its last call, which carries the whole conversation)."""
    msg = get_db().get_chat_message(message_id)
    sent = [c for c in (msg.calls if msg else []) if c.get("request")]
    if not sent:
        raise HTTPException(404, "No request was kept for this reply")
    last = sent[-1]
    return MessageRequest(
        request=as_object(last["request"]), response=as_object(last.get("response")) or None, calls=len(sent)
    )


@router.get("/messages/{message_id}/delete-info")
def api_delete_exchange_info(message_id: int) -> DeleteInfo:
    """What deleting this prompt would also remove, for the confirmation.

    That is other versions of it and the messages that followed them.
    """
    msg = get_db().get_chat_message(message_id)
    info = msg and get_db().chat_exchange_delete_info(msg.conversation_id, message_id)
    if not info:
        raise HTTPException(404, "Message not found")
    return DeleteInfo.model_validate(info)


@router.get("/messages/{message_id}/below-info")
def api_below_info(message_id: int) -> BelowInfo:
    """What is under this message (every branch of it): what redoing it deletes, for the confirmation."""
    msg = get_db().get_chat_message(message_id)
    info = msg and get_db().chat_below_info(msg.conversation_id, message_id)
    if not info:
        raise HTTPException(404, "Message not found")
    return BelowInfo.model_validate(info)


@router.delete("/messages/{message_id}/below")
def api_delete_below(message_id: int, *, delete_media: bool = False) -> ShownBranch:
    """Delete every message under this one, before it is redone; the chat now ends with it.

    Generated media moves to the library unless `delete_media` is true.
    """
    db = get_db()
    msg = db.get_chat_message(message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    require_idle(msg.conversation_id)
    detached = db.delete_chat_below(msg.conversation_id, message_id)
    if delete_media:
        _delete_detached_media(db, msg.conversation_id, detached)
    return _branch_now(db, msg.conversation_id)


def _branch_now(db: MetadataDB, conv_id: str) -> ShownBranch:
    """The chat as it is shown after a delete."""
    conversation = db.get_conversation(conv_id)
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    return ShownBranch.model_validate({"conversation": conversation.to_dict(), "messages": shown_branch(conv_id)})


def _delete_detached_media(db: MetadataDB, conv_id: str, detached: list[dict[str, JsonValue]]) -> None:
    """Delete the files and library rows of media detached from a deleted prompt turn."""
    for item in detached:
        media_id = item.get("id")
        if not isinstance(media_id, str):
            raise TypeError(media_id)
        db.delete_chat_library_item(media_id)
        file = item.get("file")
        if isinstance(file, str):
            remove_unused_file(db, conv_id, chat_file(conv_id, file))


@router.delete("/messages/{message_id}")
def api_delete_exchange(message_id: int, *, delete_media: bool = False) -> ShownBranch:
    """Delete a prompt turn (given the prompt or any of its replies) and return the updated conversation.

    Replies and alternate prompt versions are removed while later messages on
    the shown branch remain. Generated media moves to the library unless
    `delete_media` is true.
    """
    db = get_db()
    msg = db.get_chat_message(message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    require_idle(msg.conversation_id)
    detached = db.delete_chat_exchange(msg.conversation_id, message_id)
    if delete_media:
        _delete_detached_media(db, msg.conversation_id, detached)
    return _branch_now(db, msg.conversation_id)
