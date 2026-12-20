"""Pollo's video models: the config row for each, and the endpoint a model is posted to."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, cast

from web.core.config import POLLO_GENERATION_BASE
from web.providers.pollo.engine.video.types import VideoRow
from web.providers.tables import load_defaults, load_rows

if TYPE_CHECKING:
    from web.providers.pollo.engine.video.types import VideoCfg

_TABLE = Path(__file__).parents[2] / "tables" / "video.toml"
_V1_VIDEO_DEFAULTS = load_defaults(_TABLE, VideoRow)
_KLING_BASE = load_defaults(_TABLE, VideoRow, "kling")
CORE_VIDEO_MODELS = load_rows(_TABLE, VideoRow)
SPEC_ONLY_VIDEO_MODELS = load_rows(_TABLE.with_name("video_spec_only.toml"), VideoRow)


VIDEO_MODELS: dict[str, VideoRow] = {**CORE_VIDEO_MODELS, **SPEC_ONLY_VIDEO_MODELS}


def cfg(model_id: str) -> VideoCfg:
    """Return default and model-specific settings for a video model."""
    return resolve(VIDEO_MODELS[model_id])


def resolve(row: VideoRow) -> VideoCfg:
    """A row with the defaults layered under it."""
    base = {**_V1_VIDEO_DEFAULTS}
    if row.get("builder") == "kling":
        base.update(_KLING_BASE)
    # The defaults supply every key a row leaves out.
    return cast("VideoCfg", {**base, **row})


def video_model_url(model_id: str) -> str:
    """Return the generation endpoint for a video model."""
    c = cfg(model_id)
    if v1_url := c.get("V1_URL"):
        return v1_url
    return f"{POLLO_GENERATION_BASE}/{c.get('PROVIDER', '')}/{c.get('MODEL', '')}/{c['endpoint']}"
