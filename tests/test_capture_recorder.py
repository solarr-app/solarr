"""The recording proxy's own behaviour, HTTP and WebSocket.

The capture harness in ``docker/capture/`` produces the fixtures every
compatibility surface is characterized from, so the proxy itself needs evidence
that it relays traffic untouched and journals what crossed it. The SignalR event
feed Bazarr depends on travels over a WebSocket, which the proxy tunnels rather
than proxies (PLAN Phase 2 slice 2.0).
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import socket
import socketserver
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO, cast, override

import pytest
from docker.capture import recorder
from docker.capture.recorder import Frame, Journal, read_frame, read_head, serve

from .conftest import QuietHandler
from .conftest import serve as serve_http

HANDSHAKE_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TEXT = 0x1
CLOSE = 0x8


def encode(opcode: int, payload: bytes, *, mask: bool) -> bytes:
    """One frame on the wire. Clients must mask; servers must not."""

    if len(payload) > 125:
        raise ValueError("the fixtures here stay inside a one-byte length")
    header = bytes((0x80 | opcode, (0x80 if mask else 0) | len(payload)))
    if not mask:
        return header + payload
    key = b"\x01\x02\x03\x04"
    masked = bytes(byte ^ key[index % 4] for index, byte in enumerate(payload))
    return header + key + masked


class EchoUpstream(socketserver.ThreadingTCPServer):
    """A WebSocket upstream that completes the handshake and echoes one reply."""

    allow_reuse_address = True
    daemon_threads = True


class EchoHandler(socketserver.StreamRequestHandler):
    @override
    def handle(self) -> None:
        stream = cast("BinaryIO", self.rfile)
        raw = bytearray()
        while not raw.endswith(b"\r\n\r\n"):
            chunk = stream.read(1)
            if not chunk:
                return
            raw += chunk
        key = ""
        for line in bytes(raw).decode("latin-1").split("\r\n")[1:]:
            name, separator, value = line.partition(":")
            if separator and name.strip().lower() == "sec-websocket-key":
                key = value.strip()
        accept = base64.b64encode(hashlib.sha1((key + HANDSHAKE_GUID).encode()).digest()).decode()
        self.wfile.write(
            (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
            ).encode("latin-1")
        )
        self.wfile.flush()
        request = read_frame(stream)
        assert request is not None
        self.wfile.write(encode(TEXT, b'{"type":6}\x1e', mask=False))
        self.wfile.write(encode(CLOSE, b"", mask=False))
        self.wfile.flush()


@contextmanager
def echo_upstream() -> Generator[str]:
    server = EchoUpstream(("127.0.0.1", 0), EchoHandler)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        host, port = cast("tuple[str, int]", server.server_address)
        yield f"{host}:{port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@contextmanager
def recording(upstream: str, journal_path: Path) -> Generator[tuple[str, int]]:
    server = serve(0, "signalr", upstream, Journal(str(journal_path)))
    try:
        host, port = cast("tuple[str, int]", server.server_address)
        yield "127.0.0.1" if host == "0.0.0.0" else host, port
    finally:
        server.shutdown()
        server.server_close()


def records(journal_path: Path, count: int) -> list[dict[str, Any]]:
    """The journal once it holds ``count`` entries: a handler writes after it replies."""

    deadline = time.monotonic() + 30
    lines: list[str] = []
    while time.monotonic() < deadline:
        lines = journal_path.read_text().splitlines() if journal_path.exists() else []
        if len(lines) >= count:
            break
        time.sleep(0.01)
    return [cast("dict[str, Any]", json.loads(line)) for line in lines if line]


def test_http_exchange_is_forwarded_and_journaled(tmp_path: Path) -> None:
    class Upstream(QuietHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            assert json.loads(body) == {"name": "sync"}
            payload = json.dumps({"id": 7}).encode()
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    journal_path = tmp_path / "traffic.jsonl"
    with serve_http(Upstream) as base:
        _, _, authority = base.partition("http://")
        with recording(authority, journal_path) as (host, port):
            connection = socket.create_connection((host, port), timeout=10)
            with connection:
                body = b'{"name": "sync"}'
                connection.sendall(
                    b"POST /api/v3/command HTTP/1.1\r\n"
                    b"Host: recorder\r\n"
                    b"X-Api-Key: secret\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
                )
                stream = cast("BinaryIO", connection.makefile("rb"))
                head = read_head(stream)
                length = next(
                    int(value) for name, value in head[2] if name.lower() == "content-length"
                )
                delivered = stream.read(length)
    status, _, headers, _ = head
    assert status == 201
    assert ("Content-Type", "application/json") in headers
    assert delivered == b'{"id": 7}'
    (record,) = records(journal_path, 1)
    assert record["surface"] == "signalr"
    assert record["request"]["path"] == "/api/v3/command"
    assert record["request"]["body"] == {"name": "sync"}
    assert ["X-Api-Key", "<redacted>"] in record["request"]["headers"]
    assert record["response"]["status"] == 201
    assert record["response"]["reason"] == "Created"
    assert record["response"]["body"] == json.loads(delivered)
    assert ["Content-Type", "application/json"] in record["response"]["headers"]


def test_websocket_frames_are_relayed_and_journaled(tmp_path: Path) -> None:
    journal_path = tmp_path / "traffic.jsonl"
    with echo_upstream() as upstream, recording(upstream, journal_path) as (host, port):
        connection = socket.create_connection((host, port), timeout=10)
        with connection:
            connection.sendall(
                b"GET /signalr/messages HTTP/1.1\r\n"
                b"Host: recorder\r\n"
                b"Upgrade: websocket\r\n"
                b"Connection: Upgrade\r\n"
                b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                b"Sec-WebSocket-Version: 13\r\n\r\n"
            )
            stream = cast("BinaryIO", connection.makefile("rwb"))
            status, _, headers, _ = read_head(stream)
            assert status == 101
            assert ("Upgrade", "websocket") in headers
            stream.write(encode(TEXT, b'{"protocol":"json","version":1}\x1e', mask=True))
            stream.flush()
            answers = [read_frame(stream), read_frame(stream)]

    assert [frame.opcode for frame in answers if frame is not None] == [TEXT, CLOSE]
    handshake, *frames = records(journal_path, 4)
    assert handshake["upgrade"] == "websocket"
    assert handshake["response"]["status"] == 101
    assert handshake["request"]["path"] == "/signalr/messages"
    # Each direction is relayed and journaled by its own thread, so the reply
    # may be recorded before the frame that provoked it.
    by_frame = {
        (record["websocket"]["direction"], record["websocket"]["opcode"]): record["websocket"]
        for record in frames
    }
    assert len(by_frame) == len(frames) == 3
    outbound = by_frame["client->upstream", "text"]
    keepalive = by_frame["upstream->client", "text"]
    closing = by_frame["upstream->client", "close"]
    assert outbound == {
        "path": "/signalr/messages",
        "direction": "client->upstream",
        "opcode": "text",
        "fin": True,
        "bytes": 32,
        "text": '{"protocol":"json","version":1}\x1e',
        "messages": [{"protocol": "json", "version": 1}],
    }
    assert keepalive["messages"] == [{"type": 6}]
    assert closing["fin"] is True


def test_frame_journal_notes_undecodable_and_binary_payloads() -> None:
    assert Frame(b"", 0x2, True, b"\x00\x01").journal() == {
        "opcode": "binary",
        "fin": True,
        "bytes": 2,
        "binary": True,
    }
    assert Frame(b"", TEXT, False, b"\xff").journal() == {
        "opcode": "text",
        "fin": False,
        "bytes": 1,
        "undecodable": True,
    }
    assert Frame(b"", TEXT, True, b"not json").journal() == {
        "opcode": "text",
        "fin": True,
        "bytes": 8,
        "text": "not json",
    }


def test_read_frame_handles_extended_lengths() -> None:
    payload = b"x" * 200
    header = bytes((0x80 | TEXT, 126)) + len(payload).to_bytes(2, "big")
    stream = cast("BinaryIO", io.BytesIO(header + payload))
    frame = read_frame(stream)
    assert frame is not None
    assert frame.payload == payload
    assert frame.raw == header + payload
    assert read_frame(stream) is None


def test_blocked_prefixes_are_refused_without_reaching_upstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The SignalR degradation experiment needs one feature missing, not one host down."""

    monkeypatch.setattr(recorder, "BLOCKED", ("/signalr",))
    journal_path = tmp_path / "traffic.jsonl"
    with recording("127.0.0.1:1", journal_path) as (host, port):
        connection = socket.create_connection((host, port), timeout=10)
        with connection:
            connection.sendall(
                b"POST /signalr/messages/negotiate HTTP/1.1\r\nHost: recorder\r\n"
                b"Content-Length: 0\r\n\r\n"
            )
            status, _, _, _ = read_head(cast("BinaryIO", connection.makefile("rb")))
    assert status == 404
    (record,) = records(journal_path, 1)
    assert record["blocked"] is True
    assert record["request"]["path"] == "/signalr/messages/negotiate"
