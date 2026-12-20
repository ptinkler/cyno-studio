#!/usr/bin/env python3
"""Audit our Pollo model catalogue against the docs and against a live key.

Two independent signals decide what to list and how to configure each model —
neither is enough alone, as our Seedance models prove (they work but aren't in
the public spec):

  1. DOCUMENTED?  Pollo's OpenAPI spec (docs.pollo.ai/openapi.json) is the
     source of truth for a model's FEATURES — whether it has a reference-to-
     video branch, the refs cap, allowed ref types, durations, resolutions,
     ratios. This script extracts those and diffs them against our registry
     (VIDEO_MODELS in src/py/web/providers/pollo/engine/video/ + MODEL_INFO in pollo/models*.py)
     so you never hand-find a model's feature set again.

  2. ENABLED ON YOUR KEY?  (--key / POLLO_API_KEY) The probe
     (scripts/probe_pollo_models.py) submits each model for real on an account
     holding 0 credits, so nothing is charged, and says which answer for your
     key. This is the real show/hide signal: show = enabled, hide = 403/404,
     regardless of whether the model is documented. It refuses to run while the
     account holds credits.

Usage:
    # Feature diff only (fetches the ~10 MB spec, or pass a saved copy):
    PYTHONPATH=src/py python -m scripts.audit_pollo_models
    PYTHONPATH=src/py python -m scripts.audit_pollo_models --spec /path/to/openapi.json

    # Add the live availability column:
    PYTHONPATH=src/py python -m scripts.audit_pollo_models --key sk-...

Output per model: docs? | enabled? | refs(cap/types) | mismatches vs our config.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, TypedDict, cast

import httpx2

from scripts import probe_pollo_models as probe
from web.jsonutil import as_int, as_list, as_object, as_objects, as_str, body_of
from web.providers.pollo.engine import (
    AUDIO_MODELS,
    IMAGE_MODELS,
    VIDEO_MODELS,
    audio_model_url,
    image_model_url,
    video_model_url,
)
from web.providers.pollo.engine.video import cfg as video_cfg
from web.providers.pollo.models import MODEL_INFO

if TYPE_CHECKING:
    from web.providers.pollo.engine.video import VideoCfg
    from web.providers.pollo.models import ModelInfo, RefMode
    from web.types import JsonValue


def write(text: str, *, err: bool = False) -> None:
    """Write one line of this command's output (stdout, or stderr for progress notes)."""
    (sys.stderr if err else sys.stdout).write(text + "\n")


type LimitKind = Literal["image", "video", "audio"]
type Spec = dict[str, JsonValue]


class DocRefs(TypedDict):
    """The Reference-To-Video branch the docs describe for one model."""

    max: int | None
    types: list[str]
    limits: dict[LimitKind, int]


class DocLimits(TypedDict):
    """The durations, resolutions and ratios some branches of a model's input accept (empty = not stated)."""

    lengths: set[int]
    resolutions: set[str]
    ratios: set[str]
    scales: set[str]  # an upscaler's `scale`, which our row keeps as its resolutions


class DocFeature(TypedDict):
    """One documented model's generation path and feature set."""

    path: str
    refs: DocRefs | None
    plain: DocLimits  # the text, image, keyframe and extend/edit branches
    ref_limits: DocLimits | None  # the reference-to-video branch
    fields: set[str]  # the input fields of those branches (of the refs branch for a refs-only model)


class OurModel(TypedDict):
    """One model in our registry: its key, presentation info and endpoint row."""

    key: str
    info: ModelInfo
    cfg: VideoCfg


class _Remove(Enum):
    """Marker for an edit that deletes a field instead of setting it."""

    REMOVE = "remove"


type EditValue = str | dict[str, JsonValue] | _Remove
type Edits = dict[str, dict[str, EditValue]]


class _Args(argparse.Namespace):
    """Typed view of the command-line options."""

    spec: str | None = None
    key: str | None = None
    verdicts: str | None = None
    write: bool = False


SPEC_URL = "https://docs.pollo.ai/openapi.json"
# Per-type ref caps live in the free-text "constraints" of the refs description;
# pull the common phrasings so the audit can compare them to our ref_mode limits.
_LIMIT_PATTERNS: dict[LimitKind, re.Pattern[str]] = {
    # "up to 20 images, 5 audios and 5 videos": the later counts follow a comma or "and", not "up to"
    "image": re.compile(r"(?:up to|most|,|and)\s+(\d+)\s+(?:reference\s+)?image", re.IGNORECASE),
    "video": re.compile(r"(?:up to|most|,|and)\s+(\d+)\s+(?:reference\s+)?video", re.IGNORECASE),
    "audio": re.compile(r"(?:up to|most|,|and)\s+(\d+)\s+(?:audio|voice)", re.IGNORECASE),
}


def _load_spec(path_or_none: str | None) -> Spec:
    """The OpenAPI spec from a saved file, or fetched from docs.pollo.ai."""
    if path_or_none:
        with Path(path_or_none).open(encoding="utf-8") as f:
            return as_object(cast("object", json.load(f)))
    write(f"Fetching {SPEC_URL} (~10 MB)…", err=True)
    resp = httpx2.get(SPEC_URL, timeout=60, follow_redirects=True)
    resp.raise_for_status()
    return as_object(body_of(resp))


def _resolve(spec: Spec, node: Spec) -> Spec:
    """Follow a single $ref (one level is enough for these schemas)."""
    ref = as_str(node.get("$ref"))
    if not ref:
        return node
    cur = spec
    for part in ref.lstrip("#/").split("/"):
        cur = as_object(cur.get(part))
    return cur


def _ref_branch(spec: Spec, input_schema: Spec) -> Spec | None:
    """The Reference-To-Video branch of an `input` oneOf — the one with refs (or the whole input, refs-only)."""
    for branch in [*as_objects(input_schema.get("oneOf")), input_schema]:
        b = _resolve(spec, branch)
        if "refs" in as_object(b.get("properties")):
            return b
    return None


def _enum(schema: Spec, prop: str) -> list[str] | None:
    """A property's `enum` values (the string ones), or None when it declares none."""
    raw = as_object(as_object(schema.get("properties")).get(prop)).get("enum")
    if raw is None:
        return None
    return [s for item in as_list(raw) if (s := as_str(item)) is not None]


# A branch with none of these is a selector, not a request shape (Seedance 2.5's lone `resolution` branches)
_CONTENT_FIELDS = ("prompt", "image", "video", "refs", "keyframes", "audio")


def _branches(spec: Spec, schema: Spec) -> list[Spec]:
    """The request shapes of an `input` schema, nested oneOf/anyOf flattened."""
    schema = _resolve(spec, schema)
    nested = [*as_objects(schema.get("oneOf")), *as_objects(schema.get("anyOf"))]
    if not nested:
        return [schema]
    return [b for n in nested for b in _branches(spec, n)]


def _lengths(prop: Spec) -> set[int]:
    """A `duration` property's allowed seconds: its enum, or every whole second from minimum to maximum."""
    if "enum" in prop:
        return {n for item in as_list(prop["enum"]) if (n := as_int(item)) is not None}
    low, high = as_int(prop.get("minimum")), as_int(prop.get("maximum"))
    return set(range(low, high + 1)) if low is not None and high is not None else set()


def _limits(spec: Spec, branches: list[Spec]) -> DocLimits:
    """What these branches accept, together."""
    out: DocLimits = {"lengths": set(), "resolutions": set(), "ratios": set(), "scales": set()}
    for b in branches:
        props = as_object(b.get("properties"))
        out["lengths"] |= _lengths(_resolve(spec, as_object(props.get("duration"))))
        out["resolutions"] |= set(_enum(b, "resolution") or ())
        out["ratios"] |= set(_enum(b, "aspectRatio") or ())
        out["scales"] |= set(_enum(b, "scale") or ())
    return out


def _docs_feature(spec: Spec, path: str, op: Spec) -> DocFeature:
    """Extract one model's refs/durations/resolutions feature set from its POST op."""
    content = as_object(as_object(op.get("requestBody")).get("content"))
    body = _resolve(spec, as_object(as_object(content.get("application/json")).get("schema")))
    input_schema = _resolve(spec, as_object(as_object(body.get("properties")).get("input")))
    refs: DocRefs | None = None
    branch = _ref_branch(spec, input_schema)
    if branch:
        refs_prop = as_object(as_object(branch.get("properties")).get("refs"))
        items = _resolve(spec, as_object(refs_prop.get("items")))
        desc = str(refs_prop.get("description") or "") + " " + str(branch.get("description") or "")
        limits: dict[LimitKind, int] = {
            k: int(m.group(1)) for k, pat in _LIMIT_PATTERNS.items() if (m := pat.search(desc))
        }
        refs = {
            "max": as_int(refs_prop.get("maxItems")),
            "types": _enum(items, "type") or [t for t in ("image", "video", "audio") if t in desc],
            "limits": limits,
        }
    shapes = [
        b for b in _branches(spec, input_schema) if any(f in as_object(b.get("properties")) for f in _CONTENT_FIELDS)
    ]
    ref_shapes = [b for b in shapes if "refs" in as_object(b.get("properties"))]
    plain_shapes = [b for b in shapes if b not in ref_shapes]
    return {
        "path": path,
        "refs": refs,
        "plain": _limits(spec, plain_shapes),
        "ref_limits": _limits(spec, ref_shapes) if ref_shapes else None,
        "fields": {f for b in plain_shapes or ref_shapes for f in as_object(b.get("properties"))},
    }


_V1 = "/v1/generation/"


def parse_docs(spec: Spec) -> dict[str, DocFeature]:
    """{endpoint (the v1 path after /generation/) -> feature dict} for every v1 POST generation path.

    Keyed by the whole endpoint, not the model slug: one slug can serve several
    endpoints (Seedance 2.5's video and video-extend). Legacy paths are skipped.
    """
    out: dict[str, DocFeature] = {}
    for path, methods in as_object(spec.get("paths")).items():
        method_ops = as_object(methods)
        if not path.startswith(_V1) or path.endswith("/estimate") or "post" not in method_ops:
            continue
        out[path.removeprefix(_V1)] = _docs_feature(spec, path, as_object(method_ops["post"]))
    return out


def _endpoint(url: str) -> str:
    """A model URL's endpoint, as parse_docs keys it."""
    return url.split(_V1, 1)[-1]


def _our_models() -> dict[str, OurModel]:
    """Our video registry keyed by endpoint."""
    return {
        _endpoint(video_model_url(key)): {"key": key, "info": MODEL_INFO.get(key, {}), "cfg": video_cfg(key)}
        for key in VIDEO_MODELS
    }


def _other_endpoints() -> set[str]:
    """The image and audio endpoints we register (the audit table covers video only)."""
    urls = [image_model_url(k) for k in IMAGE_MODELS] + [audio_model_url(k) for k in AUDIO_MODELS]
    return {_endpoint(u) for u in urls}


def _real_limits(doc_refs: DocRefs) -> dict[LimitKind, int]:
    """The docs' per-type caps, less any that only repeat the total cap."""
    return {t: n for t, n in doc_refs["limits"].items() if n != doc_refs["max"]}


def _refs_mismatches(rm: RefMode, doc_refs: DocRefs) -> list[str]:
    """Where our ref_mode numbers disagree with the docs' refs branch."""
    msgs: list[str] = []
    if doc_refs["max"] and rm.get("max") != doc_refs["max"]:
        msgs.append(f"refs max ours={rm.get('max')} docs={doc_refs['max']}")
    our_limits = rm.get("limits") or {}
    msgs.extend(
        f"{t} cap ours={our_limits.get(t)} docs={n}"
        for t, n in _real_limits(doc_refs).items()
        if our_limits.get(t) != n
    )
    return msgs


def _set_diff[T: (int, str)](what: str, ours: tuple[T, ...], docs: set[T]) -> list[str]:
    """One line saying how our values differ from the docs' (none when either side states none)."""
    if not ours or not docs or set(ours) == docs:
        return []
    added, dropped = sorted(docs - set(ours)), sorted(set(ours) - docs)
    return [f"{what}: docs add {added or '-'}, drop {dropped or '-'}"]


def _limit_mismatches(c: VideoCfg, docs: DocFeature) -> list[str]:
    """Where our lengths, resolutions and ratios disagree with the docs' branches.

    Our row has one ratio list for every branch, and one length/resolution list unless the refs branch has its own
    (REF_VALID_*), so each is compared with the union of the branches it covers.
    """
    plain = docs["plain"]
    refs = docs["ref_limits"] or {"lengths": set(), "resolutions": set(), "ratios": set(), "scales": set()}
    if c.get("builder") == "upscale":
        return _set_diff("scales", c["VALID_RESOLUTIONS"], plain["scales"])
    msgs: list[str] = []
    if c["REF_VALID_LENGTHS"]:
        msgs += _set_diff("lengths", c["VALID_LENGTHS"], plain["lengths"])
        msgs += _set_diff("refs lengths", c["REF_VALID_LENGTHS"], refs["lengths"])
    else:
        msgs += _set_diff("lengths", c["VALID_LENGTHS"], plain["lengths"] | refs["lengths"])
    if not c.get("RESOLUTION_IS_MODE"):  # Kling's std/pro tiers ride on the resolution list
        if c["REF_VALID_RESOLUTIONS"]:
            msgs += _set_diff("resolutions", c["VALID_RESOLUTIONS"], plain["resolutions"])
            msgs += _set_diff("refs resolutions", c["REF_VALID_RESOLUTIONS"], refs["resolutions"])
        else:
            msgs += _set_diff("resolutions", c["VALID_RESOLUTIONS"], plain["resolutions"] | refs["resolutions"])
    return msgs + _set_diff("ratios", c["VALID_RATIOS"], plain["ratios"] | refs["ratios"])


# input field -> the row flag that says we send it
_FLAG_FIELDS: Final = {
    "seed": "HAS_SEED",
    "generateAudio": "HAS_GENERATE_AUDIO",
    "imageTail": "HAS_IMAGE_TAIL",
    "webSearch": "HAS_WEB_SEARCH",
    "images": "MAX_IMAGES",
}


def _flag_mismatches(c: VideoCfg, fields: set[str]) -> list[str]:
    """The optional fields the docs take that our row doesn't send, and the other way round."""
    if not fields:
        return []
    row = cast("dict[str, JsonValue]", c)
    msgs = [
        f"{field}: docs {'take' if field in fields else 'lack'} it, we {'send' if row.get(flag) else "don't"}"
        for field, flag in _FLAG_FIELDS.items()
        if bool(row.get(flag)) != (field in fields)
    ]
    # a mode rides on HAS_MODE (generic), MODES (extend, upscale) or the resolution list (Kling's std/pro)
    if "mode" in fields and not any(row.get(f) for f in ("HAS_MODE", "MODES", "RESOLUTION_IS_MODE")):
        msgs.append("mode: docs take it, we don't")
    return msgs


def mismatches(ours: OurModel, docs: DocFeature | None) -> list[str]:
    """Where our ref_mode config, limits and optional fields disagree with the docs (empty = consistent)."""
    if not docs:
        return []
    msgs = _limit_mismatches(ours["cfg"], docs) + _flag_mismatches(ours["cfg"], docs["fields"])
    rm = ours["info"].get("ref_mode")
    doc_refs = docs["refs"]
    if doc_refs and not rm:
        return [*msgs, f"docs has refs (max {doc_refs['max']}) but we declare no ref_mode"]
    if rm and not doc_refs:
        return [*msgs, "we declare ref_mode but docs show no refs branch"]
    if rm and doc_refs:
        return msgs + _refs_mismatches(rm, doc_refs)
    return msgs


def _enablement(keys: list[str], api_key: str) -> dict[str, str]:
    """The zero-balance probe (probe_pollo_models) -> {our_key: verdict}."""
    return {k: r["verdict"] for k, r in probe.scan(api_key, set(keys), echo=False).items()}


# ── --write: safe, surgical edits to our source (you review the git diff) ──
# Only the mechanical, derivable fields are touched: `hidden` (enablement) and
# `ref_mode` in pollo/tables/info*.toml, and `HAS_REFS` in video*.toml. Curated bits —
# labels, deliberate "Superseded" hides, ref_mode's own quirks like
# `no_audio_with_video` — are merged around, never overwritten.
REMOVE: Final = _Remove.REMOVE
_REPO = Path(__file__).resolve().parent.parent  # repo root
_PY = _REPO / "src" / "py"
_POLLO = _PY / "web" / "providers" / "pollo"
# A model's rows live in the first file of each pair that has its block.
MODELS_FILES = (_POLLO / "tables" / "info.toml", _POLLO / "tables" / "info_spec_only.toml")
ENGINE_FILES = (_POLLO / "tables" / "video.toml", _POLLO / "tables" / "video_spec_only.toml")
# A hide we may clear is one justified by enablement; a deliberate hide is kept.
_ENABLEMENT_HIDE = re.compile(r"enabled|403|404|unavailable|access", re.IGNORECASE)
# The docs' refs branch is applied only to these; other types get a note for a human
_REFS_APPLY = frozenset({"img2vid"})
# What each probe verdict hides a model with (the probe submits for real, so it speaks for every type)
_HIDE_FOR = {
    "DISABLED": "Not enabled for API access on this key (403)",
    "UNAVAILABLE": "Pollo says it's currently unavailable (400)",
    "NOT FOUND": "Pollo doesn't serve it to this key (404)",
}
# The ref types our frontend and backend understand; the docs also list others (element, file, link)
_REF_TYPES = ("image", "video", "audio")


def toml_literal(v: JsonValue) -> str:
    """A TOML value: strings JSON-escaped, lowercase booleans, inline tables."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Mapping):
        return "{ " + ", ".join(f"{k} = {toml_literal(x)}" for k, x in v.items()) + " }"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_literal(x) for x in v) + "]"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _to_json(value: object) -> JsonValue:
    """A JSON-shaped copy of an in-memory literal (tuples become lists)."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {k: _to_json(v) for k, v in as_object(cast("object", value)).items()}
    return [_to_json(v) for v in as_list(value)]


def _ref_mode_json(rm: RefMode) -> dict[str, JsonValue]:
    """A ref_mode as a plain JSON object, keeping its key order."""
    return {k: _to_json(v) for k, v in rm.items()}


def _table_range(lines: list[str], header: str) -> tuple[int, int] | None:
    """The `[header]` line and the last line before the next table (or the end); None if there is no such table."""
    opener = re.compile(r"^\[" + re.escape(header) + r"\]\s*(#.*)?$")
    for i, ln in enumerate(lines):
        if opener.match(ln):
            end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("[")), len(lines))
            return i, end - 1
    return None


def _field_line(lines: list[str], table: tuple[int, int], field: str) -> int | None:
    pat = re.compile(r"^" + re.escape(field) + r" = ")
    return next((i for i in range(table[0] + 1, table[1] + 1) if pat.match(lines[i])), None)


def _set_table(lines: list[str], model: tuple[int, int], header: str, value: Mapping[str, JsonValue]) -> None:
    """Replace the `[header]` subtable's keys with `value`'s, or add the subtable after the model's own keys."""
    body = [f"{k} = {toml_literal(v)}" for k, v in value.items()]
    sub = _table_range(lines, header)
    if sub:
        keep = [ln for ln in lines[sub[0] + 1 : sub[1] + 1] if not re.match(r"^[A-Za-z0-9_\"-]+ = ", ln)]
        lines[sub[0] + 1 : sub[1] + 1] = body + keep
        return
    end = model[1]
    while end > model[0] and (not lines[end].strip() or lines[end].startswith("#")):  # comments lead the next table
        end -= 1
    lines[end + 1 : end + 1] = ["", f"[{header}]", *body]


def _apply_edit(lines: list[str], header: str, field: str, val: EditValue) -> int:
    """Apply one field edit to a model's table in place; returns 1 if it changed, else 0."""
    table = _table_range(lines, header)
    if table is None:
        return 0
    if isinstance(val, Mapping):
        _set_table(lines, table, f"{header}.{field}", val)
        return 1
    at = _field_line(lines, table, field)
    if isinstance(val, _Remove):
        if at is None:
            return 0
        del lines[at]
        return 1
    line = f"{field} = {val}"
    if at is None:
        lines.insert(table[0] + 1, line)
    else:
        lines[at] = line
    return 1


def _header(key: str) -> str:
    return f"models.{key}" if re.fullmatch(r"[A-Za-z0-9_-]+", key) else f"models.{json.dumps(key)}"


def apply_edits(path: str, edits: Mapping[str, Mapping[str, EditValue]], warnings: list[str]) -> int:
    """Apply model-field edits to a table file and return the edit count.

    Tables are found afresh for each change, so line numbers stay valid.
    """
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    n = 0
    for key, fields in edits.items():
        for field, val in fields.items():
            if _table_range(lines, _header(key)) is None:
                warnings.append(f"{Path(path).name}: {key!r} not found — skipped {field}")
                continue
            n += _apply_edit(lines, _header(key), field, val)
    Path(path).write_text("\n".join(lines), encoding="utf-8")
    return n


def apply_edits_to(paths: tuple[Path, ...], edits: Edits, warnings: list[str]) -> int:
    """Apply each model's edits to the first file that holds its table."""
    texts = {p: p.read_text(encoding="utf-8").split("\n") for p in paths}
    by_file: dict[Path, Edits] = {}
    for key, fields in edits.items():
        home = next((p for p in paths if _table_range(texts[p], _header(key))), paths[0])
        by_file.setdefault(home, {})[key] = fields
    return sum(apply_edits(str(p), e, warnings) for p, e in by_file.items())


def _plan_hidden(info: ModelInfo, verdict: str | None, today: str) -> str | _Remove | None:
    """The `hidden` edit the enablement probe calls for, if any."""
    hide = info.get("hidden")
    if verdict == "ENABLED" and hide and _ENABLEMENT_HIDE.search(hide):
        return REMOVE
    reason = _HIDE_FOR.get(verdict or "")
    if reason and not hide:
        return f"{toml_literal(reason)}  # probe {today}"
    return None


def _merged_ref_mode(info: ModelInfo, doc_refs: DocRefs) -> tuple[dict[str, JsonValue], dict[str, JsonValue]]:
    """Our current ref_mode, and it merged with the docs' numbers (curated keys survive)."""
    cur = _ref_mode_json(info.get("ref_mode") or {})
    # Our own extra types (Wan's file/link) stay; the docs' known types are added
    ours = [str(t) for t in as_list(cur.get("types"))]
    types = ours + [t for t in doc_refs["types"] if t in _REF_TYPES and t not in ours]
    merged: dict[str, JsonValue] = {**cur, "types": types, "max": doc_refs["max"]}
    limits = {**as_object(cur.get("limits")), **{str(k): v for k, v in _real_limits(doc_refs).items()}}
    if limits:
        merged["limits"] = limits
    return cur, merged


def _plan_refs(o: OurModel, doc_refs: DocRefs | None, edits: tuple[Edits, Edits], notes: list[str]) -> None:
    """Plan the ref_mode / HAS_REFS edits (img2vid models only) or a note for a human, for one model."""
    models_edits, engine_edits = edits
    key, info = o["key"], o["info"]
    if doc_refs and info.get("type") not in _REFS_APPLY:
        notes.append(f"{key}: docs show a refs branch but this is a {info.get('type')} model — not auto-applied")
    elif doc_refs:
        cur, merged = _merged_ref_mode(info, doc_refs)
        if merged != cur:
            models_edits.setdefault(key, {})["ref_mode"] = merged
        if not o["cfg"].get("HAS_REFS"):
            engine_edits.setdefault(key, {})["HAS_REFS"] = "true"
    elif info.get("ref_mode"):
        notes.append(f"{key}: we declare ref_mode but docs show none — review by hand (may be a docs gap)")


def plan_writes(
    ours: Mapping[str, OurModel], docs: Mapping[str, DocFeature], enabled: Mapping[str, str]
) -> tuple[Edits, Edits, list[str]]:
    """Plan source edits and human-only notes from the model audit.

    Add or update ``ref_mode`` from docs but never remove it because the spec is
    incomplete; clear hides only when they were justified by enablement.
    """
    models_edits: Edits = {}
    engine_edits: Edits = {}
    notes: list[str] = []
    today = datetime.now().astimezone().date().isoformat()
    for endpoint, o in ours.items():
        # Enablement → hidden (needs the probe)
        hidden = _plan_hidden(o["info"], enabled.get(o["key"]), today)
        if hidden is not None:
            models_edits.setdefault(o["key"], {})["hidden"] = hidden
        # Features → ref_mode (+ engine HAS_REFS), merged so curated keys survive
        d = docs.get(endpoint)
        _plan_refs(o, d["refs"] if d else None, (models_edits, engine_edits), notes)
    # The image and audio models aren't in the docs table, but the probe speaks for them too
    for key in [*IMAGE_MODELS, *AUDIO_MODELS]:
        hidden = _plan_hidden(MODEL_INFO.get(key, {}), enabled.get(key), today)
        if hidden is not None:
            models_edits.setdefault(key, {})["hidden"] = hidden
    return models_edits, engine_edits, notes


def _write(ours: Mapping[str, OurModel], docs: Mapping[str, DocFeature], enabled: Mapping[str, str]) -> None:
    """Apply the mechanical fixes to our source, then report; you review the diff."""
    models_edits, engine_edits, notes = plan_writes(ours, docs, enabled)
    warnings: list[str] = []
    n = apply_edits_to(MODELS_FILES, models_edits, warnings) + apply_edits_to(ENGINE_FILES, engine_edits, warnings)
    for w in warnings:
        write(f"  ! {w}")
    if notes:
        write("\nHand-review (not auto-applied):")
        for note in notes:
            write(f"  - {note}")
    write(f"\nApplied {n} edit(s) to pollo/tables/info*.toml / video*.toml.")
    write("Review them with `git diff` before committing.")


def _verdicts(args: _Args, keys: list[str]) -> dict[str, str]:
    """{our_key: verdict}: from a saved probe run, a fresh probe (--key), or none."""
    if args.verdicts:
        saved = as_object(cast("JsonValue", json.loads(Path(args.verdicts).read_text())))
        return {k: as_str(as_object(v).get("verdict")) or "?" for k, v in saved.items()}
    return _enablement(keys, args.key) if args.key else {}


def main() -> int:
    """Audit the local model catalogue against Pollo's docs and API key."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", help="path to a saved openapi.json (else fetched from docs.pollo.ai)")
    ap.add_argument("--key", default=os.getenv("POLLO_API_KEY"), help="probe live availability (or POLLO_API_KEY)")
    ap.add_argument("--verdicts", help="a saved probe run (probe_pollo_models --save) instead of probing again")
    ap.add_argument(
        "--write",
        action="store_true",
        help="apply the mechanical fixes (hidden/ref_mode/HAS_REFS) to our source — review the git diff after",
    )
    args = ap.parse_args(namespace=_Args())

    docs = parse_docs(_load_spec(args.spec))
    ours = _our_models()
    enabled = _verdicts(args, [v["key"] for v in ours.values()])

    if args.write:
        _write(ours, docs, enabled)
        return 0

    write(f"\n{'model (our key)':26} {'endpoint':44} docs enabled refs            notes")
    write("-" * 110)
    for endpoint, o in sorted(ours.items(), key=lambda kv: kv[1]["key"]):
        d = docs.get(endpoint)
        refs = d["refs"] if d else None
        refs_s = f"{refs['max']}:{','.join(refs['types'])}"[:15] if refs else "-"
        notes = "; ".join(mismatches(o, d))
        if o["info"].get("hidden"):
            notes = (notes + "; " if notes else "") + "hidden in UI"
        write(f"{o['key']:26} {endpoint:44} {'Y' if d else '-':4} {enabled.get(o['key'], '?'):7} {refs_s:15} {notes}")

    # Models documented but absent from our registry — candidates to add.
    missing = sorted(set(docs) - set(ours) - _other_endpoints())
    if missing:
        write("\nIn docs, not in our registry (candidates to add):")
        for endpoint in missing:
            r = docs[endpoint]["refs"]
            write(f"  {endpoint:60}" + (f"  refs max {r['max']}" if r else ""))
    write(f"\n{len(ours)} models in registry, {len(docs)} documented, {len(missing)} documented-but-missing.")
    if enabled:
        write(f"{sum(1 for v in enabled.values() if v == 'ENABLED')}/{len(enabled)} enabled on this key.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
