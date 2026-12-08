"""Putting a file on Pollo's own CDN, for the endpoints that only fetch from there (speech to text)."""

import mimetypes
from pathlib import Path

import httpx2

from web.auth import keyctx
from web.core.config import POLLO_API_TIMEOUT, POLLO_PLATFORM_BASE
from web.jsonutil import as_object, as_str, body_of
from web.media import scrub
from web.providers.pollo.errors import UploadFailedError

UPLOAD_TIMEOUT = 300  # a long clip over a slow line


def upload(path: Path, what: str) -> str:
    """Upload ``path`` and return its videocdn.pollo.ai URL.

    POST /file/sign hands back a presigned PUT URL (20 minutes) and the URL the file is then served at.
    """
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    scrub.clean_file(path)
    try:
        resp = httpx2.post(
            f"{POLLO_PLATFORM_BASE}/file/sign",
            json={"action": "upload", "filename": path.name, "type": kind},
            headers={"x-api-key": keyctx.provider_key("pollo") or ""},
            timeout=POLLO_API_TIMEOUT,
        )
        resp.raise_for_status()
        signed = as_object(as_object(body_of(resp)).get("data"))
        sign, served = as_str(signed.get("sign")), as_str(signed.get("accessURL"))
        if not sign or not served:
            raise UploadFailedError(what, ValueError("Pollo gave no upload address"))
        with path.open("rb") as body:
            put = httpx2.put(
                sign,
                content=body,
                headers={"Content-Type": kind, "Content-Length": str(path.stat().st_size)},
                timeout=UPLOAD_TIMEOUT,
            )
        put.raise_for_status()
    except (httpx2.HTTPError, ValueError, OSError) as e:
        raise UploadFailedError(what, e) from e
    return served
