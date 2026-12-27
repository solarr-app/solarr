"""Compress what the host sends, once at build time or as it leaves (ADR-0086)."""

from __future__ import annotations

from typing import override

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipResponder, IdentityResponder
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from solarr.compat.kernel import on_compat_surface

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

    wildcard = 0.0
    for entry in ",".join(Headers(scope=scope).getlist("accept-encoding")).split(","):
        name, *parameters = (part.strip().lower() for part in entry.split(";"))
        if name == coding:
            return _weight(parameters)
        if name == "*":
            wildcard = _weight(parameters)
    return wildcard


def _weight(parameters: list[str]) -> float:
    for parameter in parameters:
        name, _, value = parameter.partition("=")
        if name.strip() == "q":
            try:
                return float(value)
            except ValueError:
                return 0.0
    return 1.0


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
        _vary_on_encoding(response.headers)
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
            except HTTPException as error:
                if error.status_code != 404:
                    raise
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
    - leaves a compatibility answer without ``Vary`` alone. Upstream's error
      pipeline sits outside its compression, so those answers never negotiate.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        compat = on_compat_surface(scope)
        encoded_by_app = False
        left_alone = False

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            async def before_compression(message: Message) -> None:
                nonlocal encoded_by_app, left_alone
                if message["type"] == "http.response.start":
                    headers = MutableHeaders(scope=message)
                    encoded_by_app = "content-encoding" in headers
                    left_alone = compat and not encoded_by_app and "vary" not in headers
                    if left_alone:
                        # The responder skips a body that states its encoding.
                        headers["Content-Encoding"] = "identity"
                await send(message)

            await self.app(scope, receive, before_compression)

        async def after_compression(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if left_alone:
                    del headers["Content-Encoding"]
                elif "vary" in headers or (message["status"] == 304 and not compat):
                    _vary_on_encoding(headers)
                if "content-encoding" in headers and not encoded_by_app:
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
        await responder(scope, receive, after_compression)
