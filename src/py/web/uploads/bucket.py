"""Uploading to an S3-compatible bucket (R2, Backblaze B2, Storj, MinIO, AWS…) and handing out a short-lived link.

Both the upload and the link are presigned URLs (AWS Signature Version 4, query-string form), so no SDK is needed.
Each object also asks to be deleted when its link dies (`x-amz-meta-object-expires`): Storj honours that; other
providers ignore it, and a lifecycle rule on the bucket is what clears their copies.
"""

from __future__ import annotations

import hashlib
import hmac
import mimetypes
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx2

from web.core import net_guard
from web.uploads.errors import UploadFailedError, UploadHttpError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from web.uploads.target import BucketTarget

UNSIGNED = "UNSIGNED-PAYLOAD"
EXPIRES_HEADER = "x-amz-meta-object-expires"
PUT_SECONDS = 900  # long enough to send a big video


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


@dataclass(frozen=True)
class Presign:
    """One request to presign: `headers` (lower-case names) must then be sent with it, unchanged."""

    method: str
    host: str
    path: str  # already percent-encoded
    seconds: int
    headers: Mapping[str, str]


def presign(req: Presign, target: BucketTarget, now: datetime) -> str:
    """The query string (signature included) that authorises `req` with `target`'s keys from `now`."""
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    scope = f"{day}/{target.region}/s3/aws4_request"
    signed = {"host": req.host, **req.headers}
    names = ";".join(sorted(signed))
    query = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{target.access_key}/{scope}",
        "X-Amz-Date": stamp,
        "X-Amz-Expires": str(req.seconds),
        "X-Amz-SignedHeaders": names,
    }
    canonical_query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in sorted(query.items()))
    canonical_headers = "".join(f"{k}:{signed[k].strip()}\n" for k in sorted(signed))
    request = f"{req.method}\n{req.path}\n{canonical_query}\n{canonical_headers}\n{names}\n{UNSIGNED}"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(request.encode()).hexdigest()])
    signing = _hmac(_hmac(_hmac(_hmac(f"AWS4{target.secret_key}".encode(), day), target.region), "s3"), "aws4_request")
    return f"{canonical_query}&X-Amz-Signature={hmac.new(signing, to_sign.encode(), hashlib.sha256).hexdigest()}"


def object_url(target: BucketTarget, req: Presign, now: datetime) -> str:
    """The presigned URL for `req`."""
    return f"{target.endpoint}{req.path}?{presign(req, target, now)}"


def upload(target: BucketTarget, filepath: Path) -> str:
    """Put the file in the bucket under a random name and return a link that works for `target.link_seconds`.

    Raises:
        UploadError: If the upload fails.
    """
    now = datetime.now(UTC)
    key = secrets.token_hex(16) + filepath.suffix.lower()
    gone = (now + timedelta(seconds=target.link_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    headers = {EXPIRES_HEADER: gone}
    host = target.endpoint.split("://", 1)[1]
    path = "/" + quote(f"{target.bucket}/{key}", safe="/-_.~")
    put_url = object_url(target, Presign("PUT", host, path, PUT_SECONDS, headers), now)
    kind = mimetypes.guess_type(filepath.name)[0] or "application/octet-stream"
    try:
        with filepath.open("rb") as body:
            request = net_guard.public_http.build_request(
                "PUT",
                put_url,
                content=body,
                headers={**headers, "Content-Type": kind, "Content-Length": str(filepath.stat().st_size)},
                timeout=httpx2.Timeout(60, connect=8, write=None),
            )
            resp = net_guard.send_public(net_guard.public_http, request)
    except (httpx2.HTTPError, net_guard.UnsafeURLError, OSError) as exc:
        raise UploadFailedError(exc) from exc
    if not resp.is_success:
        raise UploadHttpError(resp.status_code, resp.text)
    return object_url(target, Presign("GET", host, path, target.link_seconds, {}), now)
