"""Run the app for the end-to-end tests: temporary data folders, dev login, providers pointed at the mock.

``python -m scripts.e2e_app [--port 5057] [--mock http://127.0.0.1:5056]``. Serves the built frontend
(``src/js/dist``), so build it first. Nothing here reaches a real provider: every base URL is the mock's, and only
the mock's address is let through the download guard (``scripts/e2e_server.py``).

Nothing is taken from the machine it runs on: ``.env`` is not read and app settings in the shell are dropped.
"""

import argparse
import os
import signal
import tempfile

import dotenv
import uvicorn

from tests.app_env import APP_ENV


class _Args(argparse.Namespace):
    """The parsed command line."""

    port: int = 5057
    mock: str = "http://127.0.0.1:5056"


def main() -> None:
    """Set the environment, then start the app (imported after, since it reads the environment on import)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5057)
    parser.add_argument("--mock", default="http://127.0.0.1:5056")
    args = parser.parse_args(namespace=_Args())
    for name in APP_ENV:
        os.environ.pop(name, None)
    dotenv.load_dotenv = _no_dotenv  # before the app is imported, which is when it would read .env
    # uvicorn re-raises the signal that stopped it: ignore it, so the folder below is still removed
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    with tempfile.TemporaryDirectory(prefix="cyno-e2e-", ignore_cleanup_errors=True) as data:
        os.environ.update(
            {
                "CYNO_E2E_DATA": data,  # each test gets an empty folder in here (scripts/e2e_server.py)
                "CYNO_DATA_DIR": data,
                "CYNO_DB_DIR": data,
                "CYNO_CACHE_DIR": f"{data}/cache",
                "DEV_LOGIN": "1",
                "DEV_EMAIL": "e2e@local",
                "CYNO_VIDEO_POLL_SECONDS": "0.5",
                "CYNO_POLLO_POLL_SECONDS": "0.5",
                "VENICE_BASE_URL": f"{args.mock}/venice/api/v1",
                "OPENROUTER_BASE_URL": f"{args.mock}/openrouter/api/v1",
                "POLLO_BASE_URL": f"{args.mock}/pollo/api/platform",
                "CYNO_E2E_MOCK": args.mock,
            }
        )
        uvicorn.run("scripts.e2e_server:app", host="127.0.0.1", port=args.port, log_level="warning")


def _no_dotenv(*_args: object, **_kwargs: object) -> bool:
    """Stand in for ``dotenv.load_dotenv``: load nothing."""
    return False


if __name__ == "__main__":
    main()
