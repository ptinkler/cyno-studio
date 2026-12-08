"""Where a user's source uploads go, read from the one setting they type.

Empty: the provider's own upload (Pollo's). `self`: this instance serves the file. `s3://…`: an S3-compatible
bucket. Any other `https://…`: a host that takes a form upload and answers with a link; `key=value` pairs after a
`#` are sent along (the part after `#` never leaves Cyno as part of the address).
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

SELF = "self"
MIN_LINK_SECONDS = 60
LINK_SECONDS = 900  # how long a signed link (bucket, self-host) works
MAX_LINK_SECONDS = 3600  # the user's rule: nothing stays reachable longer than an hour


class BadTargetError(ValueError):
    """The upload setting can't be read (the message says why)."""


@dataclass(frozen=True)
class FormTarget:
    """A host that takes a multipart form upload and answers with a link."""

    url: str
    params: tuple[tuple[str, str], ...]

    @property
    def label(self) -> str:
        """The host's name, for messages."""
        return urlsplit(self.url).hostname or self.url


@dataclass(frozen=True)
class BucketTarget:
    """An S3-compatible bucket, reached by path-style URLs."""

    endpoint: str  # https://host[:port]
    bucket: str
    access_key: str
    secret_key: str
    region: str
    link_seconds: int

    @property
    def label(self) -> str:
        """The endpoint and bucket, never the keys."""
        return f"{urlsplit(self.endpoint).hostname}/{self.bucket}"


@dataclass(frozen=True)
class SelfTarget:
    """This instance serves the file through a signed, expiring link."""

    label: str = "self-host"


Target = FormTarget | BucketTarget | SelfTarget


def parse(value: str) -> Target | None:
    """The target a setting names, or None for the provider's own upload.

    Raises:
        BadTargetError: If the setting isn't empty, `self`, an `s3://` address or an `https://` address.
    """
    value = value.strip()
    if not value:
        return None
    if value.lower() == SELF:
        return SelfTarget()
    parts = urlsplit(value)
    if parts.scheme == "s3":
        return _bucket(value)
    if parts.scheme != "https" or not parts.hostname:
        msg = "use an https:// upload address, an s3:// bucket, or self"
        raise BadTargetError(msg)
    address = value.split("#", 1)[0]
    return FormTarget(address, tuple(parse_qsl(parts.fragment, keep_blank_values=True)))


def _bucket(value: str) -> BucketTarget:
    parts = urlsplit(value)
    bucket = parts.path.strip("/")
    if not (parts.username and parts.password and parts.hostname and bucket) or "/" in bucket:
        msg = "write a bucket as s3://ACCESS_KEY:SECRET_KEY@endpoint/bucket (percent-encode / or @ in a key)"
        raise BadTargetError(msg)
    query = dict(parse_qsl(parts.query))
    try:
        seconds = int(query.get("expires", LINK_SECONDS))
    except ValueError:
        seconds = 0
    if not MIN_LINK_SECONDS <= seconds <= MAX_LINK_SECONDS:
        msg = f"expires must be between {MIN_LINK_SECONDS} and {MAX_LINK_SECONDS} seconds"
        raise BadTargetError(msg)
    port = f":{parts.port}" if parts.port else ""
    return BucketTarget(
        endpoint=f"https://{parts.hostname}{port}",
        bucket=bucket,
        access_key=unquote(parts.username),
        secret_key=unquote(parts.password),
        region=query.get("region", "us-east-1"),
        link_seconds=seconds,
    )
