"""A hostile or broken server cannot make a built-in read without end."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from urllib.request import Request

import pytest

from solarr.builtins import _metadata_http, _qbittorrent, _sabnzbd
from solarr.builtins._qbittorrent import QbittorrentClient
from solarr.builtins._sabnzbd import SabnzbdClient
from solarr_plugin_api import DownloadHandle

from .conftest import QuietHandler, serve

_LIMIT = 1024


@pytest.fixture
def endless(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """A server whose every answer but a login runs past the (lowered) caps."""

    for module in (_metadata_http, _qbittorrent, _sabnzbd):
        monkeypatch.setattr(module, "_MAX_RESPONSE_BYTES", _LIMIT)

    class Handler(QuietHandler):
        def _answer(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or "0"))
            login = self.path == "/api/v2/auth/login"
            body = b"Ok." if login else b"[" + b" " * _LIMIT + b"]"
            self.send_response(200)
            if login:
                self.send_header("Set-Cookie", "SID=session-1; Path=/")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self._answer()

        def do_POST(self) -> None:
            self._answer()

    with serve(Handler) as url:
        yield url


def _qbittorrent_status(url: str) -> object:
    client = QbittorrentClient({"url": url, "username": "admin", "password": "secret"})
    return client.status(DownloadHandle("0" * 40))


def _sabnzbd_status(url: str) -> object:
    return SabnzbdClient({"url": url, "api_key": "key"}).status(DownloadHandle("job"))


def _metadata_object(url: str) -> object:
    return _metadata_http.json_request(Request(url), timeout=5)


def _metadata_array(url: str) -> object:
    return _metadata_http.json_array_request(Request(url), timeout=5)


@pytest.mark.parametrize(
    ("read", "source"),
    [
        (_qbittorrent_status, "qBittorrent"),
        (_sabnzbd_status, "SABnzbd"),
        (_metadata_object, "metadata"),
        (_metadata_array, "metadata"),
    ],
)
def test_a_response_past_the_cap_is_refused(
    endless: str, read: Callable[[str], object], source: str
) -> None:
    with pytest.raises(ValueError, match=f"{source} response exceeded {_LIMIT} bytes"):
        read(endless)


def test_a_response_at_the_cap_is_read(endless: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Positive control: the same answer, with room for it, is an empty list."""

    monkeypatch.setattr(_metadata_http, "_MAX_RESPONSE_BYTES", _LIMIT + 2)
    assert _metadata_array(endless) == ()
