"""Thin OpenRouter client (https://openrouter.ai/docs) used by the chat mode.

Covers the three surfaces chat needs:
  • text   — POST /chat/completions (SSE streaming, tool calls)
  • image  — POST /images           (streamed SSE, base64 results)
  • video  — POST /videos           (async job: submit → poll → download /content)

Request/response shapes were taken from https://openrouter.ai/openapi.json,
not by probing the live API (probes cost real money).
"""

import base64
import json
import socket
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import cast

import httpx2

from web.auth import keyctx
from web.core import net_guard, request_log, sse
from web.core.env import text_env
from web.jsonutil import as_object, as_objects, as_strings, body_of, loads
from web.providers import cache_marks
from web.providers.specs import ImageRequest, StreamOptions, VideoRequest
from web.types import ChatChunk, JsonValue, OpenRouterCredits, VideoJob
from web.uploads.files import file_to_data_url

# Overridable so a local fake can stand in during manual testing
OPENROUTER_BASE = text_env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
CHAT_TIMEOUT = httpx2.Timeout(connect=15, read=300, write=60, pool=15)
IMAGE_TIMEOUT = httpx2.Timeout(connect=15, read=600, write=120, pool=15)
DEFAULT_TIMEOUT = httpx2.Timeout(30)


class OpenRouterError(Exception):
    """An error returned or raised by an OpenRouter request."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Carry the message plus the HTTP status, when the call got that far."""
        super().__init__(message)
        self.status = status


class ConnectionDroppedError(OpenRouterError):
    """The connection dropped while waiting; the request may still have been billed."""

    def __init__(self, waited_seconds: int, waiting_for: str, cause: Exception) -> None:
        """Say how long we waited, for what, and which network error ended it."""
        super().__init__(
            f"The connection to OpenRouter dropped after {waited_seconds}s waiting for the {waiting_for} "
            f"({type(cause).__name__}) — usually a network/VPN closing idle connections. "
            "It may still have been billed: check OpenRouter's activity before retrying."
        )


class MissingApiKeyError(OpenRouterError):
    """No OpenRouter key is set for this user."""

    def __init__(self) -> None:
        """Build the fixed message (HTTP 503)."""
        super().__init__("No OpenRouter API key set — add one in Settings → Keys", 503)


class InvalidJsonObjectError(OpenRouterError):
    """OpenRouter's reply was not a JSON object."""

    def __init__(self) -> None:
        """Build the fixed message."""
        super().__init__("OpenRouter returned an invalid JSON object")


class InvalidVideoJobError(OpenRouterError):
    """OpenRouter's video-job reply carried no job id."""

    def __init__(self) -> None:
        """Build the fixed message."""
        super().__init__("OpenRouter returned an invalid video job")


class NoImagesError(OpenRouterError):
    """An image model answered without any image."""

    def __init__(self) -> None:
        """Build the fixed message."""
        super().__init__("Image model returned no images")


class UnsafeVideoUrlError(OpenRouterError):
    """A returned video URL points somewhere we refuse to fetch."""

    def __init__(self, cause: Exception) -> None:
        """Give the reason the address was refused."""
        super().__init__(f"Refusing to fetch unsafe video URL: {cause}")


class UnsafeImageUrlError(OpenRouterError):
    """A returned image URL points somewhere we refuse to fetch."""

    def __init__(self, cause: Exception) -> None:
        """Give the reason the address was refused."""
        super().__init__(f"Refusing to fetch unsafe image URL: {cause}")


def keepalive_socket_options() -> list[tuple[int, int, int]]:
    """Enable TCP keepalive probes every 5 seconds while a request waits.

    Image and video calls can sit silent for a minute or more
    (Seedream 5.0 Pro with references:
    ~2 min), and some networks — VPNs, NAT routers, Docker hosts — drop
    connections idle that long, surfacing as httpx2.RemoteProtocolError
    "Server disconnected without sending a response".

    NB: observed cuts at ~62s on both OpenRouter and Venice through the
    Surfshark/gluetun tunnel suggest the VPN ignores these keepalive ACKs
    (they carry no payload) and times out on idle *data*. If so, tightening
    the interval won't help and the fix is at the VPN layer.
    """
    options = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    for name, value in (("TCP_KEEPIDLE", 5), ("TCP_KEEPINTVL", 5), ("TCP_KEEPCNT", 8)):
        if hasattr(socket, name):  # Linux names; other platforms keep OS defaults
            options.append((socket.IPPROTO_TCP, getattr(socket, name), value))
    return options


# One shared, thread-safe client so every OpenRouter connection gets keepalive
http_client = httpx2.Client(transport=httpx2.HTTPTransport(socket_options=keepalive_socket_options()))


@contextmanager
def _connection_guard(waiting_for: str) -> Generator[None]:
    """Translate dropped connections into errors that identify the wait duration."""
    start = time.monotonic()
    try:
        yield
    except (httpx2.RemoteProtocolError, httpx2.ReadError, httpx2.WriteError) as e:
        waited = round(time.monotonic() - start)
        raise ConnectionDroppedError(waited, waiting_for, e) from e


def get_api_key() -> str:
    """Return the configured OpenRouter API key, or an empty string."""
    return keyctx.provider_key("openrouter") or ""


def is_configured() -> bool:
    """Return whether an OpenRouter API key is configured."""
    return bool(get_api_key())


NAME: str = "openrouter"


def _cost(value: JsonValue) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def list_models(kind: str, *, refresh: bool = False) -> list[dict[str, JsonValue]]:
    """Uniform provider interface: text/image/video models (empty without a key).

    The lists aren't cached here, so `refresh` has no effect.
    """
    _ = refresh
    if not is_configured():
        return []
    lister = {"text": list_text_models, "image": list_image_models, "video": list_video_models}.get(kind)
    return lister() if lister else []  # no audio models here


def request_headers() -> dict[str, str]:
    """The headers every OpenRouter request carries (auth plus app attribution)."""
    key = get_api_key()
    if not key:
        raise MissingApiKeyError
    return {
        "Authorization": f"Bearer {key}",
        # App attribution (https://openrouter.ai/docs/app-attribution). The URL
        # is deliberately generic — OpenRouter needs one to create the app and
        # accepts localhost with a title — so the app isn't linkable to anyone.
        # Visibility only applies when the app is first created.
        "HTTP-Referer": "http://localhost",
        "X-OpenRouter-Title": "Cyno Studio",
        "X-OpenRouter-App-Visibility": "hidden",
    }


def raise_for_response(resp: httpx2.Response) -> None:
    """Raise ``OpenRouterError`` for an HTTP error reply, with OpenRouter's own explanation."""
    if resp.status_code < HTTPStatus.BAD_REQUEST:
        return
    try:
        body = body_of(resp)
        if not isinstance(body, dict):
            message = resp.text[:500]
        else:
            body_obj = as_object(body)
            err = body_obj.get("error") or {}
            err_obj = as_object(err)
            error_message = err_obj.get("message")
            message = error_message if isinstance(error_message, str) else str(err)
            # Provider errors carry the upstream message in metadata.raw and
            # the upstream's name in metadata.provider_name.
            meta = as_object(err_obj.get("metadata")) if isinstance(err, dict) else {}
            raw = meta.get("raw")
            if isinstance(raw, str) and raw not in message:
                message = f"{message}: {raw[:300]}"
            provider = meta.get("provider_name")
            if isinstance(provider, str) and provider not in message:
                message = f"[{provider}] {message}"
    except (ValueError, AttributeError):
        message = resp.text[:500]
    raise OpenRouterError(message or f"HTTP {resp.status_code}", resp.status_code)


def _get(path: str, params: dict[str, str] | None = None) -> dict[str, JsonValue]:
    resp = http_client.get(
        f"{OPENROUTER_BASE}{path}", headers=request_headers(), params=params, timeout=DEFAULT_TIMEOUT
    )
    raise_for_response(resp)
    data = body_of(resp)
    if not isinstance(data, dict):
        raise InvalidJsonObjectError
    return as_object(data)


def get_credits() -> OpenRouterCredits:
    """Return the account's total, used, and remaining credits in dollars.

    This is distinct from GET /key, which reports only this key's spending limit.
    """
    data = as_object(_get("/credits").get("data"))
    total_value, used_value = data.get("total_credits"), data.get("total_usage")
    total = float(total_value) if isinstance(total_value, int | float | str) else 0.0
    used = float(used_value) if isinstance(used_value, int | float | str) else 0.0
    return {"total_credits": total, "total_usage": used, "remaining": round(total - used, 4)}


CHAT_ENDPOINT = "/api/v1/chat/completions"


def _chats(m: dict[str, JsonValue]) -> bool:
    """Whether a /models entry answers chat completions (``:batch`` models only take the batch API)."""
    return CHAT_ENDPOINT in as_strings(m.get("endpoints") or [])


def list_text_models() -> list[dict[str, JsonValue]]:
    """Return OpenRouter text models that can chat, and their supported capabilities."""
    data = as_objects(_get("/models", {"output_modalities": "text"}).get("data", []))
    models: list[dict[str, JsonValue]] = []
    for m in data:
        model_id = m.get("id")
        if not isinstance(model_id, str) or not _chats(m):
            continue
        arch = as_object(m.get("architecture"))
        pricing = as_object(m.get("pricing"))
        params = as_strings(m.get("supported_parameters") or [])
        models.append(
            {
                "id": model_id,
                "name": m.get("name") or model_id,
                "context_length": m.get("context_length"),
                "input_modalities": arch.get("input_modalities") or ["text"],
                "supports_tools": "tools" in params,
                "prompt_price": pricing.get("prompt"),
                "completion_price": pricing.get("completion"),
                "created": m.get("created"),
            }
        )
    return models


def _image_api_models() -> list[dict[str, JsonValue]]:
    """The dedicated image-API models (not yet marked conversational)."""
    models: list[dict[str, JsonValue]] = []
    for m in as_objects(_get("/images/models").get("data", [])):
        model_id = m.get("id")
        if not isinstance(model_id, str):
            continue
        arch = as_object(m.get("architecture"))
        params = as_object(m.get("supported_parameters"))
        models.append(
            {
                "id": model_id,
                "name": m.get("name") or model_id,
                "input_modalities": arch.get("input_modalities") or ["text"],
                "aspect_ratios": as_object(params.get("aspect_ratio")).get("values"),
                "resolutions": as_object(params.get("resolution")).get("values"),
                "created": m.get("created"),
                "conversational": False,
            }
        )
    return models


def _chat_image_model_id(m: dict[str, JsonValue]) -> str | None:
    """The id of a chat model that can output text and images, else None."""
    model_id = m.get("id")
    if not isinstance(model_id, str) or not _chats(m):
        return None
    arch = as_object(m.get("architecture"))
    if not {"text", "image"} <= set(as_strings(arch.get("output_modalities") or [])):
        return None
    if model_id.startswith("openrouter/"):
        return None  # general-purpose routers (openrouter/auto), not image models
    return model_id


def _conversational_entry(m: dict[str, JsonValue], model_id: str) -> dict[str, JsonValue]:
    """A catalogue row for a chat model that is only reachable through /chat/completions."""
    arch = as_object(m.get("architecture"))
    return {
        "id": model_id,
        "name": m.get("name") or model_id,
        "input_modalities": arch.get("input_modalities") or ["text"],
        "aspect_ratios": None,
        "resolutions": None,
        "created": m.get("created"),
        "conversational": True,
    }


def list_image_models() -> list[dict[str, JsonValue]]:
    """Return image API models and chat models that can also produce images.

    Conversational models are marked as such and can receive the whole
    conversation, as the Gemini app does, instead of a lone prompt.
    """
    models = _image_api_models()
    by_id = {str(m["id"]): m for m in models}
    for m in as_objects(_get("/models", {"output_modalities": "image"}).get("data", [])):
        model_id = _chat_image_model_id(m)
        if model_id is None:
            continue
        if model_id in by_id:
            by_id[model_id]["conversational"] = True
        else:
            models.append(_conversational_entry(m, model_id))
    return models


def list_video_models() -> list[dict[str, JsonValue]]:
    """Return OpenRouter video models that can generate videos from prompts."""
    data = as_objects(_get("/videos/models").get("data", []))
    models: list[dict[str, JsonValue]] = []
    for m in data:
        # Upscalers share this catalogue but can't generate from a prompt
        if m.get("upscale_factor") or m.get("creativity"):
            continue
        model_id = m.get("id")
        if not isinstance(model_id, str):
            continue
        models.append(
            {
                "id": model_id,
                "name": m.get("name") or model_id,
                "durations": m.get("supported_durations"),
                "resolutions": m.get("supported_resolutions"),
                "aspect_ratios": m.get("supported_aspect_ratios"),
                "frame_images": m.get("supported_frame_images") or [],
                "generate_audio": m.get("generate_audio"),
                "created": m.get("created"),
            }
        )
    return models


def stream_chat(
    model: str, messages: list[dict[str, JsonValue]], options: StreamOptions | None = None
) -> Iterator[ChatChunk]:
    """Yield parsed chat-completion chunks.

    Raises OpenRouterError on pre-stream HTTP errors and on mid-stream error
    chunks.

    OpenRouter sends ": OPENROUTER PROCESSING" keep-alives while a provider
    is slow, and each one resets httpx2's read timeout — so a stalled upstream
    would otherwise hang forever. `max_seconds` caps the whole call and
    `should_stop` is polled on every line (keep-alives included), so a
    cancel is noticed within seconds even when no tokens are flowing.
    """
    options = options or StreamOptions()
    body: dict[str, JsonValue] = {
        "model": model,
        "messages": list[JsonValue](
            cache_marks.with_cache_mark(messages) if cache_marks.needs_mark(model) else messages
        ),
        "stream": True,  # usage (incl. cost) always arrives on the final chunk
    }
    if options.tools:
        body["tools"] = options.tools
        if options.tool_choice:
            body["tool_choice"] = options.tool_choice
    if options.session_id:
        body["session_id"] = options.session_id  # keeps a chat on one upstream host, whose cache has it

    with (
        request_log.logged("openrouter", "POST", "/chat/completions", body) as outcome,
        http_client.stream(
            "POST", f"{OPENROUTER_BASE}/chat/completions", headers=request_headers(), json=body, timeout=CHAT_TIMEOUT
        ) as resp,
    ):
        outcome["status"] = resp.status_code
        if resp.status_code >= HTTPStatus.BAD_REQUEST:
            resp.read()
            outcome["response"] = request_log.response_of(resp)
            raise_for_response(resp)
        chunks = sse.chat_chunks(resp.iter_lines(), OpenRouterError, options.max_seconds, options.should_stop)
        yield from request_log.chat_reply(chunks, outcome)


def _image_body(
    model: str,
    prompt: str,
    options: dict[str, JsonValue],
    input_images: list[str] | None,
) -> dict[str, JsonValue]:
    """The /images request body: set options only, streamed for text-to-image.

    Streamed so the connection carries traffic while the image renders:
    a silent request was cut at exactly 60s by something between us and
    OpenRouter (TCP keepalive didn't help). Streaming only helps if bytes
    actually flow before 60s, so we also ask for partial-image frames —
    without them the stream stays silent until the render is done and a slow
    model (Seedream ~2 min) is still cut at 60s. Only the final image is kept.
    OpenRouter rejects streaming for image-to-image (edit) requests, so
    only stream plain text-to-image — edits come back as plain JSON.
    """
    body: dict[str, JsonValue] = {"model": model, "prompt": prompt}
    body.update({k: v for k, v in options.items() if v})
    if input_images:
        body["input_references"] = [{"type": "image_url", "image_url": {"url": u}} for u in input_images]
    else:
        body["stream"] = True
        body["partial_images"] = 2  # keepalive previews; ignored if unsupported
    return body


def generate_image(req: ImageRequest) -> tuple[list[tuple[bytes, str]], float | None]:
    """Generate images and return their bytes, media types, and USD cost."""
    body = _image_body(
        req.model,
        req.prompt,
        {"aspect_ratio": req.aspect_ratio, "resolution": req.resolution, "session_id": req.session_id},
        # The Images API takes references inline, not as URLs
        [file_to_data_url(p) for p in req.ref_paths],
    )
    with (
        request_log.logged("openrouter", "POST", "/images", body) as outcome,
        _connection_guard("image"),
        http_client.stream(
            "POST", f"{OPENROUTER_BASE}/images", headers=request_headers(), json=body, timeout=IMAGE_TIMEOUT
        ) as resp,
    ):
        outcome["status"] = resp.status_code
        if resp.status_code >= HTTPStatus.BAD_REQUEST:
            resp.read()
            outcome["response"] = request_log.response_of(resp)
            raise_for_response(resp)
        if "text/event-stream" not in resp.headers.get("content-type", ""):
            resp.read()  # a provider that doesn't stream answers with plain JSON
            outcome["response"] = request_log.response_of(resp)
            return _images_from_json(as_object(body_of(resp)))
        images, cost = _images_from_stream(resp.iter_lines())
        outcome["response"] = {"images": [t for _, t in images], "cost": cost}
        return images, cost


def _images_from_json(data: dict[str, JsonValue]) -> tuple[list[tuple[bytes, str]], float | None]:
    images: list[tuple[bytes, str]] = []
    for item in as_objects(data.get("data", [])):
        encoded = item.get("b64_json")
        if not isinstance(encoded, str):
            continue
        media_type = item.get("media_type")
        images.append((base64.b64decode(encoded), media_type if isinstance(media_type, str) else "image/png"))
    if not images:
        raise NoImagesError
    usage = as_object(data.get("usage"))
    return images, _cost(usage.get("cost"))


def _stream_events(lines: Iterator[str]) -> Iterator[tuple[str, dict[str, JsonValue]]]:
    """The (event name, JSON chunk) pairs of an SSE stream, up to "[DONE]"."""
    event = ""
    for line in lines:
        if line.startswith("event:"):
            event = line[6:].strip()
            continue
        if not line.startswith("data:"):
            if not line:
                event = ""
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            return
        try:
            yield event, as_object(loads(payload))
        except json.JSONDecodeError:
            continue


def _images_from_stream(lines: Iterator[str]) -> tuple[list[tuple[bytes, str]], float | None]:
    """Extract completed images from an /images SSE stream, skipping previews and keep-alives."""
    images: list[tuple[bytes, str]] = []
    cost = None
    for event, chunk in _stream_events(lines):
        image, parsed_cost = _completed_image(chunk, event)
        if image:
            images.append(image)
        if parsed_cost is not None:
            cost = parsed_cost
    if not images:
        raise NoImagesError
    return images, cost


def _completed_image(chunk: dict[str, JsonValue], event: str) -> tuple[tuple[bytes, str] | None, float | None]:
    kind = chunk.get("type") or event
    if not isinstance(kind, str):
        kind = event
    err = chunk.get("error")
    if kind == "error" or err:
        detail = err or chunk
        message = as_object(detail).get("message")
        raise OpenRouterError(message if isinstance(message, str) else str(detail) or "Image generation failed")
    encoded = chunk.get("b64_json")
    if not kind.endswith("completed") or not isinstance(encoded, str):
        return None, None
    media_type = chunk.get("media_type")
    image = (base64.b64decode(encoded), media_type if isinstance(media_type, str) else "image/png")
    usage = as_object(chunk.get("usage"))
    return image, _cost(usage.get("cost"))


def _fetch_image(url: str) -> tuple[bytes, str]:
    """Download an image a provider linked to, guarded against SSRF (loopback/metadata/LAN)."""
    try:
        r = net_guard.get_public(http_client, url, timeout=IMAGE_TIMEOUT)
    except net_guard.UnsafeURLError as exc:
        raise UnsafeImageUrlError(exc) from exc
    r.raise_for_status()
    content_type = r.headers.get("content-type") or "image/png"
    return r.content, content_type.split(";")[0]


def _chat_image(part: dict[str, JsonValue]) -> tuple[bytes, str] | None:
    """The image a chat response part carries (a data: URL or a link), or None."""
    image_url = as_object(part.get("image_url"))
    url_value = image_url.get("url")
    url = url_value if isinstance(url_value, str) else ""
    if url.startswith("data:"):
        header, _, b64 = url.partition(",")
        return base64.b64decode(b64), header[5:].split(";")[0] or "image/png"
    return _fetch_image(url) if url else None


def _no_image_error(message: dict[str, JsonValue]) -> OpenRouterError:
    """The error for a reply without images (e.g. the model declined — its text says why)."""
    content = message.get("content")
    said = content.strip() if isinstance(content, str) else ""
    return OpenRouterError("The image model returned no image" + (f": {said[:300]}" if said else ""))


def generate_image_chat(
    model: str,
    messages: list[dict[str, JsonValue]],
    aspect_ratio: str | None = None,
    session_id: str | None = None,
) -> tuple[list[tuple[bytes, str]], float | None]:
    """Generate images with a conversational model using chat context.

    Returns image bytes and media types, plus the cost in USD.
    """
    body: dict[str, JsonValue] = {"model": model, "messages": messages, "modalities": ["image", "text"]}
    if aspect_ratio:
        body["image_config"] = {"aspect_ratio": aspect_ratio}
    if session_id:
        body["session_id"] = session_id
    with request_log.logged("openrouter", "POST", "/chat/completions", body) as outcome:
        with _connection_guard("image"):
            resp = http_client.post(
                f"{OPENROUTER_BASE}/chat/completions", headers=request_headers(), json=body, timeout=IMAGE_TIMEOUT
            )
        outcome["status"] = resp.status_code
        outcome["response"] = request_log.response_of(resp)
        raise_for_response(resp)
    data = as_object(body_of(resp))
    choices = as_objects(data.get("choices") or [])
    message = as_object(choices[0].get("message")) if choices else {}
    found = (_chat_image(part) for part in as_objects(message.get("images") or []))
    images = [image for image in found if image]
    if not images:
        raise _no_image_error(message)
    usage = as_object(data.get("usage"))
    return images, _cost(usage.get("cost"))


def submit_video(req: VideoRequest) -> VideoJob:
    """Start a video job. Returns {"id", "polling_url", "status"}.

    Takes the model, prompt, length, shape and first frame (inline, not as a path); the other inputs of a
    `VideoRequest` aren't offered here.
    """
    frames: list[JsonValue] = (
        [{"type": "image_url", "image_url": {"url": file_to_data_url(req.first_frame)}, "frame_type": "first_frame"}]
        if req.first_frame
        else []
    )
    options: dict[str, JsonValue] = {
        "duration": req.duration,
        "aspect_ratio": req.aspect_ratio,
        "resolution": req.resolution,
        "frame_images": frames,
        "session_id": req.session_id,
    }
    body: dict[str, JsonValue] = {"model": req.model, "prompt": req.prompt}
    body.update({k: v for k, v in options.items() if v})
    if req.generate_audio is not None:
        body["generate_audio"] = req.generate_audio

    with request_log.logged("openrouter", "POST", "/videos", body) as outcome:
        with _connection_guard("video job to start"):
            resp = http_client.post(
                f"{OPENROUTER_BASE}/videos", headers=request_headers(), json=body, timeout=IMAGE_TIMEOUT
            )
        outcome["status"] = resp.status_code
        outcome["response"] = request_log.response_of(resp)
        raise_for_response(resp)
    result = as_object(body_of(resp))
    job_id = result.get("id")
    if not isinstance(job_id, str):
        raise InvalidVideoJobError
    return cast("VideoJob", result)


def get_video(job_id: str) -> dict[str, JsonValue]:
    """Status: pending | in_progress | completed | failed | cancelled | expired."""
    return _get(f"/videos/{job_id}")


def download_video(job_id: str, dest: Path, index: int = 0) -> None:
    """Download a completed video job to ``dest``.

    OpenRouter answers with the file, or with a redirect to where it is stored: that address is fetched only
    if it is public, and without our key.
    """
    tmp = dest.with_suffix(dest.suffix + ".part")
    with http_client.stream(
        "GET",
        f"{OPENROUTER_BASE}/videos/{job_id}/content",
        headers=request_headers(),
        params={"index": index},
        timeout=IMAGE_TIMEOUT,
        follow_redirects=False,
    ) as resp:
        if resp.is_redirect and "location" in resp.headers:
            location = str(resp.next_request.url) if resp.next_request else resp.headers["location"]
            _download_stored(location, dest)
            return
        if resp.status_code >= HTTPStatus.BAD_REQUEST:
            resp.read()
            raise_for_response(resp)
        with tmp.open("wb") as f:
            f.writelines(resp.iter_bytes())
    tmp.replace(dest)


def _download_stored(url: str, dest: Path) -> None:
    try:
        net_guard.download_public(net_guard.public_http, url, dest, timeout=IMAGE_TIMEOUT)
    except net_guard.UnsafeURLError as exc:
        raise UnsafeVideoUrlError(exc) from exc
