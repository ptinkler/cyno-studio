"""The image half of the model audit: quality, mode and seed against a documented request."""

import pytest

from scripts import audit_pollo_images
from web.providers.pollo.engine import image_model_url
from web.types import JsonValue

pytestmark = pytest.mark.no_tenant

QUALITY: JsonValue = {"type": "string", "enum": ["low", "medium", "high", "xhigh", "max"], "default": "low"}
MODE: JsonValue = {"type": "string", "enum": ["flare", "sunburst"], "default": "flare"}


def _spec(*shapes: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """A spec documenting GPT Image 2.6 with these request shapes."""
    path = "/v1/generation/" + image_model_url("gptimage26").split("/v1/generation/", 1)[-1]
    branches: list[JsonValue] = [{"properties": shape} for shape in shapes]
    body: JsonValue = {"properties": {"input": {"oneOf": branches}}}
    op: JsonValue = {"requestBody": {"content": {"application/json": {"schema": body}}}}
    return {"paths": {path: {"post": op}}}


def test_a_row_that_matches_its_docs_is_clean() -> None:
    """GPT Image 2.6's row lists the documented quality and mode picks, default first, and sends no seed."""
    spec = _spec({"prompt": {}, "quality": QUALITY, "mode": MODE}, {"prompt": {}, "images": {}, "quality": QUALITY})
    assert audit_pollo_images.mismatches(spec) == {}


def test_new_picks_another_default_and_a_seed_are_reported() -> None:
    """A pick the row lacks, a different default and an undeclared seed each show up."""
    quality: JsonValue = {"enum": ["low", "medium", "high", "xhigh", "max", "ultra"], "default": "low"}
    mode: JsonValue = {"enum": ["flare", "sunburst"], "default": "sunburst"}
    spec = _spec({"prompt": {}, "quality": quality, "mode": mode, "seed": {"type": "integer"}})
    assert audit_pollo_images.mismatches(spec) == {
        "gptimage26": [
            (
                "quality: docs ['low', 'medium', 'high', 'xhigh', 'max', 'ultra'], "
                "we ['low', 'medium', 'high', 'xhigh', 'max']"
            ),
            "mode: docs ['sunburst', 'flare'], we ['flare', 'sunburst']",
            "seed: docs take it, we don't",
        ]
    }


def test_an_undocumented_row_is_left_alone() -> None:
    """Rows whose endpoint the spec doesn't document aren't judged here (the video table lists those)."""
    assert audit_pollo_images.mismatches({"paths": {}}) == {}
