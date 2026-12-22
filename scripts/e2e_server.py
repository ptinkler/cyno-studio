"""The app as the end-to-end tests run it: ``web.api``'s app, allowed to download from the mock providers.

Pollo and OpenRouter answer with links to the finished files, and the mock's links point at 127.0.0.1, which the
SSRF guard (``web.core.net_guard``) rightly refuses. Venice's video models are rows in code, so the mock's rows
replace them. Only ``scripts/e2e_app.py`` loads this module, after pointing every provider at the mock; the app
itself never allows a private address.

``POST /__e2e/reset`` moves the app to a new, empty data folder with no in-memory state, so no test sees another's
data. It exists only here.
"""

import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import web.core.config as config
import web.core.metadata.manager as metadata_manager
from scripts import venice_listed_rows
from tests.mock_providers import venice as mock_venice
from web.api import app
from web.core import net_guard, resets
from web.providers.venice import models as venice_models

_MOCK = urlparse(os.environ["CYNO_E2E_MOCK"])
_public_address = net_guard.public_address


def _public_or_mock(url: str) -> str:
    """The mock's own address as it is; anything else through the guard's usual check."""
    parsed = urlparse(url)
    if parsed.hostname and (parsed.hostname, parsed.port) == (_MOCK.hostname, _MOCK.port):
        return parsed.hostname
    return _public_address(url)


net_guard.public_address = _public_or_mock
venice_models.VIDEO_MODELS = mock_venice.VIDEO_MODELS
venice_models.TEXT_MODELS = venice_listed_rows.rows_of(mock_venice.MODELS["text"])
venice_models.IMAGE_MODELS = venice_listed_rows.rows_of(mock_venice.MODELS["image"])
venice_models.INPAINT_MODELS = venice_listed_rows.rows_of(mock_venice.MODELS["inpaint"])


def _reset() -> None:
    """Point the app at a new, empty data folder, as if it had just been installed."""
    data = Path(tempfile.mkdtemp(dir=os.environ["CYNO_E2E_DATA"]))
    os.environ["CYNO_CACHE_DIR"] = str(data / "cache")
    config.ROOT_DIR = data
    config.DB_PATH = data / "data" / "metadata.db"
    resets.reset_all()
    metadata_manager.swap_db_instance(None)


app.add_api_route("/__e2e/reset", _reset, methods=["POST"], include_in_schema=False)
app.router.routes.insert(0, app.router.routes.pop())  # ahead of the catch-all that serves the frontend

__all__ = ["app"]
