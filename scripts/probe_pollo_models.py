#!/usr/bin/env python3
"""Find which Pollo models are enabled for an API key, by submitting real requests with NO credits on the account.

Pollo gates models per key: a model can answer 403 "not enabled for API access" when you submit. Nothing free
tells: price estimates answer even for models the key can't use. A real submit does, and with a balance of 0 an
enabled model refuses for want of credits, a gated one says it isn't enabled. A model that costs nothing (speech
to text on a short clip) runs. Not every model checks the balance first: those in NEVER_PROBE are never sent.

The script checks the balance first and stops unless it is exactly 0, and again afterwards.

Each model is sent the request its golden test vector proves we build (tests/data/pollo_payloads_golden.json),
its media swapped for real files Pollo can read: a picture and a sound clip put on Pollo's CDN, and a short
public video. TTS models get a real voice from Pollo's voice list.

    ENABLED      not enough credits (or a free job ran)
    DISABLED     403 / not enabled for API access
    UNAVAILABLE  400 "currently unavailable": Pollo has switched the model off
    NOT FOUND    404: Pollo doesn't serve this endpoint to the key
    UNKNOWN      any other answer (shown): the request failed before the enablement check

Find a model's verdict with `scan()`; scripts/audit_pollo_models.py --key --write turns them into `hidden`.

Usage (from the repo root):
    POLLO_API_KEY=sk-... make probe-models
    make probe-models ARGS="--key sk-... --kind audio"
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile
import time
import wave
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

import httpx2
from PIL import Image

from web.auth import keyctx
from web.core.config import POLLO_PLATFORM_BASE
from web.jsonutil import as_object, as_objects, as_str, body_of
from web.providers.pollo import catalogue, cdn
from web.providers.pollo.models import MODEL_INFO

if TYPE_CHECKING:
    from web.types import JsonValue

GOLDEN = Path(__file__).resolve().parent.parent / "tests" / "data" / "pollo_payloads_golden.json"
VIDEO_URL = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"  # Pollo reads it (2026-12-06)
TIMEOUT = 30
PAUSE = 0.3  # between submits, to stay clear of rate limits
KINDS = ("video", "image", "audio")
# Models Pollo runs on a zero balance, so a probe would be a real, charged job
NEVER_PROBE = {"faceswap": "ran and finished on a 0 balance, priced 35 credits (2026-12-20); known ENABLED"}
SUFFIX_KIND = {
    **dict.fromkeys((".png", ".jpg", ".jpeg", ".webp"), "image"),
    ".mp4": "video",
    **dict.fromkeys((".mp3", ".wav", ".m4a"), "audio"),
}


def write(text: str) -> None:
    """One line of output."""
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


# A tiny priced request: its estimate carries the account's balance (/v1/credit/balance answers 404 for an
# account that never had a plan)
_BALANCE_PROBE = ("pollo-ai/pollo-v1-5/video", {"input": {"prompt": "a fox", "resolution": "480p", "length": 5}})


def balance(key: str) -> float | None:
    """The key's available credits, read from a free price estimate (None when Pollo doesn't say)."""
    path, payload = _BALANCE_PROBE
    resp = httpx2.post(
        f"{POLLO_PLATFORM_BASE}/v1/generation/{path}/estimate",
        json=payload,
        headers={"x-api-key": key},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    body = as_object(body_of(resp))
    left = as_object(body.get("data")).get("availableCredits", body.get("availableCredits"))
    return float(left) if isinstance(left, int | float) else None


def _media(folder: Path) -> dict[str, str]:
    """Real media Pollo can fetch, by kind: a picture and a 2 s tone on its CDN, and a public video."""
    picture = folder / "probe.png"
    Image.new("RGB", (768, 768), (180, 120, 90)).save(picture)
    sound = folder / "probe.wav"
    frames = io.BytesIO()
    with wave.open(frames, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x10" * 32000)
    sound.write_bytes(frames.getvalue())
    return {"image": cdn.upload(picture, "picture"), "audio": cdn.upload(sound, "sound"), "video": VIDEO_URL}


def _voice() -> str | None:
    """A real TTS voice id."""
    voices = as_objects(catalogue.list_voices(page_size=1).get("voices"))
    return as_str(voices[0].get("voiceId")) if voices else None


def swap_media(value: JsonValue, media: dict[str, str], voice: str | None) -> JsonValue:
    """The golden payload with its placeholder media and voice replaced by real ones."""
    if isinstance(value, dict):
        return {k: (voice if k == "voiceId" and voice else swap_media(v, media, voice)) for k, v in value.items()}
    if isinstance(value, list):
        return [swap_media(v, media, voice) for v in value]
    if isinstance(value, str) and value.startswith("http"):
        kind = SUFFIX_KIND.get(Path(value.split("?")[0]).suffix.lower())
        return media.get(kind, value) if kind else value
    return value


def classify(status: int, text: str) -> tuple[str, str]:
    """A verdict and a note from Pollo's answer."""
    low = text.lower()
    try:
        data = as_object(as_object(cast("JsonValue", json.loads(text))).get("data"))
    except ValueError:
        data = {}
    if data.get("taskId"):
        return "ENABLED", f"a job ran (it may be charged): {as_str(data.get('taskId'))}"
    if "not enabled" in low:
        return "DISABLED", "not enabled for API access"
    if "currently unavailable" in low:
        return "UNAVAILABLE", "Pollo says it's currently unavailable"
    if "credit" in low or "balance" in low or status == HTTPStatus.PAYMENT_REQUIRED:
        return "ENABLED", "refused: not enough credits"
    if status == HTTPStatus.NOT_FOUND:
        return "NOT FOUND", "404"
    return "UNKNOWN", f"HTTP {status}: {text[:160]}"


def probe(url: str, payload: JsonValue, key: str) -> tuple[str, str]:
    """Submit one request and classify the answer."""
    try:
        resp = httpx2.post(url, json=payload, headers={"x-api-key": key}, timeout=TIMEOUT)
    except httpx2.HTTPError as e:
        return "ERR", str(e)[:140]
    return classify(resp.status_code, resp.text)


class NonZeroBalanceError(RuntimeError):
    """The account holds credits, so a submit could be charged: nothing is sent."""

    def __init__(self, credits_left: float | None) -> None:
        super().__init__(f"the balance is {credits_left!r} credits; this probe runs only on an account with exactly 0")


def _requests(models: set[str] | None, kinds: tuple[str, ...]) -> list[tuple[str, str, str, JsonValue]]:
    """(kind, model, url, golden payload) for each model asked for."""
    golden = as_object(cast("JsonValue", json.loads(GOLDEN.read_text())))
    found: list[tuple[str, str, str, JsonValue]] = []
    for kind in kinds:
        for model, entry in as_object(golden.get(kind)).items():
            if model in NEVER_PROBE or (models is not None and model not in models):
                continue
            cases = as_objects(as_object(entry).get("cases"))
            payload = next((c["ok"] for c in cases if "ok" in c), None)
            url = as_str(as_object(entry).get("url"))
            if payload is not None and url:
                found.append((kind, model, url, payload))
    return found


def scan(
    key: str, models: set[str] | None = None, kinds: tuple[str, ...] = KINDS, *, echo: bool = True
) -> dict[str, dict[str, str]]:
    """Probe the models (all of these kinds, or only `models`): {model: {kind, label, verdict, note}}.

    Raises NonZeroBalanceError, sending nothing, unless the balance is exactly 0.
    """
    before = balance(key)
    if before != 0:
        raise NonZeroBalanceError(before)
    token = keyctx.set_keys({"pollo": key})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            media = _media(Path(tmp))
        voice = _voice()
    finally:
        keyctx.reset_keys(token)
    results: dict[str, dict[str, str]] = {}
    for kind, model, url, payload in _requests(models, kinds):
        verdict, note = probe(url, swap_media(payload, media, voice), key)
        label = as_str(MODEL_INFO.get(model, {}).get("label")) or model
        results[model] = {"kind": kind, "label": label, "verdict": verdict, "note": note}
        if echo:
            write(f"  {verdict:9}  {kind:5}  {model:28}  {label:30}  {note}")
        time.sleep(PAUSE)
    return results


class _Args(argparse.Namespace):
    key: str | None = None
    kind: str | None = None
    save: str | None = None


def main() -> int:
    """Probe every model of the chosen kinds; print one line each and a JSON summary."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", default=os.getenv("POLLO_API_KEY"), help="Pollo API key (or set POLLO_API_KEY)")
    ap.add_argument("--kind", choices=KINDS, help="only this kind of model (default: all)")
    ap.add_argument("--save", help="also write the verdicts to this JSON file (audit_pollo_models --verdicts reads it)")
    args = ap.parse_args(namespace=_Args())
    if not args.key:
        ap.error("no API key: pass --key or set POLLO_API_KEY")
    try:
        results = scan(args.key, kinds=(args.kind,) if args.kind else KINDS)
    except NonZeroBalanceError as e:
        write(f"STOP: {e}.")
        return 2
    verdicts = [r["verdict"] for r in results.values()]
    tally = ", ".join(f"{verdicts.count(v)} {v.lower()}" for v in sorted(set(verdicts)))
    write(f"\n{tally}. Balance after: {balance(args.key)!r}.")
    if args.save:
        Path(args.save).write_text(json.dumps(results, indent=1))
    else:
        write(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
