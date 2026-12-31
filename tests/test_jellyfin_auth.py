"""Jellyfin user-auth and Quick Connect adapter tests against a real local HTTP server."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, override

import pytest

from solarr.builtins.jellyfin import definition as jellyfin_definition
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.media_servers import MediaServerService, MediaServerUnreachable
from solarr.plugins.registry import PluginRegistry
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    AuthenticatingMediaServer,
    MediaServer,
    MediaServerUser,
    QuickConnectMediaServer,
)


class _StubJellyfinState:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str, str, dict[str, Any] | None]] = []
        self.users: list[dict[str, Any]] = [
            {"Id": "jf-alice", "Name": "Alice", "Policy": {"IsDisabled": False}},
            {"Id": "jf-disabled", "Name": "Disabled", "Policy": {"IsDisabled": True}},
        ]
        self.quick_connect_enabled = True
        self.quick_connect_status: dict[str, str | int] = {"sec-1": "pending"}
        self.fail_status: int | None = None
        self.logout_fails = False


def _start_stub(state: _StubJellyfinState) -> tuple[HTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        @override
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send(self, code: int, payload: object = None) -> None:
            self.send_response(code)
            if payload is not None:
                data = json.dumps(payload).encode()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.end_headers()

        def _read_body(self) -> dict[str, Any] | None:
            length = int(self.headers.get("Content-Length", "0"))
            if length == 0:
                return None
            return json.loads(self.rfile.read(length))

        def _handle(self) -> None:
            body = self._read_body()
            auth = self.headers.get("Authorization", "")
            state.requests.append((self.command, self.path, auth, body))
            if state.fail_status is not None:
                self._send(state.fail_status, {"error": "boom"})
                return
            if self.command == "GET" and self.path == "/Users":
                if 'Token="admin-secret"' not in auth:
                    self._send(401)
                    return
                self._send(200, state.users)
                return
            if self.command == "GET" and self.path == "/System/Info":
                self._send(200, {"Version": "10.10.0"})
                return
            if self.command == "POST" and self.path == "/Users/AuthenticateByName":
                assert 'Token="admin-secret"' not in auth
                assert 'DeviceId="solarr"' in auth
                username = (body or {}).get("Username")
                password = (body or {}).get("Pw")
                if username == "Alice" and password == "good-pw":
                    self._send(
                        200,
                        {
                            "AccessToken": "ephemeral-token-1",
                            "User": {
                                "Id": "jf-alice",
                                "Name": "AliceRenamed",
                                "Policy": {"IsDisabled": False},
                            },
                        },
                    )
                    return
                if username == "Disabled" and password == "good-pw":
                    self._send(
                        200,
                        {
                            "AccessToken": "ephemeral-token-disabled",
                            "User": {
                                "Id": "jf-disabled",
                                "Name": "Disabled",
                                "Policy": {"IsDisabled": True},
                            },
                        },
                    )
                    return
                self._send(401)
                return
            if self.command == "GET" and self.path == "/QuickConnect/Enabled":
                assert 'Token="admin-secret"' not in auth
                self._send(200, state.quick_connect_enabled)
                return
            if self.command == "POST" and self.path == "/QuickConnect/Initiate":
                assert 'Token="admin-secret"' not in auth
                self._send(200, {"Secret": "sec-1", "Code": "654321"})
                return
            if self.command == "GET" and self.path.startswith("/QuickConnect/Connect?"):
                secret = self.path.split("secret=", 1)[1]
                status = state.quick_connect_status.get(secret)
                if status in (None, "expired"):
                    self._send(404)
                    return
                self._send(200, {"Authenticated": status == "authenticated"})
                return
            if self.command == "POST" and self.path == "/Users/AuthenticateWithQuickConnect":
                secret = (body or {}).get("Secret")
                if secret == "sec-1" and state.quick_connect_status.get("sec-1") == "authenticated":
                    self._send(
                        200,
                        {
                            "AccessToken": "ephemeral-qc-token",
                            "User": {
                                "Id": "jf-alice",
                                "Name": "Alice",
                                "Policy": {"IsDisabled": False},
                            },
                        },
                    )
                    return
                self._send(404)
                return
            if self.command == "POST" and self.path == "/Sessions/Logout":
                if state.logout_fails:
                    self._send(500)
                    return
                self._send(204)
                return
            self._send(404)

        def do_GET(self) -> None:
            self._handle()

        def do_POST(self) -> None:
            self._handle()

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"


def _build_service(tmp_path: Path, base_url: str) -> MediaServerService:
    db = tmp_path / "library.db"
    migrate(db)
    engine = create_library_engine(db)
    registry: PluginRegistry[MediaServer] = PluginRegistry(
        {jellyfin_definition.manifest.plugin_id: jellyfin_definition}, ()
    )
    store = PluginInstanceStore(engine, kind=MEDIA_SERVER_KIND)
    writes = WriteCoordinator()
    service = MediaServerService(registry, store, writes, channel=InProcessPluginChannel())
    service.add(
        PluginInstance(
            None,
            "jf",
            "Jellyfin",
            jellyfin_definition.manifest.plugin_id,
            1,
            {"base_url": base_url, "api_key": "admin-secret"},
            True,
        )
    )
    return service


def test_jellyfin_adapter_user_auth_and_quick_connect(tmp_path: Path) -> None:
    state = _StubJellyfinState()
    server, url = _start_stub(state)
    try:
        adapter = jellyfin_definition.factory({"base_url": url, "api_key": "admin-secret"})
        assert isinstance(adapter, AuthenticatingMediaServer)
        assert isinstance(adapter, QuickConnectMediaServer)

        users = adapter.list_users()
        assert users == (
            MediaServerUser("jf-alice", "Alice", disabled=False),
            MediaServerUser("jf-disabled", "Disabled", disabled=True),
        )

        # Wrong password and blank inputs return None without logout.
        assert adapter.authenticate_user("", "good-pw") is None
        assert adapter.authenticate_user("Alice", "") is None
        assert adapter.authenticate_user("Alice", "wrong-pw") is None

        # Valid login returns user with fresh name and immediately logs out the token.
        authed = adapter.authenticate_user("Alice", "good-pw")
        assert authed == MediaServerUser("jf-alice", "AliceRenamed", disabled=False)
        logouts = [req for req in state.requests if req[1] == "/Sessions/Logout"]
        assert len(logouts) == 1
        assert 'Token="ephemeral-token-1"' in logouts[0][2]

        # Disabled user is refused even with a valid password, and its token is logged out.
        assert adapter.authenticate_user("Disabled", "good-pw") is None
        logouts = [req for req in state.requests if req[1] == "/Sessions/Logout"]
        assert len(logouts) == 2
        assert 'Token="ephemeral-token-disabled"' in logouts[1][2]

        # Failed logout does not prevent sign-in.
        state.logout_fails = True
        assert adapter.authenticate_user("Alice", "good-pw") == authed
        state.logout_fails = False

        # Quick Connect lifecycle: enabled -> start -> pending -> authenticated -> complete -> logout.
        assert adapter.quick_connect_enabled() is True
        challenge = adapter.start_quick_connect()
        assert challenge.code == "654321"
        assert "sec-1" not in repr(challenge)
        assert adapter.check_quick_connect("sec-1") == "pending"
        assert adapter.check_quick_connect("missing-sec") == "expired"
        state.quick_connect_status["sec-1"] = "authenticated"
        assert adapter.check_quick_connect("sec-1") == "authenticated"
        qc_user = adapter.complete_quick_connect("sec-1")
        assert qc_user == MediaServerUser("jf-alice", "Alice", disabled=False)
        assert any(
            'Token="ephemeral-qc-token"' in req[2]
            for req in state.requests
            if req[1] == "/Sessions/Logout"
        )

        # Server 5xx raises rather than returning None.
        state.fail_status = 502
        with pytest.raises(RuntimeError, match="HTTP 502"):
            adapter.authenticate_user("Alice", "super-secret-password")
        with pytest.raises(RuntimeError, match="HTTP 502"):
            adapter.check_quick_connect("very-secret-qc")
    finally:
        server.shutdown()


def test_media_server_service_wraps_failures_and_redacts_secrets(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    state = _StubJellyfinState()
    server, url = _start_stub(state)
    try:
        service = _build_service(tmp_path, url)
        assert service.auth_keys() == ("jf",)
        assert service.is_auth_capable("jf") is True
        assert service.supports_quick_connect("jf") is True
        assert len(service.auth_sources()) == 1

        state.fail_status = 503
        with pytest.raises(MediaServerUnreachable, match="Could not reach Jellyfin"):
            service.authenticate_user("jf", "Alice", "do-not-log-this-pw")
        with pytest.raises(MediaServerUnreachable, match="Could not reach Jellyfin"):
            service.check_quick_connect("jf", "do-not-log-this-secret")
        assert "do-not-log-this-pw" not in caplog.text
        assert "do-not-log-this-secret" not in caplog.text
    finally:
        server.shutdown()
