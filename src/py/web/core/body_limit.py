"""Cap on the size of a request body, so the app does not depend on a proxy to refuse an enormous one.

The biggest single upload is a 200 MB video (see web/uploads/files.py); the cap leaves room for multipart overhead.
A body that announces a size over the cap is refused before it is read; one that does not (chunked) is cut off
as soon as it has sent more than the cap.
"""

from typing import cast

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY_BYTES = 210 * 1024**2
TOO_LARGE = "Request body too large"
_STATUS = 413


class _BodyTooLargeError(Exception):
    """The body being read went over the cap."""


def _announced(scope: Scope) -> int:
    """The Content-Length the client announced (0 when it sent none or something unreadable)."""
    for name, value in cast("list[tuple[bytes, bytes]]", scope.get("headers", [])):
        if name == b"content-length":
            return int(value) if value.isdigit() else 0
    return 0


class _Watch:
    """One request's traffic: bytes received so far, and whether an answer has started."""

    def __init__(self, receive: Receive, send: Send, max_bytes: int) -> None:
        """Wrap the request's receive and send."""
        self._receive = receive
        self._send = send
        self._max_bytes = max_bytes
        self._received = 0
        self.answering = False

    async def receive(self) -> Message:
        """The next message, but a body that has grown past the cap raises instead."""
        message = await self._receive()
        if message["type"] == "http.request":
            self._received += len(cast("bytes", message.get("body", b"")))
            if self._received > self._max_bytes:
                raise _BodyTooLargeError
        return message

    async def send(self, message: Message) -> None:
        """Pass a message on, noting when the answer begins."""
        self.answering = self.answering or message["type"] == "http.response.start"
        await self._send(message)


class BodyLimitMiddleware:
    """Answer 413 to a request whose body is over `max_bytes`."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        """Wrap the ASGI app this middleware sits in front of."""
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse an oversized body, announced or streamed."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
        elif _announced(scope) > self.max_bytes:
            await PlainTextResponse(TOO_LARGE, status_code=_STATUS)(scope, receive, send)
        else:
            await self._watched(scope, _Watch(receive, send, self.max_bytes), receive, send)

    async def _watched(self, scope: Scope, watch: _Watch, receive: Receive, send: Send) -> None:
        try:
            await self.app(scope, watch.receive, watch.send)
        except _BodyTooLargeError:
            if watch.answering:
                raise  # the answer is already on its way; the connection is dropped instead
            await PlainTextResponse(TOO_LARGE, status_code=_STATUS)(scope, receive, send)
