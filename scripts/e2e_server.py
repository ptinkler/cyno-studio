"""The app as the end-to-end tests run it: ``web.api``'s app, allowed to download from the mock providers.

Pollo and OpenRouter answer with links to the finished files, and the mock's links point at 127.0.0.1, which the
SSRF guard (``web.core.net_guard``) rightly refuses. Only ``scripts/e2e_app.py`` loads this module, after pointing
every provider at the mock; the app itself never allows a private address.
"""

import os
from urllib.parse import urlparse

from web.api import app
from web.core import net_guard

_MOCK = urlparse(os.environ["CYNO_E2E_MOCK"])
_public_address = net_guard.public_address


def _public_or_mock(url: str) -> str:
    """The mock's own address as it is; anything else through the guard's usual check."""
    parsed = urlparse(url)
    if parsed.hostname and (parsed.hostname, parsed.port) == (_MOCK.hostname, _MOCK.port):
        return parsed.hostname
    return _public_address(url)


net_guard.public_address = _public_or_mock

__all__ = ["app"]
