"""The admin VPN card's routes, against a stand-in for Gluetun's control server."""

import httpx2
import pytest
from fastapi.testclient import TestClient

from tests import jsonpath as jp
from web import vpn

pytest_plugins = ["tests.api_fixtures"]

SETTINGS = {
    "type": "wireguard",
    "provider": {"name": "surfshark", "server_selection": {"countries": ["united states"]}},
}


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """What the app PUTs to Gluetun, which answers like v3.41.3."""
    puts: list[tuple[str, str]] = []
    replies = {
        "/v1/vpn/settings": SETTINGS,
        "/v1/vpn/status": {"status": "running"},
        "/v1/publicip/ip": {"public_ip": "203.0.113.7", "country": "United States"},
    }

    def get(url: str, **_: object) -> httpx2.Response:
        return httpx2.Response(200, json=replies[url.removeprefix(vpn.GLUETUN_API)])

    def put(url: str, *, content: str, **_: object) -> httpx2.Response:
        puts.append((url.removeprefix(vpn.GLUETUN_API), content))
        return httpx2.Response(200, text="running")

    monkeypatch.setattr(vpn.httpx2, "get", get)
    monkeypatch.setattr(vpn.httpx2, "put", put)
    return puts


@pytest.mark.usefixtures("sent")
def test_status_names_the_country_and_the_choices(client: TestClient) -> None:
    """Gluetun's lowercase country is shown as the matching choice."""
    status = client.get("/api/vpn/status")
    assert jp.seq(status, "server_countries") == ["United States"]
    assert "Japan" in jp.seq(status, "choices")


def test_switching_sends_the_shape_gluetun_reads(client: TestClient, sent: list[tuple[str, str]]) -> None:
    """Gluetun answers 200 to any other shape and changes nothing."""
    assert client.put("/api/vpn/country", json={"country": "Japan"}).json()["ok"] is True
    assert sent == [("/v1/vpn/settings", '{"provider": {"server_selection": {"countries": ["Japan"]}}}')]


def test_an_unknown_country_is_refused(client: TestClient, sent: list[tuple[str, str]]) -> None:
    """Nothing is sent for a country that is not on the list."""
    assert client.put("/api/vpn/country", json={"country": "Narnia"}).status_code == 400
    assert sent == []


def test_a_refusal_is_reported(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gluetun's own words reach the card."""

    def put(*_: object, **__: object) -> httpx2.Response:
        return httpx2.Response(401, text="Unauthorized")

    monkeypatch.setattr(vpn.httpx2, "put", put)
    assert jp.obj(client.put("/api/vpn/country", json={"country": "Japan"})) == {
        "ok": False,
        "message": "Gluetun responded 401: Unauthorized",
    }
