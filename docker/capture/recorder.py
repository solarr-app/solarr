"""Recording reverse proxy for the Phase 1C.2c Prowlarr traffic capture.

Stdlib-only. One process listens on one port per compatibility surface and
forwards every request verbatim to the real Sonarr or Radarr behind it, so
Prowlarr's sync traffic is observed rather than guessed. Each exchange is
appended to ``$RECORDER_OUT/traffic.jsonl`` as one JSON object holding the
request line, query, headers, and body plus the upstream status, headers, and
body. API-key values are replaced with a sentinel wherever they appear — headers,
query strings, and credential fields inside JSON bodies — while the names,
types, and ordering around them stay, so the capture still shows exactly where
credentials travel.

Bodies are forwarded as raw bytes. The one rewritten request header is
``Accept-Encoding``, forced to ``identity``: Sonarr and Radarr answer with
Brotli otherwise, which the stdlib cannot expand. Each record keeps the headers
as received and notes the rewrite.

A request carrying ``Upgrade: websocket`` is tunneled instead of proxied: the
handshake is forwarded byte-for-byte and journaled as an ordinary exchange, then
every frame in both directions is relayed verbatim and journaled with its
direction, opcode, and unmasked payload. That is how the SignalR event feed
Bazarr depends on gets characterized rather than guessed.
"""

from __future__ import annotations

import gzip
import json
import os
import socket
import threading
import zlib
from contextlib import suppress
from http.client import HTTPConnection, HTTPResponse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, BinaryIO, ClassVar, cast
from urllib.parse import urlsplit

OUT_DIR = os.environ.get("RECORDER_OUT", "/out")
ROUTES = os.environ.get("RECORDER_ROUTES", "8989=sonarr:8989,7878=radarr:7878")
# Path prefixes answered with 404 instead of being forwarded. The degradation
# experiments need a surface that is reachable but missing one feature, which is
# what a client sees when an emulating server has not implemented it.
BLOCKED = tuple(prefix for prefix in os.environ.get("RECORDER_BLOCKED", "").split(",") if prefix)
SECRET_HEADERS = frozenset({"x-api-key", "authorization"})
# Every mechanism `compat.kernel.API_KEY_QUERY` accepts as a credential.
SECRET_QUERY = frozenset({"apikey", "apiKey", "access_token"})
SECRET_FIELDS = frozenset({"apiKey", "apikey", "authPassword", "password", "passkey"})
REDACTED = "<redacted>"
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)

# SignalR's JSON hub protocol delimits messages inside one text frame with this
# byte, so a frame usually carries several messages.
RECORD_SEPARATOR = "\x1e"
OPCODES = {
    0x0: "continuation",
    0x1: "text",
    0x2: "binary",
    0x8: "close",
    0x9: "ping",
    0xA: "pong",
}
CLIENT_TO_UPSTREAM = "client->upstream"
UPSTREAM_TO_CLIENT = "upstream->client"


class Journal:
    """Append-only JSONL sink shared by every listening port."""

    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._seq = 0

    def record(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self._seq += 1
            entry = {"seq": self._seq, **entry}
            with open(self._path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, sort_keys=False) + "\n")
                handle.flush()


def decode_body(raw: bytes, encoding: str | None) -> Any:
    if encoding == "gzip":
        try:
            raw = gzip.decompress(raw)
        except (OSError, zlib.error):
            return {"undecodable": True, "bytes": len(raw)}
    elif encoding == "deflate":
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            return {"undecodable": True, "bytes": len(raw)}
    if not raw:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {"undecodable": True, "bytes": len(raw)}
    try:
        return redact_body(json.loads(text))
    except json.JSONDecodeError:
        return text


def redact_body(value: Any) -> Any:
    """Blank credential values inside *arr field lists and plain JSON objects.

    Upstream field objects carry the secret under ``value`` while the field is
    identified by ``name``, so both shapes need handling. Field names, types,
    and ordering survive; only the plaintext goes.
    """
    if isinstance(value, list):
        return [redact_body(item) for item in value]
    if not isinstance(value, dict):
        return value
    entry = cast("dict[str, Any]", value)
    if entry.get("name") in SECRET_FIELDS and "value" in entry:
        return {**{key: redact_body(item) for key, item in entry.items()}, "value": REDACTED}
    return {
        key: REDACTED if key in SECRET_FIELDS else redact_body(item) for key, item in entry.items()
    }


def redact_headers(items: list[tuple[str, str]]) -> list[list[str]]:
    return [[name, REDACTED if name.lower() in SECRET_HEADERS else value] for name, value in items]


def redact_query(query: str) -> str:
    if not query:
        return query
    parts: list[str] = []
    for pair in query.split("&"):
        name, _, value = pair.partition("=")
        parts.append(f"{name}={REDACTED}" if name in SECRET_QUERY and value else pair)
    return "&".join(parts)


class Frame:
    """One WebSocket frame: the bytes as they arrived, plus what they mean."""

    def __init__(self, raw: bytes, opcode: int, fin: bool, payload: bytes) -> None:
        self.raw = raw
        self.opcode = opcode
        self.fin = fin
        self.payload = payload

    def journal(self) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "opcode": OPCODES.get(self.opcode, f"reserved-{self.opcode:#x}"),
            "fin": self.fin,
            "bytes": len(self.payload),
        }
        if self.opcode == 0x2:
            entry["binary"] = True
            return entry
        try:
            text = self.payload.decode("utf-8")
        except UnicodeDecodeError:
            entry["undecodable"] = True
            return entry
        entry["text"] = text
        messages = _messages(text)
        if messages is not None:
            entry["messages"] = messages
        return entry


def _messages(text: str) -> list[Any] | None:
    """The JSON messages inside one text frame, or None if it is not JSON.

    SignalR's hub protocol packs several JSON documents into a frame, each
    terminated by a record separator, so a frame is only meaningful once it is
    split.
    """

    parts = [part for part in text.split(RECORD_SEPARATOR) if part]
    decoded: list[Any] = []
    for part in parts:
        try:
            decoded.append(redact_body(json.loads(part)))
        except json.JSONDecodeError:
            return None
    return decoded or None


def read_frame(stream: BinaryIO) -> Frame | None:
    """Read exactly one frame, or return None at end of stream.

    The raw bytes are kept so the relay can forward the frame untouched; the
    payload is unmasked, because only the journal needs to read it.
    """

    header = stream.read(2)
    if len(header) < 2:
        return None
    raw = bytearray(header)
    fin = bool(header[0] & 0x80)
    opcode = header[0] & 0x0F
    masked = bool(header[1] & 0x80)
    length = header[1] & 0x7F
    if length == 126:
        extra = stream.read(2)
        raw += extra
        length = int.from_bytes(extra, "big")
    elif length == 127:
        extra = stream.read(8)
        raw += extra
        length = int.from_bytes(extra, "big")
    mask = b""
    if masked:
        mask = stream.read(4)
        raw += mask
    payload = stream.read(length) if length else b""
    raw += payload
    if masked and payload:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return Frame(bytes(raw), opcode, fin, payload)


def read_head(stream: BinaryIO) -> tuple[int, str, list[tuple[str, str]], bytes]:
    """The upstream handshake response: parsed, plus the bytes to pass through."""

    raw = bytearray()
    while not raw.endswith(b"\r\n\r\n"):
        chunk = stream.read(1)
        if not chunk:
            break
        raw += chunk
    lines = bytes(raw).decode("latin-1").split("\r\n")
    parts = lines[0].split(" ", 2) if lines else []
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 502
    reason = parts[2] if len(parts) > 2 else ""
    headers: list[tuple[str, str]] = []
    for line in lines[1:]:
        name, separator, value = line.partition(":")
        if separator:
            headers.append((name.strip(), value.strip()))
    return status, reason, headers, bytes(raw)


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    surface: ClassVar[str] = "unknown"
    upstream: ClassVar[str] = ""
    journal: ClassVar[Journal]

    def log_message(self, format: str, *args: object) -> None:
        del format, args

    def _forward(self) -> None:
        if any(self.path.startswith(prefix) for prefix in BLOCKED):
            self._refuse()
            return
        if (self.headers.get("Upgrade") or "").lower() == "websocket":
            self._tunnel()
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        headers = {
            name: value
            for name, value in self.headers.items()
            if name.lower() not in HOP_BY_HOP and name.lower() != "accept-encoding"
        }
        # Upstream compresses with Brotli, which the stdlib cannot expand, so the
        # forwarded request asks for identity and every recorded body stays
        # readable. Recorded request headers are the ones actually received.
        headers["Accept-Encoding"] = "identity"
        host, _, port = self.upstream.partition(":")
        connection = HTTPConnection(host, int(port), timeout=60)
        try:
            connection.request(self.command, self.path, body=body, headers=headers)
            response: HTTPResponse = connection.getresponse()
            payload = response.read()
            response_headers = [
                (name, value)
                for name, value in response.getheaders()
                if name.lower() not in HOP_BY_HOP and name.lower() != "content-length"
            ]
            self.send_response(response.status, response.reason)
            for name, value in response_headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            status, reason = response.status, response.reason
            recorded_headers = redact_headers(response_headers)
            recorded_body = decode_body(payload, response.getheader("Content-Encoding"))
        except OSError as error:
            status, reason = 502, "Bad Gateway"
            recorded_headers = []
            recorded_body = {"proxyError": str(error)}
            self.send_response(status, reason)
            self.send_header("Content-Length", "0")
            self.end_headers()
        finally:
            connection.close()
        split = urlsplit(self.path)
        self.journal.record(
            {
                "surface": self.surface,
                "request": {
                    "method": self.command,
                    "path": split.path,
                    "query": redact_query(split.query),
                    "headers": redact_headers(list(self.headers.items())),
                    "body": decode_body(body, self.headers.get("Content-Encoding")),
                },
                "proxy": {"forwardedAcceptEncoding": "identity"},
                "response": {
                    "status": status,
                    "reason": reason,
                    "headers": recorded_headers,
                    "body": recorded_body,
                },
            }
        )

    def _refuse(self) -> None:
        """Answer a blocked path the way a server without the feature would."""

        self.send_response(404, "Not Found")
        self.send_header("Content-Length", "0")
        self.end_headers()
        split = urlsplit(self.path)
        self.journal.record(
            {
                "surface": self.surface,
                "blocked": True,
                "request": {
                    "method": self.command,
                    "path": split.path,
                    "query": redact_query(split.query),
                    "headers": redact_headers(list(self.headers.items())),
                    "body": None,
                },
                "response": {"status": 404, "reason": "Not Found", "headers": [], "body": None},
            }
        )

    def _tunnel(self) -> None:
        """Relay one WebSocket connection, journaling the handshake and frames."""

        self.close_connection = True
        host, _, port = self.upstream.partition(":")
        try:
            upstream = socket.create_connection((host, int(port)), timeout=60)
        except OSError as error:
            self.send_response(502, "Bad Gateway")
            self.send_header("Content-Length", "0")
            self.end_headers()
            self._record_handshake(502, "Bad Gateway", [], {"proxyError": str(error)})
            return
        with upstream:
            channel = cast("BinaryIO", upstream.makefile("rwb"))
            head = f"{self.command} {self.path} HTTP/1.1\r\n" + "".join(
                f"{name}: {value}\r\n" for name, value in self.headers.items()
            )
            channel.write(head.encode("latin-1") + b"\r\n")
            channel.flush()
            status, reason, headers, raw = read_head(channel)
            self.wfile.write(raw)
            self.wfile.flush()
            self._record_handshake(status, reason, headers, None)
            if status != 101:
                return
            self._relay_frames(channel, upstream)

    def _relay_frames(self, channel: BinaryIO, upstream: socket.socket) -> None:
        finished = threading.Event()
        relays = (
            threading.Thread(
                target=self._relay,
                args=(cast("BinaryIO", self.rfile), channel, CLIENT_TO_UPSTREAM, finished),
                daemon=True,
            ),
            threading.Thread(
                target=self._relay,
                args=(channel, cast("BinaryIO", self.wfile), UPSTREAM_TO_CLIENT, finished),
                daemon=True,
            ),
        )
        for thread in relays:
            thread.start()
        finished.wait()
        # One side is done; closing both sockets ends the other side's blocking
        # read instead of leaving a thread parked on a connection nobody reads.
        for sock in (upstream, self.connection):
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
        for thread in relays:
            thread.join(timeout=5)

    def _relay(
        self, source: BinaryIO, sink: BinaryIO, direction: str, finished: threading.Event
    ) -> None:
        try:
            while True:
                frame = read_frame(source)
                if frame is None:
                    return
                sink.write(frame.raw)
                sink.flush()
                self.journal.record(
                    {
                        "surface": self.surface,
                        "websocket": {
                            "path": urlsplit(self.path).path,
                            "direction": direction,
                            **frame.journal(),
                        },
                    }
                )
                if frame.opcode == 0x8:
                    return
        except (OSError, ValueError):
            return
        finally:
            finished.set()

    def _record_handshake(
        self,
        status: int,
        reason: str,
        headers: list[tuple[str, str]],
        body: object,
    ) -> None:
        split = urlsplit(self.path)
        self.journal.record(
            {
                "surface": self.surface,
                "upgrade": "websocket",
                "request": {
                    "method": self.command,
                    "path": split.path,
                    "query": redact_query(split.query),
                    "headers": redact_headers(list(self.headers.items())),
                    "body": None,
                },
                "response": {
                    "status": status,
                    "reason": reason,
                    "headers": redact_headers(headers),
                    "body": body,
                },
            }
        )

    do_GET = _forward
    do_POST = _forward
    do_PUT = _forward
    do_DELETE = _forward
    do_HEAD = _forward
    do_OPTIONS = _forward
    do_PATCH = _forward


def serve(port: int, surface: str, upstream: str, journal: Journal) -> ThreadingHTTPServer:
    """Record one surface on ``port``, forwarding to ``upstream``.

    Port 0 binds an ephemeral port, which is how the tests reach this without
    reserving the capture stack's fixed ports.
    """

    handler = type(
        f"Proxy{surface.title()}",
        (ProxyHandler,),
        {"surface": surface, "upstream": upstream, "journal": journal},
    )
    server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"recording {surface} on :{server.server_address[1]} -> {upstream}", flush=True)
    return server


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    journal = Journal(os.path.join(OUT_DIR, "traffic.jsonl"))
    for port, _, upstream in (route.partition("=") for route in ROUTES.split(",")):
        serve(int(port), upstream.split(":")[0], upstream, journal)
    threading.Event().wait()


if __name__ == "__main__":
    main()
