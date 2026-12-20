"""Print the TOML rows for Venice video models, to add them to web/providers/venice/tables/video/<maker>.toml.

Settings come from Venice's /models. What a model takes (reference images, videos and sounds and how many,
where a source clip goes) comes from Venice's request validator: every request here carries a bogus
resolution, so it always fails validation and nothing is queued or billed (the script stops if a
request is ever accepted). Review the rows before adding them: the family comes from the model id.

    VENICE_API_KEY=… PYTHONPATH=src/py uv run python -m scripts.venice_video_rows seedance-2-6-reference-to-video-basic
"""

import json
import os
import re
import sys
import time

from web.auth import keyctx
from web.jsonutil import as_int, as_list, as_object, as_str, body_of
from web.providers.venice import client
from web.providers.venice.errors import VeniceError
from web.types import JsonValue

type JsonObject = dict[str, JsonValue]

PAUSE_SECONDS = 1.2  # Venice rate-limits bursts
RATE_LIMIT_WAITS = (10, 30, 60, 120)
PROBE_COUNT = 99  # more than any model takes, so the answer names the limit
REF_FIELDS = {"image": "reference_image_urls", "video": "reference_video_urls", "audio": "reference_audio_urls"}
FAMILY_MARKERS = (
    ("reference", ("reference-to-video",)),
    ("frames", ("first-last-frame", "transition")),
    ("angles", ("multi-angle",)),
    ("upscale", ("upscale",)),
    ("motion", ("motion-control",)),
)


def _write(text: str) -> None:
    sys.stdout.write(text + "\n")


def listing() -> dict[str, JsonObject]:
    """Venice's video models by id."""
    data = as_list(as_object(body_of(client.request(client.Call("GET", "/models?type=video")))).get("data"))
    return {as_str(m.get("id")) or "": m for m in map(as_object, data)}


def family_of(model_id: str, constraints: JsonObject) -> str:
    """The family a model id belongs to."""
    for family, markers in FAMILY_MARKERS:
        if any(marker in model_id for marker in markers):
            return family
    return "video" if as_str(constraints.get("model_type")) == "video" else "standard"


def _refused(body: JsonObject) -> str:
    """Venice's validation answer to a request that can't pass it (waits out its rate limit)."""
    for wait in RATE_LIMIT_WAITS:
        try:
            client.request(client.Call("POST", "/video/queue", {**body, "prompt": "x", "resolution": "bogus"}))
        except VeniceError as e:
            answer = str(e)
            if "Rate limit" not in answer:
                time.sleep(PAUSE_SECONDS)
                return answer
            time.sleep(wait)
            continue
        sys.exit(f"{body.get('model')} accepted a bogus request: stopped")
    sys.exit("Venice kept answering 'Rate limit exceeded': stopped")


def limit(model: str, field: str, extra: JsonObject | None = None) -> int:
    """How many items the model takes in a list field (0 when it doesn't take the field)."""
    kind = "audio" if "audio" in field else "video" if "video" in field else "image"
    urls = [
        f"https://example.com/{i}.{ {'audio': 'mp3', 'video': 'mp4'}.get(kind, 'png') }" for i in range(PROBE_COUNT)
    ]
    answer = _refused({"model": model, **(extra or {}), field: urls})
    if re.search(rf'"{field}": \{{"_errors": \["This model does not', answer):
        return 0
    if found := re.search(rf"{field} must have at most (\d+)", answer):
        return int(found.group(1))
    sys.exit(f"{model}: Venice's answer gave no limit for {field}: {answer[:300]}")


def takes(model: str, field: str) -> bool:
    """Whether the model takes a single-value field."""
    answer = _refused({"model": model, field: 123})
    if f'"{field}"' not in answer:
        sys.exit(f"{model}: Venice's answer didn't mention {field}: {answer[:300]}")
    return not re.search(rf'"{field}": \{{"_errors": \["This model does not', answer)


def variant(m: JsonObject) -> list[str]:
    """One listed model's settings, as the lines of its variant table."""
    c = as_object(as_object(m.get("model_spec")).get("constraints"))
    lines = [f"id = {json.dumps(as_str(m.get('id')))}"]
    lines += [
        f"{key} = {json.dumps([str(v) for v in as_list(c.get(key))])}"
        for key in ("durations", "resolutions", "aspect_ratios")
    ]
    lines += [f"{key} = true" for key in ("audio", "audio_configurable") if c.get(key) is True]
    return lines


def _spec(m: JsonObject) -> JsonObject:
    return as_object(m.get("model_spec"))


def _model_type(m: JsonObject) -> str | None:
    return as_str(as_object(_spec(m).get("constraints")).get("model_type"))


def _variants(family: str, models: list[JsonObject]) -> list[str]:
    if family != "standard":
        return ["[models.image]", *variant(models[0])]
    by_type = {_model_type(m): m for m in models}
    return [
        line
        for key, kind in (("text", "text-to-video"), ("image", "image-to-video"))
        if (m := by_type.get(kind))
        for line in (f"[models.{key}]", *variant(m))
    ]


def _inputs(family: str, model_id: str) -> list[str]:
    """What a reference or source-video model takes, read from Venice's validator, as its table's lines."""
    if family == "reference":
        counts = {kind: limit(model_id, field) for kind, field in REF_FIELDS.items()}
        return ["[models.refs]", *(f"{k} = {v}" for k, v in counts.items() if v)]
    if family == "video":
        clip = "reference_video_urls" if takes(model_id, "reference_video_urls") else "video_url"
        photos = limit(model_id, "reference_image_urls", {clip: "https://example.com/a.mp4"})
        inputs = ([f"video_field = {json.dumps(clip)}"] if clip != "video_url" else []) + (
            [f"photos = {photos}"] if photos else []
        )
        return ["[models.source]", *inputs]
    return []


def row(models: list[JsonObject]) -> str:
    """A `[[models]]` entry for one picker row: a model, or a text→video and image→video pair."""
    first = models[0]
    first_id = as_str(first.get("id")) or ""
    family = family_of(first_id, as_object(_spec(first).get("constraints")))
    specs = [_spec(m) for m in models]
    privacy = "anonymized" if any(s.get("privacy") == "anonymized" for s in specs) else "private"
    lines = [
        "[[models]]",
        f"name = {json.dumps(as_str(_spec(first).get('name')) or first_id)}",
        f"family = {json.dumps(family)}",
        f"privacy = {json.dumps(privacy)}",
    ]
    if any(s.get("uncensored") is True for s in specs):
        lines.append("uncensored = true")
    lines.append(f"created = {as_int(first.get('created')) or 0}")
    lines += _variants(family, models) + _inputs(family, first_id)
    return "\n".join(lines) + "\n"


def entries(listed: dict[str, JsonObject], ids: list[str]) -> list[list[JsonObject]]:
    """The asked-for models grouped into entries (a standard model with its text/image twin)."""
    out: list[list[JsonObject]] = []
    done: set[str] = set()
    for model_id in ids:
        if model_id in done:
            continue
        m = listed[model_id]
        if family_of(model_id, as_object(as_object(m.get("model_spec")).get("constraints"))) == "standard":
            twin_ids = (
                model_id.replace("image-to-video", "text-to-video"),
                model_id.replace("text-to-video", "image-to-video"),
            )
            group = [listed[i] for i in dict.fromkeys(twin_ids) if i in listed]
        else:
            group = [m]
        done.update(as_str(g.get("id")) or "" for g in group)
        out.append(group)
    return out


def main() -> None:
    """Print a row for each model named (every listed one with --all)."""
    keyctx.set_keys({"venice": os.environ["VENICE_API_KEY"]})
    listed = listing()
    ids = list(listed) if sys.argv[1:] == ["--all"] else sys.argv[1:]
    if missing := [i for i in ids if i not in listed]:
        sys.exit(f"Not in Venice's list: {', '.join(missing)}")
    for group in entries(listed, ids):
        _write(row(group))


if __name__ == "__main__":
    main()
