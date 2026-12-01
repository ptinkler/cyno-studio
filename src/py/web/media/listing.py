"""The media list's filters beyond kind / source / origin / search, its order, and the choices its filter menu offers.

Filters: which model made it, when (today / past week / past month / older), and a video's length (short /
medium / long). Orders: date, length, cost or name, either way. Length needs every video's length known, so
a list filtered or sorted by it reads the ones not yet known first (slow once; remembered after).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, TypedDict

from web.media.paths import LibraryEntry

When = Literal["all", "today", "week", "month", "older"]
Length = Literal["all", "short", "medium", "long"]
SortBy = Literal["date", "length", "cost", "name"]

SHORT_MAX_S = 5.5  # "up to 5s" (a 5s clip often reads 5.04s)
MEDIUM_MAX_S = 10.5
WEEK_DAYS = 7
MONTH_DAYS = 30


@dataclass
class ExtraFilter:
    """Filters on who made it, when, and how long it runs."""

    model: str = ""
    when: When = "all"
    length: Length = "all"

    @property
    def active(self) -> bool:
        """Whether any of these narrows the list."""
        return bool(self.model) or self.when != "all" or self.length != "all"


def _created(item: LibraryEntry) -> datetime | None:
    raw = item.get("created_at")
    if not raw:
        return None
    try:
        made = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return made if made.tzinfo else made.astimezone()


def _within(item: LibraryEntry, when: When, now: datetime) -> bool:
    if when == "all":
        return True
    made = _created(item)
    if made is None:
        return when == "older"
    age = now - made
    if when == "today":
        return made.date() == now.date()
    if when == "week":
        return age <= timedelta(days=WEEK_DAYS)
    if when == "month":
        return age <= timedelta(days=MONTH_DAYS)
    return age > timedelta(days=MONTH_DAYS)


def _length_band(seconds: float | None) -> Length:
    if seconds is None:
        return "all"
    if seconds <= SHORT_MAX_S:
        return "short"
    return "medium" if seconds <= MEDIUM_MAX_S else "long"


def passes(item: LibraryEntry, extra: ExtraFilter, now: datetime) -> bool:
    """Whether an item passes the model, date and length filters (a length filter keeps videos only)."""
    if extra.model and item.get("model") != extra.model:
        return False
    if extra.length != "all" and (item.get("kind") != "video" or _length_band(item.get("duration")) != extra.length):
        return False
    return _within(item, extra.when, now)


def _sort_key(by: SortBy) -> Callable[[LibraryEntry], tuple[bool, float | str]]:
    """A key putting items without the value last, whichever way the list runs."""
    if by == "name":
        return lambda i: (False, i.get("name", "").lower())
    if by == "length":
        return lambda i: (i.get("duration") is None, i.get("duration") or 0.0)
    if by == "cost":
        return lambda i: (i.get("cost") is None, i.get("cost") or 0.0)
    return lambda i: (_created(i) is None, _stamp(i))


def _stamp(item: LibraryEntry) -> float:
    made = _created(item)
    return made.timestamp() if made else 0.0


def sort_items(items: list[LibraryEntry], by: SortBy, *, descending: bool) -> list[LibraryEntry]:
    """The items in the asked order; ones without the value (no length, no cost, no date) stay at the end."""
    key = _sort_key(by)
    known = [i for i in items if not key(i)[0]]
    unknown = [i for i in items if key(i)[0]]
    return sorted(known, key=lambda i: key(i)[1], reverse=descending) + unknown


class ChatChoice(TypedDict):
    """A chat the filter menu offers: its id and title."""

    id: str
    title: str


class MediaChoices(TypedDict):
    """What the filter menu can offer, from the whole library: the models used and the chats with media."""

    models: list[str]
    chats: list[ChatChoice]


def choices(items: list[LibraryEntry]) -> MediaChoices:
    """The models and chats present, sorted for a menu."""
    models = sorted({m for i in items if (m := i.get("model"))})
    chats: dict[str, str] = {}
    for i in items:
        cid = i.get("conversation_id")
        if cid and cid not in chats:
            chats[cid] = i.get("conversation_title") or "Untitled"
    return {
        "models": models,
        "chats": [{"id": cid, "title": title} for cid, title in sorted(chats.items(), key=lambda c: c[1].lower())],
    }
