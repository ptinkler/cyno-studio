"""The app refuses an oversized request body itself, announced or streamed, without a proxy's help."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from web.core.body_limit import TOO_LARGE, BodyLimitMiddleware

CAP = 1000


@pytest.fixture
def small_app() -> TestClient:
    """An app whose one route reads the whole body, behind a 1000-byte cap."""
    app = FastAPI()
    app.add_middleware(BodyLimitMiddleware, max_bytes=CAP)

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    return TestClient(app, raise_server_exceptions=False)


def test_a_body_within_the_cap_passes(small_app: TestClient) -> None:
    """A body of exactly the cap is read in full."""
    r = small_app.post("/echo", content=b"x" * CAP)
    assert r.json() == {"bytes": CAP}


def test_an_announced_oversize_body_is_refused_unread(small_app: TestClient) -> None:
    """Content-Length over the cap answers 413 before the route runs."""
    r = small_app.post("/echo", content=b"x" * (CAP + 1))
    assert r.status_code == 413
    assert r.text == TOO_LARGE


def test_a_streamed_oversize_body_is_cut_off(small_app: TestClient) -> None:
    """A chunked body that never announces a size is stopped once it has sent more than the cap."""

    def chunks() -> Iterator[bytes]:
        for _ in range(5):
            yield b"x" * 300

    r = small_app.post("/echo", content=chunks())
    assert r.status_code == 413
