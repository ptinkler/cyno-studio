"""Hosting a source file where the setting says: generic form upload, bucket, link checks, no fallback."""

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest

from tests.stubs import stub
from web.core import net_guard
from web.uploads import bucket, form, hosts, served
from web.uploads.errors import HostError, NoFileOnPageError, UploadError
from web.uploads.target import BucketTarget, FormTarget

BODY = b"0123456789"
PAGE = "https://host.example/abc/f.png"
DIRECT = "https://host.example/dl/123.sig/abc/f.png"


class _Net:
    """Stands in for the network: what each link answers to a one-byte request, and pages' HTML."""

    def __init__(self, answers: Mapping[str, tuple[int, str, int | None]], pages: dict[str, str] | None = None) -> None:
        self.answers = answers  # url -> (status, content type, whole size)
        self.pages = pages or {}
        self.asked: list[tuple[str, str | None]] = []  # (url, Range header)
        self.bodies_read = 0

    @contextmanager
    def open_public(
        self, _client: object, url: str, *, headers: Mapping[str, str] | None = None, **_kw: object
    ) -> Generator[httpx2.Response]:
        self.asked.append((url, (headers or {}).get("Range")))
        status, kind, size = self.answers[url]
        h = {"content-type": kind}
        if size is not None:
            h["content-range"] = f"bytes 0-0/{size}"
        yield httpx2.Response(status, headers=h)

    def get_public(self, _client: object, url: str, **_kw: object) -> httpx2.Response:
        self.bodies_read += 1
        return httpx2.Response(200, text=self.pages[url], headers={"content-type": "text/html"})


@pytest.fixture
def file(tmp_path: Path) -> Path:
    """A ten-byte file to upload."""
    f = tmp_path / "f.png"
    f.write_bytes(BODY)
    return f


def _net(monkeypatch: pytest.MonkeyPatch, net: _Net) -> _Net:
    monkeypatch.setattr(net_guard, "open_public", net.open_public)
    monkeypatch.setattr(net_guard, "get_public", net.get_public)
    return net


class TestServedLink:
    """Checking a link with one byte, never the whole file."""

    def test_direct_link_is_asked_for_one_byte(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A link that serves a file is handed out as it is, after a one-byte request."""
        net = _net(monkeypatch, _Net({DIRECT: (206, "image/png", 10)}))
        assert served.served_link(DIRECT, 10, "f.png") == DIRECT
        assert net.asked == [(DIRECT, "bytes=0-0")]

    def test_page_leads_to_the_link_with_the_files_size(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """On a page, the same-site link that serves something the upload's size is the one."""
        html = f'<a href="/about">x</a><img src="/logo.png"><a href="{DIRECT}">get</a>'
        answers = {
            PAGE: (200, "text/html", None),
            DIRECT: (206, "image/png", 10),
            "https://host.example/logo.png": (206, "image/png", 999),
            "https://host.example/about": (200, "text/html", None),
        }
        net = _net(monkeypatch, _Net(answers, {PAGE: html}))
        assert served.served_link(PAGE, 10, "f.png") == DIRECT
        assert all(rng == "bytes=0-0" for _, rng in net.asked)
        assert net.bodies_read == 1  # the page, never the file

    def test_other_sites_on_the_page_are_never_asked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A link to another site is not followed, so the error says no link on the page serves the file."""
        answers = {PAGE: (200, "text/html", None)}
        net = _net(monkeypatch, _Net(answers, {PAGE: '<a href="https://elsewhere.example/f.png">x</a>'}))
        with pytest.raises(NoFileOnPageError):
            served.served_link(PAGE, 10, "f.png")
        assert [u for u, _ in net.asked] == [PAGE]

    def test_error_status(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A link answering 404 is refused with its status."""
        _net(monkeypatch, _Net({DIRECT: (404, "text/plain", None)}))
        with pytest.raises(UploadError, match="HTTP 404"):
            served.served_link(DIRECT, 10, "f.png")

    def test_host_ignoring_the_range_still_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A 200 with the whole file is fine: only its headers are read."""
        _net(monkeypatch, _Net({DIRECT: (200, "video/mp4", None)}))
        assert served.served_link(DIRECT, 10, "f.mp4") == DIRECT


class TestFormReply:
    """Finding the link in whatever a host answers."""

    @pytest.mark.parametrize(
        ("reply", "link"),
        [
            ("https://litter.example/a.png\n", "https://litter.example/a.png"),
            ('{"status":"success","data":{"url":"https://t.example/x/a.png"}}', "https://t.example/x/a.png"),
            ('{"fileName":"a","downloadLink":"https://d.example/a"}', "https://d.example/a"),
            ('{"files":[{"hash":"h","url":"https://p.example/f/a.png"}]}', "https://p.example/f/a.png"),
            ('{"error":"nope"}', None),
        ],
    )
    def test_first_link(self, reply: str, link: str | None) -> None:
        """Plain text or JSON at any depth."""
        assert form.first_link(reply) == link

    def test_upload_sends_options_as_fields_and_headers_under_a_random_name(
        self, file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`#expire=600` goes as a form field and a header; the file's own name doesn't leave."""
        sent: list[httpx2.Request] = []

        def send(_client: object, request: httpx2.Request, **_kw: object) -> httpx2.Response:
            request.read()
            sent.append(request)
            return httpx2.Response(200, text='{"data":{"url":"https://h.example/a"}}')

        monkeypatch.setattr(net_guard, "send_public", send)
        link = form.upload(FormTarget("https://h.example/up", (("expire", "600"),)), file)
        assert link == "https://h.example/a"
        (req,) = sent
        assert req.headers["expire"] == "600"
        assert b'name="expire"' in req.content
        assert b'filename="f.png"' not in req.content

    def test_refusal_is_reported_with_status(self, file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A 429 says so."""
        monkeypatch.setattr(net_guard, "send_public", stub(lambda: httpx2.Response(429, text="slow down")))
        with pytest.raises(UploadError, match="HTTP 429: slow down"):
            form.upload(FormTarget("https://h.example/up", ()), file)


class TestBucket:
    """S3 presigning without an SDK."""

    def test_matches_awss_published_example(self) -> None:
        """AWS's documented presigned GET (examplebucket/test.txt, 2013-05-24) signs the same."""
        aws_example = ("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
        t = BucketTarget("https://x", "b", *aws_example, "us-east-1", 1)
        req = bucket.Presign("GET", "examplebucket.s3.amazonaws.com", "/test.txt", 86400, {})
        query = bucket.presign(req, t, datetime(2013, 5, 24, tzinfo=UTC))
        assert query.endswith("X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404")

    def test_upload_signs_the_expiry_and_links_for_the_set_time(
        self, file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The PUT carries the signed expiry header; the link lasts the target's seconds, under a random name."""
        sent: list[httpx2.Request] = []

        def send(_client: object, request: httpx2.Request, **_kw: object) -> httpx2.Response:
            sent.append(request)
            return httpx2.Response(200)

        monkeypatch.setattr(net_guard, "send_public", send)
        t = BucketTarget("https://s3.example", "media", "AK", "SK", "auto", 600)
        link = bucket.upload(t, file)
        (put,) = sent
        assert put.method == "PUT"
        assert bucket.EXPIRES_HEADER in put.headers
        assert "x-amz-meta-object-expires" in str(put.url)
        assert link.startswith("https://s3.example/media/")
        assert "X-Amz-Expires=600" in link
        assert "/f.png" not in link


class TestUploadFile:
    """The one entry point: default, the user's destination, no fallback, reuse."""

    def test_no_setting_uses_the_default_once(self, file: Path) -> None:
        """The provider's own upload, reused on a retry."""
        hosts.clear_url_cache()
        calls: list[Path] = []

        def default(p: Path) -> str:
            calls.append(p)
            return "https://pollo.example/x.png"

        assert hosts.upload_file(file, "", default) == "https://pollo.example/x.png"
        assert hosts.upload_file(file, "", default) == "https://pollo.example/x.png"
        assert len(calls) == 1

    def test_a_failure_names_the_host_and_never_falls_back(self, file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """The upload fails with the host's name; the default is not tried."""
        hosts.clear_url_cache()
        monkeypatch.setattr(net_guard, "send_public", stub(lambda: httpx2.Response(503, text="down")))
        default = stub(lambda: pytest.fail("fell back to the default"))
        with pytest.raises(HostError, match=r"^h\.example: the upload was refused with HTTP 503: down$"):
            hosts.upload_file(file, "https://h.example/up", default)

    def test_retry_reuses_the_upload_and_rechecks_the_link(self, file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A second job on the same file re-derives the link from the stored page without uploading again."""
        hosts.clear_url_cache()
        uploads: list[str] = []

        def send(_client: object, request: httpx2.Request, **_kw: object) -> httpx2.Response:
            uploads.append(str(request.url))
            return httpx2.Response(200, text=f'{{"url":"{PAGE}"}}')

        monkeypatch.setattr(net_guard, "send_public", send)
        answers = {PAGE: (200, "text/html", None), DIRECT: (206, "image/png", 10)}
        net = _net(monkeypatch, _Net(answers, {PAGE: f'<a href="{DIRECT}">x</a>'}))
        monkeypatch.setattr(hosts, "_record", stub(lambda: None))
        setting = "https://host.example/api#expire=600"
        assert hosts.upload_file(file, setting, stub(lambda: "")) == DIRECT
        assert hosts.upload_file(file, setting, stub(lambda: "")) == DIRECT
        assert len(uploads) == 1
        assert net.bodies_read == 2  # the page each time, never the file
