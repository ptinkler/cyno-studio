"""A response's media slots: one card per kind (image, video, audio), each with every version it has had.

The live version is the card's own fields; the others are in `versions`, and `version_shown` is where the live one
sits among them all (missing = last). Whichever is showing is the real one: what the chat sends as context and
references, pins, downloads. A new generation of a kind the response already has becomes that card's newest
version, never a second card; failed attempts are versions too, and any version can be hidden.
"""

from typing import cast

from web.core.metadata import MediaFields, MediaItem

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


def as_version(item: MediaFields) -> MediaFields:
    """What a card keeps about one of its versions."""
    return cast("MediaFields", {k: v for k, v in item.items() if k in VERSION_FIELDS and v is not None})


def as_live(version: MediaFields) -> MediaFields:
    """A version's fields as the card's own: every one of VERSION_FIELDS, unset ones cleared."""
    return cast("MediaFields", {k: version.get(k) for k in VERSION_FIELDS})


def all_versions(item: MediaFields) -> tuple[list[MediaFields], int]:
    """Every version the card has had, in order, and which is live (a live one still pending is left out)."""
    versions = item.get("versions") or []
    shown = item.get("version_shown")
    at = shown if shown is not None and 0 <= shown <= len(versions) else len(versions)
    finished = item.get("file") or item.get("status") == "error"
    live = [as_version(item)] if finished else []
    return [*versions[:at], *live, *versions[at:]], at


def into_slot(card: MediaItem, fresh: MediaFields) -> MediaItem:
    """`fresh` as the newest version of `card`: its id, with everything the card had before kept as versions."""
    versions, _ = all_versions(card)
    return {
        **fresh,
        "id": card["id"],
        "versions": versions,
        "version_shown": len(versions),
        "favourite": card.get("favourite"),
    }


def showing(item: MediaFields, index: int) -> MediaFields | None:
    """The fields that make version `index` the live one, counted as `all_versions` counts; None: no such one."""
    versions, _ = all_versions(item)
    if not 0 <= index < len(versions):
        return None
    chosen = versions.pop(index)
    return {
        **as_live(chosen),
        "moderated": bool(chosen.get("moderated")),
        "versions": versions,
        "version_shown": index,
        "tries_from": None,  # the user picked, so the tries are no longer side by side
    }


def slot_of(media: list[MediaItem], kind: str | None) -> int | None:
    """Where the response's card of this kind is (None: it has none yet)."""
    return next((i for i, m in enumerate(media) if m.get("kind") == kind and m.get("source") == "generated"), None)


def with_hidden(item: MediaFields, index: int, *, hidden: bool) -> MediaFields | None:
    """The fields that hide (or show again) version `index`, counted as `all_versions` counts; None: no such one."""
    every, at = all_versions(item)
    if not 0 <= index < len(every):
        return None
    raw = list(item.get("versions") or [])
    live_counted = len(every) > len(raw)
    if live_counted and index == at:
        return {"hidden": hidden or None}  # the live one
    j = index - 1 if live_counted and index > at else index
    raw[j] = {**raw[j], "hidden": hidden or None}
    return {"versions": raw}
