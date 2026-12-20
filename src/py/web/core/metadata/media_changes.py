"""Counts committed writes that change what the media list shows.

The media list (web/media/index.py) is slow to build, so it is rebuilt only when this count moves: chat media,
the media library, kept chat folders, or a chat's title or existence changed. A chat message without media, a pin,
a settings save and the like leave it alone. `write_session` bumps the count after its commit, so a build that
records the count never reads data older than it.
"""

import threading
from typing import TYPE_CHECKING, cast

from sqlalchemy import event, inspect
from sqlalchemy.orm import ORMExecuteState, Session
from sqlalchemy.orm.unitofwork import UOWTransaction

from web.core.metadata.models import Base, ChatConversation, ChatLibraryItem, ChatMessage, KeptChatFolder

if TYPE_CHECKING:
    from collections.abc import Iterable

_FLAG = "media_changed"  # set in Session.info by a write the media list shows


class _Counter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.value = 0

    def bump(self) -> None:
        with self._lock:
            self.value += 1


_count = _Counter()


def media_change_count() -> int:
    """How many committed writes have changed the media list in this process."""
    return _count.value


def session_ended(session: Session) -> None:
    """Count the session if it changed the media list (called when a write session finishes)."""
    if session.info.pop(_FLAG, False):
        _count.bump()


def _changed(obj: Base, column: str) -> bool:
    return inspect(obj).attrs[column].history.has_changes()


def _shown(obj: object, *, updated: bool) -> bool:
    """Whether adding, deleting (updated=False) or updating this row changes the media list."""
    if isinstance(obj, ChatMessage):
        return _changed(obj, "media_json") if updated else bool(obj.media_json)
    if isinstance(obj, ChatConversation):
        return not updated or _changed(obj, "title")
    return isinstance(obj, (ChatLibraryItem, KeptChatFolder))


@event.listens_for(Session, "after_flush")
def _note_flush(session: Session, _flush: UOWTransaction) -> None:
    added_or_gone = cast("Iterable[object]", (*session.new, *session.deleted))
    dirty = cast("Iterable[object]", session.dirty)
    if any(_shown(o, updated=False) for o in added_or_gone) or any(_shown(o, updated=True) for o in dirty):
        session.info[_FLAG] = True


@event.listens_for(Session, "do_orm_execute")
def _note_bulk(state: ORMExecuteState) -> None:
    """Bulk updates and deletes skip the flush. Bulk updates of chats set pins and branches only, never a title."""
    if not (state.is_update or state.is_delete) or state.bind_mapper is None:
        return
    entity = state.bind_mapper.class_
    if entity in (ChatMessage, ChatLibraryItem, KeptChatFolder) or (entity is ChatConversation and state.is_delete):
        state.session.info[_FLAG] = True
