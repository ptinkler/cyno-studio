"""Background threads: started as the process, or as the caller (its tenant and provider keys)."""

import contextvars
import threading
from collections.abc import Callable


def start_thread(target: Callable[[], object], *, name: str) -> threading.Thread:
    """Start a daemon thread with a fresh context: no tenant, no provider keys (process-wide work)."""
    thread = threading.Thread(target=target, daemon=True, name=name)
    thread.start()
    return thread


def start_as_caller(target: Callable[[], object], *, name: str) -> threading.Thread:
    """Start a daemon thread in a copy of the current context, so it runs as the signed-in user."""
    ctx = contextvars.copy_context()
    return start_thread(lambda: ctx.run(target), name=name)
