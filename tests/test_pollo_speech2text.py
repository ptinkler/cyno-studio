"""Speech to text: the clip's length, the upload to Pollo's CDN, the transcript state and the .srt."""

import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING

import httpx2
import pytest

from tests.chat_fixtures import wav_bytes
from web.core import get_task
from web.media.clip_length import clip_ms
from web.media.srt import to_srt
from web.providers.pollo import cdn
from web.providers.pollo.transcripts import transcript_state

if TYPE_CHECKING:
    from web.types import JsonValue


def test_clip_length_is_read_from_the_file(tmp_path: Path) -> None:
    """A 1.5 s WAV is 1500 ms; a file that is no clip has no length."""
    clip = tmp_path / "talk.wav"
    clip.write_bytes(wav_bytes(1.5))
    assert clip_ms(clip) == 1500
    junk = tmp_path / "junk.mp3"
    junk.write_bytes(b"not audio")
    assert clip_ms(junk) is None


def test_upload_signs_then_puts_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The file is PUT to the signed address, and the served address comes back."""
    clip = tmp_path / "talk.wav"
    clip.write_bytes(b"RIFF1234")
    kind = mimetypes.guess_type(clip.name)[0]
    signed: list[object] = []
    puts: list[tuple[str, object]] = []

    def fake_post(url: str, **kw: object) -> httpx2.Response:
        signed.append(kw.get("json"))
        data = {"sign": "https://r2.example/put?sig=1", "expired": 1, "accessURL": "https://videocdn.pollo.ai/a.wav"}
        return httpx2.Response(200, json={"code": "SUCCESS", "data": data}, request=httpx2.Request("POST", url))

    def fake_put(url: str, **kw: object) -> httpx2.Response:
        puts.append((url, kw.get("headers")))
        return httpx2.Response(200, request=httpx2.Request("PUT", url))

    monkeypatch.setattr(cdn.httpx2, "post", fake_post)
    monkeypatch.setattr(cdn.httpx2, "put", fake_put)
    assert cdn.upload(clip, "clip") == "https://videocdn.pollo.ai/a.wav"
    assert signed == [{"action": "upload", "filename": "talk.wav", "type": kind}]
    assert puts == [("https://r2.example/put?sig=1", {"Content-Type": kind, "Content-Length": "8"})]


def test_transcript_states() -> None:
    """Running, done (text and cues), and the final verdicts that carry no text."""
    assert transcript_state({"status": "processing"}, None) == {"status": "in_progress"}
    done = transcript_state(
        {"status": "succeed", "text": "Hi.", "utterances": [{"startMs": 0, "endMs": 900, "text": "Hi."}]}, 1
    )
    assert done == {
        "status": "completed",
        "transcript": {"text": "Hi.", "cues": [{"start_ms": 0, "end_ms": 900, "text": "Hi."}]},
        "credits": 1,
    }
    assert transcript_state({"status": "no_speech"}, 1) == {"status": "failed", "error": "No speech found in the clip"}


def test_status_reply_carries_the_transcription(monkeypatch: pytest.MonkeyPatch) -> None:
    """A speech-to-text task has no generations; its transcription comes back beside a stand-in result."""
    transcription: dict[str, JsonValue] = {"status": "processing"}

    def fake_request(method: str, url: str, **_kw: object) -> httpx2.Response:
        body = {"code": "SUCCESS", "data": {"taskId": "t", "credit": 3, "transcription": transcription}}
        return httpx2.Response(200, json=body, request=httpx2.Request(method, url))

    monkeypatch.setattr(get_task.httpx2, "request", fake_request)
    reply = get_task.get_task_reply("t", "k")
    assert reply.transcription == transcription
    assert reply.results == [("transcription", None, None, 3)]


def test_srt_numbers_and_times_each_cue() -> None:
    """Cues become numbered SRT blocks; with no cues the whole text is one block."""
    cues: list[dict[str, JsonValue]] = [{"start_ms": 3_723_456, "end_ms": 3_724_000, "text": " Later. "}]
    assert to_srt(cues, "") == "1\n01:02:03,456 --> 01:02:04,000\nLater.\n\n"
    assert to_srt([], "All of it.") == "1\n00:00:00,000 --> 00:00:00,000\nAll of it.\n\n"
    assert to_srt([], "") == ""
