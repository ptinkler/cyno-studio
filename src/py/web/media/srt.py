"""Timed transcript cues as an .srt subtitle file."""

from collections.abc import Mapping, Sequence

from web.types import JsonValue

_MS_PER_HOUR, _MS_PER_MINUTE, _MS_PER_SECOND = 3_600_000, 60_000, 1000


def _stamp(ms: int) -> str:
    """Milliseconds as an SRT time: 00:01:02,345."""
    hours, rest = divmod(max(ms, 0), _MS_PER_HOUR)
    minutes, rest = divmod(rest, _MS_PER_MINUTE)
    seconds, millis = divmod(rest, _MS_PER_SECOND)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _ms(value: JsonValue) -> int:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0


def to_srt(cues: Sequence[Mapping[str, JsonValue]], text: str) -> str:
    """Number each cue with its times; with no cues, the whole text is one cue from the start."""
    rows = [(_ms(c.get("start_ms")), _ms(c.get("end_ms")), str(c.get("text") or "").strip()) for c in cues]
    rows = [r for r in rows if r[2]] or ([(0, 0, text.strip())] if text.strip() else [])
    return "".join(
        f"{n}\n{_stamp(start)} --> {_stamp(end)}\n{line}\n\n" for n, (start, end, line) in enumerate(rows, 1)
    )
