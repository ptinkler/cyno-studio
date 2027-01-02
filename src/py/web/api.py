"""Cyno Studio — API Backend (FastAPI).

Run:  make dev-api   (uvicorn web.api:app, from the repo root)

.env loading and logging setup live in web/__init__.py, which Python runs
before any web.* module, so everything here is a plain top-level import.
"""

import ipaddress
import logging
import threading
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Annotated, cast

import uvicorn
from fastapi import Cookie, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from web import character_looks, characters, vpn
from web.auth import keyctx, user_keys
from web.auth.dev_login import router as dev_login_router
from web.auth.dev_login import seed_dev_user
from web.auth.oauth import configured_providers, register_providers
from web.auth.oauth_routes import router as oauth_router
from web.auth.passwords import hash_password, needs_rehash, spend_verification_time, verify_password
from web.auth.schemas import AuthStatus, LoginResult, Ok, login_result, session_user
from web.auth.session import USER_COOKIE, check_secrets, resolve_user_session, set_user_cookie, signing_key
from web.auth.signin_requests import router as signin_requests_router
from web.auth.user_keys import router as keys_router
from web.auth.users import REQUEST_USER, admin_emails, require_user, resolve_current_user
from web.chat import router as chat_router
from web.chat import startup_resume_chat
from web.core.body_limit import BodyLimitMiddleware
from web.core.db_copy import copy_before_migration, start_db_copy
from web.core.env import bool_env
from web.core.metadata import User, get_db, reset_tenant, set_tenant
from web.core.metadata.schema import ensure_schema, pending_version
from web.core.openapi import event_stream_only
from web.core.resets import on_reset
from web.core.security_headers import SecurityHeadersMiddleware
from web.media.download import router as media_download_router
from web.media.public import router as public_media_router
from web.media.routes import router as media_router
from web.storage.cleanup import start_storage_cleanup
from web.storage.quota_routes import admin_router as storage_users_router
from web.storage.quota_routes import router as my_storage_router
from web.storage.routes import router as storage_router
from web.transfer.export import router as chat_export_router
from web.transfer.import_routes import router as chat_import_router
from web.types import JsonValue
from web.uploads.cleanup import start_cleanup
from web.uploads.settings import router as upload_settings_router

log = logging.getLogger(__name__)

_MAX_PASSWORD_CHARS = 1024
_MAX_TRACKED_LOGIN_KEYS = 2048  # above this many keys, idle ones are pruned so the map can't grow unbounded
ROOT_DIR = Path(__file__).resolve().parents[3]  # the repo root (src/py/web/api.py)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    """Lifespan context manager for startup/shutdown events."""
    check_secrets()  # a guessable session secret lets anyone forge a login
    # Startup: announce the auth posture so a misconfigured deploy is obvious
    admins = admin_emails()
    if admins:
        log.info("auth: email+password login for admin(s) %s; others via OAuth", ", ".join(sorted(admins)))
    else:
        log.warning("auth: no ADMIN_EMAILS set — no one can create a local admin until it is configured")
    # Register any OAuth providers that have credentials configured
    register_providers()
    providers = configured_providers()
    log.info("OAuth providers: %s", ", ".join(providers) if providers else "none configured")
    # Alembic owns the schema; bring it up to date before anything reads it.
    db = get_db()
    if version := pending_version(db.engine, db.db_path):
        copy_before_migration(version)
    ensure_schema(db.engine, db.db_path)
    # Dev: seed the one-click dev account when enabled (no-op otherwise).
    seed_dev_user()
    startup_resume_chat()
    stop_cleanup = start_cleanup()
    stop_storage_cleanup = start_storage_cleanup()
    stop_db_copy = start_db_copy()
    yield
    stop_db_copy.set()
    stop_storage_cleanup.set()
    stop_cleanup.set()


# The interactive API docs (/docs, /redoc, /openapi.json) expose the whole API
# surface unauthenticated, so they're off by default — enable with ENABLE_API_DOCS
# (or in dev, where DEV_LOGIN is set).
_docs_on = bool_env("ENABLE_API_DOCS") or bool_env("DEV_LOGIN")
app = FastAPI(
    title="Cyno Studio API",
    lifespan=lifespan,
    docs_url="/docs" if _docs_on else None,
    redoc_url="/redoc" if _docs_on else None,
    openapi_url="/openapi.json" if _docs_on else None,
)

_build_openapi = app.openapi
_schema: dict[str, JsonValue] = {}


def _openapi() -> dict[str, JsonValue]:
    """The OpenAPI schema (built once), with event-stream routes described only as event streams."""
    if not _schema:
        _schema.update(event_stream_only(_build_openapi()))
    return _schema


app.openapi = _openapi

# CORS: only the Vite dev server (which proxies /api, so it rarely needs it) and only in dev. In production the
# page and the API share an origin, so no other origin gets to make credentialed requests.
_DEV_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://localhost:5173",
    "https://127.0.0.1:5173",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_DEV_ORIGINS if bool_env("DEV_LOGIN") else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Session middleware holds Authlib's transient OAuth state across the redirect.
# SameSite=lax so the state cookie survives the return hop from the provider;
# Secure (https_only) by default, matching the login cookie — disable only for
# plain-HTTP LAN dev via COOKIE_SECURE=false.
app.add_middleware(
    SessionMiddleware,
    secret_key=signing_key("oauth-state").hex(),  # not the login-cookie key: a signature for one use fails in another
    same_site="lax",
    https_only=bool_env("COOKIE_SECURE", default=True),
)


class UserContextMiddleware:
    """Bind the signed-in user's provider keys AND tenant for the whole request,.

    The streamed response body is included. A pure ASGI middleware (not
    BaseHTTPMiddleware) is required: its context survives into the response
    streaming, where chat turns run and would otherwise see no keys or tenant.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap the ASGI app this middleware sits in front of."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Bind user keys and tenant data while handling an API request."""
        path = cast("str", scope.get("path", ""))
        if scope["type"] != "http" or not path.startswith("/api"):
            return await self.app(scope, receive, send)

        raw_headers = cast("list[tuple[bytes, bytes]]", scope.get("headers", []))
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in raw_headers}
        jar = SimpleCookie()
        jar.load(headers.get("cookie", ""))

        def cookie(name: str) -> str | None:
            return jar[name].value if name in jar else None

        user = resolve_current_user(cookie("user_session"))
        scope.setdefault("state", {})[REQUEST_USER] = user  # the routes' dependencies reuse it
        ktoken = keyctx.set_keys(user_keys.get_user_keys(user) if user else {})
        # "" owns no rows, so an unauthenticated API call sees no tenant data
        # (with None the scope filter would be bypassed entirely).
        ttoken = set_tenant(user.id if user else "")
        try:
            await self.app(scope, receive, send)
        finally:
            keyctx.reset_keys(ktoken)
            reset_tenant(ttoken)


app.add_middleware(UserContextMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(BodyLimitMiddleware)  # outermost: an oversized body is refused before anything reads it


class LoginRequest(BaseModel):
    """Credentials submitted to the local email-and-password login endpoint."""

    email: str = Field(max_length=320)
    password: str = Field(max_length=_MAX_PASSWORD_CHARS)  # argon2 hashes whatever it is given: bound the work


# Login brute-force throttle: per-client-IP sliding window (in-memory).
LOGIN_MAX_ATTEMPTS = 10
LOGIN_WINDOW_SECONDS = 300
_login_attempts: dict[str, list[float]] = {}
_known_login_ips: dict[
    str, set[str]
] = {}  # the addresses an account has signed in from (so a stranger can't lock it out)
_MAX_KNOWN_IPS = 5
_login_lock = threading.Lock()


@on_reset
def reset_login_attempts() -> None:
    """Forget every client's recent failed logins (tests, between runs)."""
    with _login_lock:
        _login_attempts.clear()
        _known_login_ips.clear()


# Where a reverse proxy in front of the app connects from: this machine, or a private / link-local network
# (a docker network, a home LAN). Not "anything non-global": documentation and other reserved ranges are not proxies.
_PROXY_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",
        "::1/128",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "169.254.0.0/16",
        "fc00::/7",
        "fe80::/10",
    )
)


def _is_proxy(host: str) -> bool:
    """Whether a connection from `host` could be a reverse proxy on this machine or network."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(addr in network for network in _PROXY_NETWORKS if network.version == addr.version)


def client_ip(request: Request) -> str:
    """The real client IP.

    The forwarding headers (X-Real-IP, then the first X-Forwarded-For hop) are believed only when the
    connection comes from a private or loopback address, as a reverse proxy's does. A connection from
    anywhere else is the client itself, and any such header is its own claim.
    """
    peer = request.client.host if request.client else "unknown"
    if not _is_proxy(peer):
        return peer
    real = request.headers.get("x-real-ip", "").strip()
    if real:
        return real
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or peer


def _recent_failures(key: str, now: float) -> list[float]:
    """The failed logins under `key` still inside the window (caller holds the lock)."""
    return [t for t in _login_attempts.get(key, []) if now - t < LOGIN_WINDOW_SECONDS]


def _login_keys(request: Request, email: str) -> tuple[str, str]:
    """What a login is counted against: the client IP and the account.

    The account key also stops rotated forwarding headers from lifting the per-account cap.
    """
    return f"ip:{client_ip(request)}", f"email:{email}"


def _login_blocked(keys: tuple[str, str]) -> bool:
    """Whether the client IP has used up its failed logins, or the account has (for an address it never signed in from).

    Failures from strangers fill the account's count, so an address the account has signed in from is not held
    to it: anyone else can't lock the owner out, while a stranger is still held to the cap.
    """
    ip_key, account_key = keys
    now = time.time()
    with _login_lock:
        if len(_recent_failures(ip_key, now)) >= LOGIN_MAX_ATTEMPTS:
            return True
        known = ip_key.removeprefix("ip:") in _known_login_ips.get(account_key, ())
        return not known and len(_recent_failures(account_key, now)) >= LOGIN_MAX_ATTEMPTS


def _remember_login_ip(keys: tuple[str, str]) -> None:
    """Note that the account signed in from this address."""
    ip_key, account_key = keys
    with _login_lock:
        ips = _known_login_ips.setdefault(account_key, set())
        if len(ips) >= _MAX_KNOWN_IPS:
            ips.pop()
        ips.add(ip_key.removeprefix("ip:"))
        if len(_known_login_ips) > _MAX_TRACKED_LOGIN_KEYS:
            _known_login_ips.pop(next(iter(_known_login_ips)))


def _record_login_failure(keys: tuple[str, str]) -> None:
    """Count a wrong password against the client IP and the account (a right one costs nothing)."""
    now = time.time()
    with _login_lock:
        for key in keys:
            _login_attempts[key] = [*_recent_failures(key, now), now]
        # Opportunistically drop idle keys so the map can't grow unbounded.
        if len(_login_attempts) > _MAX_TRACKED_LOGIN_KEYS:
            for k in [k for k in _login_attempts if not _recent_failures(k, now)]:
                _login_attempts.pop(k, None)


@app.post("/api/auth/login")
async def api_auth_login(data: LoginRequest, response: Response, request: Request) -> LoginResult:
    """Authenticate a local user and set the signed-in session cookie."""
    email = data.email.strip().lower()
    keys = _login_keys(request, email)
    if _login_blocked(keys):
        raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again later.")
    db = get_db()
    user = db.get_user_by_email(email)
    if not user or not user.password_hash:
        spend_verification_time(data.password)  # an unknown email must not answer faster than a wrong password
        _record_login_failure(keys)
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    if not verify_password(user.password_hash, data.password):
        _record_login_failure(keys)
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    if needs_rehash(user.password_hash):  # transparently upgrade to stronger params
        db.set_user_password(user.id, hash_password(data.password))
    _remember_login_ip(keys)
    set_user_cookie(response, request, user.id, user.session_version)
    return login_result(user)


@app.post("/api/auth/logout")
async def api_auth_logout(response: Response, user_session: Annotated[str | None, Cookie()] = None) -> Ok:
    """Clear the signed-in user cookie, and refuse that cookie from now on (a copy of it is no good either)."""
    claim = resolve_user_session(user_session)
    if claim:
        get_db().revoke_session(claim.token_id, claim.expires)
    response.delete_cookie(key=USER_COOKIE, samesite="lax")
    return Ok(ok=True)


@app.post("/api/auth/logout-others")
async def api_auth_logout_others(
    response: Response, request: Request, user: Annotated[User, Depends(require_user)]
) -> Ok:
    """Sign out every other device: their login cookies stop working; this one stays signed in."""
    set_user_cookie(response, request, user.id, get_db().bump_session_version(user.id))
    return Ok(ok=True)


@app.get("/api/health")
def api_health() -> Ok:
    """Liveness for uptime monitors: 200 when the app can read its database, 503 when not. Unauthenticated, no data."""
    try:
        get_db().count_users()
    except Exception:
        log.exception("health check: database unreachable")
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return Ok(ok=True)


@app.get("/api/auth/status")
async def api_auth_status(user_session: Annotated[str | None, Cookie()] = None) -> AuthStatus:
    """Return whether a user is signed in and their public account details.

    Admin accounts are created via the CLI (web.provision_admin), never through the app.
    """
    user = resolve_current_user(user_session)
    return AuthStatus(authenticated=user is not None, user=session_user(user) if user else None)


# Must be registered before the SPA catch-all below.
app.include_router(oauth_router)
app.include_router(signin_requests_router)
app.include_router(keys_router)
app.include_router(upload_settings_router)
app.include_router(public_media_router)
app.include_router(dev_login_router)
app.include_router(chat_router)
app.include_router(chat_import_router)
app.include_router(chat_export_router)
app.include_router(characters.router)
app.include_router(character_looks.router)
app.include_router(media_download_router)
app.include_router(media_router)
app.include_router(vpn.router)
app.include_router(storage_router)
app.include_router(storage_users_router)
app.include_router(my_storage_router)


STATIC_DIR = ROOT_DIR / "src" / "js" / "dist"  # the built frontend


def static_file(path: str, static_dir: Path = STATIC_DIR) -> Path:
    """Map a request path to a file in the SPA build, falling back to index.html.

    Resolved and confined to static_dir: encoded "../" (e.g. /..%2F.env)
    reaches us un-normalised and would otherwise escape the directory.
    """
    file = (static_dir / path).resolve()
    if file.is_relative_to(static_dir.resolve()) and file.is_file():
        return file
    return static_dir / "index.html"


def frontend_response(path: str, static_dir: Path = STATIC_DIR) -> FileResponse:
    """The SPA file for `path`. An unknown /api path is a 404, never the SPA page: a client reading JSON would get HTML.

    index.html is always revalidated, so a browser never replays a stale copy of it.
    """
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "Not found")
    file = static_file(path, static_dir)
    return FileResponse(file, headers={"Cache-Control": "no-cache"} if file.name == "index.html" else None)


if STATIC_DIR.is_dir():
    # Serve static assets (js, css, etc.)
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="static-assets")

    @app.get("/{path:path}", include_in_schema=False)  # the SPA, not part of the API
    def serve_frontend(path: str) -> FileResponse:
        """Catch-all: serve the Vue SPA index.html for any non-API route."""
        return frontend_response(path)


if __name__ == "__main__":
    log.info("starting Cyno Studio server on http://localhost:5000 (docs at /docs)")
    uvicorn.run(app, host="127.0.0.1", port=5000)
