"""User session tokens for signed-in accounts.

Login is by user session only: a local admin signs in with email + password, an
allowed user signs in via OAuth, and either way the browser carries a signed
`user_session` cookie holding the user id. There is no API key — every
protected endpoint requires a resolvable session (see web/auth/users.py).
"""

import base64
import hashlib
import hmac
import logging
import secrets
import time
from typing import NamedTuple

from fastapi import Request, Response

from web.core.env import bool_env, bool_env_or_none, text_env

log = logging.getLogger(__name__)

_TOKEN_PARTS = 5  # <user id>.<version>.<expiry>.<nonce>.<signature>

# The session token and the cookie carrying it expire together.
SESSION_TTL = 60 * 60 * 24 * 30  # 30 days

USER_COOKIE = "user_session"


def b64url(raw: bytes) -> str:
    """URL-safe base64 without padding, for the parts of a signed token."""
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def unb64url(text: str) -> bytes:
    """The bytes `b64url` made `text` from (ValueError if it is not valid base64)."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


#
# The cookie holds a signed, expiring user id — not a raw credential — so a
# leaked cookie isn't a permanent password and sessions expire on their own.
# Signed with SESSION_SECRET when set, else a dev fallback.


def session_secret() -> str:
    """SESSION_SECRET as configured ("" when unset): login cookies are signed with it, other secrets fall back on it."""
    return text_env("SESSION_SECRET")


def user_secret() -> bytes:
    """Return the signing key derived from the configured session secret."""
    explicit = session_secret()
    if explicit:
        return hashlib.sha256(
            b"pollo-user-v1\x00" + explicit.encode()
        ).digest()  # changing the salt signs every user out
    return hashlib.sha256(b"pollo-user-v1-dev").digest()


MIN_SECRET_CHARS = 32
PLACEHOLDER_PREFIX = "change_me"  # what .env.example ships


class WeakSessionSecretError(RuntimeError):
    """SESSION_SECRET is missing, short or still the example value, so session cookies could be forged."""

    def __init__(self) -> None:
        """Say what to set, and what else depends on it."""
        super().__init__(
            f"SESSION_SECRET must be a random string of at least {MIN_SECRET_CHARS} characters "
            "(openssl rand -hex 32). It signs login cookies; without a real one anyone can forge a session. "
            "Stored provider keys are encrypted with KEYS_SECRET, else this: set KEYS_SECRET too, "
            "since changing this one makes keys saved without it unreadable (they have to be entered again)."
        )


def check_secrets() -> None:
    """Refuse to start with a guessable session secret (DEV_LOGIN, the throwaway dev setup, is exempt).

    The other two secrets can't be refused: changing either one orphans data already saved with it.
    They are warned about instead.
    """
    if bool_env("DEV_LOGIN"):
        return
    secret = session_secret()
    if len(secret) < MIN_SECRET_CHARS or secret.lower().startswith(PLACEHOLDER_PREFIX):
        raise WeakSessionSecretError
    for name in ("KEYS_SECRET", "PASSWORD_PEPPER"):
        if text_env(name).lower().startswith(PLACEHOLDER_PREFIX):
            log.warning("%s is still the example value from .env.example: anyone can read what it protects", name)


def signing_key(purpose: str) -> bytes:
    """A signing key for one purpose, derived from the secret, so a signature made for one use is no good for another.

    Login cookies keep the key `user_secret` gives (changing it would sign everyone out).
    """
    return hmac.new(user_secret(), f"purpose:{purpose}".encode(), hashlib.sha256).digest()


def _sign(payload: str) -> str:
    return b64url(hmac.new(user_secret(), payload.encode(), hashlib.sha256).digest())


def make_user_session(user_id: str, version: int = 0) -> str:
    """A signed cookie value for a signed-in user id, good while the user's session version is still `version`."""
    # The nonce makes every cookie its own: two made in the same second would otherwise be one, and signing one out
    # (which retires that exact cookie) would sign out the other
    payload = f"{user_id}.{version}.{int(time.time()) + SESSION_TTL}.{secrets.token_urlsafe(9)}"
    return f"{payload}.{_sign(payload)}"


def cookie_secure(request: Request) -> bool:
    """Whether the session cookie should be marked Secure (HTTPS-only).

    Secure by default, so a deployment behind a TLS reverse proxy needs no config. The
    one automatic exemption is plain-HTTP access to a loopback host, where
    local dev would otherwise break — browsers treat localhost as secure, so
    the cookie still works there. COOKIE_SECURE=true/false overrides either
    way: set it false only to serve auth over plain HTTP on a LAN.
    """
    override = bool_env_or_none("COOKIE_SECURE")
    if override is not None:
        return override
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if request.url.scheme == "https" or forwarded == "https":
        return True
    host = (request.url.hostname or "").lower()
    return host not in {"localhost", "127.0.0.1", "::1"}


def set_user_cookie(response: Response, request: Request, user_id: str, version: int = 0) -> None:
    """Set the signed-in user's session cookie on the response.

    Password login, OAuth, and development login all set the cookie here.
    """
    response.set_cookie(
        key=USER_COOKIE,
        value=make_user_session(user_id, version),
        httponly=True,
        samesite="lax",  # lax so the OAuth redirect back from the provider keeps it
        secure=cookie_secure(request),
        max_age=SESSION_TTL,
    )


class SessionClaim(NamedTuple):
    """Who a valid login cookie is for, the session version it was made at, and which cookie it is."""

    user_id: str
    version: int
    expires: int  # unix time the cookie dies
    token_id: str  # names this one cookie (its signature), so logging out can retire just it


def resolve_user_session(token: str | None) -> SessionClaim | None:
    """Return who a login cookie is for, or None when it is forged, malformed or expired.

    Whether its version is still the user's current one is for the caller to check.
    User ids are UUID hex strings and therefore contain no periods.
    """
    if not token:
        return None
    parts = token.strip().split(".")
    if len(parts) != _TOKEN_PARTS:
        return None
    *claims, sig_b64 = parts
    user_id, version, exp_s, _nonce = claims
    expected = _sign(".".join(claims))
    try:
        if not hmac.compare_digest(expected, sig_b64) or time.time() > int(exp_s):
            return None
        return SessionClaim(user_id, int(version), int(exp_s), sig_b64)
    except (ValueError, TypeError):
        return None
