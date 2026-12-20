from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins._newznab import NewznabIndexer
from solarr.builtins._qbittorrent import QbittorrentClient
from solarr.builtins._sabnzbd import SabnzbdClient
from solarr.builtins._tmdb import TmdbMetadataProvider
from solarr.builtins._tvmaze import TvmazeMetadataProvider

from .conftest import QuietHandler, serve


class _CredentialSink(QuietHandler):
    requests: ClassVar[list[tuple[str, str, str, bytes]]] = []

    def do_GET(self) -> None:
        self._capture()

    def do_POST(self) -> None:
        self._capture()

    def _capture(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        body = self.rfile.read(length)
        type(self).requests.append(
            (
                self.path,
                self.headers.get("Authorization") or "",
                self.headers.get("Cookie") or "",
                body,
            )
        )
        payload = b"{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _RedirectingCredentialServer(QuietHandler):
    target_url: ClassVar[str] = ""

    def do_GET(self) -> None:
        query = urlsplit(self.path).query
        location = f"{type(self).target_url}/sink"
        if query:
            location = f"{location}?{query}"
        self.send_response(302)
        self.send_header("Location", location)
        self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        self.rfile.read(length)
        self.send_response(302)
        self.send_header("Location", f"{type(self).target_url}/sink")
        self.end_headers()


@contextmanager
def _cross_origin_servers() -> Generator[tuple[str, type[_CredentialSink]]]:
    _CredentialSink.requests = []
    with serve(_CredentialSink) as target_url:
        _RedirectingCredentialServer.target_url = target_url
        with serve(_RedirectingCredentialServer) as source_url:
            yield source_url, _CredentialSink


def test_newznab_shaped_indexers_do_not_follow_api_key_redirects() -> None:
    with _cross_origin_servers() as (source_url, sink):
        adapter = NewznabIndexer(
            {"url": source_url, "api_key": "indexer-secret"}, protocol="usenet"
        )

        assert not adapter.probe().ok

    assert sink.requests == []


def test_sabnzbd_does_not_follow_api_key_redirects() -> None:
    with _cross_origin_servers() as (source_url, sink):
        adapter = SabnzbdClient({"url": source_url, "api_key": "sab-secret"})

        assert not adapter.probe().ok

    assert sink.requests == []


def test_metadata_http_does_not_follow_bearer_redirects() -> None:
    with _cross_origin_servers() as (source_url, sink):
        adapter = TmdbMetadataProvider(
            {
                "api_token": "metadata-secret",
                "base_url": source_url,
                "image_base_url": source_url,
            }
        )

        assert not adapter.probe().ok

    assert sink.requests == []


def test_anonymous_metadata_http_preserves_cross_origin_redirects() -> None:
    with _cross_origin_servers() as (source_url, sink):
        adapter = TvmazeMetadataProvider({"base_url": source_url})

        assert adapter.probe().ok

    assert len(sink.requests) == 1


class _QbittorrentRedirectServer(QuietHandler):
    target_url: ClassVar[str] = ""

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        body = self.rfile.read(length)
        assert parse_qs(body.decode()) == {
            "username": ["admin"],
            "password": ["qbit-secret"],
        }
        self.send_response(200)
        self.send_header("Set-Cookie", "SID=local-session; HttpOnly; path=/")
        self.send_header("Content-Length", "3")
        self.end_headers()
        self.wfile.write(b"Ok.")

    def do_GET(self) -> None:
        self.send_response(302)
        self.send_header("Location", f"{type(self).target_url}/sink")
        self.end_headers()


def test_qbittorrent_does_not_follow_authenticated_redirects() -> None:
    _CredentialSink.requests = []
    with serve(_CredentialSink) as target_url:
        _QbittorrentRedirectServer.target_url = target_url
        with serve(_QbittorrentRedirectServer) as source_url:
            adapter = QbittorrentClient(
                {"url": source_url, "username": "admin", "password": "qbit-secret"}
            )

            assert not adapter.probe().ok

    assert _CredentialSink.requests == []


class _NewznabSuccessServer(QuietHandler):
    redirect: ClassVar[bool] = False

    def do_GET(self) -> None:
        if type(self).redirect and self.path.startswith("/api?"):
            self.send_response(302)
            self.send_header("Location", f"/caps?{urlsplit(self.path).query}")
            self.end_headers()
            return
        query = parse_qs(urlsplit(self.path).query)
        assert query["apikey"] == ["indexer-secret"]
        payload = b'<?xml version="1.0"?><caps><server title="Controlled"/></caps>'
        self.send_response(200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.mark.parametrize("redirect", (False, True), ids=("direct", "same-origin-redirect"))
def test_credential_request_direct_and_same_origin_success(redirect: bool) -> None:
    _NewznabSuccessServer.redirect = redirect
    with serve(_NewznabSuccessServer) as source_url:
        adapter = NewznabIndexer(
            {"url": source_url, "api_key": "indexer-secret"}, protocol="usenet"
        )

        assert adapter.probe().ok


def test_qbittorrent_login_does_not_follow_cross_origin_redirect_with_password() -> None:
    class LoginRedirect(QuietHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length)
            assert b"password=qbit-secret" in body
            self.send_response(302)
            self.send_header("Location", f"{_RedirectingCredentialServer.target_url}/sink")
            self.end_headers()

    _CredentialSink.requests = []
    with serve(_CredentialSink) as target_url:
        _RedirectingCredentialServer.target_url = target_url
        with serve(LoginRedirect) as source_url:
            adapter = QbittorrentClient(
                {"url": source_url, "username": "admin", "password": "qbit-secret"}
            )

            assert not adapter.probe().ok

    assert _CredentialSink.requests == []
