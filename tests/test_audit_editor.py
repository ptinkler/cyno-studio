"""The audit's --write editor must make only the intended surgical change.

That is, to a model entry, leaving everything else (including curated fields) intact.
"""

import tomllib
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from scripts import audit_pollo_models as audit
from scripts.audit_pollo_models import DocFeature, DocLimits, DocRefs, OurModel
from tests.jsonpath import dig, obj
from web.providers.pollo.engine.video import VideoRow, resolve
from web.providers.pollo.models import ModelInfo
from web.types import JsonValue

_TABLE = TypeAdapter(dict[str, JsonValue])


def _models(src: str) -> dict[str, JsonValue]:
    """The `[models.*]` tables of generated TOML: proves the output still parses."""
    return obj(_TABLE.validate_python(tomllib.loads(src)), "models")


pytestmark = pytest.mark.no_tenant

SAMPLE = """# Pollo models

[models.alpha]
label = "Alpha"
type = "img2vid"
hidden = "Not enabled for API access on this key (403)"  # old
options = ["image_tail"]

# beta's own note
[models.beta]
label = "Beta"
type = "img2vid"

[models.beta.ref_mode]
types = ["image", "video"]
max = 7
limits = { image = 4, video = 1 }
no_audio_with_video = true
"""


def _write_apply(tmp_path: Path, edits: audit.Edits) -> tuple[str, int, list[str]]:
    f = tmp_path / "m.toml"
    f.write_text(SAMPLE, encoding="utf-8")
    warnings: list[str] = []
    n = audit.apply_edits(str(f), edits, warnings)
    return f.read_text(encoding="utf-8"), n, warnings


def test_toml_literal() -> None:
    """Strings JSON-escaped, lowercase booleans, inline tables."""
    assert audit.toml_literal({"types": ["image"], "max": 7, "no_audio_with_video": True}) == (
        '{ types = ["image"], max = 7, no_audio_with_video = true }'
    )


def test_remove_hidden_leaves_rest(tmp_path: Path) -> None:
    """Removing alpha's hide touches nothing else, comments included."""
    out, n, warns = _write_apply(tmp_path, {"alpha": {"hidden": audit.REMOVE}})
    assert (n, warns) == (1, [])
    assert out == SAMPLE.replace('hidden = "Not enabled for API access on this key (403)"  # old\n', "")


def test_add_ref_mode_as_a_subtable(tmp_path: Path) -> None:
    """A new ref_mode lands as the model's own subtable, after its keys and before the next model's comment."""
    out, n, _ = _write_apply(tmp_path, {"alpha": {"ref_mode": {"types": ["image"], "max": 3}}})
    assert n == 1
    assert '[models.alpha.ref_mode]\ntypes = ["image"]\nmax = 3\n\n# beta' in out
    assert dig(_models(out), "alpha", "ref_mode") == {"types": ["image"], "max": 3}


def test_replace_ref_mode_keys(tmp_path: Path) -> None:
    """An existing ref_mode's keys are replaced wholesale (the caller merges in the curated ones)."""
    merged: dict[str, JsonValue] = {
        "types": ["image", "video"],
        "max": 15,
        "limits": {"image": 10, "video": 5},
        "no_audio_with_video": True,
    }
    out, n, warns = _write_apply(tmp_path, {"beta": {"ref_mode": merged}})
    assert (n, warns) == (1, [])
    assert dig(_models(out), "beta", "ref_mode") == merged
    assert out.count("[models.beta.ref_mode]") == 1


def test_value_keeps_its_comment(tmp_path: Path) -> None:
    """A planned hide carries its probe date as a comment and still parses."""
    val = '"Not enabled for API access (403)"  # 2026-11-09 probe'
    out, n, _ = _write_apply(tmp_path, {"beta": {"hidden": val}})
    assert n == 1
    assert '[models.beta]\nhidden = "Not enabled for API access (403)"  # 2026-11-09 probe\n' in out
    assert dig(_models(out), "beta", "hidden") == "Not enabled for API access (403)"


def test_unknown_model_warns_and_skips(tmp_path: Path) -> None:
    """An edit for a model the file lacks is skipped with a warning."""
    out, n, warns = _write_apply(tmp_path, {"missing": {"hidden": audit.REMOVE}})
    assert n == 0
    assert warns
    assert out == SAMPLE


def test_write_targets_exist_and_hold_what_it_edits() -> None:
    """The files --write edits exist (a moved file once broke it silently) and hold those fields."""
    assert all(p.is_file() for p in (*audit.MODELS_FILES, *audit.ENGINE_FILES))
    assert all("HAS_REFS = " in p.read_text(encoding="utf-8") for p in audit.ENGINE_FILES)


def test_edits_go_to_the_file_holding_the_model(tmp_path: Path) -> None:
    """A model's edit lands in whichever of the files has its table."""
    first, second = tmp_path / "a.toml", tmp_path / "b.toml"
    first.write_text("[models.one]\nHAS_REFS = false\n", encoding="utf-8")
    second.write_text("[models.two]\nHAS_REFS = false\n", encoding="utf-8")
    warns: list[str] = []
    n = audit.apply_edits_to((first, second), {"two": {"HAS_REFS": "true"}}, warns)
    assert (n, warns) == (1, [])
    assert "HAS_REFS = true" in second.read_text(encoding="utf-8")
    assert "HAS_REFS = false" in first.read_text(encoding="utf-8")


def _ours(key: str, info: ModelInfo, row: VideoRow | None = None) -> dict[str, OurModel]:
    return {key: {"key": key, "info": info, "cfg": resolve(row or {})}}


def _limits(
    lengths: set[int] | None = None, resolutions: set[str] | None = None, ratios: set[str] | None = None
) -> DocLimits:
    return {
        "lengths": lengths or set(),
        "resolutions": resolutions or set(),
        "ratios": ratios or set(),
        "scales": set(),
    }


def _docs(
    slug: str,
    refs: DocRefs | None,
    plain: DocLimits | None = None,
    ref_limits: DocLimits | None = None,
    fields: set[str] | None = None,
) -> dict[str, DocFeature]:
    feature: DocFeature = {
        "path": f"/generation/x/{slug}/video",
        "refs": refs,
        "plain": plain or _limits(),
        "ref_limits": ref_limits,
        "fields": fields or set(),
    }
    return {slug: feature}


def test_limits_are_compared_per_branch() -> None:
    """Test that lengths, resolutions and ratios are diffed against the branches each of our lists covers."""
    row: VideoRow = {
        "VALID_LENGTHS": (5, 10),
        "VALID_RESOLUTIONS": ("720p",),
        "VALID_RATIOS": ("16:9",),
        "REF_VALID_LENGTHS": (8,),
    }
    ours = _ours("m", {}, row)["m"]
    docs = _docs(
        "m",
        None,
        plain=_limits({5, 10}, {"720p", "4K"}, {"16:9"}),
        ref_limits=_limits({8}, {"720p"}, {"16:9", "adaptive"}),
    )["m"]
    assert audit.mismatches(ours, docs) == [
        "resolutions: docs add ['4K'], drop -",
        "ratios: docs add ['adaptive'], drop -",
    ]
    same = _docs("m", None, plain=_limits({5, 10}, {"720p"}, {"16:9"}), ref_limits=_limits({8}))["m"]
    assert audit.mismatches(ours, same) == []


EDIT_HIDE = "Not enabled for API access on this key (403)"


def test_enabled_unhides_an_enablement_hide_but_keeps_a_deliberate_one() -> None:
    """A model the probe finds enabled comes back, whatever its type; a hide by choice (superseded) stays."""
    edit: ModelInfo = {"label": "Edit", "type": "video_edit", "options": [], "hidden": EDIT_HIDE}
    old: ModelInfo = {"label": "Old", "type": "img2vid", "options": [], "hidden": "Superseded by the Kling 3.0 models"}
    ours = {"e": _ours("edit", edit)["edit"], "o": _ours("old", old)["old"]}
    models_edits, _, _ = audit.plan_writes(ours, {}, {"edit": "ENABLED", "old": "ENABLED"})
    assert models_edits["edit"]["hidden"] is audit.REMOVE
    assert "old" not in models_edits


@pytest.mark.parametrize(
    ("verdict", "reason"),
    [("UNAVAILABLE", "currently unavailable (400)"), ("NOT FOUND", "(404)"), ("UNKNOWN", None)],
)
def test_unavailable_and_404_hide_too(verdict: str, reason: str | None) -> None:
    """Pollo switching a model off, or not serving it, hides it as a 403 does; an unclear answer changes nothing."""
    info: ModelInfo = {"label": "M", "type": "img2vid", "options": []}
    models_edits, _, _ = audit.plan_writes(_ours("m", info), {}, {"m": verdict})
    got = models_edits.get("m", {}).get("hidden")
    assert (reason in str(got)) if reason else got is None


def test_a_403_hides_any_model() -> None:
    """Test that a definitive 403 still hides a model, whatever its type."""
    info: ModelInfo = {"label": "Edit", "type": "video_edit", "options": []}
    models_edits, _, _ = audit.plan_writes(_ours("edit", info), {}, {"edit": "DISABLED"})
    assert "hidden" in models_edits["edit"]


def test_docs_refs_merge_into_the_curated_ref_mode() -> None:
    """Test that docs numbers update the cap but keep curated per-type limits and drop types we don't support."""
    info: ModelInfo = {
        "label": "Seedance",
        "type": "img2vid",
        "options": ["refs"],
        "ref_mode": {"types": ["image", "video", "audio"], "max": 15, "limits": {"image": 9, "video": 3, "audio": 3}},
    }
    docs = _docs("seedance-x", {"max": 12, "types": ["image", "video", "audio", "element"], "limits": {"image": 8}})
    ours = {"seedance-x": _ours("seedance", info)["seedance"]}
    models_edits, _, _ = audit.plan_writes(ours, docs, {})
    edit = models_edits["seedance"]["ref_mode"]
    assert edit == {"types": ["image", "video", "audio"], "max": 12, "limits": {"image": 8, "video": 3, "audio": 3}}


def test_refs_are_not_applied_to_a_video_edit_model() -> None:
    """Test that a documented refs branch on an edit model is a note for a human, not an edit."""
    info: ModelInfo = {"label": "Wan edit", "type": "video_edit", "options": []}
    ours = {"wan-edit": _ours("wanedit", info)["wanedit"]}
    docs = _docs("wan-edit", {"max": 10, "types": ["image", "video"], "limits": {}})
    models_edits, engine_edits, notes = audit.plan_writes(ours, docs, {})
    assert models_edits == {}
    assert engine_edits == {}
    assert any("wanedit" in n and "not auto-applied" in n for n in notes)


def test_image_and_audio_models_are_hidden_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """The probe's verdicts reach the image and audio models, outside the docs table."""
    shown: dict[str, ModelInfo] = {k: {"label": k, "type": "", "options": []} for k in ("speech2text", "fluxdev")}
    monkeypatch.setattr(audit, "MODEL_INFO", shown)
    models_edits, _, _ = audit.plan_writes({}, {}, {"speech2text": "DISABLED", "fluxdev": "UNAVAILABLE"})
    assert "(403)" in str(models_edits["speech2text"]["hidden"])
    assert "(400)" in str(models_edits["fluxdev"]["hidden"])


def test_optional_fields_are_compared_with_the_row_flags() -> None:
    """Test that a field the docs take but the row never sends is reported, and the reverse."""
    ours = _ours("m", {}, {"HAS_IMAGE_TAIL": True})["m"]
    docs = _docs("m", None, fields={"prompt", "image", "seed"})["m"]
    assert audit.mismatches(ours, docs) == ["seed: docs take it, we don't", "imageTail: docs lack it, we send"]


def test_a_documented_mode_needs_a_way_to_send_it() -> None:
    """Test that a mode field is reported unless the row sends one (HAS_MODE, MODES or Kling's tiers)."""
    docs = _docs("m", None, fields={"prompt", "mode"})["m"]
    assert audit.mismatches(_ours("m", {})["m"], docs) == ["mode: docs take it, we don't"]
    assert audit.mismatches(_ours("m", {}, {"HAS_MODE": True})["m"], docs) == []
