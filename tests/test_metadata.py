"""Tests for web.core.metadata — MetadataDB singleton and timestamp handling."""

import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

import web.core.config as config_mod
from web.core.metadata import ChatConversation, MetadataDB, get_db, manager
from web.core.metadata._base import UnknownFieldError, set_fields


@pytest.fixture
def db(tmp_path: Path):
    """Return a MetadataDB backed by a fresh temp file."""
    return MetadataDB(db_path=tmp_path / "test.db")


class TestGlobalDB:
    """Tests for global db."""

    def test_get_db_returns_singleton(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that get db returns singleton."""
        old = None
        monkeypatch.setattr(config_mod, "DB_PATH", tmp_path / "data" / "singleton.db")
        try:
            old = manager.swap_db_instance(None)
            assert get_db() is get_db()
            # it opens the configured path, read when it's made (so a test's redirect is honoured)
            assert get_db().db_path == tmp_path / "data" / "singleton.db"
        finally:
            manager.swap_db_instance(old)


@pytest.mark.parametrize("tz", ["UTC", "Europe/London", "America/New_York"])
def test_timestamps_carry_the_servers_utc_offset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tz: str) -> None:
    """Stored timestamps are naive server-local time.

    Serialised without an offset, a browser in another timezone misreads them (a UTC server and a UTC+1
    browser showed a 1:20 render as 61:20).
    """
    monkeypatch.setenv("TZ", tz)
    time.tzset()
    try:
        db = MetadataDB(db_path=tmp_path / "m.db")
        conv = db.create_conversation()
        stamp = db.add_chat_message(conv.id, "user", "hi").to_dict()["created_at"]
        assert isinstance(stamp, str)
        parsed = datetime.fromisoformat(stamp)
        assert parsed.tzinfo is not None
        assert abs((datetime.now(UTC) - parsed).total_seconds()) < 5
    finally:
        monkeypatch.undo()
        time.tzset()


class TestSetFields:
    """Row updates name fields explicitly: a misspelt or non-field name must fail, not vanish."""

    def test_sets_columns_and_property_setters(self) -> None:
        """Test that a column and a property with a setter are both set."""
        conv = ChatConversation()
        set_fields(conv, {"title": "Hello", "instruction_ids": [3, 4]})
        assert conv.title == "Hello"
        assert conv.instruction_ids == [3, 4]

    def test_unknown_field_is_an_error(self) -> None:
        """Test that an unknown name raises instead of being silently dropped."""
        with pytest.raises(UnknownFieldError, match="ChatConversation has no field 'titel'"):
            set_fields(ChatConversation(), {"titel": "typo"})

    def test_a_method_name_is_not_a_field(self) -> None:
        """Test that a name that is a method, not a field, is rejected (hasattr alone would let it through)."""
        with pytest.raises(UnknownFieldError):
            set_fields(ChatConversation(), {"to_dict": 1})


def test_reply_names_the_model_that_wrote_the_words_shown(db: MetadataDB) -> None:
    """After Redo text with another chat model, the reply names that model, and the first again when stepped back."""
    conv = db.create_conversation()
    reply = db.add_chat_message(conv.id, "assistant", "New words.", model="first/model")
    versions = (
        '{"items": [{"content": "Old.", "model": "first/model"}, {"content": "New words.", "model": "second/model"}]'
    )
    updated = db.update_chat_message(reply.id, text_versions_json=versions + ', "shown": 1}')
    assert updated is not None
    assert updated.to_dict()["model"] == "second/model"
    stepped = db.update_chat_message(reply.id, text_versions_json=versions + ', "shown": 0}')
    assert stepped is not None
    assert stepped.to_dict()["model"] == "first/model"
