"""Questions a running turn puts to the user, and the answers that wake it."""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

type Status = Literal["pending", "expired"]
type Announce = Callable[[str, Status], None]

_POLL_SECONDS = 0.25


@dataclass
class _Pending:
    conv_id: str
    answered: threading.Event
    approved: bool = False


_pending: dict[str, _Pending] = {}
_lock = threading.Lock()


def ask(conv_id: str, cancel: threading.Event, announce: Announce, timeout: float) -> bool:
    """Put a question to the user and wait; True only if they approve.

    `announce` tells the user's screen (id, "pending"), and again (id, "expired") when nobody answered in
    `timeout` seconds or the turn was stopped. Either of those counts as a no.
    """
    approval_id = uuid.uuid4().hex
    pending = _Pending(conv_id, threading.Event())
    with _lock:
        _pending[approval_id] = pending
    announce(approval_id, "pending")
    deadline = time.monotonic() + timeout
    try:
        while not pending.answered.wait(_POLL_SECONDS):
            if cancel.is_set() or time.monotonic() > deadline:
                announce(approval_id, "expired")
                return False
        return pending.approved
    finally:
        with _lock:
            _pending.pop(approval_id, None)


def answer(conv_id: str, approval_id: str, *, approve: bool) -> bool:
    """Give the waiting turn its answer; False when there is no such question in this chat (any more)."""
    with _lock:
        pending = _pending.get(approval_id)
    if pending is None or pending.conv_id != conv_id:
        return False
    pending.approved = approve
    pending.answered.set()
    return True
