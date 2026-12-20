"""Login cookies: signed, expiring, and revocable by raising the user's session version."""

import base64
import hashlib
import hmac
import time

import pytest
from fastapi.testclient import TestClient

import web.api as api_mod
import web.auth.users as auth_users
from web.auth.session import USER_COOKIE, make_user_session, resolve_user_session, user_secret
from web.auth.users import current_user, require_user
from web.core.metadata import MetadataDB

pytest_plugins = ["tests.api_fixtures"]


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _signed(payload: str) -> str:
    return f"{payload}.{_b64(hmac.new(user_secret(), payload.encode(), hashlib.sha256).digest())}"


class TestCookie:
    """What a cookie says, and what makes it worthless."""

    def test_carries_the_user_and_version(self) -> None:
        """Both come back out of a valid cookie."""
        claim = resolve_user_session(make_user_session("abc", 3))
        assert claim is not None
        assert (claim.user_id, claim.version) == ("abc", 3)

    def test_a_cookie_without_a_version_is_refused(self) -> None:
        """Only `<id>.<version>.<expiry>.<nonce>.<signature>` is a login, even signed."""
        assert resolve_user_session(_signed(f"abc.{int(time.time()) + 60}")) is None

    def test_the_version_cannot_be_edited(self) -> None:
        """It is covered by the signature: lowering it to dodge a revocation fails."""
        user, _version, exp, nonce, sig = make_user_session("abc", 2).split(".")
        assert resolve_user_session(f"{user}.0.{exp}.{nonce}.{sig}") is None

    def test_expired_and_malformed_cookies_are_refused(self) -> None:
        """Past its expiry, wrong shape, or nothing."""
        assert resolve_user_session(_signed(f"abc.1.{int(time.time()) - 1}.n")) is None
        assert resolve_user_session(_signed(f"abc.1.{int(time.time()) + 60}")) is None  # no nonce
        assert resolve_user_session("abc") is None
        assert resolve_user_session("a.b.c.d.e.f") is None
        assert resolve_user_session(None) is None


class TestRevocation:
    """Raising the user's version signs every earlier cookie out."""

    def test_an_old_cookie_stops_working(self, db: MetadataDB, monkeypatch: pytest.MonkeyPatch) -> None:
        """The cookie of a version that has been replaced no longer finds the user."""
        monkeypatch.setattr(auth_users, "get_db", lambda: db)
        user = db.ensure_admin("a@x.com")
        old = make_user_session(user.id, user.session_version)
        assert current_user(old) is not None
        new_version = db.bump_session_version(user.id)
        assert current_user(old) is None
        assert current_user(make_user_session(user.id, new_version)) is not None

    def test_a_new_password_signs_the_other_devices_out(self, db: MetadataDB) -> None:
        """Setting a password for an account that already had one ends its sessions; the first one doesn't."""
        first = db.create_local_admin("a@x.com", "hash-1")
        assert first.session_version == 0
        again = db.create_local_admin("a@x.com", "hash-2")
        assert again.session_version == 1

    def test_unknown_user(self, db: MetadataDB) -> None:
        """Nothing to raise for an id that isn't a user."""
        assert db.bump_session_version("nobody") == 0


class TestSignOutOthers:
    """The endpoint behind "Sign out other devices"."""

    def test_raises_the_version_and_keeps_this_device_signed_in(self, client: TestClient, db: MetadataDB) -> None:
        """The reply sets a cookie at the new version; the old one is dead."""
        user = db.ensure_admin("a@x.com")
        api_mod.app.dependency_overrides[require_user] = lambda: user
        try:
            r = client.post("/api/auth/logout-others")
        finally:
            api_mod.app.dependency_overrides.clear()
        assert r.status_code == 200
        cookie = r.cookies[USER_COOKIE]
        claim = resolve_user_session(cookie)
        assert claim is not None
        assert (claim.user_id, claim.version) == (user.id, 1)
        stored = db.get_user(user.id)
        assert stored is not None
        assert stored.session_version == 1


class TestSignOut:
    """Logging out retires that cookie, not just the browser's copy of it."""

    def test_a_signed_out_cookie_is_dead_but_other_cookies_are_not(
        self, client: TestClient, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A copy of the cookie that was logged out no longer signs in; another device's cookie still does."""
        monkeypatch.setattr(auth_users, "get_db", lambda: db)
        user = db.ensure_admin("a@x.com")
        mine = make_user_session(user.id, user.session_version)
        other = make_user_session(user.id, user.session_version)  # the same second: still a cookie of its own
        assert current_user(mine) is not None
        client.cookies.set(USER_COOKIE, mine)
        assert client.post("/api/auth/logout").status_code == 200
        assert current_user(mine) is None
        assert current_user(other) is not None


class TestAccessRemoved:
    """Taking someone off the lists ends sessions they already have."""

    def _cookie_for(self, db: MetadataDB, email: str, *, admin: bool = False) -> str:
        user = db.upsert_oauth_user(
            {"provider": "google", "sub": f"sub-{email}", "email": email, "name": "N", "avatar": None}, is_admin=admin
        )
        return make_user_session(user.id, user.session_version)

    def test_an_email_taken_off_the_allowlist_is_signed_out(
        self, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The cookie works while the address is listed, and stops when it is not."""
        monkeypatch.setattr(auth_users, "get_db", lambda: db)
        monkeypatch.setenv("ALLOWED_EMAILS", "a@x.com,b@x.com")
        cookie = self._cookie_for(db, "b@x.com")
        assert current_user(cookie) is not None
        monkeypatch.setenv("ALLOWED_EMAILS", "a@x.com")
        assert current_user(cookie) is None

    def test_open_signup_and_approved_ids_stay_in(self, db: MetadataDB, monkeypatch: pytest.MonkeyPatch) -> None:
        """Lists don't remove people the settings still let in."""
        monkeypatch.setattr(auth_users, "get_db", lambda: db)
        monkeypatch.setenv("ALLOWED_EMAILS", "a@x.com")
        cookie = self._cookie_for(db, "c@x.com")
        assert current_user(cookie) is None
        monkeypatch.setenv("OPEN_SIGNUP", "true")
        assert current_user(cookie) is not None
        monkeypatch.delenv("OPEN_SIGNUP")
        monkeypatch.setenv("ALLOWED_OAUTH_IDS", "google:sub-c@x.com")
        assert current_user(cookie) is not None

    def test_an_admin_taken_off_admin_emails_is_no_longer_admin(
        self, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The flag in the row stays, but the request sees an ordinary user."""
        monkeypatch.setattr(auth_users, "get_db", lambda: db)
        monkeypatch.setenv("ADMIN_EMAILS", "boss@x.com,b@x.com")
        cookie = self._cookie_for(db, "b@x.com", admin=True)
        user = current_user(cookie)
        assert user is not None
        assert user.is_admin
        monkeypatch.setenv("ADMIN_EMAILS", "boss@x.com")
        monkeypatch.setenv("ALLOWED_EMAILS", "boss@x.com,b@x.com")
        user = current_user(cookie)
        assert user is not None
        assert not user.is_admin

    def test_with_no_lists_the_bootstrapped_owner_stays_and_others_go(
        self, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No lists and no open signup: only the owner who bootstrapped the instance is let in."""
        monkeypatch.setattr(auth_users, "get_db", lambda: db)
        for name in ("ALLOWED_EMAILS", "ADMIN_EMAILS", "OPEN_SIGNUP", "ALLOWED_OAUTH_IDS"):
            monkeypatch.delenv(name, raising=False)
        owner = self._cookie_for(db, "o@x.com", admin=True)
        guest = self._cookie_for(db, "g@x.com")
        assert current_user(owner) is not None
        assert current_user(guest) is None
