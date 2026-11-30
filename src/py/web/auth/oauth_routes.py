"""OAuth sign-in routes: provider list, login redirect, callback, and `me`.

Logout is handled by /api/auth/logout in api.py, which clears the session cookie.
"""

from __future__ import annotations

import logging
import os
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, HTTPException, Request
from fastapi.responses import RedirectResponse

from web.auth import users
from web.auth.dev_login import dev_login_enabled
from web.auth.oauth import EMAIL_PROVIDERS, configured_providers, normalize_profile, oauth
from web.auth.schemas import AuthMe, AuthProviders, account_user
from web.auth.session import set_user_cookie
from web.core.metadata import get_db

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth")


def _redirect_uri(request: Request, provider: str) -> str:
    """Build the provider's callback URL.

    PUBLIC_BASE_URL pins the public HTTPS host; otherwise use the request URL.
    """
    base = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if base:
        return f"{base}/api/auth/callback/{provider}"
    return str(request.url_for("oauth_callback", provider=provider))


@router.get("/providers")
async def providers(user_session: Annotated[str | None, Cookie()] = None) -> AuthProviders:
    """Return configured sign-in providers and the current user, if any."""
    user = users.resolve_current_user(user_session)
    return AuthProviders(
        providers=configured_providers(),
        open_signup=users.open_signup(),
        dev_login=dev_login_enabled(),
        user=account_user(user) if user else None,
    )


@router.get("/me")
async def me(user_session: Annotated[str | None, Cookie()] = None) -> AuthMe:
    """Return the signed-in user, if any."""
    user = users.resolve_current_user(user_session)
    return AuthMe(user=account_user(user) if user else None)


@router.get("/login/{provider}", name="oauth_login")
async def login(provider: str, request: Request) -> RedirectResponse:
    """Redirect to the selected OAuth provider."""
    if provider not in configured_providers():
        raise HTTPException(status_code=404, detail="Unknown or unconfigured provider")
    client = oauth.create_client(provider)
    return await client.authorize_redirect(request, _redirect_uri(request, provider))


@router.get("/callback/{provider}", name="oauth_callback")
async def callback(provider: str, request: Request) -> RedirectResponse:
    """Complete an OAuth sign-in and redirect to the application."""
    if provider not in configured_providers():
        raise HTTPException(status_code=404, detail="Unknown or unconfigured provider")
    client = oauth.create_client(provider)
    try:
        token = await client.authorize_access_token(request)
        profile = await normalize_profile(provider, client, token)
    except Exception as e:  # provider errors, denied consent, bad state
        log.warning("OAuth sign-in with %s failed: %s", provider, e)  # the reason is for the log, not the caller
        raise HTTPException(status_code=400, detail="OAuth sign-in failed. Try again.") from e
    sub, email = profile.get("sub"), profile.get("email")
    if not sub or (provider in EMAIL_PROVIDERS and not email):
        raise HTTPException(
            status_code=400,
            detail="Provider did not return a usable profile: it needs an id and, for Google and Microsoft, "
            "a verified email address",
        )

    db = get_db()
    identity = f"{provider}:{sub}"
    allowed, is_admin = users.admit(email, is_first_user=db.count_users() == 0, identity=identity)
    if not allowed and db.signin_approved(identity):
        allowed = True  # the admin let this one in from Settings
    if not allowed:
        db.record_signin_request(identity, provider=provider, email=email, name=profile.get("name"))
        # Without an email the person can't say who they are, so the id is what the admin needs to let them in
        query = {"auth": "denied"} if email else {"auth": "denied", "id": identity}
        return RedirectResponse(url=f"/?{urlencode(query)}", status_code=302)

    user = db.upsert_oauth_user(profile, is_admin=is_admin)
    resp = RedirectResponse(url="/", status_code=302)
    set_user_cookie(resp, request, user.id, user.session_version)  # samesite=lax survives the redirect back
    return resp
