"""The zero-balance enablement probe: no request while the account holds credits; real media; verdicts."""

import pytest

from scripts import probe_pollo_models as probe

pytestmark = pytest.mark.no_tenant


def test_nothing_is_sent_while_the_account_holds_credits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any balance but exactly 0 stops the scan before a single request."""
    sent: list[str] = []

    def fake_probe(url: str, *_rest: object) -> tuple[str, str]:
        sent.append(url)
        return "ENABLED", ""

    def fake_balance(_key: str) -> float:
        return 12.5

    monkeypatch.setattr(probe, "balance", fake_balance)
    monkeypatch.setattr(probe, "probe", fake_probe)
    with pytest.raises(probe.NonZeroBalanceError):
        probe.scan("sk-test")
    assert sent == []


def test_a_model_pollo_runs_on_a_zero_balance_is_never_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Face swap finished a job on a 0 balance; the probe leaves it out even when asked for by name."""
    sent: list[str] = []

    def fake_probe(url: str, *_rest: object) -> tuple[str, str]:
        sent.append(url)
        return "ENABLED", ""

    def zero(_key: str) -> float:
        return 0

    def no_media(_folder: object) -> dict[str, str]:
        return {}

    monkeypatch.setattr(probe, "balance", zero)
    monkeypatch.setattr(probe, "probe", fake_probe)
    monkeypatch.setattr(probe, "_media", no_media)
    monkeypatch.setattr(probe, "_voice", lambda: None)
    monkeypatch.setattr(probe, "PAUSE", 0)
    assert probe.scan("sk-test", {"faceswap", "seedance20fast"}, echo=False).keys() == {"seedance20fast"}
    assert not any("face-swap" in url for url in sent)


def test_placeholder_media_and_voice_are_swapped_for_real_ones() -> None:
    """URLs are replaced by kind, wherever they sit; a voice id by the real one; anything else is left alone."""
    media = {"image": "https://cdn/p.png", "video": "https://cdn/v.mp4", "audio": "https://cdn/s.wav"}
    golden = {
        "input": {
            "image": "https://example.com/a.png",
            "refs": [{"url": "https://example.com/b.mp4"}, {"url": "https://example.com/c.mp3?x=1"}],
            "voiceId": "v1",
            "prompt": "http is a word",
            "page": "https://example.com/readme.html",
        }
    }
    assert probe.swap_media(golden, media, "voice-9") == {
        "input": {
            "image": "https://cdn/p.png",
            "refs": [{"url": "https://cdn/v.mp4"}, {"url": "https://cdn/s.wav"}],
            "voiceId": "voice-9",
            "prompt": "http is a word",
            "page": "https://example.com/readme.html",
        }
    }


@pytest.mark.parametrize(
    ("status", "body", "verdict"),
    [
        (403, '{"code":"FORBIDDEN","message":"This model is not enabled for API access."}', "DISABLED"),
        (400, '{"code":"BAD","message":"Insufficient credits"}', "ENABLED"),
        (200, '{"code":"SUCCESS","data":{"taskId":"t1","status":"waiting"}}', "ENABLED"),
        (404, '{"message":"Not found"}', "NOT FOUND"),
        (400, '{"message":"Invalid voiceId"}', "UNKNOWN"),
    ],
)
def test_answers_are_read_right(status: int, body: str, verdict: str) -> None:
    """Pollo's answer, to a verdict."""
    assert probe.classify(status, body)[0] == verdict
