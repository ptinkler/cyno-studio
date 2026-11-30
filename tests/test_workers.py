"""Background work runs as the conversation's owner, so its queries are scoped and its rows stamped."""

import pytest

from web.auth.passwords import hash_password
from web.chat.workers import with_owner_keys
from web.core import metadata
from web.core.metadata import MetadataDB, current_tenant

pytest_plugins = ["tests.api_fixtures"]


@with_owner_keys
def _tenant_seen(_conv_id: str) -> str | None:
    return current_tenant()


@pytest.mark.usefixtures("client")
def test_a_worker_runs_as_the_chats_owner(db: MetadataDB) -> None:
    """The owner's tenant is bound while the worker runs, and the caller's context is restored after."""
    owner = db.create_local_admin("owner@x.com", hash_password("longenough1"))
    token = metadata.set_tenant(owner.id)
    try:
        conv = db.create_conversation()
    finally:
        metadata.reset_tenant(token)

    outside = metadata.set_tenant(None)  # a poller thread starts with no tenant at all
    try:
        assert _tenant_seen(conv.id) == owner.id
        assert current_tenant() is None
    finally:
        metadata.reset_tenant(outside)


@pytest.mark.usefixtures("client")
def test_a_chat_with_no_owner_leaves_the_tenant_alone(db: MetadataDB) -> None:
    """Legacy rows without an owner have nobody to run as: the context is left as it was."""
    outside = metadata.set_tenant(None)
    try:
        conv = db.create_conversation()
        assert _tenant_seen(conv.id) is None
    finally:
        metadata.reset_tenant(outside)
