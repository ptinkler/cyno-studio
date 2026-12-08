"""Per-user source-media hosting preferences.

Pollo only accepts a URL, so a source image/audio/video the user attaches must
be hosted somewhere first. This picks where: Pollo's own file storage (the
default: nothing else to set up, but the link is public and long-lived), a
third-party temp host (litterbox / uguu / tmpfiles) or self-hosting from this
instance. One setting covers all media kinds. Stored as plain JSON on the user
row (non-secret), over an instance-wide default from the environment.
"""

from __future__ import annotations

import contextlib
import json
import secrets
from http import HTTPStatus
from typing import TYPE_CHECKING, Annotated, TypedDict, cast

import httpx2
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from web.auth.users import require_user
from web.core import config
from web.core.env import public_base_url, text_env
from web.core.metadata import User, current_tenant, get_db
from web.core.net_guard import UnsafeURLError, get_public
from web.jsonutil import loads
from web.media.public import selfhost_url

if TYPE_CHECKING:
    from collections.abc import Mapping

router = APIRouter(prefix="/api/settings/uploads")

HOSTS = ("pollo", "litterbox", "uguu", "tmpfiles", "selfhost")
# Litterbox only keeps files for these spans; we present them as the expiry
# choices and map to the nearest for other hosts (self-host TTL, tmpfiles secs).
EXPIRY_OPTIONS = (60, 720, 1440, 4320)  # 1h / 12h / 24h / 72h, in minutes
# Hosts whose retention the user can actually choose (uguu 3h, tmpfiles 1h: fixed; Pollo keeps files itself).
EXPIRY_CONFIGURABLE = ("litterbox", "selfhost")


class UploadPrefs(TypedDict):
    """The effective source-media hosting preferences."""

    primary: str
    backup: str | None
    expiry_minutes: int
    selfhost_base: str


def _public_base_default() -> str:
    return (text_env("UPLOAD_SELFHOST_BASE") or public_base_url()).rstrip("/")


def default_prefs() -> UploadPrefs:
    """Return the instance-wide upload defaults from the environment.

    Pollo's own storage by default, with no backup: falling back would hand the file to a third party the
    user never chose.
    """
    primary = text_env("UPLOAD_PRIMARY", "pollo")
    backup = text_env("UPLOAD_BACKUP", "")
    try:
        expiry = int(text_env("UPLOAD_EXPIRY_MINUTES", "60"))
    except ValueError:
        expiry = 60
    return {
        "primary": primary if primary in HOSTS else "pollo",
        "backup": backup if backup in HOSTS else None,
        "expiry_minutes": min(EXPIRY_OPTIONS, key=lambda v: abs(v - expiry)),
        "selfhost_base": _public_base_default(),
    }


def _sanitize(raw: Mapping[str, object], base: UploadPrefs) -> UploadPrefs:
    """Merge valid stored preferences over the supplied defaults.

    Invalid values are dropped so a malformed stored blob cannot break uploads.
    """
    out = UploadPrefs(**base)
    primary = raw.get("primary")
    if isinstance(primary, str) and primary in HOSTS:
        out["primary"] = primary
    if "backup" in raw:
        backup = raw["backup"]
        out["backup"] = backup if isinstance(backup, str) and backup in HOSTS else None
    expiry = raw.get("expiry_minutes")
    if isinstance(expiry, int) and expiry in EXPIRY_OPTIONS:
        out["expiry_minutes"] = expiry
    selfhost_base = raw.get("selfhost_base")
    if isinstance(selfhost_base, str) and selfhost_base.strip():
        out["selfhost_base"] = selfhost_base.strip().rstrip("/")
    # A backup equal to the primary is just "no backup".
    if out["backup"] == out["primary"]:
        out["backup"] = None
    return out


def resolve_prefs(user: User) -> UploadPrefs:
    """The effective prefs for a user: their stored choices over the default."""
    base = default_prefs()
    blob = user.upload_prefs_json
    if not blob:
        return base
    try:
        raw = loads(blob)
    except (ValueError, TypeError):
        return base
    return _sanitize(cast("dict[str, object]", raw), base) if isinstance(raw, dict) else base


def current_upload_prefs() -> UploadPrefs:
    """Return upload preferences for the current request.

    Resolve them through the bound tenant, or use instance defaults anonymously.
    """
    uid = current_tenant()
    if uid:
        user = get_db().get_user(uid)
        if user:
            return resolve_prefs(user)
    return default_prefs()


class UploadPrefsUpdate(BaseModel):
    """Optional upload-host preferences submitted by a user."""

    primary: str | None = None
    backup: str | None = None
    expiry_minutes: int | None = None
    selfhost_base: str | None = None


class UploadSettings(BaseModel):
    """A user's upload preferences and the choices the settings page offers."""

    prefs: UploadPrefs
    hosts: list[str]
    expiry_options: list[int]
    expiry_configurable: list[str]
    selfhost_base_default: str
    public_base_url_set: bool


def _settings(prefs: UploadPrefs) -> UploadSettings:
    return UploadSettings(
        prefs=prefs,
        hosts=list(HOSTS),
        expiry_options=list(EXPIRY_OPTIONS),
        expiry_configurable=list(EXPIRY_CONFIGURABLE),
        selfhost_base_default=_public_base_default(),
        public_base_url_set=bool(_public_base_default()),
    )


@router.get("")
async def get_upload_prefs(user: Annotated[User, Depends(require_user)]) -> UploadSettings:
    """Return the user's upload preferences and available choices."""
    return _settings(resolve_prefs(user))


@router.put("")
async def set_upload_prefs(data: UploadPrefsUpdate, user: Annotated[User, Depends(require_user)]) -> UploadSettings:
    """Save the user's upload preferences."""
    fields: dict[str, object] = {
        "primary": data.primary,
        "backup": data.backup,
        "expiry_minutes": data.expiry_minutes,
        "selfhost_base": data.selfhost_base,
    }
    given = {k: v for k, v in fields.items() if v is not None}
    merged = _sanitize(given, resolve_prefs(user))
    get_db().set_user_upload_prefs(user.id, json.dumps(merged))
    return _settings(merged)


class SelfhostTest(BaseModel):
    """Optional self-host base URL to check."""

    selfhost_base: str | None = None


class SelfhostCheck(BaseModel):
    """The outcome of a self-host reachability check."""

    ok: bool
    detail: str


@router.post("/test-selfhost")
async def check_selfhost(data: SelfhostTest, user: Annotated[User, Depends(require_user)]) -> SelfhostCheck:
    """Check that the configured self-host URL can serve media externally.

    Stage a small file, fetch its signed public URL and verify the returned bytes.
    """
    base = (data.selfhost_base or resolve_prefs(user)["selfhost_base"] or "").strip()
    token = secrets.token_hex(8)
    test_dir = config.ROOT_DIR / "chat" / "__selfhost_test__"
    test_dir.mkdir(parents=True, exist_ok=True)
    test_file = test_dir / f"{token}.txt"
    test_file.write_text(token)
    try:
        url = selfhost_url(test_file, base, ttl_seconds=120)
        with httpx2.Client() as client:
            resp = get_public(client, url, timeout=10)
        if resp.status_code != HTTPStatus.OK:
            return SelfhostCheck(
                ok=False, detail=f"The URL returned HTTP {resp.status_code} — check the base URL and proxy."
            )
        if resp.text.strip() != token:
            return SelfhostCheck(
                ok=False, detail="The URL was reachable but served the wrong content (proxy/caching?)."
            )
    except UnsafeURLError as e:  # before ValueError, which it subclasses
        return SelfhostCheck(ok=False, detail=f"Not publicly reachable: {e}. Pollo needs a public https address.")
    except ValueError as e:
        return SelfhostCheck(ok=False, detail=str(e))
    except httpx2.HTTPError as e:
        return SelfhostCheck(ok=False, detail=f"Couldn't reach the URL: {e}")
    finally:
        test_file.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            test_dir.rmdir()  # remove the staging dir when empty
    return SelfhostCheck(ok=True, detail=f"Reachable — Pollo can fetch source media from {base}.")
