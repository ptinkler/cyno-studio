"""The image half of the model audit: each image row's quality and mode picks and seed flag against the docs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from scripts import pollo_spec
from web.jsonutil import as_object, as_str
from web.providers.pollo.engine import IMAGE_MODELS, image_model_url
from web.providers.pollo.engine.image import img_cfg

if TYPE_CHECKING:
    from scripts.pollo_spec import Spec

_V1 = "/v1/generation/"


def _picks(spec: Spec, shapes: list[Spec], field: str) -> list[str]:
    """A field's choices across the request shapes, the first shape's default first (empty: no such field)."""
    found: list[str] = []
    default: str | None = None
    for shape in shapes:
        prop = pollo_spec.resolve(spec, as_object(as_object(shape.get("properties")).get(field)))
        default = default or as_str(prop.get("default"))
        found += [v for v in pollo_spec.enum(shape, field) or [] if v not in found]
    return sorted(found, key=lambda v: v != default)


def model_mismatches(spec: Spec, key: str, op: Spec) -> list[str]:
    """Where one image row's QUALITIES, MODES and HAS_SEED disagree with its documented request."""
    c = img_cfg(key)
    shapes = pollo_spec.branches(spec, pollo_spec.input_schema(spec, op))
    msgs: list[str] = []
    for field, ours in (("quality", list(c["QUALITIES"])), ("mode", list(c["MODES"]))):
        docs = _picks(spec, shapes, field)
        if ours != docs:
            msgs.append(f"{field}: docs {docs or '-'}, we {ours or '-'}")
    documented_seed = any("seed" in as_object(s.get("properties")) for s in shapes)
    if documented_seed != c["HAS_SEED"]:
        msgs.append(f"seed: docs {'take' if documented_seed else 'lack'} it, we {'send' if c['HAS_SEED'] else "don't"}")
    return msgs


def mismatches(spec: Spec) -> dict[str, list[str]]:
    """{image row: its mismatches} for every documented image row that disagrees with the docs."""
    paths = as_object(spec.get("paths"))
    out: dict[str, list[str]] = {}
    for key in IMAGE_MODELS:
        path = _V1 + image_model_url(key).split(_V1, 1)[-1]
        op = as_object(as_object(paths.get(path)).get("post"))
        if op and (msgs := model_mismatches(spec, key, op)):
            out[key] = msgs
    return out
