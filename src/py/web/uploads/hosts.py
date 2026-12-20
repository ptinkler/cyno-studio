"""Host a local source file for a provider that accepts only a URL, where the user's upload setting says.

No setting: the provider's own upload (passed in as `default`). Otherwise the one destination the user set; if it
fails, the job stops with the reason: nothing falls back to anywhere the user didn't choose.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import httpx2

from web.core.clock import local_now
from web.core.env import public_base_url, text_env
from web.core.metadata import get_db
from web.core.resets import on_reset
from web.media import scrub
from web.media.public import selfhost_url
from web.uploads import bucket, form, served
from web.uploads.errors import HostError, UploadError
from web.uploads.target import LINK_SECONDS, MAX_LINK_SECONDS, BucketTarget, FormTarget, SelfTarget, Target, parse

log = logging.getLogger(__name__)

# A retry (or a second model on the same source) would otherwise upload the same file again. Each upload is
# remembered by (file, size, mtime, setting) for a while and reused, its link re-derived and re-checked first.
_CacheKey = tuple[str, int, int, str]
_cache: dict[_CacheKey, tuple[str, float]] = {}
_cache_lock = threading.Lock()
_CACHE_MAX = 256
REUSE_SECONDS = 600  # a form host's retention is its own business: reuse briefly, re-checked each time
DEFAULT_REUSE_SECONDS = 86400  # the provider's own upload is kept by the provider


@on_reset
def clear_url_cache() -> None:
    """Forget every remembered upload (tests, and after the setting changes)."""
    with _cache_lock:
        _cache.clear()


def _key(filepath: Path, setting: str) -> _CacheKey | None:
    try:
        st = filepath.stat()
    except OSError:
        return None
    return (str(filepath.resolve()), st.st_size, st.st_mtime_ns, setting)


def _cached(key: _CacheKey | None) -> str | None:
    if key is None:
        return None
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[1] > time.time():
            return hit[0]
        _cache.pop(key, None)
    return None


def _remember(key: _CacheKey | None, stored: str, seconds: int) -> None:
    if key is None:
        return
    with _cache_lock:
        now = time.time()
        for k in [k for k, (_, until) in _cache.items() if until <= now]:
            del _cache[k]
        if len(_cache) >= _CACHE_MAX:
            del _cache[min(_cache, key=lambda k: _cache[k][1])]
        _cache[key] = (stored, now + seconds * 0.9)  # stop reusing before the link truly lapses


def selfhost_base() -> str:
    """The public address this instance serves self-hosted files from."""
    return (text_env("UPLOAD_SELFHOST_BASE") or public_base_url()).rstrip("/")


def _store(target: Target, filepath: Path) -> tuple[str, int]:
    """Upload to `target`: what to remember (a link, or a page holding it) and for how many seconds."""
    if isinstance(target, FormTarget):
        return form.upload(target, filepath), REUSE_SECONDS
    if isinstance(target, BucketTarget):
        return bucket.upload(target, filepath), target.link_seconds
    return selfhost_url(filepath, selfhost_base(), ttl_seconds=LINK_SECONDS), LINK_SECONDS


def _hand_out(target: Target, stored: str, filepath: Path) -> str:
    """The link to give the provider now, checked to serve the file (self-host serves itself: no check)."""
    if isinstance(target, SelfTarget):
        return stored
    return served.served_link(stored, filepath.stat().st_size, filepath.name)


def upload_file(filepath: Path, setting: str, default: Callable[[Path], str]) -> str:
    """Host `filepath` where `setting` says (`default` when it's empty) and return the link.

    Raises:
        UploadError: Naming the destination and why, if the file couldn't be hosted there.
    """
    scrub.clean_file(filepath)  # nothing leaves with its metadata, wherever it goes
    target = parse(setting)
    key = _key(filepath, setting)
    if target is None:
        if url := _cached(key):
            return url
        url = default(filepath)
        _remember(key, url, DEFAULT_REUSE_SECONDS)
        return url
    try:
        return _upload_to(target, filepath, key)
    except (ValueError, httpx2.HTTPError, OSError) as exc:  # UploadError is a ValueError
        log.warning("upload to %s failed: %s", target.label, exc)
        raise HostError(target.label, exc) from exc


def _upload_to(target: Target, filepath: Path, key: _CacheKey | None) -> str:
    if stored := _cached(key):
        try:
            return _hand_out(target, stored, filepath)
        except UploadError as exc:
            log.info("%s: earlier upload no longer served (%s), uploading again", target.label, exc)
    stored, seconds = _store(target, filepath)
    url = _hand_out(target, stored, filepath)
    _remember(key, stored, seconds)
    _record(url, MAX_LINK_SECONDS if isinstance(target, FormTarget) else seconds)
    log.info("%s: uploaded", target.label)
    return url


def _record(url: str, seconds: int) -> None:
    """Note when the link dies, so stored requests are scrubbed of it afterwards."""
    try:
        get_db().record_hosted_upload(url, local_now() + timedelta(seconds=seconds))
    except Exception:  # bookkeeping must never fail an upload
        log.warning("couldn't record the hosted upload", exc_info=True)
