"""Unified model registry + runtime generator.

One ModelSpec per model: the data (VALID_* for the catalogue/validation, the
endpoint, the family) and a factory for the runtime object. One PolloGenerator
resolves inputs, builds the payload via the family functions, and submits or
prices the request.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx2

from web.core.cloudflare import is_cloudflare_block
from web.core.config import POLLO_API_TIMEOUT
from web.jsonutil import as_str
from web.providers.pollo.engine.audio import AUDIO_MODELS, audio_model_url, audio_payload
from web.providers.pollo.engine.audio import cfg as audio_cfg
from web.providers.pollo.engine.errors import (
    ApiTimeoutError,
    ApiUnreachableError,
    CloudflareBlockedError,
    NoEndpointError,
    UnsupportedAudioModelError,
    UnsupportedImageModelError,
    UnsupportedVideoModelError,
)
from web.providers.pollo.engine.image import IMAGE_MODELS, image_model_url, image_payload, img_cfg
from web.providers.pollo.engine.video import VIDEO_MODELS, cfg, video_model_url, video_payload

if TYPE_CHECKING:
    from web.providers.pollo.engine._shared import Payload
    from web.types import JsonValue

# A video row's builder name -> the family a ModelSpec carries. They differ only
# for the catch-all builder, whose family is the plain "video".
_FAMILY = {"generic": "video"}
# families that work on a source video and take no source image
_VIDEO_ONLY_FAMILIES = ("extend", "edit", "upscale", "bgremove", "subtitle", "reframe", "interpolate", "restyle")


@dataclass
class ModelSpec:
    """Static model data and a factory for its runtime generator.

    The catalogue and validation read the ``VALID_*``, ``ACCEPTS_IMAGES`` and
    ``MAX_IMAGES`` fields; payload builders use the endpoint and family.
    """

    model_id: str
    kind: str  # "video" | "image" | "audio"
    family: str  # "image", "audio", or a video builder's family ("video", "kling", "extend"…)
    model_url: str
    VALID_RATIOS: tuple[str, ...] = ()
    VALID_LENGTHS: tuple[int, ...] = ()
    VALID_RESOLUTIONS: tuple[str, ...] = ()
    ACCEPTS_IMAGES: bool = True
    MAX_IMAGES: int = 0
    TEXT_TO_VIDEO: bool = True  # False: a prompt alone isn't enough (image or references needed)
    IMAGE_TAIL: bool = False  # takes a last frame
    RATIO_FROM_IMAGE: bool = False  # animating a picture takes no ratio: the video has the picture's shape
    SEED: bool = False
    QUALITIES: tuple[str, ...] = ()  # an image model's quality picks (Pollo's default first)
    MODES: tuple[str, ...] = ()  # an image model's mode picks (Pollo's default first)

    def __call__(self, **kwargs: JsonValue) -> PolloGenerator:
        """Create a runtime generator for this model."""
        return PolloGenerator(self, **kwargs)


def _build_payload(spec: ModelSpec, prompt: str, image_url: str | None, **kw: JsonValue) -> Payload:
    if spec.kind == "audio":
        return audio_payload(spec.model_id, prompt=prompt, **kw)
    build = image_payload if spec.kind == "image" else video_payload
    return build(spec.model_id, prompt=prompt, image_url=image_url, **kw)


class PolloGenerator:
    """Generate one runtime Pollo request.

    Resolves inputs, builds the payload with the engine's family functions, and
    submits or estimates the request.
    """

    def __init__(self, spec: ModelSpec, **kwargs: JsonValue) -> None:
        """Bind this generator to one model's spec and the call's parameters."""
        self.spec = spec
        self.model_url = spec.model_url
        self.api_key = as_str(kwargs.get("api_key"))
        self.prompt = as_str(kwargs.get("prompt")) or ""
        self.image_url = as_str(kwargs.get("image_url"))
        if spec.kind == "audio" or spec.family in _VIDEO_ONLY_FAMILIES:
            self.image_url = None  # audio, or works on a source video: never a source image
        if spec.family in (
            "motion",
            "upscale",
            "bgremove",
            "subtitle",
            "faceswap",
            "reframe",
            "interpolate",
            "restyle",
        ):
            self.prompt = self.prompt or " "  # ignored by these; the API wants it non-empty
        # what the family builders take (resolved prompt/image_url pass explicitly)
        self._kwargs = {k: v for k, v in kwargs.items() if k not in ("api_key", "project", "prompt", "image_url")}
        self._payload: Payload | None = None
        self.payload_attrs: dict[str, JsonValue] = {}

    def get_payload(self) -> Payload:
        """Build and cache the request body for this generation."""
        if self._payload is None:
            self._payload = _build_payload(self.spec, self.prompt, self.image_url, **self._kwargs)
        self.payload_attrs = self._payload["input"]
        return self._payload

    @property
    def estimate_url(self) -> str | None:
        """The endpoint's free price-check twin (see web/providers/pollo/estimate.py)."""
        return f"{self.model_url}/estimate" if self.model_url else None

    def send_request(self) -> httpx2.Response:
        """Submit the built request to Pollo and return its HTTP response."""
        if not self.model_url:
            raise NoEndpointError(self.spec.model_id)
        payload = self.get_payload()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["x-api-key"] = self.api_key
        try:
            resp = httpx2.request(
                "POST", self.model_url, content=json.dumps(payload), headers=headers, timeout=POLLO_API_TIMEOUT
            )
        except httpx2.ConnectError as e:
            raise ApiUnreachableError(self.model_url, e) from e
        except httpx2.TimeoutException as e:
            raise ApiTimeoutError(self.model_url, e) from e
        if is_cloudflare_block(resp):
            raise CloudflareBlockedError(resp.status_code)
        return resp


# Registries (model_id -> ModelSpec), one per kind.
def _video_spec(model_id: str) -> ModelSpec:
    c = cfg(model_id)
    return ModelSpec(
        model_id,
        "video",
        _FAMILY.get(c["builder"], c["builder"]),
        video_model_url(model_id),
        VALID_RATIOS=tuple(c["VALID_RATIOS"]),
        VALID_LENGTHS=tuple(c["VALID_LENGTHS"]),
        VALID_RESOLUTIONS=tuple(c["VALID_RESOLUTIONS"]),
        TEXT_TO_VIDEO=c["TEXT_TO_VIDEO"],
        MAX_IMAGES=c["MAX_IMAGES"],
        IMAGE_TAIL=c["HAS_IMAGE_TAIL"],
        RATIO_FROM_IMAGE=bool(c["VALID_RATIOS"]) and not (c["HAS_ASPECT_RATIO_ON_IMAGE"] or c["IMAGE_AS_REF"]),
        SEED=c["HAS_SEED"] or c["REF_HAS_SEED"],
    )


def _image_spec(model_id: str) -> ModelSpec:
    c = img_cfg(model_id)
    return ModelSpec(
        model_id,
        "image",
        "image",
        image_model_url(model_id),
        VALID_RATIOS=tuple(c["VALID_RATIOS"]),
        VALID_RESOLUTIONS=tuple(c["VALID_RESOLUTIONS"]),
        ACCEPTS_IMAGES=c["ACCEPTS_IMAGES"],
        MAX_IMAGES=c["MAX_IMAGES"],
        SEED=c["HAS_SEED"],
        QUALITIES=tuple(c["QUALITIES"]),
        MODES=tuple(c["MODES"]),
    )


VIDEO_GENERATORS: dict[str, ModelSpec] = {_mid: _video_spec(_mid) for _mid in VIDEO_MODELS}
IMAGE_GENERATORS: dict[str, ModelSpec] = {_mid: _image_spec(_mid) for _mid in IMAGE_MODELS}
AUDIO_GENERATORS: dict[str, ModelSpec] = {
    _mid: ModelSpec(_mid, "audio", audio_cfg(_mid)["builder"], audio_model_url(_mid)) for _mid in AUDIO_MODELS
}


def audio_generator(model_id: str, **kwargs: JsonValue) -> PolloGenerator:
    """Create a generator for a supported audio model."""
    try:
        return AUDIO_GENERATORS[model_id](**kwargs)
    except KeyError:
        raise UnsupportedAudioModelError(model_id, AUDIO_GENERATORS) from None


def video_generator(model_id: str, **kwargs: JsonValue) -> PolloGenerator:
    """Create a generator for a supported video model."""
    try:
        return VIDEO_GENERATORS[model_id](**kwargs)
    except KeyError:
        raise UnsupportedVideoModelError(model_id, VIDEO_GENERATORS) from None


def image_generator(model_id: str, **kwargs: JsonValue) -> PolloGenerator:
    """Create a generator for a supported image model."""
    try:
        return IMAGE_GENERATORS[model_id](**kwargs)
    except KeyError:
        raise UnsupportedImageModelError(model_id, IMAGE_GENERATORS) from None
