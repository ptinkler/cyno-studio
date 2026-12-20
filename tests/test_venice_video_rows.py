"""Tests for the Venice video model rows (tables/video/*.toml) and the script that prints new ones."""

import tomllib

from pydantic import TypeAdapter

from scripts import venice_video_rows as video_rows
from web.providers.venice.catalogue import FAMILY_LABELS, video_entry
from web.providers.venice.video_models import VIDEO_MODELS
from web.providers.venice.video_spec import Variant, VideoModel
from web.types import JsonValue


def test_every_entry_has_its_own_id() -> None:
    """Test that no two rows share a picker id or a Venice model id."""
    entry_ids = [row.id for row in VIDEO_MODELS]
    model_ids = [v.id for row in VIDEO_MODELS for v in (row.text, row.image) if v]
    assert len(entry_ids) == len(set(entry_ids))
    assert len(model_ids) == len(set(model_ids))


def test_every_row_says_what_its_family_needs() -> None:
    """Test that reference rows carry limits, source-video rows carry inputs, and the rest carry neither."""
    for row in VIDEO_MODELS:
        assert row.family == "standard" or row.family in FAMILY_LABELS, row.id
        assert (row.refs is not None) == (row.family == "reference"), row.id
        assert (row.source is not None) == (row.family == "video"), row.id
        if row.refs:
            assert row.refs.image > 0, row.id
        if row.family != "standard":
            assert row.text is None, row.id


def test_every_row_builds_an_entry() -> None:
    """Test that each row becomes a picker entry with its settings."""
    for row in VIDEO_MODELS:
        entry = video_entry(row)
        assert entry.public["id"] == f"venice/{row.id}"
        assert entry.text or entry.image


def test_only_models_whose_naming_venice_documents_get_the_picker() -> None:
    """Test that prompt naming is set only on the reference rows Venice's docs cover."""
    named = {row.id for row in VIDEO_MODELS if row.refs and row.refs.names}
    assert named == {
        *(f"seedance-2-{v}-reference-to-video-basic" for v in ("0", "0-fast", "0-mini", "5", "5-flash", "6")),
        *(f"wan-3-0{v}-reference-to-video" for v in ("", "-prime", "-pro", "-prime-pro")),
        "grok-imagine-reference-to-video-private",
        "grok-imagine-1-5-reference-to-video-private",
    }


def _listed(model_id: str, model_type: str) -> dict[str, JsonValue]:
    constraints: dict[str, JsonValue] = {
        "model_type": model_type,
        "durations": ["5s", "10s"],
        "resolutions": ["720p"],
        "aspect_ratios": ["16:9"] if model_type == "text-to-video" else [],
        "audio": True,
    }
    return {"id": model_id, "created": 1790000000, "model_spec": {"name": "Pair 1", "constraints": constraints}}


def test_a_printed_row_is_a_valid_table_entry() -> None:
    """Test that the row printer's TOML loads as a VideoModel, a text→video model paired with its image twin."""
    pair = [_listed("pair-1-text-to-video", "text-to-video"), _listed("pair-1-image-to-video", "image-to-video")]
    printed = tomllib.loads(video_rows.row(pair))
    (model,) = TypeAdapter(list[VideoModel]).validate_python(printed["models"])
    assert model == VideoModel(
        "Pair 1",
        "standard",
        text=Variant("pair-1-text-to-video", ("5s", "10s"), ("720p",), ("16:9",), audio=True),
        image=Variant("pair-1-image-to-video", ("5s", "10s"), ("720p",), (), audio=True),
        privacy="private",
        created=1790000000,
    )
