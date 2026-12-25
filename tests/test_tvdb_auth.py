"""TVDB v4 bearer token refresh on HTTP 401."""

from __future__ import annotations

import json
from urllib.error import HTTPError

import pytest

from solarr.builtins._tvdb import TvdbMetadataProvider
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataLookup, MetadataQuery

from .conftest import QuietHandler, serve


def test_tvdb_refreshes_expired_bearer_token_once_and_reuses_it() -> None:
    logins: list[str] = []
    auth_headers: list[str] = []
    active_token = {"value": ""}
    expire_first = {"armed": True}

    class Handler(QuietHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            self.rfile.read(length)
            token = f"token-{len(logins) + 1}"
            logins.append(token)
            active_token["value"] = token
            payload = json.dumps({"data": {"token": token}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            header = self.headers.get("Authorization") or ""
            auth_headers.append(header)
            if header != f"Bearer {active_token['value']}":
                self.send_response(401)
                self.end_headers()
                return
            # Before the answer, which lets the client send its next request.
            if expire_first["armed"]:
                expire_first["armed"] = False
                active_token["value"] = "expired-on-server"
            payload = json.dumps(
                {"data": [{"tvdb_id": "81189", "name": "Breaking Bad", "year": "2008"}]}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with serve(Handler) as url:
        provider = TvdbMetadataProvider({"api_key": "k", "base_url": url})
        query = MetadataQuery(MetadataKind.SERIES, "Breaking Bad", limit=5)

        first = provider.search(query)
        second = provider.search(query)
        third = provider.search(query)

    assert [item.title for item in first] == ["Breaking Bad"]
    assert [item.title for item in second] == ["Breaking Bad"]
    assert [item.title for item in third] == ["Breaking Bad"]
    assert logins == ["token-1", "token-2"]
    assert auth_headers == [
        "Bearer token-1",
        "Bearer token-1",
        "Bearer token-2",
        "Bearer token-2",
    ]


def test_tvdb_stops_after_one_401_retry_and_clears_token() -> None:
    logins = 0
    gets = 0

    class Handler(QuietHandler):
        def do_POST(self) -> None:
            nonlocal logins
            length = int(self.headers.get("Content-Length") or "0")
            self.rfile.read(length)
            logins += 1
            payload = json.dumps({"data": {"token": f"token-{logins}"}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            nonlocal gets
            gets += 1
            self.send_response(401)
            self.end_headers()

    with serve(Handler) as url:
        provider = TvdbMetadataProvider({"api_key": "k", "base_url": url})
        with pytest.raises(HTTPError) as raised:
            provider.search(MetadataQuery(MetadataKind.SERIES, "Breaking Bad", limit=5))

    assert raised.value.code == 401
    assert logins == 2
    assert gets == 2
    assert provider._token is None


def test_tvdb_does_not_relogin_on_404() -> None:
    logins = 0

    class Handler(QuietHandler):
        def do_POST(self) -> None:
            nonlocal logins
            length = int(self.headers.get("Content-Length") or "0")
            self.rfile.read(length)
            logins += 1
            payload = json.dumps({"data": {"token": "token-1"}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            self.send_response(404)
            self.end_headers()

    with serve(Handler) as url:
        provider = TvdbMetadataProvider({"api_key": "k", "base_url": url})
        assert provider.search(MetadataQuery(MetadataKind.SERIES, "Missing", limit=5)) == ()
        assert (
            provider.lookup(
                MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "999999"))
            )
            is None
        )

    assert logins == 1
