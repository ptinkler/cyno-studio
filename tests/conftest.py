"""Global test fixtures.

They prevent tests from touching the real database, the real assets, the developer's .env, or the network.
"""

import types
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NoReturn

import httpx2
import pytest

# Imported at collection, before any fixture patches anything: a module's
# `from x import y` names bind once, and whatever they point at then is what
# runs for the rest of the session.
import web.api
import web.auth.users
import web.core.config as config_mod
import web.core.metadata.manager as metadata_manager
import web.media.index as media_index
from web.core import metadata

# Every setting the app reads from the environment. A developer's .env is
# loaded at import (web/core/config.py), so without this a test would behave
# differently on their machine than in CI (DEV_LOGIN, for one, changes how the
# key routes behave). A test that wants one of these sets it itself.
_APP_ENV = (
    "ADMIN_EMAILS",
    "ALLOWED_EMAILS",
    "CHAT_TITLE_MODEL",
    "COOKIE_SECURE",
    "CYNO_BACKUP_DIR",
    "CYNO_CACHE_DIR",
    "CYNO_DATA_DIR",
    "CYNO_DB_DIR",
    "DEV_EMAIL",
    "DEV_LOGIN",
    "ENABLE_API_DOCS",
    "GLUETUN_API_KEY",
    "KEYS_SECRET",
    "OPENROUTER_BASE_URL",
    "OPEN_SIGNUP",
    "PASSWORD_PEPPER",
    "PUBLIC_BASE_URL",
    "SESSION_SECRET",
    "THUMB_WORKERS",
    "UPLOAD_BACKUP",
    "UPLOAD_EXPIRY_MINUTES",
    "UPLOAD_PRIMARY",
    "UPLOAD_SELFHOST_BASE",
    "VENICE_BASE_URL",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every test against a bare environment, whatever is in .env."""
    for name in _APP_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _fresh_login_throttle() -> Iterator[None]:
    """Every test starts, and leaves, with no failed logins counted (the test client is one address)."""
    web.api.reset_login_attempts()
    yield
    web.api.reset_login_attempts()


@pytest.fixture(autouse=True)
def _guard_real_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Redirect config paths to a temp directory.

    So no test can accidentally create files in the real data/assets directories.
    """
    monkeypatch.setattr(config_mod, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(config_mod, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(config_mod, "DB_PATH", tmp_path / "data" / "metadata.db")
    # Code that calls get_db() opens this test's database, never one an earlier test (or the real app) opened
    metadata_manager.swap_db_instance(None)


# Per-test provider keys, injected without ever touching the environment:
# production reads a user's keys from the DB, and nothing (prod or test) reads
# a provider key from an env var. Tests request the `provider_keys` fixture and
# set entries on it, e.g. provider_keys["pollo"] = "test-key".
_TEST_PROVIDER_KEYS: dict[str, str | None] = {}


@pytest.fixture(autouse=True)
def provider_keys(monkeypatch: pytest.MonkeyPatch) -> dict[str, str | None]:
    """Inject per-user provider keys for a test via an in-memory dict, patching only the resolver seam.

    No API key is read from the environment.
    """
    _TEST_PROVIDER_KEYS.clear()

    def provider_key(provider: str) -> str | None:
        return _TEST_PROVIDER_KEYS.get(provider) or None

    monkeypatch.setattr(
        "web.auth.keyctx.provider_key",
        provider_key,
        raising=False,
    )
    return _TEST_PROVIDER_KEYS


def pytest_configure(config: pytest.Config) -> None:
    """Document the pytest configure test helper."""
    config.addinivalue_line("markers", "no_tenant: run without a bound tenant (schema/migration tests on old DBs)")


@pytest.fixture(autouse=True)
def _tenant(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[types.SimpleNamespace | None]:
    """Bind one test tenant so multi-tenant ORM scoping is consistent.

    Rows created directly via the db and via the API (middleware) all belong to it, and the middleware resolves this
    same admin without touching the real DB.

    Tests marked `no_tenant` opt out — they build pre-user_id schemas where the
    scope filter can't reference the column yet.
    """
    if "no_tenant" in request.keywords:
        yield None
        return

    admin_id = "test-user"
    admin = types.SimpleNamespace(
        id=admin_id,
        is_admin=True,
        email="admin@local",
        name="Admin",
        password_hash=None,
        api_keys_json=None,
        upload_prefs_json=None,
    )

    # Match the real 1-arg signature so a stale multi-arg call fails here too.
    # Patch every module that imported the name, not just where it is defined:
    # `from .users import resolve_current_user` binds at import, so patching
    # web.auth.users alone would leave web.api's middleware calling the real one.
    def resolve(user_cookie: str | None = None) -> types.SimpleNamespace:
        return admin

    # Patch every module that imported the name, not just where it is defined:
    # `from .users import resolve_current_user` binds at import, so patching
    # web.auth.users alone would leave web.api's middleware calling the real one.
    for module in (web.auth.users, web.api):
        monkeypatch.setattr(module, "resolve_current_user", resolve)
    token = metadata.set_tenant(admin_id)
    try:
        yield admin
    finally:
        metadata.reset_tenant(token)


@pytest.fixture(autouse=True)
def _media_list_builds_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rebuild a stale media list before answering, not on a thread that could outlive the test."""

    def inline(work: Callable[[], None]) -> None:
        work()

    monkeypatch.setattr(media_index, "in_background", inline)


@pytest.fixture(autouse=True)
def _no_outbound_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly instead of reaching a real API.

    Everything a test needs is mocked, so a real request means something is
    wrong — usually a background thread (a video poller, a turn worker) that
    outlived the test that started it and is now running with the mocks undone.
    Left alone that shows up as an unrelated test timing out 30 seconds later,
    which is very hard to trace back; this names it on the spot.
    """

    def blocked(_self: object, request: httpx2.Request) -> NoReturn:
        pytest.fail(f"a test tried to reach the network: {request.url}")

    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", blocked)
