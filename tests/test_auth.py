"""Email+password admin auth: hashing, registration gating, login."""

from pathlib import Path

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

import web.api as api_mod
from tests.jsonpath import obj
from web.auth import oauth_routes, passwords
from web.auth.passwords import hash_password
from web.core.metadata import MetadataDB


@pytest.fixture
def db(tmp_path: Path):
    """Provide the db fixture."""
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    return MetadataDB(db_path=tmp_path / "data" / "metadata.db")


@pytest.fixture
def client(db: MetadataDB, monkeypatch: pytest.MonkeyPatch):
    """Provide the client fixture."""
    monkeypatch.setattr(api_mod, "get_db", lambda: db)
    monkeypatch.setenv("ADMIN_EMAILS", "admin@x.com")
    return TestClient(api_mod.app, raise_server_exceptions=False)


class TestHashing:
    """Tests for hashing."""

    def test_roundtrip_and_pepper(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that roundtrip and pepper."""
        monkeypatch.setenv("PASSWORD_PEPPER", "pepper-one")
        h = passwords.hash_password("correct horse battery")
        assert h != "correct horse battery"  # not plaintext
        assert passwords.verify_password(h, "correct horse battery")
        assert not passwords.verify_password(h, "wrong")
        assert not passwords.verify_password(None, "anything")
        # A different pepper must fail to verify the same password.
        monkeypatch.setenv("PASSWORD_PEPPER", "pepper-two")
        assert not passwords.verify_password(h, "correct horse battery")

    def test_the_stored_value_is_ciphertext_not_an_argon2_string(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A copy of the database holds nothing that can be attacked without the pepper."""
        monkeypatch.setenv("PASSWORD_PEPPER", "pepper-one")
        h = passwords.hash_password("correct horse battery")
        assert "argon2" not in h
        assert not passwords.verify_password(h[:-4] + "AAAA", "correct horse battery")  # tampered

    def test_a_password_is_the_same_however_it_was_typed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Composed and decomposed forms of one character (é) are one password."""
        monkeypatch.setenv("PASSWORD_PEPPER", "p")
        h = passwords.hash_password("caf\u00e9 au lait 1")
        assert passwords.verify_password(h, "cafe\u0301 au lait 1")

    def test_a_bare_argon2_hash_is_a_mismatch_not_an_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Hashes from before the pepper encrypted them no longer verify (the admin sets the password again)."""
        monkeypatch.setenv("PASSWORD_PEPPER", "p")
        bare = passwords.PasswordHasher().hash(b"correct horse battery")
        assert not passwords.verify_password(bare, "correct horse battery")
        assert not passwords.needs_rehash(bare)

    def test_unique_salt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that unique salt."""
        monkeypatch.setenv("PASSWORD_PEPPER", "p")
        assert passwords.hash_password("samepassword") != passwords.hash_password("samepassword")


class TestKeys:
    """The signed-in user manages their own provider keys (no env)."""

    def test_get_keys(self, client: TestClient) -> None:
        """Test that get keys."""
        r = client.get("/api/keys")
        assert r.status_code == 200
        assert set(obj(r, "keys")) == {"pollo", "venice", "openrouter"}

    def test_put_keys(self, client: TestClient, db: MetadataDB, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that put keys."""
        monkeypatch.setenv("KEYS_SECRET", "test-secret")
        monkeypatch.setattr("web.auth.user_keys.get_db", lambda: db)
        r = client.put("/api/keys", json={"keys": {"pollo": "sk-test-key"}})
        assert r.status_code == 200


class TestLogin:
    """Admins are created via the CLI (web.provision_admin), not the app — there is no register endpoint.

    Login verifies against that CLI-set password.
    """

    def test_no_register_endpoint(self, client: TestClient) -> None:
        """Test that no register endpoint."""
        r = client.post("/api/auth/register", json={"email": "admin@x.com", "password": "longenough1"})
        assert r.status_code in (404, 405)  # no such route — admins are CLI-only

    def test_unknown_user(self, client: TestClient) -> None:
        """Test that unknown user."""
        r = client.post("/api/auth/login", json={"email": "ghost@x.com", "password": "whatever123"})
        assert r.status_code == 401

    def test_cli_created_admin_can_log_in(self, client: TestClient, db: MetadataDB) -> None:
        """Test that cli created admin can log in."""
        db.create_local_admin("admin@x.com", hash_password("longenough1"), name="Admin")
        assert client.post("/api/auth/login", json={"email": "admin@x.com", "password": "nope"}).status_code == 401
        ok = client.post("/api/auth/login", json={"email": "admin@x.com", "password": "longenough1"})
        assert ok.status_code == 200
        assert ok.json()["email"] == "admin@x.com"
        assert client.cookies.get("user_session")


def test_unknown_email_still_spends_the_time_of_a_password_check(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unknown email must not answer faster than a wrong password, or the difference lists the accounts."""
    spent: list[str] = []
    monkeypatch.setattr(api_mod, "spend_verification_time", spent.append)
    r = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "pw"})
    assert r.status_code == 401
    assert spent == ["pw"]


class TestLoginFailureThrottle:
    """Only wrong passwords count toward the throttle, and what is sent is bounded."""

    def test_right_passwords_never_trip_it(self, client: TestClient, db: MetadataDB) -> None:
        """Signing in over and over with the right password is not a brute force."""
        db.create_local_admin("admin@x.com", hash_password("longenough1"), name="Admin")
        for _ in range(api_mod.LOGIN_MAX_ATTEMPTS + 3):
            ok = client.post("/api/auth/login", json={"email": "admin@x.com", "password": "longenough1"})
            assert ok.status_code == 200

    def test_failures_trip_it_then_even_the_right_password_waits(self, client: TestClient, db: MetadataDB) -> None:
        """After the allowed wrong guesses the account answers 429 until the window passes."""
        db.create_local_admin("admin@x.com", hash_password("longenough1"), name="Admin")
        for _ in range(api_mod.LOGIN_MAX_ATTEMPTS):
            assert client.post("/api/auth/login", json={"email": "admin@x.com", "password": "no"}).status_code == 401
        blocked = client.post("/api/auth/login", json={"email": "admin@x.com", "password": "longenough1"})
        assert blocked.status_code == 429

    def test_a_stranger_cannot_lock_the_owner_out(
        self, client: TestClient, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Failures from other addresses fill the account's count; the owner's own address is still let through."""
        db.create_local_admin("admin@x.com", hash_password("longenough1"), name="Admin")
        where = {"ip": "203.0.113.1"}

        def from_where(_request: Request) -> str:
            return where["ip"]

        monkeypatch.setattr(api_mod, "client_ip", from_where)
        good = {"email": "admin@x.com", "password": "longenough1"}
        assert client.post("/api/auth/login", json=good).status_code == 200  # the owner's address is now known
        where["ip"] = "198.51.100.9"
        for _ in range(api_mod.LOGIN_MAX_ATTEMPTS):
            assert client.post("/api/auth/login", json={**good, "password": "no"}).status_code == 401
        assert client.post("/api/auth/login", json=good).status_code == 429  # a stranger stays held
        where["ip"] = "203.0.113.1"
        assert client.post("/api/auth/login", json=good).status_code == 200  # the owner is not

    def test_an_enormous_password_is_refused_before_hashing(self, client: TestClient) -> None:
        """A password far past any real one is a 422, not work for argon2."""
        r = client.post("/api/auth/login", json={"email": "a@x.com", "password": "x" * 5000})
        assert r.status_code == 422


def test_oauth_failures_are_logged_not_shown(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The provider's reason for refusing goes to the log; the caller gets a fixed message."""

    class _Client:
        async def authorize_access_token(self, _request: object) -> dict[str, str]:
            msg = "secret provider detail"
            raise RuntimeError(msg)

    monkeypatch.setattr(oauth_routes, "configured_providers", lambda: ["google"])

    def create_client(_name: str) -> _Client:
        return _Client()

    monkeypatch.setattr(oauth_routes.oauth, "create_client", create_client)
    r = client.get("/api/auth/callback/google")
    assert r.status_code == 400
    assert "secret provider detail" not in r.text
