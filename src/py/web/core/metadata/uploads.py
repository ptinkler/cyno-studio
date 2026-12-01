"""Public upload URLs and their expiry, so dead ones can be scrubbed from what the app stored."""

from datetime import datetime
from typing import cast

import sqlalchemy as sa

from web.core.clock import local_now
from web.core.metadata._base import DBBase
from web.core.metadata.models import ChatLibraryItem, ChatMessage, HostedUpload
from web.core.metadata.tenant import reset_tenant, set_tenant

_STORED_JSON = ((ChatMessage, ChatMessage.media_json), (ChatLibraryItem, ChatLibraryItem.item_json))
_MIN_URL = len("https://a.b/c")


def is_web_url(url: str) -> bool:
    """A real http(s) address: only those are scrubbed, so a stray short string can never be replaced in text."""
    return url.startswith(("http://", "https://")) and len(url) >= _MIN_URL


_BATCH = 100  # URLs per query: each adds a LIKE term, and SQLite limits how long an expression can get


class UploadMixin(DBBase):
    """Track hosted upload URLs and blank the expired ones out of stored media."""

    def record_hosted_upload(self, url: str, expires_at: datetime) -> None:
        """Remember a URL until `expires_at` (a later upload of the same URL moves it); anything else is ignored."""
        if not is_web_url(url):
            return
        with self.write_session() as session:
            row = session.get(HostedUpload, url)
            if row:
                row.expires_at = max(row.expires_at, expires_at)
            else:
                session.add(HostedUpload(url=url, expires_at=expires_at))
            session.commit()

    def expired_hosted_uploads(self) -> list[str]:
        """The remembered URLs whose host has dropped the file by now."""
        with self.read_session() as session:
            rows = session.query(HostedUpload.url).filter(HostedUpload.expires_at <= local_now()).all()
            return [r[0] for r in rows if is_web_url(r[0])]

    def scrub_hosted_uploads(self, urls: list[str], placeholder: str) -> None:
        """Replace each URL in stored messages and library items, then forget it.

        Every user's rows are cleaned (this is a system task). Each table is read once per batch of URLs,
        not once per URL.
        """
        token = set_tenant(None)  # None disables the per-tenant select filter
        try:
            with self.write_session() as session:
                for start in range(0, len(urls), _BATCH):
                    batch = urls[start : start + _BATCH]
                    for model, column in _STORED_JSON:
                        rows = session.query(model).filter(
                            sa.or_(*(column.contains(u, autoescape=True) for u in batch))
                        )
                        for row in rows:
                            text = cast("str", getattr(row, column.key))
                            for url in batch:
                                text = text.replace(url, placeholder)
                            setattr(row, column.key, text)
                    session.execute(sa.delete(HostedUpload).where(HostedUpload.url.in_(batch)))
                session.commit()
        finally:
            reset_tenant(token)
