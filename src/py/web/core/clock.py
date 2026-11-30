"""The one way the app reads the time it stores: local wall-clock time, no timezone attached."""

from datetime import datetime


def local_now() -> datetime:
    """The current local time as a naive datetime, which is how every timestamp column is stored."""
    return datetime.now().astimezone().replace(tzinfo=None)
