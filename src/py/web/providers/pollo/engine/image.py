"""Image API bodies."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict, cast

from pydantic import with_config

from web.core.config import POLLO_GENERATION_BASE
from web.jsonutil import as_str, as_strings
from web.providers.pollo.engine._shared import Payload, parse_aspect_ratio
from web.providers.pollo.engine.errors import SourceImageRequiredError
from web.providers.tables import load_defaults, load_rows

if TYPE_CHECKING:
    from web.types import JsonValue


@with_config(extra="forbid")  # a table row with an unknown key fails to load
class ImageRow(TypedDict, total=False):
    """One image model's table row: its endpoint plus overrides of the defaults."""

    PROVIDER: str
    MODEL: str
    V1_URL: str
    TOOL: str
    FIXED: dict[str, str]  # fields always sent as they are (Kling Long Image's skill)
    VALID_RATIOS: tuple[str, ...]
    VALID_RESOLUTIONS: tuple[str, ...]
    DEFAULT_RATIO_KEYWORD: str
    HAS_SEED: bool
    ACCEPTS_IMAGES: bool
    MAX_IMAGES: int
    ASPECT_RATIO_WITH_IMAGES: bool
    NEEDS_IMAGES: bool
    QUALITIES: tuple[str, ...]  # Pollo's default first
    MODES: tuple[str, ...]  # Pollo's default first (an upscaler's kind, GPT Image's flare/sunburst)


class ImageCfg(TypedDict):
    """An image model's settings once the defaults are layered under its row."""

    VALID_RATIOS: tuple[str, ...]
    VALID_RESOLUTIONS: tuple[str, ...]
    DEFAULT_RATIO_KEYWORD: str
    HAS_SEED: bool
    ACCEPTS_IMAGES: bool
    MAX_IMAGES: int
    ASPECT_RATIO_WITH_IMAGES: bool
    NEEDS_IMAGES: bool
    QUALITIES: tuple[str, ...]
    MODES: tuple[str, ...]
    PROVIDER: NotRequired[str]
    MODEL: NotRequired[str]
    V1_URL: NotRequired[str]
    TOOL: NotRequired[str]
    FIXED: NotRequired[dict[str, str]]


_TABLE = Path(__file__).parents[1] / "tables" / "image.toml"
_V1_IMAGE_DEFAULTS = load_defaults(_TABLE, ImageRow)
CORE_IMAGE_MODELS = load_rows(_TABLE, ImageRow)
SPEC_ONLY_IMAGE_MODELS = load_rows(_TABLE.with_name("image_spec_only.toml"), ImageRow)

IMAGE_MODELS: dict[str, ImageRow] = {**CORE_IMAGE_MODELS, **SPEC_ONLY_IMAGE_MODELS}


def img_cfg(model_id: str) -> ImageCfg:
    """Return defaults and model-specific settings for an image model."""
    # The defaults supply every key a row leaves out.
    return cast("ImageCfg", {**_V1_IMAGE_DEFAULTS, **IMAGE_MODELS[model_id]})


def image_model_url(model_id: str) -> str:
    """Return the generation endpoint for an image model."""
    c = img_cfg(model_id)
    return c.get("V1_URL") or f"{POLLO_GENERATION_BASE}/{c.get('PROVIDER', '')}/{c.get('MODEL', '')}/image"


def _tool_payload(c: ImageCfg, image_url: str | None, **kw: JsonValue) -> Payload:
    """An image tool: {image} (+ upscale's integer scale from "2x"-style values, + the camera's move)."""
    image = image_url or next(iter(as_strings(kw.get("images"))), None)
    if not image:
        raise SourceImageRequiredError
    attrs: dict[str, JsonValue] = {"image": image}
    if mode := _listed(kw.get("mode"), c["MODES"]):
        attrs["mode"] = mode
    if c.get("TOOL") == "upscale":
        scale = str(kw.get("resolution") or "2x")
        attrs["scale"] = int(scale[:-1]) if scale in c["VALID_RESOLUTIONS"] else 2
    if c.get("TOOL") == "camera":
        attrs.update(_camera_move(kw))
    return {"input": attrs}


# Camera angle's moves and what Pollo takes: azimuth in 30-degree steps, elevation and zoom in a range
_AZIMUTHS = range(0, 360, 30)
_CAMERA_RANGES = {"elevation": (-30, 30), "zoom": (0, 10)}


def _camera_move(kw: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """The picked moves; one left unset (or out of range) is left to Pollo's default."""
    move: dict[str, JsonValue] = {}
    azimuth = kw.get("azimuth")
    if isinstance(azimuth, int) and not isinstance(azimuth, bool) and azimuth in _AZIMUTHS:
        move["azimuth"] = azimuth
    for name, (lo, hi) in _CAMERA_RANGES.items():
        value = kw.get(name)
        if isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi:
            move[name] = value
    return move


def _listed(value: JsonValue, allowed: tuple[str, ...]) -> str | None:
    """`value` when the model lists it; anything else (one picked for another model) is left to Pollo's default."""
    picked = as_str(value)
    return picked if picked in allowed else None


def _source_images(c: ImageCfg, image_url: str | None, kw: dict[str, JsonValue]) -> list[str]:
    """The reference images to send: none for text-only models, capped at the model's maximum."""
    if not c["ACCEPTS_IMAGES"]:
        return []
    images = ([image_url] if image_url else []) + as_strings(kw.get("images"))
    return images[: c["MAX_IMAGES"]] if c["MAX_IMAGES"] else images


def image_payload(model_id: str, *, prompt: str, image_url: str | None, **kw: JsonValue) -> Payload:
    """Build the image API request body."""
    c = img_cfg(model_id)
    if c.get("TOOL"):
        return _tool_payload(c, image_url, **kw)
    aspect_ratio = as_str(kw.get("aspect_ratio")) or parse_aspect_ratio(c["DEFAULT_RATIO_KEYWORD"])
    resolution = as_str(kw.get("resolution"))
    images = _source_images(c, image_url, kw)
    if c["NEEDS_IMAGES"] and not images:
        raise SourceImageRequiredError
    # (value, sent only when) — a value of None is never sent
    candidates: dict[str, tuple[JsonValue, bool]] = {
        "aspectRatio": (aspect_ratio, bool(c["VALID_RATIOS"]) and (not images or c["ASPECT_RATIO_WITH_IMAGES"])),
        "images": (images or None, True),
        "resolution": (resolution if resolution in c["VALID_RESOLUTIONS"] else None, True),
        "seed": (kw.get("seed") if c["HAS_SEED"] else None, True),
        "quality": (_listed(kw.get("quality"), c["QUALITIES"]), True),
        "mode": (_listed(kw.get("mode"), c["MODES"]), True),
    }
    attrs: dict[str, JsonValue] = {"prompt": prompt, **c.get("FIXED", {})}
    attrs.update({k: v for k, (v, allowed) in candidates.items() if v is not None and allowed})
    return {"input": attrs}
