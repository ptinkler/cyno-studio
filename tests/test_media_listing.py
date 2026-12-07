"""The media list's model / date / length filters, its orders, and the choices its filter menu offers."""

from datetime import datetime, timedelta
from typing import cast

from web.media.listing import ExtraFilter, Length, When, choices, kind_counts, passes, sort_items
from web.media.paths import LibraryEntry
from web.media.sizes import Shape, shape_of

NOW = datetime(2026, 12, 1, 12, 0).astimezone()


def _item(name: str, **extra: object) -> LibraryEntry:
    base: dict[str, object] = {
        "id": f"lib:{name}",
        "kind": "image",
        "source": "generated",
        "origin": "chat",
        "name": name,
        "url": "",
        "thumb_url": "",
        "created_at": NOW.isoformat(),
        "duration": None,
    }
    base.update(extra)
    return cast("LibraryEntry", base)


def _ago(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat()


def test_model_filter_keeps_that_models_items() -> None:
    """Test that a model filter keeps only what that model made."""
    a = _item("a", model="venice/chroma")
    b = _item("b", model="pollo/veo")
    assert [i["name"] for i in (a, b) if passes(i, ExtraFilter(model="venice/chroma"), NOW, {})] == ["a"]


def test_date_filter_bands() -> None:
    """Test that today / past week / past month / older pick the right ages."""
    today, days3, days20, days90 = (_item(n, created_at=_ago(d)) for n, d in (("t", 0), ("w", 3), ("m", 20), ("o", 90)))
    items = [today, days3, days20, days90]

    def kept(when: When) -> list[str]:
        return [i["name"] for i in items if passes(i, ExtraFilter(when=when), NOW, {})]

    assert kept("today") == ["t"]
    assert kept("week") == ["t", "w"]
    assert kept("month") == ["t", "w", "m"]
    assert kept("older") == ["o"]


def test_length_filter_keeps_videos_of_that_length() -> None:
    """Test that each length band keeps the videos in it (up to 5s, 6-10s, 11-20s, 21-30s, past 30s), never pictures."""
    clips = [
        _item(n, kind="video", duration=d)
        for n, d in (("s", 5.04), ("m", 8), ("l", 15), ("r", 20.04), ("x", 25), ("xx", 30.04), ("xxx", 45))
    ]
    picture = _item("p")

    def kept(length: Length) -> list[str]:
        return [i["name"] for i in [*clips, picture] if passes(i, ExtraFilter(length=length), NOW, {})]

    assert kept("short") == ["s"]
    assert kept("medium") == ["m"]
    assert kept("long") == ["l", "r"]
    assert kept("longer") == ["x", "xx"]
    assert kept("longest") == ["xxx"]


def test_sorting_either_way_with_unknowns_last() -> None:
    """Test that length and cost sort both ways, keeping items without the value at the end."""
    items = [
        _item("short", kind="video", duration=4, cost=0.3),
        _item("none"),
        _item("long", kind="video", duration=12, cost=0.1),
    ]
    assert [i["name"] for i in sort_items(items, "length", descending=True)] == ["long", "short", "none"]
    assert [i["name"] for i in sort_items(items, "length", descending=False)] == ["short", "long", "none"]
    assert [i["name"] for i in sort_items(items, "cost", descending=False)] == ["long", "short", "none"]
    assert [i["name"] for i in sort_items(items, "name", descending=False)] == ["long", "none", "short"]


def test_choices_list_models_and_chats_once_each() -> None:
    """The filter menu offers each model once, A-Z, and each chat once, the one with the newest media first."""
    items = [
        _item("a", model="venice/z", conversation_id="c2", conversation_title="Zebra", created_at="2026-01-01"),
        _item("b", model="pollo/a", conversation_id="c1", conversation_title="Apple", created_at="2026-02-01"),
        _item("c", model="venice/z", conversation_id="c2", conversation_title="Zebra", created_at="2026-03-01"),
    ]
    got = choices(items)
    assert got["models"] == ["pollo/a", "venice/z"]
    assert got["chats"] == [{"id": "c2", "title": "Zebra"}, {"id": "c1", "title": "Apple"}]


def test_provider_and_cost_filters() -> None:
    """Test that provider comes from the model id and cost falls into bands (no cost counts as free)."""
    items = [
        _item("v", model="venice/chroma", cost=0.01),
        _item("o", model="google/gemini", cost=0.2),
        _item("p", model="pollo/veo", cost=1.5),
        _item("u", source="upload"),
    ]

    def kept(extra: ExtraFilter) -> list[str]:
        return [i["name"] for i in items if passes(i, extra, NOW, {})]

    assert kept(ExtraFilter(provider="openrouter")) == ["o"]
    assert kept(ExtraFilter(provider="pollo")) == ["p"]
    assert kept(ExtraFilter(cost="free")) == ["u"]
    assert kept(ExtraFilter(cost="low")) == ["v"]
    assert kept(ExtraFilter(cost="mid")) == ["o"]
    assert kept(ExtraFilter(cost="high")) == ["p"]


def test_shape_filter_uses_the_given_shapes() -> None:
    """Test that a shape filter keeps the items of that shape (and drops ones whose size couldn't be read)."""
    items = [_item("a"), _item("b"), _item("c")]
    shapes: dict[str, Shape] = {"lib:a": "portrait", "lib:b": "landscape"}
    assert [i["name"] for i in items if passes(i, ExtraFilter(shape="portrait"), NOW, shapes)] == ["a"]


def test_shape_of_sizes() -> None:
    """Test that near-square sizes count as square."""
    assert shape_of(1024, 1024) == "square"
    assert shape_of(1024, 1000) == "square"
    assert shape_of(1280, 720) == "landscape"
    assert shape_of(720, 1280) == "portrait"


def test_kind_counts() -> None:
    """Test that the tabs count pictures and videos."""
    items = [_item("a"), _item("b", kind="video"), _item("c"), _item("d", kind="audio")]
    assert kind_counts(items) == {"image": 2, "video": 1, "audio": 1}


def test_favourites_filter_keeps_starred() -> None:
    """Test that favourites-only keeps the starred items."""
    items = [_item("a", favourite=True), _item("b", favourite=False), _item("c")]
    assert [i["name"] for i in items if passes(i, ExtraFilter(favourites=True), NOW, {})] == ["a"]
