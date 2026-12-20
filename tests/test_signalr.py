from __future__ import annotations

import json
from collections.abc import Callable, Generator
from contextlib import contextmanager
from threading import Thread
from typing import cast

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from solarr.compat.kernel import EMULATED_VERSIONS, credential
from solarr.compat.signalr import EventListener, SignalRTransport, receive_message

API_KEY = "0123456789abcdef0123456789abcdef"
RS = "\x1e"


class Events:
    def __init__(self) -> None:
        self.listeners: dict[str, EventListener] = {}
        self.removed: list[str] = []

    def subscribe(self, surface: str, listener: EventListener) -> Callable[[], None]:
        self.listeners[surface] = listener

        def unsubscribe() -> None:
            self.listeners.pop(surface, None)
            self.removed.append(surface)

        return unsubscribe


def authenticated(request: Request) -> bool:
    return credential(request) == API_KEY


@contextmanager
def client(
    *, events: Events | None = None, keepalive_seconds: float = 15.0
) -> Generator[TestClient]:
    transport = SignalRTransport(
        authenticated,
        Events().subscribe if events is None else events.subscribe,
        keepalive_seconds=keepalive_seconds,
        queue_size=2,
    )
    with TestClient(Starlette(routes=transport.routes())) as started:
        yield started


def negotiate(started: TestClient, surface: str) -> str:
    response = started.post(f"/{surface}/signalr/messages/negotiate?access_token={API_KEY}")
    assert response.status_code == 200
    payload = cast("dict[str, object]", response.json())
    connection_id = payload["connectionId"]
    assert isinstance(connection_id, str)
    return connection_id


def test_negotiate_is_the_captured_v0_response_and_query_token_auth() -> None:
    with client() as started:
        assert started.post("/sonarr/signalr/messages/negotiate").status_code == 401
        response = started.post(f"/sonarr/signalr/messages/negotiate?access_token={API_KEY}")

    assert response.headers["content-type"] == "application/json"
    assert "x-application-version" not in response.headers
    payload = response.json()
    assert payload["negotiateVersion"] == 0
    assert isinstance(payload["connectionId"], str)
    assert payload["availableTransports"] == [
        {"transport": "WebSockets", "transferFormats": ["Text", "Binary"]},
        {"transport": "ServerSentEvents", "transferFormats": ["Text"]},
        {"transport": "LongPolling", "transferFormats": ["Text", "Binary"]},
    ]


@pytest.mark.parametrize("surface", ("sonarr", "radarr"))
def test_handshake_and_initial_version_match_the_capture(surface: str) -> None:
    with client() as started:
        connection_id = negotiate(started, surface)
        with started.websocket_connect(
            f"/{surface}/signalr/messages?access_token={API_KEY}&id={connection_id}"
        ) as websocket:
            websocket.send_text('{"protocol": "json", "version": 1}' + RS)
            assert websocket.receive_text() == "{}" + RS
            assert json.loads(websocket.receive_text().removesuffix(RS)) == receive_message(
                {"body": {"version": EMULATED_VERSIONS[surface]}, "name": "version"}
            )


def test_negotiated_ids_are_one_use_and_surface_scoped() -> None:
    with client() as started:
        connection_id = negotiate(started, "sonarr")
        with (
            pytest.raises(WebSocketDisconnect),
            started.websocket_connect(
                f"/radarr/signalr/messages?access_token={API_KEY}&id={connection_id}"
            ),
        ):
            pass
        with started.websocket_connect(
            f"/sonarr/signalr/messages?access_token={API_KEY}&id={connection_id}"
        ) as websocket:
            websocket.send_text('{"protocol":"json","version":1}' + RS)
            websocket.receive_text()
            websocket.receive_text()
        with (
            pytest.raises(WebSocketDisconnect),
            started.websocket_connect(
                f"/sonarr/signalr/messages?access_token={API_KEY}&id={connection_id}"
            ),
        ):
            pass


def test_ping_keepalive_import_projection_and_disconnect_cleanup() -> None:
    events = Events()
    with client(events=events, keepalive_seconds=0.02) as started:
        connection_id = negotiate(started, "radarr")
        with started.websocket_connect(
            f"/radarr/signalr/messages?access_token={API_KEY}&id={connection_id}"
        ) as websocket:
            websocket.send_text('{"protocol":"json","version":1}' + RS)
            websocket.receive_text()
            websocket.receive_text()
            assert json.loads(websocket.receive_text().removesuffix(RS)) == {"type": 6}
            websocket.send_text('{"type":6}' + RS)
            publisher = Thread(
                target=events.listeners["radarr"],
                args=({"body": {"imported": True}, "name": "download"},),
            )
            publisher.start()
            publisher.join()
            assert json.loads(websocket.receive_text().removesuffix(RS)) == receive_message(
                {"body": {"imported": True}, "name": "download"}
            )

    assert events.listeners == {}
    assert events.removed == ["radarr"]


def test_an_open_connection_ends_once_its_credential_stops_authenticating() -> None:
    """A regenerated host key locks out an open socket too (ADR-0066)."""

    keys = [API_KEY]

    def current(request: Request) -> bool:
        return credential(request) == keys[0]

    transport = SignalRTransport(current, Events().subscribe, keepalive_seconds=0.02)
    with TestClient(Starlette(routes=transport.routes())) as started:
        connection_id = negotiate(started, "sonarr")
        with started.websocket_connect(
            f"/sonarr/signalr/messages?access_token={API_KEY}&id={connection_id}"
        ) as websocket:
            websocket.send_text('{"protocol":"json","version":1}' + RS)
            websocket.receive_text()
            websocket.receive_text()
            assert json.loads(websocket.receive_text().removesuffix(RS)) == {"type": 6}
            keys[0] = "regenerated"
            with pytest.raises(WebSocketDisconnect) as closed:
                while True:
                    websocket.receive_text()
    assert closed.value.code == 4401


def test_negotiated_ids_expire_and_cap_evicts_oldest() -> None:
    """Abandoned negotiate IDs must expire and obey max_negotiated."""

    now = [100.0]
    transport = SignalRTransport(
        authenticated,
        Events().subscribe,
        clock=lambda: now[0],
        negotiate_ttl_seconds=10.0,
        max_negotiated=2,
    )
    with TestClient(Starlette(routes=transport.routes())) as started:
        expiring = negotiate(started, "sonarr")
        now[0] = 110.0
        with (
            pytest.raises(WebSocketDisconnect) as expired_close,
            started.websocket_connect(
                f"/sonarr/signalr/messages?access_token={API_KEY}&id={expiring}"
            ),
        ):
            pass
        assert expired_close.value.code == 4404

        first = negotiate(started, "sonarr")
        second = negotiate(started, "sonarr")
        third = negotiate(started, "sonarr")
        with (
            pytest.raises(WebSocketDisconnect) as evicted_close,
            started.websocket_connect(
                f"/sonarr/signalr/messages?access_token={API_KEY}&id={first}"
            ),
        ):
            pass
        assert evicted_close.value.code == 4404
        with started.websocket_connect(
            f"/sonarr/signalr/messages?access_token={API_KEY}&id={second}"
        ) as ws:
            ws.send_text('{"protocol":"json","version":1}' + RS)
            ws.receive_text()
        with started.websocket_connect(
            f"/sonarr/signalr/messages?access_token={API_KEY}&id={third}"
        ) as ws:
            ws.send_text('{"protocol":"json","version":1}' + RS)
            ws.receive_text()
