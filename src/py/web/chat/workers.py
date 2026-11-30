"""Background-worker helpers: run work as the right user (tenant and provider keys), in or after a request."""

import contextlib
import contextvars
import functools
import threading
from collections.abc import Callable, Generator
from typing import Concatenate

from web.auth import keyctx, user_keys
from web.core.metadata import get_db, reset_tenant, set_tenant


def ctx_thread(target: Callable[[], None], *, name: str | None = None) -> threading.Thread:
    """Create a daemon thread that inherits the current request context.

    The copied context carries tenant and provider-key values into the worker.
    """
    ctx = contextvars.copy_context()
    return threading.Thread(target=lambda: ctx.run(target), daemon=True, name=name)


@contextlib.contextmanager
def _owner_keys(conv_id: str) -> Generator[None]:
    """Bind the conversation owner's provider keys and tenant for background work.

    A worker that outlives its request has no tenant, which would leave its queries unscoped and its new
    rows unstamped; it runs as the chat's owner instead.
    """
    conv = get_db().get_conversation(conv_id)
    owner = get_db().get_user(conv.user_id) if conv and conv.user_id else None
    key_token = keyctx.set_keys(user_keys.get_user_keys(owner) if owner else {})
    tenant_token = set_tenant(owner.id) if owner else None
    try:
        yield
    finally:
        if tenant_token:
            reset_tenant(tenant_token)
        keyctx.reset_keys(key_token)


def with_owner_keys[**P, R](
    fn: Callable[Concatenate[str, P], R],
) -> Callable[Concatenate[str, P], R]:
    """Decorate a worker to bind its conversation owner's provider keys.

    The wrapped worker must accept its conversation ID as the first argument.
    """

    @functools.wraps(fn)
    def wrapper(conv_id: str, *args: P.args, **kwargs: P.kwargs) -> R:
        with _owner_keys(conv_id):
            return fn(conv_id, *args, **kwargs)

    return wrapper
