"""The captured SignalR transport used by Bazarr.

This is deliberately a small transport, not a general SignalR server.  It
implements the negotiation and JSON framing Bazarr used in the Phase 2 capture,
then exposes one subscription seam for already-projected compatibility events.
The projection belongs to the resource owner; this module only supplies the
captured ``receiveMessage`` envelope.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from collections.abc import Callable, Mapping
from contextlib import suppress
from time import monotonic
from typing import Protocol, cast

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route, WebSocketRoute
from starlette.types import Scope
from starlette.websockets import WebSocket, WebSocketDisconnect

from .kernel import EMULATED_VERSIONS, SHARED_HEADERS, SURFACES, Authenticate, unauthorized

RECORD_SEPARATOR = "\x1e"
DEFAULT_KEEPALIVE_SECONDS = 15.0
DEFAULT_QUEUE_SIZE = 32
DEFAULT_NEGOTIATE_TTL_SECONDS = 60.0
DEFAULT_MAX_NEGOTIATED = 256

ProjectedArgument = Mapping[str, object]
EventListener = Callable[[ProjectedArgument], None]
Unsubscribe = Callable[[], None]


class Subscribe(Protocol):
    """Attach one surface-scoped listener to the host's import event bus."""

    def __call__(self, surface: str, listener: EventListener) -> Unsubscribe: ...


def no_events(surface: str, listener: EventListener) -> Unsubscribe:
    """Default subscription for hosts that have not wired import events yet."""

    del surface, listener
    return lambda: None


def receive_message(argument: ProjectedArgument) -> dict[str, object]:
    """Wrap one resource-owned argument in the only captured broadcast envelope."""

    return {
        "type": 1,
        "target": "receiveMessage",
        "arguments": [dict(argument)],
    }


def _frame(payload: object) -> str:
    return json.dumps(payload, separators=(",", ":")) + RECORD_SEPARATOR


def negotiate_payload(connection_id: str) -> dict[str, object]:
    """The captured ASP.NET Core SignalR negotiate-v0 response."""

    return {
        "negotiateVersion": 0,
        "connectionId": connection_id,
        "availableTransports": [
            {"transport": "WebSockets", "transferFormats": ["Text", "Binary"]},
            {"transport": "ServerSentEvents", "transferFormats": ["Text"]},
            {"transport": "LongPolling", "transferFormats": ["Text", "Binary"]},
        ],
    }


class SignalRTransport:
    """Own negotiated IDs and the bounded queues of active SignalR clients."""

    def __init__(
        self,
        authenticate: Authenticate,
        subscribe: Subscribe = no_events,
        *,
        keepalive_seconds: float = DEFAULT_KEEPALIVE_SECONDS,
        queue_size: int = DEFAULT_QUEUE_SIZE,
        clock: Callable[[], float] = monotonic,
        negotiate_ttl_seconds: float = DEFAULT_NEGOTIATE_TTL_SECONDS,
        max_negotiated: int = DEFAULT_MAX_NEGOTIATED,
    ) -> None:
        if keepalive_seconds <= 0:
            raise ValueError("keepalive interval must be positive")
        if queue_size < 1:
            raise ValueError("queue size must be positive")
        if negotiate_ttl_seconds <= 0:
            raise ValueError("negotiate TTL must be positive")
        if max_negotiated < 1:
            raise ValueError("max negotiated IDs must be positive")
        self._authenticate = authenticate
        self._subscribe = subscribe
        self._keepalive_seconds = keepalive_seconds
        self._queue_size = queue_size
        self._clock = clock
        self._negotiate_ttl_seconds = negotiate_ttl_seconds
        self._max_negotiated = max_negotiated
        self._negotiated: dict[str, tuple[str, float]] = {}

    def _prune_negotiated(self, now: float) -> None:
        expired = [key for key, (_, expires_at) in self._negotiated.items() if expires_at <= now]
        for key in expired:
            del self._negotiated[key]

    def routes(self) -> list[BaseRoute]:
        built: list[BaseRoute] = []
        for surface in SURFACES:
            built.extend(
                (
                    Route(
                        f"/{surface}/signalr/messages/negotiate",
                        self._negotiate(surface),
                        methods=["POST"],
                    ),
                    WebSocketRoute(
                        f"/{surface}/signalr/messages",
                        self._messages(surface),
                    ),
                )
            )
        return built

    def _negotiate(self, surface: str) -> Callable[[Request], object]:
        async def endpoint(request: Request) -> Response:
            if not self._authenticate(request):
                return unauthorized()
            now = self._clock()
            self._prune_negotiated(now)
            while len(self._negotiated) >= self._max_negotiated:
                del self._negotiated[next(iter(self._negotiated))]
            connection_id = secrets.token_urlsafe(16)
            self._negotiated[connection_id] = (surface, now + self._negotiate_ttl_seconds)
            return JSONResponse(
                negotiate_payload(connection_id),
                headers={
                    "Cache-Control": "no-cache, no-store",
                    **SHARED_HEADERS,
                    "Vary": "Accept-Encoding",
                },
            )

        return endpoint

    def _messages(self, surface: str) -> Callable[[WebSocket], object]:
        async def endpoint(websocket: WebSocket) -> None:
            # The shared compatibility authenticator is HTTP-shaped, while a
            # WebSocket carries the same headers, query, and application in a
            # ``websocket`` scope.  Present that common connection data through
            # a request without changing the authenticator's public contract.
            request = Request(cast("Scope", {**websocket.scope, "type": "http"}))
            connection_id = websocket.query_params.get("id")
            if not self._authenticate(request):
                await websocket.close(code=4401)
                return
            self._prune_negotiated(self._clock())
            if connection_id is None:
                await websocket.close(code=4404)
                return
            entry = self._negotiated.get(connection_id)
            if entry is None or entry[0] != surface:
                await websocket.close(code=4404)
                return
            del self._negotiated[connection_id]

            await websocket.accept()
            try:
                handshake = await websocket.receive_text()
                if not _valid_handshake(handshake):
                    await websocket.close(code=1002)
                    return
                queue, unsubscribe = self._subscription(surface)
                try:
                    await websocket.send_text("{}" + RECORD_SEPARATOR)
                    await websocket.send_text(
                        _frame(
                            receive_message(
                                {
                                    "body": {"version": EMULATED_VERSIONS[surface]},
                                    "name": "version",
                                }
                            )
                        )
                    )
                    await self._serve(websocket, queue, request)
                finally:
                    unsubscribe()
            except WebSocketDisconnect:
                return

        return endpoint

    def _subscription(self, surface: str) -> tuple[asyncio.Queue[ProjectedArgument], Unsubscribe]:
        queue: asyncio.Queue[ProjectedArgument] = asyncio.Queue(self._queue_size)
        loop = asyncio.get_running_loop()

        def offer(argument: ProjectedArgument) -> None:
            if queue.full():
                with suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            queue.put_nowait(argument)

        def enqueue(argument: ProjectedArgument) -> None:
            loop.call_soon_threadsafe(offer, dict(argument))

        return queue, self._subscribe(surface, enqueue)

    async def _serve(
        self, websocket: WebSocket, queue: asyncio.Queue[ProjectedArgument], request: Request
    ) -> None:
        receive = asyncio.create_task(websocket.receive_text())
        event = asyncio.create_task(queue.get())
        try:
            while True:
                done, _ = await asyncio.wait(
                    (receive, event),
                    timeout=self._keepalive_seconds,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                # A connection outlives the credential it opened with: once
                # that no longer authenticates (the key was regenerated), it
                # ends rather than keep streaming to a client now locked out.
                if not self._authenticate(request):
                    await websocket.close(code=4401)
                    return
                if not done:
                    await websocket.send_text(_frame({"type": 6}))
                    continue
                if receive in done:
                    message = receive.result()
                    if not _valid_client_frames(message):
                        await websocket.close(code=1002)
                        return
                    receive = asyncio.create_task(websocket.receive_text())
                if event in done:
                    await websocket.send_text(_frame(receive_message(event.result())))
                    event = asyncio.create_task(queue.get())
        finally:
            for task in (receive, event):
                task.cancel()
                with suppress(asyncio.CancelledError, WebSocketDisconnect):
                    await task


def routes(
    authenticate: Authenticate,
    subscribe: Subscribe = no_events,
    *,
    keepalive_seconds: float = DEFAULT_KEEPALIVE_SECONDS,
    queue_size: int = DEFAULT_QUEUE_SIZE,
) -> list[BaseRoute]:
    """Build a transport for integration into the application router."""

    return SignalRTransport(
        authenticate,
        subscribe,
        keepalive_seconds=keepalive_seconds,
        queue_size=queue_size,
    ).routes()


def _valid_handshake(raw: str) -> bool:
    frames = _documents(raw)
    return frames == [{"protocol": "json", "version": 1}]


def _valid_client_frames(raw: str) -> bool:
    frames = _documents(raw)
    return bool(frames) and all(frame == {"type": 6} for frame in frames)


def _documents(raw: str) -> list[dict[str, object]]:
    if not raw.endswith(RECORD_SEPARATOR):
        return []
    documents: list[dict[str, object]] = []
    for frame in raw.split(RECORD_SEPARATOR)[:-1]:
        try:
            value = cast("object", json.loads(frame))
        except ValueError:
            return []
        if not isinstance(value, dict):
            return []
        documents.append(cast("dict[str, object]", value))
    return documents
