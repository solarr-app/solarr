"""An oversized body is refused before any route reads it (security review, finding 1)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import cast

from starlette.types import Message, Receive, Scope, Send

from solarr.api.http.body_limit import MAX_BODY_BYTES, BodyLimit


def _call(
    limit: int, chunks: list[bytes], headers: list[tuple[bytes, bytes]] | None = None
) -> tuple[list[Message], list[bytes]]:
    """The messages sent back, and the body chunks the wrapped app was given."""

    sent: list[Message] = []
    read: list[bytes] = []
    pending = [
        {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
        for i, chunk in enumerate(chunks)
    ]

    async def receive() -> Message:
        return pending.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    async def app(_scope: Scope, receive: Receive, send: Send) -> None:
        while True:
            message = await receive()
            read.append(message["body"])
            if not message["more_body"]:
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    scope = cast(Scope, {"type": "http", "path": "/api/v1/session", "headers": headers or []})
    asyncio.run(BodyLimit(app, limit=limit)(scope, receive, send))
    return sent, read


def test_a_body_declared_over_the_limit_is_refused_unread() -> None:
    sent, read = _call(10, [b"x" * 11], [(b"content-length", b"11")])

    assert sent[0]["status"] == 413
    assert read == []


def test_a_streamed_body_is_refused_once_it_passes_the_limit() -> None:
    sent, read = _call(10, [b"x" * 6, b"x" * 6, b"x" * 6])

    assert sent[0]["status"] == 413
    assert len(read) == 1


def test_a_body_within_the_limit_reaches_the_route() -> None:
    sent, read = _call(10, [b"x" * 5, b"x" * 5], [(b"content-length", b"10")])

    assert sent[0]["status"] == 200
    assert b"".join(read) == b"x" * 10


def test_the_host_caps_bodies_at_the_upstream_default(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from solarr.api.app import create_app

    assert MAX_BODY_BYTES == 30_000_000
    with TestClient(
        create_app(tmp_path / "library.db", "0123456789abcdef0123456789abcdef")
    ) as client:
        answer = client.post(
            "/api/v1/session",
            content=b"x",
            headers={"content-length": str(MAX_BODY_BYTES + 1)},
        )
    assert answer.status_code == 413
