"""Direct magnet: URLs in qBittorrent adapter."""

from __future__ import annotations

import base64
from urllib.error import HTTPError
from urllib.parse import parse_qs

import pytest

from solarr.builtins._qbittorrent import QbittorrentClient
from solarr_plugin_api import (
    DownloadHandle,
    DownloadRequest,
    Release,
    ReleaseFetchError,
    call_deadline,
    deadline_remaining,
)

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
        with pytest.raises(ReleaseFetchError):
            client.add(DownloadRequest(Release("Example", bad_url, protocol="torrent")))

    assert calls == []


def _send_file(handler: QuietHandler, payload: bytes) -> None:
    handler.send_response(200)
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)


class _FailingLinks(QuietHandler):
    """An indexer whose links fail in several ways, beside a client refusing every add."""

    def do_GET(self) -> None:
        if self.path.startswith("/not-a-torrent"):
            _send_file(self, b"<html")
            return
        if self.path.startswith("/nested"):
            _send_file(self, b"d4:info" + b"l" * 5000)
            return
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "gopher:/s3cret/release.torrent")
            self.end_headers()
            return
        self.send_response(500)
        self.end_headers()

    def do_POST(self) -> None:
        self.send_response(500)
        self.end_headers()


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("/dead/s3cret", "HTTP 500 Internal Server Error"),
        ("/not-a-torrent/s3cret", "the link did not return a torrent file"),
        ("/nested/s3cret", "the link did not return a torrent file"),
        ("/redirect/s3cret", "HTTP 302 Found"),
        # http.client's own message for this quotes the path.
        ("/with space/s3cret", "InvalidURL"),
    ],
)
def test_a_failing_download_link_is_the_releases_fault_and_is_not_quoted(
    path: str, reason: str
) -> None:
    with serve(_FailingLinks) as url:
        client = QbittorrentClient({"url": url, "username": "admin", "password": "secret"})
        with pytest.raises(ReleaseFetchError) as raised:
            client.add(DownloadRequest(Release("Example", url + path, protocol="torrent")))

    assert str(raised.value) == reason


def _add_from_silent_link(port: int, timeout: str) -> None:
    client = QbittorrentClient(
        {"url": "http://127.0.0.1:9", "username": "a", "password": "b", "timeout": timeout}
    )
    link = f"http://127.0.0.1:{port}/t"
    client.add(DownloadRequest(Release("Example", link, protocol="torrent")))


def test_a_download_link_that_never_answers_is_the_releases_fault(silent_port: int) -> None:
    with pytest.raises(ReleaseFetchError, match="did not answer in time"):
        _add_from_silent_link(silent_port, "0.2")


def test_a_failing_client_is_not_reported_as_a_failed_fetch() -> None:
    magnet = f"magnet:?xt=urn:btih:{_HEX_HASH}"
    with serve(_FailingLinks) as url:
        client = QbittorrentClient({"url": url, "username": "admin", "password": "secret"})
        with pytest.raises(HTTPError):
            client.add(DownloadRequest(Release("Example", magnet, protocol="torrent")))


def test_a_link_that_outlasts_the_whole_call_still_reports_itself(silent_port: int) -> None:
    with call_deadline(2):
        with pytest.raises(ReleaseFetchError):
            _add_from_silent_link(silent_port, "30")
        remaining = deadline_remaining()

    assert remaining is not None and remaining > 0


def test_a_file_qbittorrent_calls_no_torrent_is_the_releases_fault() -> None:
    class Handler(QuietHandler):
        def do_GET(self) -> None:
            _send_file(self, b"d4:infod4:name1:aee")

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or "0"))
            login = self.path == "/api/v2/auth/login"
            self.send_response(204 if login else 415)
            if login:
                self.send_header("Set-Cookie", "SID=session-1; Path=/")
            self.send_header("Content-Length", "0")
            self.end_headers()

    with serve(Handler) as url:
        client = QbittorrentClient({"url": url, "username": "admin", "password": "secret"})
        with pytest.raises(ReleaseFetchError, match="no valid torrent"):
            client.add(DownloadRequest(Release("Example", f"{url}/t", protocol="torrent")))
