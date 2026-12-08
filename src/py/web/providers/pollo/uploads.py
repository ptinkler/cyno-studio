"""Hosting local files for Pollo, which only accepts URLs: on Pollo's own upload, or where the user's setting says."""

from collections.abc import Mapping
from pathlib import Path

from web.providers.pollo import cdn
from web.providers.pollo.errors import ReferenceFileRequiredError, UploadFailedError
from web.types import JsonValue
from web.uploads import hosts as image_hosts
from web.uploads import settings as upload_settings


def upload(path: Path, what: str = "image") -> str:
    """Host a local file for Pollo: on Pollo's own upload, unless the user set an upload address."""
    try:
        return image_hosts.upload_file(path, upload_settings.current_setting(), lambda p: cdn.upload(p, what))
    except ValueError as e:
        raise UploadFailedError(what, e) from e


def upload_ref_item(item: Mapping[str, object]) -> dict[str, JsonValue]:
    """Upload one image, video, or audio reference and shape it for Pollo.

    The result has ``url``, ``name`` (when supplied), and ``type``. Upload
    URLs are cached and reused across retries.
    """
    typ = str(item.get("type") or "image")
    path = item["path"]
    if not isinstance(path, Path):
        raise ReferenceFileRequiredError
    url = upload(path, "video") if typ == "video" else upload(path, "audio") if typ == "audio" else upload(path)
    ref: dict[str, JsonValue] = {"url": url, "type": typ}
    if name := item.get("name"):
        ref["name"] = str(name)
    return ref
