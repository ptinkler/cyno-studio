"""Sending a file to the user's own upload address (a form host or a bucket)."""

from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import httpx2

from web.core import net_guard
from web.uploads.errors import UploadFailedError, UploadHttpError

TIMEOUT = httpx2.Timeout(60, connect=8, write=None)  # sending a big file takes as long as it takes


def send_file(filepath: Path, request_for: Callable[[BinaryIO], httpx2.Request]) -> httpx2.Response:
    """Send the request `request_for` builds around the open file, to its public address; the successful reply.

    Raises:
        UploadFailedError: If it could not be sent.
        UploadHttpError: If the host answered with an error.
    """
    try:
        with filepath.open("rb") as f:
            resp = net_guard.send_public(net_guard.public_http, request_for(f))
    except (httpx2.HTTPError, net_guard.UnsafeURLError, OSError) as exc:
        raise UploadFailedError(exc) from exc
    if not resp.is_success:
        raise UploadHttpError(resp.status_code, resp.text)
    return resp
