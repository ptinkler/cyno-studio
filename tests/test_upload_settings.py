"""Where a user's source uploads go: the one setting, how it is stored and shown, and the old choices it replaces."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.jsonpath import text
from web.auth import user_keys
from web.core.metadata import MetadataDB
from web.core.metadata.models import User
from web.uploads import settings as upload_settings
from web.uploads import target as upload_target
from web.uploads.target import BucketTarget, FormTarget, SelfTarget

pytest_plugins = ["tests.chat_fixtures"]

BUCKET = "s3://AKID:se%2Fcret@gateway.example.com/media?region=auto&expires=600"


class TestParse:
    """Reading the setting."""

    def test_empty_is_the_providers_own_upload(self) -> None:
        """Nothing typed: the provider's own upload."""
        assert upload_target.parse("  ") is None

    def test_self(self) -> None:
        """`self` is self-hosting."""
        assert isinstance(upload_target.parse("Self"), SelfTarget)

    def test_form_address_and_its_options(self) -> None:
        """The part after # becomes the options; the address loses it."""
        t = upload_target.parse("https://up.example/api/upload#expire=600&a=b")
        assert t == FormTarget("https://up.example/api/upload", (("expire", "600"), ("a", "b")))
        assert isinstance(t, FormTarget)
        assert t.label == "up.example"

    def test_bucket(self) -> None:
        """An s3:// address names endpoint, bucket and keys; the label never shows the keys."""
        t = upload_target.parse(BUCKET)
        assert t == BucketTarget("https://gateway.example.com", "media", "AKID", "se/cret", "auto", 600)
        assert isinstance(t, BucketTarget)
        assert "AKID" not in t.label

    @pytest.mark.parametrize(
        "value",
        [
            "http://plain.example/upload",
            "ftp://x.example/",
            "s3://gateway.example.com/media",
            "s3://a:b@gateway.example.com/",
            "s3://a:b@g.example/media?expires=7200",
        ],
    )
    def test_bad_settings_are_refused(self, value: str) -> None:
        """Plain http, other schemes, a bucket without keys or name, a link over an hour."""
        with pytest.raises(upload_target.BadTargetError):
            upload_target.parse(value)


def _user(blob: str | None) -> User:
    return User(id="u1", upload_prefs_json=blob)


class TestOldChoices:
    """Settings saved before the one setting existed."""

    @pytest.mark.parametrize(
        ("primary", "setting"),
        [
            ("tmpfiles", "https://tmpfiles.org/api/v1/upload#expire=3600"),
            ("selfhost", "self"),
            ("litterbox", ""),
            ("uguu", ""),
        ],
    )
    def test_converted(self, primary: str, setting: str) -> None:
        """A tmpfiles choice becomes its address, self-host `self`, the dead hosts the default."""
        old = json.dumps({"primary": primary, "backup": "tmpfiles", "expiry_minutes": 60})
        assert upload_settings.setting_of(_user(old)) == setting

    def test_new_setting_read_back(self) -> None:
        """A saved setting comes back as it was."""
        assert upload_settings.setting_of(_user(user_keys.seal({"target": BUCKET}))) == BUCKET


class TestApi:
    """The settings page's view of it."""

    def test_saved_encrypted_and_never_shown(
        self, client: TestClient, db: MetadataDB, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The bucket's keys are stored encrypted and the page only sees the kind and host."""
        monkeypatch.setenv("KEYS_SECRET", "test-secret")
        monkeypatch.setattr(user_keys, "store_keys_plaintext", lambda: False)
        stored: list[str | None] = []

        def keep(_uid: str, blob: str | None) -> None:
            stored.append(blob)

        monkeypatch.setattr(db, "set_user_upload_prefs", keep)
        r = client.put("/api/settings/uploads", json={"target": BUCKET})
        assert r.status_code == 200
        assert "se/cret" not in r.text
        assert "cret" not in r.text
        assert text(r, "kind") == "bucket"
        assert text(r, "host") == "gateway.example.com/media"
        (blob,) = stored
        assert blob
        assert "AKID" not in blob
        assert user_keys.unseal(blob) == {"target": BUCKET}

    def test_bad_setting_is_422(self, client: TestClient) -> None:
        """A setting that can't be read isn't saved."""
        r = client.put("/api/settings/uploads", json={"target": "http://x.example"})
        assert r.status_code == 422
        assert "https://" in r.text

    def test_clearing_goes_back_to_default(self, client: TestClient) -> None:
        """An empty setting is the provider's own upload."""
        r = client.put("/api/settings/uploads", json={"target": ""})
        assert text(r, "kind") == "default"

    def test_test_with_no_setting_says_default(self, client: TestClient) -> None:
        """Testing the default uploads nothing."""
        r = client.post("/api/settings/uploads/test", json={"target": ""})
        assert r.json() == {"ok": True, "detail": "No upload address set: Pollo's own upload is used."}
