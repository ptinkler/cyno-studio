"""A speech-to-text task's state: the transcript Pollo returns instead of a file."""

from collections.abc import Mapping

from web.jsonutil import as_objects, as_str
from web.types import JsonValue

# Final verdicts that are not a transcript
_NO_TEXT = {
    "no_speech": "No speech found in the clip",
    "no_audio": "The clip has no audio track",
    "failed": "Pollo: transcription failed",
}


def transcript_state(transcription: Mapping[str, JsonValue], charged: float | None) -> dict[str, JsonValue]:
    """The task state for a transcription: in progress, completed with the transcript, or failed."""
    status = as_str(transcription.get("status"))
    if status in _NO_TEXT:
        return {"status": "failed", "error": _NO_TEXT[status]}
    if status != "succeed":
        return {"status": "in_progress"}
    cues: list[JsonValue] = [
        {"start_ms": u.get("startMs"), "end_ms": u.get("endMs"), "text": u.get("text")}
        for u in as_objects(transcription.get("utterances"))
    ]
    return {
        "status": "completed",
        "transcript": {"text": as_str(transcription.get("text")) or "", "cues": cues},
        "credits": charged,
    }
