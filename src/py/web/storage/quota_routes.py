"""Disk use and limits: each user sees their own; the admin sees everyone's and sets the limits."""

from typing import Annotated

from anyio import to_thread
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from web.auth.users import require_admin, require_user
from web.core.metadata import get_db
from web.core.metadata.models import User
from web.storage import quota, usage

router = APIRouter(prefix="/api/storage")
admin_router = APIRouter(prefix="/api/admin/storage/users", dependencies=[Depends(require_admin)])


class StorageUsage(BaseModel):
    """How much disk the user's files take, and their limit (null = none)."""

    used_bytes: int
    limit_bytes: int | None


class UserStorage(BaseModel):
    """One user's disk use and limit, for the admin."""

    id: str
    email: str | None
    name: str | None
    used_bytes: int
    quota_mb: int | None


class QuotaUpdate(BaseModel):
    """A user's new limit in MB; null removes it."""

    quota_mb: int | None = Field(default=None, ge=1)


@router.get("")
async def api_my_storage(user: Annotated[User, Depends(require_user)]) -> StorageUsage:
    """The signed-in user's disk use and limit."""
    used = await to_thread.run_sync(usage.used_bytes, user.id)
    return StorageUsage(used_bytes=used, limit_bytes=quota.limit_bytes(user.id))


def _everyone() -> list[UserStorage]:
    return [
        UserStorage(id=u.id, email=u.email, name=u.name, used_bytes=usage.used_bytes(u.id), quota_mb=u.disk_quota_mb)
        for u in get_db().list_users()
    ]


@admin_router.get("")
async def api_users_storage() -> list[UserStorage]:
    """Every user's disk use and limit."""
    return await to_thread.run_sync(_everyone)


@admin_router.put("/{user_id}/quota")
def api_set_quota(user_id: str, data: QuotaUpdate) -> QuotaUpdate:
    """Set (or, with null, remove) a user's disk limit."""
    if not get_db().set_user_disk_quota(user_id, data.quota_mb):
        raise HTTPException(404, "No such user")
    return data
