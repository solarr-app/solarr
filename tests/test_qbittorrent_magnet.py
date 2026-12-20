"""Direct magnet: URLs in qBittorrent adapter."""

from __future__ import annotations

import base64
from urllib.parse import parse_qs

import pytest

from solarr.builtins._qbittorrent import QbittorrentClient
from solarr_plugin_api import DownloadHandle, DownloadRequest, Release

from .conftest import QuietHandler, serve

_HEX_HASH = "0123456789abcdef0123456789abcdef01234567"
_B32_HASH = base64.b32encode(bytes.fromhex(_HEX_HASH)).decode("ascii")


def test_add_accepts_direct_hex_and_base32_magnet_urls() -> None:
    captured: list[tuple[str, str, dict[str, list[str]]]] = []

    class Handler(QuietHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length).decode()
            if self.path == "/api/v2/auth/login":
                self.send_response(200)
                self.send_header("Set-Cookie", "SID=session-1; Path=/")
                self.send_header("Content-Length", "3")
                self.end_headers()
                self.wfile.write(b"Ok.")
                return
            captured.append((self.path, self.headers.get("Content-Type") or "", parse_qs(body)))
            self.send_response(200)
            self.send_header("Content-Length", "3")
            self.end_headers()
            self.wfile.write(b"Ok.")

    with serve(Handler) as url:
        client = QbittorrentClient(
            {"url": url, "username": "admin", "password": "secret", "category": "solarr"}
        )
        for digest in (_HEX_HASH, _B32_HASH):
            magnet = f"magnet:?xt=urn:btih:{digest}&dn=Example"
            handle = client.add(DownloadRequest(Release("Example", magnet, protocol="torrent")))
            assert handle == DownloadHandle(_HEX_HASH)

    assert len(captured) == 2
    for path, content_type, form in captured:
        assert path == "/api/v2/torrents/add"
        assert content_type == "application/x-www-form-urlencoded"
        assert form["category"] == ["solarr"]
        assert form["urls"][0].startswith("magnet:?xt=urn:btih:")


@pytest.mark.parametrize(
    "bad_url",
    [
        "magnet:?xt=urn:btih:not-a-hash",
        "magnet:?dn=NoHash",
        "file:///tmp/release.torrent",
    ],
)
def test_add_rejects_invalid_magnet_and_non_http_urls_without_calling_client(bad_url: str) -> None:
    calls: list[str] = []

    class Handler(QuietHandler):
        def do_POST(self) -> None:
            calls.append(self.path)
            self.send_response(200)
            self.send_header("Set-Cookie", "SID=session-1; Path=/")
            self.send_header("Content-Length", "3")
            self.end_headers()
            self.wfile.write(b"Ok.")

    with serve(Handler) as url:
        client = QbittorrentClient({"url": url, "username": "admin", "password": "secret"})
        with pytest.raises(ValueError):
            client.add(DownloadRequest(Release("Example", bad_url, protocol="torrent")))

    assert calls == []
