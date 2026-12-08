"""Expired upload URLs are blanked from stored media and request logs, and live ones are left alone."""

import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import web.api as api_mod
from tests.stubs import stub
from web.core import config, metadata
from web.core.metadata import MetadataDB
from web.uploads import cleanup, hosts

pytest_plugins = ["tests.chat_fixtures"]

DEAD = "https://litter.example/dead.png"
LIVE = "https://litter.example/live.png"


def _now() -> datetime:
    return datetime.now().astimezone().replace(tzinfo=None)


def _message_with(db: MetadataDB, url: str) -> int:
    conv = db.create_conversation()
    msg = db.add_chat_message(conv.id, "assistant", media=[{"id": "m1", "log": {"request": {"image": url}}}])
    return msg.id


@pytest.mark.usefixtures("chat")
def test_only_expired_urls_are_scrubbed(db: MetadataDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a dead URL is replaced in messages and logs, the live one stays, and the row is forgotten."""
    monkeypatch.setattr(config, "ROOT_DIR", tmp_path)
    logs = tmp_path / "logs" / "u1"
    logs.mkdir(parents=True)
    (logs / "requests.jsonl").write_text(f'{{"request": "{DEAD}"}}\n{{"request": "{LIVE}"}}\n', encoding="utf-8")
    db.record_hosted_upload(DEAD, _now() - timedelta(minutes=1))
    db.record_hosted_upload(LIVE, _now() + timedelta(hours=1))
    dead_msg, live_msg = _message_with(db, DEAD), _message_with(db, LIVE)

    assert cleanup.purge_expired() == 1

    texts = {m.id: m.media_json or "" for m in db.get_chat_messages_by_ids([dead_msg, live_msg])}
    assert DEAD not in texts[dead_msg]
    assert cleanup.PLACEHOLDER in texts[dead_msg]
    assert LIVE in texts[live_msg]
    log_text = (logs / "requests.jsonl").read_text(encoding="utf-8")
    assert DEAD not in log_text
    assert LIVE in log_text
    assert db.expired_hosted_uploads() == []


@pytest.mark.usefixtures("chat")
def test_nothing_expired_does_nothing() -> None:
    """Test that with no expired URLs nothing is touched."""
    assert cleanup.purge_expired() == 0


@pytest.mark.usefixtures("chat")
def test_upload_records_an_hour_for_a_form_host(
    db: MetadataDB, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A form host's link is scrubbed from stored requests after an hour, the longest anything may live."""
    seen: dict[str, datetime] = {}

    def record(url: str, at: datetime) -> None:
        seen[url] = at

    f = tmp_path / "f.png"
    f.write_bytes(b"x")
    hosts.clear_url_cache()
    monkeypatch.setattr(hosts.form, "upload", stub(lambda: DEAD))
    monkeypatch.setattr(hosts.served, "served_link", stub(lambda: DEAD))
    monkeypatch.setattr(db, "record_hosted_upload", record)
    assert hosts.upload_file(f, "https://litter.example/up", stub(lambda: "")) == DEAD
    assert timedelta(minutes=59) < seen[DEAD] - _now() <= timedelta(minutes=60)


def test_the_app_runs_the_cleanup_while_it_is_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hourly scrub is started at startup and stopped at shutdown (it never ran when nothing started it)."""
    stop = threading.Event()
    started: list[bool] = []
    monkeypatch.setenv("SESSION_SECRET", "s" * 40)
    monkeypatch.setattr(api_mod, "start_cleanup", lambda: (started.append(True), stop)[1])
    monkeypatch.setattr(api_mod, "start_backups", lambda: None)
    monkeypatch.setattr(api_mod, "startup_resume_chat", lambda: None)
    with TestClient(api_mod.app):
        assert started == [True]
        assert not stop.is_set()
    assert stop.is_set()


@pytest.mark.usefixtures("chat")
def test_every_users_rows_are_scrubbed_in_one_pass(db: MetadataDB) -> None:
    """The scrub is a system task: rows of any owner are cleaned, however many URLs there are."""
    urls = [f"https://litter.example/dead{i}.png" for i in range(150)]  # more than one batch
    mine = _message_with(db, urls[0])
    token = metadata.set_tenant("someone-else")
    try:
        theirs = _message_with(db, urls[-1])
    finally:
        metadata.reset_tenant(token)
    for url in urls:
        db.record_hosted_upload(url, _now() - timedelta(minutes=1))

    assert cleanup.purge_expired() == len(urls)

    outside = metadata.set_tenant(None)
    try:
        texts = [m.media_json or "" for m in db.get_chat_messages_by_ids([mine, theirs])]
    finally:
        metadata.reset_tenant(outside)
    assert all(cleanup.PLACEHOLDER in t and "litter.example" not in t for t in texts)
    assert db.expired_hosted_uploads() == []


def test_only_real_web_addresses_are_recorded_or_scrubbed(db: MetadataDB) -> None:
    """A stray value (a letter, a path) is never recorded, so the scrub can't replace it inside text."""
    db.record_hosted_upload("T", _now() - timedelta(minutes=1))
    db.record_hosted_upload("uploads/x.png", _now() - timedelta(minutes=1))
    assert db.expired_hosted_uploads() == []
    assert cleanup.purge_expired() == 0
