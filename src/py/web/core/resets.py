"""In-memory state a fresh process starts without.

Each module that keeps such state (caches, throttles, job progress) registers how to drop it, so tests can start
every test as a fresh process would. This module imports nothing, so anything may import it.
"""

from collections.abc import Callable

_resets: list[Callable[[], None]] = []


def on_reset(fn: Callable[[], None]) -> Callable[[], None]:
    """Register how to drop one module's in-memory state. Usable as a decorator; returns the function unchanged."""
    _resets.append(fn)
    return fn


def reset_all() -> None:
    """Drop every registered piece of in-memory state, as a fresh process starts."""
    for fn in _resets:
        fn()
