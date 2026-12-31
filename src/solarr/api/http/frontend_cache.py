"""Frontend cache and security headers without wrapping or buffering response streams."""

from __future__ import annotations

import base64
import hashlib
from html.parser import HTMLParser
from pathlib import Path
from typing import override

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from solarr.compat.vocabulary import ANSWERED_SURFACES


class _InlineScriptCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._capturing = False
        self._chunks: list[str] = []
        self.scripts: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "script":
            return
        if any(name.lower() == "src" for name, _ in attrs):
            return
        self._capturing = True
        self._chunks = []

    @override
    def handle_data(self, data: str) -> None:
        if self._capturing:
            self._chunks.append(data)

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._capturing:
            body = "".join(self._chunks)
            if body:
                self.scripts.append(body)
            self._capturing = False
            self._chunks = []


def content_security_policy(index_html: Path | None) -> str:
    """Build a strict same-origin CSP allowing inline scripts baked into ``index.html``."""

    hashes: list[str] = []
    if index_html is not None and index_html.is_file():
        collector = _InlineScriptCollector()
        collector.feed(index_html.read_text(encoding="utf-8"))
        for body in collector.scripts:
            digest = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode("ascii")
            hashes.append(f"'sha256-{digest}'")
    script_src = " ".join(("'self'", *hashes))
    return (
        "default-src 'self'; "
        f"script-src {script_src}; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self'; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "frame-src https://www.youtube-nocookie.com; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "form-action 'self'; "
        "frame-ancestors 'none'"
    )


_COMPAT_ROOTS = tuple(f"/{surface}" for surface in sorted(ANSWERED_SURFACES))


def _is_compat_path(path: str) -> bool:
    lowered = path.lower()
    return any(lowered == root or lowered.startswith(f"{root}/") for root in _COMPAT_ROOTS)


class SecurityHeaders:
    """Set security headers on native and web-client responses without buffering streams."""

    def __init__(self, app: ASGIApp, *, csp: str) -> None:
        self.app = app
        self._csp = csp

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _is_compat_path(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        async def send_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                if headers.get("content-type", "").startswith("text/html"):
                    headers.setdefault("Content-Security-Policy", self._csp)
            await send(message)

        await self.app(scope, receive, send_headers)


class FrontendCachePolicy:
    """Change only the response headers, leaving streaming teardown to ASGI.

    BaseHTTPMiddleware introduces another memory stream around every response.
    With FastAPI's SSE producer, a disconnect can close that receiver before
    the producer is cancelled. Header policy needs no such stream.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_headers(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] == 200:
                headers = MutableHeaders(scope=message)
                if scope["path"].startswith("/assets/"):
                    headers["Cache-Control"] = "public, max-age=31536000, immutable"
                elif scope["path"].endswith(".webmanifest") or headers.get(
                    "content-type", ""
                ).startswith("text/html"):
                    headers["Cache-Control"] = "no-cache"
            await send(message)

        await self.app(scope, receive, send_headers)
