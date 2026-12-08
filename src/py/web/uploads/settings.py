"""Each user's one upload setting: where source files go for a provider (Pollo) that only takes a URL.

Empty means the provider's own upload. The setting can hold bucket keys, so it is stored encrypted, like provider
keys, and never sent back whole: the page sees its kind and host only.
"""

from __future__ import annotations

import contextlib
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from PIL import Image
from pydantic import BaseModel

from web.auth.user_keys import seal, unseal
from web.auth.users import require_user
from web.core import config
from web.core.metadata import User, current_tenant, get_db
from web.uploads import hosts, served
from web.uploads.errors import UploadError
from web.uploads.target import BadTargetError, BucketTarget, SelfTarget, parse

router = APIRouter(prefix="/api/settings/uploads")

# What the old host choices become (the dead ones, uguu and litterbox, go back to the default).
_OLD_HOSTS = {"tmpfiles": "https://tmpfiles.org/api/v1/upload#expire=3600", "selfhost": "self"}

Kind = Literal["default", "self", "form", "bucket"]


def setting_of(user: User) -> str:
    """The user's upload setting ("" when unset), old host choices converted."""
    values = unseal(user.upload_prefs_json)
    if "target" in values:
        return values["target"]
    return _OLD_HOSTS.get(values.get("primary", ""), "")


def current_setting() -> str:
    """The signed-in user's upload setting ("" anonymously or when unset)."""
    uid = current_tenant()
    user = get_db().get_user(uid) if uid else None
    return setting_of(user) if user else ""


class UploadSettings(BaseModel):
    """What the settings page shows: the setting's kind and host, never the setting itself."""

    kind: Kind
    host: str
    selfhost_base: str


def _view(setting: str) -> UploadSettings:
    target = parse(setting)
    kind: Kind = (
        "default"
        if target is None
        else "self"
        if isinstance(target, SelfTarget)
        else "bucket"
        if isinstance(target, BucketTarget)
        else "form"
    )
    return UploadSettings(kind=kind, host=target.label if target else "", selfhost_base=hosts.selfhost_base())


@router.get("")
async def get_upload_settings(user: Annotated[User, Depends(require_user)]) -> UploadSettings:
    """The user's upload setting, described."""
    return _view(setting_of(user))


class UploadSettingUpdate(BaseModel):
    """A new upload setting ("" for the provider's own upload)."""

    target: str


def _checked(setting: str) -> str:
    try:
        parse(setting)
    except BadTargetError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return setting.strip()


@router.put("")
async def set_upload_settings(
    data: UploadSettingUpdate, user: Annotated[User, Depends(require_user)]
) -> UploadSettings:
    """Save the user's upload setting."""
    setting = _checked(data.target)
    get_db().set_user_upload_prefs(user.id, seal({"target": setting}) if setting else None)
    return _view(setting)


class UploadTest(BaseModel):
    """A setting to try (the saved one when omitted)."""

    target: str | None = None


class UploadCheck(BaseModel):
    """How a test upload went."""

    ok: bool
    detail: str


@router.post("/test")
def check_upload(data: UploadTest, user: Annotated[User, Depends(require_user)]) -> UploadCheck:
    """Upload a small grey picture where the setting says and check the link serves it."""
    setting = _checked(data.target) if data.target is not None else setting_of(user)
    target = parse(setting)
    if target is None:
        return UploadCheck(ok=True, detail="No upload address set: Pollo's own upload is used.")
    test_dir = config.ROOT_DIR / "chat" / "__upload_test__"  # self-host serves only the media folders
    test_dir.mkdir(parents=True, exist_ok=True)
    picture = test_dir / f"{secrets.token_hex(8)}.png"
    Image.new("RGB", (64, 64), (128, 128, 128)).save(picture)
    try:
        link = hosts.upload_file(picture, setting, default=lambda _: "")
        if isinstance(target, SelfTarget):  # jobs skip the check for self-host: this is where it's tested
            served.served_link(link, picture.stat().st_size, picture.name)
    except (UploadError, ValueError) as e:
        return UploadCheck(ok=False, detail=str(e))
    finally:
        picture.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            test_dir.rmdir()
    where = "this instance" if isinstance(target, SelfTarget) else target.label
    return UploadCheck(ok=True, detail=f"Works: {where} took a test picture and serves it.")
