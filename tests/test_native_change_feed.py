"""The change feed as a transport: authenticated, streamed, and framed as SSE.

The feed's value is entirely in a browser being able to hold it open, so what
matters at this boundary is that the same credential every other native read
requires is required here too, that the response starts before it ends, and that
what comes down the wire is parseable by an ordinary SSE reader rather than by a
client written against this host in particular.

Driven over ASGI directly rather than through ``TestClient``: that client runs
the whole application call to completion before handing back a response, which a
stream that is only useful while it stays open never reaches.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import Depends, FastAPI, HTTPException
from starlette.types import Message, Scope

from solarr.accounts.service import SESSION_TOUCH_INTERVAL
from solarr.api import change_feed
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.changefeed import ChangeFeed
from solarr.host import HostApiKey
from solarr.media import LibraryTarget

from .conftest import enable_requests

API_KEY = "api-secret"
HEADERS = {"X-Api-Key": API_KEY}

TARGET = LibraryTarget("movie", "arrival")

#: Long enough that a loaded machine is not the reason a test fails, short
#: enough that a genuinely broken stream fails the run rather than hanging it.
PATIENCE_SECONDS = 10.0


def _scope(headers: dict[str, str], path: str = "/api/v1/events") -> Scope:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
        "client": ("127.0.0.1", 51234),
        "server": ("testserver", 80),
    }


async def _read_stream(
    app: FastAPI,
    headers: dict[str, str],
    wanted: int,
    provoke: Callable[[], None] | None = None,
) -> tuple[Message, list[dict[str, Any]]]:
    """Hold the stream open until ``wanted`` notices have arrived, then hang up.

    ``provoke`` is repeated rather than performed once: a subscriber attaches
    when its request reaches the host, not when this test asked for one, and the
    feed replays nothing to a reader that was not yet there.
    """

    disconnected = asyncio.Event()
    started: Message = {}
    body = bytearray()

    async def receive() -> Message:
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        if message["type"] == "http.response.start":
            started.update(message)
        elif message["type"] == "http.response.body":
            body.extend(cast(bytes, message.get("body", b"")))

    task = asyncio.create_task(app(_scope(headers), receive, send))
    try:
        deadline = asyncio.get_running_loop().time() + PATIENCE_SECONDS
        while asyncio.get_running_loop().time() < deadline:
            if task.done():
                break
            if provoke is not None:
                await asyncio.to_thread(provoke)
            if len(_notices(body)) >= wanted:
                break
            await asyncio.sleep(0.02)
    finally:
        disconnected.set()
        await asyncio.wait_for(task, PATIENCE_SECONDS)
    return started, _notices(body)


def _notices(body: bytearray) -> list[dict[str, Any]]:
    """Every complete ``data:`` line, read the way any SSE parser reads them."""

    notices: list[dict[str, Any]] = []
    for line in body.decode(errors="ignore").splitlines():
        if line.startswith("data:"):
            notices.append(json.loads(line.removeprefix("data:").strip()))
    return notices


def _host(app: FastAPI) -> Runtime:
    runtime = app.state.runtime
    assert isinstance(runtime, Runtime)
    return runtime


def test_the_change_feed_requires_the_same_credential_every_other_read_does(
    tmp_path: Path,
) -> None:
    async def run() -> list[int]:
        app = create_app(tmp_path / "solarr.db", API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            unauthenticated, _ = await _read_stream(app, {}, wanted=1)
            wrong, _ = await _read_stream(app, {"X-Api-Key": "wrong"}, wanted=1)
            return [unauthenticated["status"], wrong["status"]]

    assert asyncio.run(run()) == [401, 401]


@pytest.mark.parametrize("accepted", [{}, {"Accept-Encoding": "gzip, deflate, br"}])
def test_a_write_reaches_a_reader_holding_the_stream_open(
    tmp_path: Path, accepted: dict[str, str]
) -> None:
    """One monitoring edit, seen by a browser that never asked for it.

    Browsers always offer compression, which would hold notices back (ADR-0086).
    """

    async def run() -> tuple[Message, list[dict[str, Any]]]:
        app = create_app(tmp_path / "solarr.db", API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            host = _host(app)

            def edit() -> None:
                host.details.set_monitoring(TARGET, monitored=False)

            return await _read_stream(app, HEADERS | accepted, wanted=4, provoke=edit)

    started, notices = asyncio.run(run())

    assert started["status"] == 200
    headers = {name.decode(): value.decode() for name, value in started["headers"]}
    assert headers["content-type"].startswith("text/event-stream")
    # A proxy that buffers this response makes the feed useless without making
    # it look broken, which is the failure worth stating at the transport.
    assert headers["x-accel-buffering"] == "no"
    assert "content-encoding" not in headers

    # One edit, the four reads it made stale, and the target named only on the
    # notice that addresses a single target rather than a whole list.
    assert [notice["scope"] for notice in notices[:4]] == [
        "library",
        "overview",
        "calendar",
        "target",
    ]
    assert [(notice["owner"], notice["key"]) for notice in notices[:4]] == [
        (None, None),
        (None, None),
        (None, None),
        ("movie", "arrival"),
    ]
    # Numbered, ascending, and not from one: the edit that provoked these is
    # repeated until it lands on an attached reader, and the notices published
    # before this one connected are gone rather than replayed. That is the
    # design — a reader that missed something refetches, it does not resume.
    sequence = [notice["seq"] for notice in notices[:4]]
    assert sequence == sorted(sequence)
    assert len(set(sequence)) == 4


async def _read_after(
    app: FastAPI,
    headers: dict[str, str],
    change: Callable[[], None],
    publish: Callable[[], None],
) -> tuple[list[dict[str, Any]], bool]:
    """What a reader already attached receives after ``change``, and whether it was cut off."""

    disconnected = asyncio.Event()
    body = bytearray()

    async def receive() -> Message:
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        if message["type"] == "http.response.body":
            body.extend(cast(bytes, message.get("body", b"")))

    task = asyncio.create_task(app(_scope(headers), receive, send))
    try:
        async with asyncio.timeout(PATIENCE_SECONDS):
            while not _notices(body):
                await asyncio.to_thread(publish)
                await asyncio.sleep(0.02)
            # Let what those edits published arrive before counting from here.
            seen = -1
            while seen != len(_notices(body)):
                seen = len(_notices(body))
                await asyncio.sleep(0.2)
            await asyncio.to_thread(change)
            await asyncio.to_thread(publish)
            while not task.done() and len(_notices(body)) == seen:
                await asyncio.wait([task], timeout=0.02)
            ended = task.done()
    finally:
        disconnected.set()
        await asyncio.wait_for(task, PATIENCE_SECONDS)
    return _notices(body)[seen:], ended


@pytest.mark.parametrize(
    ("change", "delivered"),
    [
        ("requester", False),
        # The role alone, with the session left in place: the permission is
        # checked, not only that somebody is still signed in.
        ("requester, session kept", False),
        ("editor", True),
    ],
)
def test_open_stream_sends_nothing_after_the_session_ends(
    tmp_path: Path, change: str, delivered: bool
) -> None:
    async def run() -> tuple[list[dict[str, Any]], bool]:
        database = tmp_path / "solarr.db"
        enable_requests(database)
        app = create_app(database, API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            host = _host(app)
            admin = host.accounts.create("admin", "correct horse", "admin")
            host.accounts.create("other", "correct horse", "admin")
            token = host.accounts.open_session(admin.id)

            def apply() -> None:
                if change == "requester, session kept":
                    with closing(sqlite3.connect(database)) as connection, connection:
                        connection.execute(
                            "UPDATE users SET role = 'requester' WHERE id = ?", (admin.id,)
                        )
                else:
                    host.accounts.update(admin.id, role=change, keeping=token)

            def publish() -> None:
                host.details.set_monitoring(TARGET, monitored=False)

            return await _read_after(app, {"Cookie": f"solarr_session={token}"}, apply, publish)

    notices, ended = asyncio.run(run())

    assert (bool(notices), ended) == (delivered, not delivered)


def test_open_stream_sends_nothing_after_the_key_is_regenerated(tmp_path: Path) -> None:
    async def run() -> tuple[list[dict[str, Any]], bool]:
        app = create_app(tmp_path / "solarr.db", frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            host = _host(app)
            key = app.state.host_key

            def publish() -> None:
                host.details.set_monitoring(TARGET, monitored=False)

            return await _read_after(app, {"X-Api-Key": key.value}, key.regenerate, publish)

    assert asyncio.run(run()) == ([], True)


@pytest.mark.parametrize("frontend", [False, True])
def test_disconnect_during_a_burst_closes_quietly(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, frontend: bool
) -> None:
    async def run() -> None:
        frontend_root = tmp_path / "frontend"
        if frontend:
            frontend_root.mkdir()
            (frontend_root / "index.html").write_text("<html></html>")
        app = create_app(tmp_path / "solarr.db", API_KEY, frontend_root=frontend_root)
        async with app.router.lifespan_context(app):
            host = _host(app)
            disconnected = asyncio.Event()
            delivered = asyncio.Event()

            async def receive() -> Message:
                await disconnected.wait()
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                if message["type"] == "http.response.body" and message.get("body"):
                    delivered.set()
                    disconnected.set()
                    # The socket reader goes away while more notices are being
                    # forwarded. Let the transport observe its disconnect.
                    await asyncio.sleep(0)

            async with asyncio.timeout(PATIENCE_SECONDS):
                task = asyncio.create_task(app(_scope(HEADERS), receive, send))
                while not delivered.is_set() and not task.done():
                    await asyncio.to_thread(host.details.set_monitoring, TARGET, monitored=False)
                    await asyncio.sleep(0.001)
                await task
            assert delivered.is_set()

    with caplog.at_level(logging.ERROR):
        asyncio.run(run())
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_switching_requests_announces_on_the_change_feed(tmp_path: Path) -> None:
    async def run() -> list[dict[str, Any]]:
        app = create_app(tmp_path / "solarr.db", API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            host = _host(app)
            notices, ended = await _read_after(
                app,
                HEADERS,
                lambda: None,
                lambda: host.request_switch.set_enabled(True),
            )
            assert not ended
            return notices

    notices = asyncio.run(run())
    assert [notice["scope"] for notice in notices] == ["requests"]


def test_disconnect_while_events_are_queued_closes_quietly_without_leaking_subscriber(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Client disconnect while events are backed up must not raise BrokenResourceError."""

    async def run() -> int:
        app = create_app(tmp_path / "solarr.db", API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            host = _host(app)
            disconnected = asyncio.Event()
            delivered = asyncio.Event()

            async def receive() -> Message:
                await disconnected.wait()
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                if message["type"] == "http.response.body" and message.get("body"):
                    delivered.set()
                    # Slow consumer: let the producer fill its buffer and block
                    # on send before the client hangs up.
                    await asyncio.sleep(0.05)
                    disconnected.set()

            async with asyncio.timeout(PATIENCE_SECONDS):
                task = asyncio.create_task(app(_scope(HEADERS), receive, send))
                while not delivered.is_set() and not task.done():
                    await asyncio.to_thread(host.details.set_monitoring, TARGET, monitored=False)
                    await asyncio.sleep(0.005)
                for _ in range(5):
                    await asyncio.to_thread(host.details.set_monitoring, TARGET, monitored=False)
                await task
            assert delivered.is_set()
            return app.state.change_feed.subscribers

    with caplog.at_level(logging.ERROR):
        remaining = asyncio.run(run())
    assert remaining == 0
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_disconnect_during_keepalive_closes_quietly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Idle keepalives are emitted and disconnecting during them leaves no error or leak."""

    monkeypatch.setattr(change_feed, "CHANGE_FEED_IDLE_SECONDS", 0.02)

    async def run() -> tuple[list[bytes], int]:
        app = create_app(tmp_path / "solarr.db", API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            disconnected = asyncio.Event()
            keepalives: list[bytes] = []

            async def receive() -> Message:
                await disconnected.wait()
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                if message["type"] == "http.response.body":
                    chunk = cast(bytes, message.get("body", b""))
                    if chunk.startswith(b":"):
                        keepalives.append(chunk)
                        # Hold send open across another keepalive interval before disconnecting.
                        await asyncio.sleep(0.05)
                        disconnected.set()

            async with asyncio.timeout(PATIENCE_SECONDS):
                await app(_scope(HEADERS), receive, send)
            return keepalives, app.state.change_feed.subscribers

    with caplog.at_level(logging.ERROR):
        keepalives, remaining = asyncio.run(run())
    assert keepalives
    assert remaining == 0
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_genuine_error_inside_change_feed_is_still_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Unexpected failures inside the feed still surface and log an error."""

    async def run() -> tuple[bool, int]:
        database = tmp_path / "solarr.db"
        enable_requests(database)
        app = create_app(database, API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            host = _host(app)
            admin = host.accounts.create("admin", "correct horse", "admin")
            token = host.accounts.open_session(admin.id)
            disconnected = asyncio.Event()
            delivered = asyncio.Event()

            async def receive() -> Message:
                await disconnected.wait()
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                if message["type"] == "http.response.body" and message.get("body"):
                    delivered.set()

            def broken_principal(_token: str) -> Any:
                raise RuntimeError("account store broke")

            task = asyncio.create_task(
                app(_scope({"Cookie": f"solarr_session={token}"}), receive, send)
            )
            raised = False
            try:
                async with asyncio.timeout(PATIENCE_SECONDS):
                    while not delivered.is_set() and not task.done():
                        await asyncio.to_thread(
                            host.details.set_monitoring, TARGET, monitored=False
                        )
                        await asyncio.sleep(0.01)
                    monkeypatch.setattr(host.accounts, "principal", broken_principal)
                    await asyncio.to_thread(host.details.set_monitoring, TARGET, monitored=False)
                    try:
                        await task
                    except* RuntimeError as group:
                        raised = any("account store broke" in str(exc) for exc in group.exceptions)
            finally:
                disconnected.set()
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            return raised, app.state.change_feed.subscribers

    with caplog.at_level(logging.ERROR):
        raised, remaining = asyncio.run(run())
    assert raised is True
    assert remaining == 0
    errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert any("/api/v1/events failed unexpectedly" in record.getMessage() for record in errors)


def test_asgi_2_4_disconnect_during_keepalive_closes_quietly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """ASGI 2.4+ transport errors on send end the stream cleanly without logging an error."""

    monkeypatch.setattr(change_feed, "CHANGE_FEED_IDLE_SECONDS", 0.02)

    async def run() -> int:
        app = create_app(tmp_path / "solarr.db", API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            scope = _scope(HEADERS)
            scope["asgi"] = {"version": "3.0", "spec_version": "2.4"}

            async def receive() -> Message:
                await asyncio.sleep(PATIENCE_SECONDS)
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                if message["type"] == "http.response.body":
                    raise BrokenPipeError("client closed socket")

            async with asyncio.timeout(PATIENCE_SECONDS):
                await app(scope, receive, send)
            return app.state.change_feed.subscribers

    with caplog.at_level(logging.ERROR):
        remaining = asyncio.run(run())
    assert remaining == 0
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_session_renewal_cookie_is_sent_on_change_feed_connect(tmp_path: Path) -> None:
    """Opening /api/v1/events with a due-for-renewal session preserves Set-Cookie."""

    async def run() -> Message:
        database = tmp_path / "solarr.db"
        enable_requests(database)
        app = create_app(database, API_KEY, frontend_root=tmp_path / "no-spa")
        async with app.router.lifespan_context(app):
            host = _host(app)
            admin = host.accounts.create("admin", "correct horse", "admin")
            token = host.accounts.open_session(admin.id)
            stale = int(SESSION_TOUCH_INTERVAL.total_seconds()) + 60
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute(
                    "UPDATE user_sessions SET last_used_at = datetime('now', ? || ' seconds')",
                    (f"-{stale}",),
                )
            started: Message = {}
            disconnected = asyncio.Event()

            async def receive() -> Message:
                await disconnected.wait()
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                if message["type"] == "http.response.start":
                    started.update(message)
                    disconnected.set()

            async with asyncio.timeout(PATIENCE_SECONDS):
                await app(_scope({"Cookie": f"solarr_session={token}"}), receive, send)
            return started

    started = asyncio.run(run())
    assert started["status"] == 200
    set_cookies = [
        value.decode() for name, value in started["headers"] if name.lower() == b"set-cookie"
    ]
    assert any("solarr_session=" in header for header in set_cookies)


def test_change_feed_honours_included_router_dependencies_and_overrides(tmp_path: Path) -> None:
    """Custom SSE route preserves FastAPI's effective router dependencies and overrides."""

    def guard() -> None:
        raise HTTPException(status_code=418, detail="blocked by router")

    async def run(*, override_guard: bool) -> int:
        app = FastAPI()
        app.include_router(
            change_feed.build_router(changes=ChangeFeed(), host_key=HostApiKey(tmp_path, API_KEY)),
            dependencies=[Depends(guard)],
        )
        if override_guard:
            app.dependency_overrides[guard] = lambda: (_ for _ in ()).throw(
                HTTPException(status_code=451, detail="blocked by override")
            )
        started: Message = {}

        async def receive() -> Message:
            return {"type": "http.disconnect"}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.start":
                started.update(message)

        await app(_scope(HEADERS), receive, send)
        return int(started["status"])

    assert asyncio.run(run(override_guard=False)) == 418
    assert asyncio.run(run(override_guard=True)) == 451
