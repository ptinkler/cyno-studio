"""Each user's disk limit (set by the admin; none by default): what's used, and refusing what would go over."""

from fastapi import HTTPException

from web.core.metadata import get_db
from web.core.metadata.tenant import current_tenant
from web.storage import usage

MB = 1024 * 1024
# HTTP 507 Insufficient Storage: the request is fine, the account has no room for it
STORAGE_FULL = 507


def limit_bytes(user_id: str) -> int | None:
    """The user's limit in bytes, or None for no limit."""
    user = get_db().get_user(user_id)
    quota = user.disk_quota_mb if user else None
    return quota * MB if quota is not None else None


def _size(n: float) -> str:
    """Bytes as the Settings page shows them: 812 MB, 9.8 GB."""
    return f"{n / MB / 1024:.1f} GB" if n >= 1024 * MB else f"{round(n / MB)} MB"


def full_message(extra: int = 0) -> str | None:
    """Why the signed-in user has no room for `extra` more bytes, or None when they do (or have no limit)."""
    user_id = current_tenant()
    limit = limit_bytes(user_id) if user_id else None
    if user_id is None or limit is None:
        return None
    used = usage.used_bytes(user_id)
    if used + extra <= limit:
        return None
    return (
        f"Your storage is full: {_size(used)} of {_size(limit)} used. "
        "Delete some media to make room, or ask the admin for more."
    )


def ensure_room(extra: int = 0) -> None:
    """Refuse (507) a request that would take the signed-in user over their limit.

    Once allowed, the bytes count at once, so quick uploads in a row can't each slip in under a stale total.
    """
    if message := full_message(extra):
        raise HTTPException(STORAGE_FULL, message)
    if user_id := current_tenant():
        usage.add(user_id, extra)
