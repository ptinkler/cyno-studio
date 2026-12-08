"""Checking a hosted link serves the file, one byte at a time: a file is never downloaded again.

A provider that fetches a web page where the file should be fails the job, so a link is asked for its first byte
before it is handed out. A host whose link is a page (with the file linked on it) is followed to the link on that
page that serves something the same size as the upload.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from http import HTTPStatus
from urllib.parse import urljoin, urlsplit

import httpx2

from web.core import net_guard
from web.uploads.errors import (
    HostedFileStatusError,
    HostedFileUnreachableError,
    NoFileOnPageError,
)

TIMEOUT = httpx2.Timeout(15, connect=8)
MAX_CANDIDATES = 10  # links on a page worth asking about
_PAGE_TYPES = ("text/html", "application/xhtml+xml")
_RANGE_TOTAL = re.compile(r"/(\d+)\s*$")


@dataclass(frozen=True)
class Probe:
    """What a link answered when asked for its first byte."""

    status: int
    is_page: bool
    size: int | None  # the whole file's size, when the answer says


def probe(url: str) -> Probe:
    """Ask `url` for its first byte and read only the answer's headers.

    Raises:
        HostedFileUnreachableError: If the link can't be reached or isn't a public address.
    """
    try:
        with net_guard.open_public(net_guard.public_http, url, timeout=TIMEOUT, headers={"Range": "bytes=0-0"}) as r:
            kind = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
            return Probe(r.status_code, kind in _PAGE_TYPES, _size(r))
    except (httpx2.HTTPError, net_guard.UnsafeURLError) as exc:
        raise HostedFileUnreachableError(exc) from exc


def _size(resp: httpx2.Response) -> int | None:
    if resp.status_code == HTTPStatus.PARTIAL_CONTENT:
        m = _RANGE_TOTAL.search(resp.headers.get("content-range") or "")
        return int(m.group(1)) if m else None
    length = resp.headers.get("content-length") or ""
    return int(length) if length.isdigit() else None


def _ok(status: int) -> bool:
    return status in (HTTPStatus.OK, HTTPStatus.PARTIAL_CONTENT)


def served_link(url: str, size: int, name: str) -> str:
    """A link that serves the uploaded file: `url` itself, or the file's link on the page `url` is.

    `size` is the upload's size in bytes and `name` its file name (links naming it are tried first).

    Raises:
        UploadError: If neither `url` nor any link on its page serves the file.
    """
    first = probe(url)
    if not _ok(first.status):
        raise HostedFileStatusError(first.status)
    if not first.is_page:
        return url
    for link in _candidates(url, name):
        try:
            found = probe(link)
        except HostedFileUnreachableError:
            continue
        if _ok(found.status) and not found.is_page and found.size == size:
            return link
    raise NoFileOnPageError


def _page(url: str) -> str:
    try:
        resp = net_guard.get_public(net_guard.public_http, url, timeout=TIMEOUT, max_bytes=net_guard.MAX_PAGE_BYTES)
    except (httpx2.HTTPError, net_guard.UnsafeURLError) as exc:
        raise HostedFileUnreachableError(exc) from exc
    return resp.text


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del tag
        self.found += [v for k, v in attrs if k in ("href", "src") and v]


def _links(url: str) -> list[str]:
    """The page's links on its own site, in page order, without repeats or the page itself."""
    parser = _Links()
    parser.feed(_page(url))
    host = urlsplit(url).hostname
    out: list[str] = []
    for raw in parser.found:
        link = urljoin(url, raw).split("#", 1)[0]
        parts = urlsplit(link)
        if parts.scheme in ("http", "https") and parts.hostname == host and link != url and link not in out:
            out.append(link)
    return out


def _candidates(url: str, name: str) -> list[str]:
    """Up to MAX_CANDIDATES links from the page, those naming the file first."""
    links = _links(url)
    return sorted(links, key=lambda link: name not in link)[:MAX_CANDIDATES]
