"""Find which inputs each Venice source-video model takes, and diff them against MODEL_INPUTS.

Venice's /models doesn't say. Its queue validator does: it answers "This model does not support …" for a field
the model lacks. Every request here carries a wrong-typed field and a bogus resolution, so it always
fails validation and nothing is queued or billed (the script stops if a request is ever accepted).

    VENICE_API_KEY=… PYTHONPATH=src/py uv run python -m scripts.probe_venice_inputs
"""

import os
import re
import sys
import time

from web.auth import keyctx
from web.jsonutil import as_list, as_object, as_str, body_of
from web.providers.venice import client
from web.providers.venice.errors import VeniceError
from web.providers.venice.inputs import inputs_of

FIELDS = ("video_url", "reference_video_urls", "reference_image_urls")
PAUSE_SECONDS = 1.2  # Venice rate-limits bursts


def _write(text: str) -> None:
    sys.stdout.write(text + "\n")


def _source_video_models() -> list[str]:
    """Venice's video-to-video models (upscalers take a factor, not a resolution, so they stay out)."""
    models = as_list(as_object(body_of(client.request(client.Call("GET", "/models?type=video")))).get("data"))
    out: list[str] = []
    for model in map(as_object, models):
        kind = as_str(as_object(as_object(model.get("model_spec")).get("constraints")).get("model_type"))
        model_id = as_str(model.get("id")) or ""
        if kind == "video" and "upscale" not in model_id and not model_id.startswith("topaz"):
            out.append(model_id)
    return out


def _takes(model: str, field: str) -> bool:
    """Whether Venice's validator accepts the field for the model."""
    value = [123] if field.endswith("_urls") else 123
    body = {"model": model, "prompt": "x", "resolution": "bogus", field: value}
    try:
        client.request(client.Call("POST", "/video/queue", body))
    except VeniceError as e:
        time.sleep(PAUSE_SECONDS)
        answer = str(e)
        if f'"{field}"' not in answer:
            sys.exit(f"{model}: Venice's answer didn't mention {field}, so it can't be read: {answer[:200]}")
        return not re.search(rf'"{field}": \{{"_errors": \["This model does not', answer)
    sys.exit(f"{model} accepted a bogus request: stopped")


def main() -> None:
    """Print each model's probed inputs and flag where they differ from MODEL_INPUTS."""
    keyctx.set_keys({"venice": os.environ["VENICE_API_KEY"]})
    for model in _source_video_models():
        takes = {f: _takes(model, f) for f in FIELDS}
        known = inputs_of(model)
        video_field = "reference_video_urls" if takes["reference_video_urls"] else "video_url"
        photos = takes["reference_image_urls"]
        drift = "" if (known.video_field, known.photos) == (video_field, photos) else "  <- differs from MODEL_INPUTS"
        _write(f"{model:45} video={video_field:21} photos={photos}{drift}")


if __name__ == "__main__":
    main()
