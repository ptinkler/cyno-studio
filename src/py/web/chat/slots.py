"""A response's media slots: one card per kind (image, video, audio), each with every version it has had.

The live version is the card's own fields; the others are in `versions`, and `version_shown` is where the live one
sits among them all (missing = last). Whichever is showing is the real one: what the chat sends as context and
references, pins, downloads. A new generation of a kind the response already has becomes that card's newest
version, never a second card; failed attempts are versions too, and any version can be hidden.
"""

from collections.abc import Mapping

from web.types import JsonValue

# What a card keeps about each version: the result, how it was made (and the chat model's call that asked for it,
# with the result that call got back), whether it failed, and whether the user hid it
VERSION_FIELDS = (
    "file",
    "prompt",
    "model",
    "cost",
    "credits",
    "params",
    "request",
    "response",
    "status",
    "error",
    "moderated",
    "call",
    "call_result",
    "hidden",
    "prompt_version",
)


def as_version(item: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """What a card keeps about one of its versions."""
    return {k: item[k] for k in VERSION_FIELDS if item.get(k) is not None}


def all_versions(item: Mapping[str, JsonValue]) -> tuple[list[dict[str, JsonValue]], int]:
    """Every version the card has had, in order, and which is live (a live one still pending is left out)."""
    raw = item.get("versions")
    versions = [v for v in (raw if isinstance(raw, list) else []) if isinstance(v, dict)]
    shown = item.get("version_shown")
    at = (
        shown
        if isinstance(shown, int) and not isinstance(shown, bool) and 0 <= shown <= len(versions)
        else len(versions)
    )
    finished = item.get("file") or item.get("status") == "error"
    live = [as_version(item)] if finished else []
    return [*versions[:at], *live, *versions[at:]], at


def spent(item: Mapping[str, JsonValue]) -> list[JsonValue]:
    """Failed-attempt charges kept from older records (failures aren't billed, so nothing new is added)."""
    raw = item.get("spent")
    return list(raw) if isinstance(raw, list) else []


def into_slot(card: Mapping[str, JsonValue], fresh: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """`fresh` as the newest version of `card`: its id, with everything the card had before kept as versions."""
    versions, _ = all_versions(card)
    return {
        **fresh,
        "id": card["id"],
        "versions": list[JsonValue](versions),
        "version_shown": len(versions),
        "spent": spent(card),
        "favourite": card.get("favourite"),
    }


def slot_of(media: list[dict[str, JsonValue]], kind: JsonValue) -> int | None:
    """Where the response's card of this kind is (None: it has none yet)."""
    return next((i for i, m in enumerate(media) if m.get("kind") == kind and m.get("source") == "generated"), None)


def with_hidden(item: Mapping[str, JsonValue], index: int, *, hidden: bool) -> dict[str, JsonValue] | None:
    """The fields that hide (or show again) version `index`, counted as `all_versions` counts; None: no such one."""
    every, at = all_versions(item)
    if not 0 <= index < len(every):
        return None
    raw = _raw_versions(item)
    live_counted = len(every) > len(raw)
    if live_counted and index == at:
        return {"hidden": hidden or None}  # the live one
    j = index - 1 if live_counted and index > at else index
    raw[j] = {**raw[j], "hidden": hidden or None}
    return {"versions": list[JsonValue](raw)}


def _raw_versions(item: Mapping[str, JsonValue]) -> list[dict[str, JsonValue]]:
    raw = item.get("versions")
    return [dict(v) for v in (raw if isinstance(raw, list) else []) if isinstance(v, dict)]
