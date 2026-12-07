"""The media list's filters beyond kind / source / origin / search, its order, and the choices its filter menu offers.

Filters: which model and provider made it, what it cost, when (today / past week / past month / older), its
shape (portrait / square / landscape, from web.media.sizes) and a video's length (short / medium / long).
Orders: date, length, cost or name, either way. Length (and shape) need every file's value known, so a list
filtered or sorted by them reads the ones not yet known first (slow once; remembered after).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, TypedDict

from web.media.paths import LibraryEntry
from web.media.sizes import Shape

When = Literal["all", "today", "week", "month", "older"]
Length = Literal["all", "short", "medium", "long", "longer", "longest"]
SortBy = Literal["date", "length", "cost", "name"]
Provider = Literal["all", "venice", "openrouter", "pollo"]
Cost = Literal["all", "free", "low", "mid", "high"]

# Each band ends a half second late: a 5s clip often reads 5.04s
SHORT_MAX_S = 5.5  # up to 5s
MEDIUM_MAX_S = 10.5  # 6-10s
LONG_MAX_S = 20.5  # 11-20s
LONGER_MAX_S = 30.5  # 21-30s; past it is "longest"
WEEK_DAYS = 7
MONTH_DAYS = 30
LOW_MAX_USD = 0.05
MID_MAX_USD = 0.5


@dataclass
class ExtraFilter:
    """Filters on who made it, when, and how long it runs."""

    model: str = ""
    provider: Provider = "all"
    cost: Cost = "all"
    when: When = "all"
    shape: Literal["all", "portrait", "square", "landscape"] = "all"
    length: Length = "all"
    favourites: bool = False  # only what's starred

    @property
    def active(self) -> bool:
        """Whether any of these narrows the list."""
        bands = (self.provider, self.cost, self.when, self.shape, self.length)
        return bool(self.model) or self.favourites or any(b != "all" for b in bands)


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
    if seconds <= MEDIUM_MAX_S:
        return "medium"
    if seconds <= LONG_MAX_S:
        return "long"
    return "longer" if seconds <= LONGER_MAX_S else "longest"


def provider_of(model: str | None) -> Provider | None:
    """The provider a model id belongs to (its prefix; OpenRouter's have the maker's), None without a model."""
    if not model:
        return None
    prefix = model.split("/", 1)[0]
    return "venice" if prefix == "venice" else "pollo" if prefix == "pollo" else "openrouter"


def _cost_band(cost: float | None) -> Cost:
    """Free (or not recorded: uploads), under 5¢, up to 50¢, or more."""
    if not cost or cost <= 0:
        return "free"
    if cost < LOW_MAX_USD:
        return "low"
    return "mid" if cost <= MID_MAX_USD else "high"


def _who_and_what(item: LibraryEntry, extra: ExtraFilter) -> bool:
    """The favourites, model, provider and cost filters."""
    if extra.favourites and not item.get("favourite"):
        return False
    if extra.model and item.get("model") != extra.model:
        return False
    if extra.provider != "all" and provider_of(item.get("model")) != extra.provider:
        return False
    return extra.cost == "all" or _cost_band(item.get("cost")) == extra.cost


def passes(item: LibraryEntry, extra: ExtraFilter, now: datetime, shapes: dict[str, Shape]) -> bool:
    """Whether an item passes these filters (`shapes`: each item's shape, when filtering by it)."""
    if not _who_and_what(item, extra):
        return False
    if extra.shape != "all" and shapes.get(item["id"]) != extra.shape:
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


class KindCounts(TypedDict):
    """How many pictures, videos and sounds the library holds (the tabs' counts)."""

    image: int
    video: int
    audio: int


def kind_counts(items: list[LibraryEntry]) -> KindCounts:
    """Pictures, videos and sounds in these items."""
    return {
        "image": sum(1 for i in items if i.get("kind") == "image"),
        "video": sum(1 for i in items if i.get("kind") == "video"),
        "audio": sum(1 for i in items if i.get("kind") == "audio"),
    }


def choices(items: list[LibraryEntry]) -> MediaChoices:
    """The models present, A-Z, and the chats, the one with the newest media first."""
    models = sorted({m for i in items if (m := i.get("model"))})
    chats: dict[str, str] = {}
    newest: dict[str, str] = {}
    for i in items:
        cid = i.get("conversation_id")
        if not cid:
            continue
        chats.setdefault(cid, i.get("conversation_title") or "Untitled")
        newest[cid] = max(newest.get(cid, ""), i.get("created_at") or "")
    order = sorted(chats, key=lambda cid: newest[cid], reverse=True)
    return {"models": models, "chats": [{"id": cid, "title": chats[cid]} for cid in order]}
