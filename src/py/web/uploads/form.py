"""Uploading to a host that takes a multipart form and answers with a link, whichever host it is."""

from __future__ import annotations

import re
import secrets
from collections.abc import Mapping
from typing import TYPE_CHECKING

import httpx2

from web.core import net_guard
from web.jsonutil import loads
from web.uploads.errors import NoLinkInReplyError, UploadFailedError, UploadHttpError

if TYPE_CHECKING:
    from pathlib import Path

    from web.types import JsonValue
    from web.uploads.target import FormTarget

FIELD = "file"
_LINK = re.compile(r"https?://[^\s\"'<>\\]+")
_TOKEN = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")  # a valid HTTP header name


def upload(target: FormTarget, filepath: Path) -> str:
    """Post the file and return the first link in the host's reply.

    The file goes under a random name, so its own name never leaves. Each `#key=value` pair goes as a form field
    and, where it can, as a header too: hosts read their options from one or the other.

    Raises:
        UploadError: If the upload fails or the reply holds no link.
    """
    params = dict(target.params)
    headers = {k: v for k, v in params.items() if _TOKEN.match(k) and v.isascii()}
    name = secrets.token_hex(8) + filepath.suffix.lower()
    try:
        with filepath.open("rb") as f:
            request = net_guard.public_http.build_request(
                "POST",
                target.url,
                data=params,
                files={FIELD: (name, f)},
                headers=headers,
                timeout=httpx2.Timeout(60, connect=8, write=None),  # sending a big file takes as long as it takes
            )
            resp = net_guard.send_public(net_guard.public_http, request)
    except (httpx2.HTTPError, net_guard.UnsafeURLError, OSError) as exc:
        raise UploadFailedError(exc) from exc
    if not resp.is_success:
        raise UploadHttpError(resp.status_code, resp.text)
    link = first_link(resp.text)
    if not link:
        raise NoLinkInReplyError(resp.text)
    return link


def first_link(reply: str) -> str | None:
    """The first http(s) link in a reply: the first string value that is one, for JSON; else the first in the text."""
    try:
        data = loads(reply)
    except ValueError:
        found = _LINK.search(reply)
        return found.group(0) if found else None
    return _first_in(data)


def _first_in(value: JsonValue) -> str | None:
    if isinstance(value, str):
        return value.strip() if _LINK.fullmatch(value.strip()) else None
    if isinstance(value, Mapping):
        items = list(value.values())
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return None
    for item in items:
        if link := _first_in(item):
            return link
    return None
