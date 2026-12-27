"""Compress what the host sends, once at build time or as it leaves (ADR-0086)."""

from __future__ import annotations

from typing import override

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipResponder, IdentityResponder
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from solarr.compat.kernel import negotiates_encoding

#: Below about this size the answer fits one packet either way.
MINIMUM_SIZE = 1024
#: Level 9 takes over twice as long for a few percent.
GZIP_LEVEL = 5

#: The copies ``frontend/compress-assets.ts`` writes beside each asset, best first.
_PRECOMPRESSED = (("br", ".br"), ("gzip", ".gz"))


def coding_quality(scope: Scope, coding: str) -> float:
    """How much the client wants ``coding``; 0 when it refuses it or does not say.

    A client that sends no ``Accept-Encoding`` formally accepts anything, but in
    practice cannot decode it, so it counts as not saying.
    """

    weights: dict[str, str] = {}
    for entry in ",".join(Headers(scope=scope).getlist("accept-encoding")).split(","):
        name, _, weight = (part.strip() for part in entry.lower().partition(";"))
        weights.setdefault(name, weight)
    weight = weights.get(coding, weights.get("*", "q=0"))
    try:
        return float(weight.removeprefix("q=")) if weight else 1.0
    except ValueError:
        return 0.0


def _vary_on_encoding(headers: MutableHeaders) -> None:
    """Name ``Accept-Encoding`` in ``Vary`` exactly once, keeping the rest."""

    names = [name.strip() for value in headers.getlist("vary") for name in value.split(",")]
    kept = [name for name in names if name and name.lower() != "accept-encoding"]
    headers["Vary"] = ", ".join((*kept, "Accept-Encoding"))


class PrecompressedFiles(StaticFiles):
    """Serve the ``.br`` or ``.gz`` copy of a file to a client that accepts it.

    Each copy is a file of its own to Starlette, so its ETag, length and ranges
    describe the bytes actually sent. ``mimetypes`` reads past both suffixes,
    which keeps the original's media type.
    """

    @override
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await self._compressed(path, scope) or await super().get_response(path, scope)
        response.headers["Vary"] = "Accept-Encoding"
        return response

    async def _compressed(self, path: str, scope: Scope) -> Response | None:
        wanted = [
            (quality, coding, suffix)
            for coding, suffix in _PRECOMPRESSED
            if (quality := coding_quality(scope, coding)) > 0
        ]
        # Stable, so Brotli wins a tie.
        for _, coding, suffix in sorted(wanted, key=lambda choice: -choice[0]):
            try:
                response = await super().get_response(path + suffix, scope)
            except HTTPException:
                # The plain file answers instead, or refuses for itself.
                continue
            if response.status_code != 304:
                response.headers["Content-Encoding"] = coding
            return response
        return None


class ResponseCompression:
    """Starlette's gzip, with the header rules it leaves to the application.

    Starlette's responders decide what to compress: nothing already encoded,
    partial, small, in a compressed image format or streamed as events. Around them this

    - honours ``gzip;q=0``;
    - names ``Accept-Encoding`` in ``Vary`` once, also on a 304;
    - weakens the ETag of a body it compressed and withdraws ``Accept-Ranges``,
      which both describe the uncompressed bytes;
    - leaves alone an answer that does not negotiate its encoding.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def app(scope: Scope, receive: Receive, compress: Send) -> None:
            onward = compress

            async def route(message: Message) -> None:
                nonlocal onward
                if message["type"] == "http.response.start":
                    headers = Headers(raw=message["headers"])
                    if "content-encoding" in headers or not negotiates_encoding(scope, headers):
                        onward = send
                await onward(message)

            await self.app(scope, receive, route)

        async def send_compressed(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if "vary" in headers or message["status"] == 304:
                    _vary_on_encoding(headers)
                if "content-encoding" in headers:
                    del headers["Accept-Ranges"]
                    etag = headers.get("etag")
                    if etag is not None and not etag.startswith("W/"):
                        headers["ETag"] = f"W/{etag}"
            await send(message)

        responder = (
            GZipResponder(app, MINIMUM_SIZE, GZIP_LEVEL)
            if coding_quality(scope, "gzip") > 0
            else IdentityResponder(app, MINIMUM_SIZE)
        )
        await responder(scope, receive, send_compressed)
