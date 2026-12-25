"""Controlled usenet side of the Phase 1D exit dossier.

One process, two servers, because they describe one thing:

- an HTTP Newznab surface (``t=caps``, ``t=search``, and ``/n/<id>.nzb``)
  answering with a decoy the library must reject and one correct release, the
  same shape the torrent fixture uses so both halves of the loop are decided
  the same way;
- a minimal NNTP server serving the single yEnc article each NZB names, so a
  stock SABnzbd really downloads, assembles, and unpacks a file with no
  external network and no usenet account.

Stdlib only, and a fixture rather than production code: it implements exactly
the commands SABnzbd issues and answers everything else with an error.
"""

from __future__ import annotations

import hashlib
import os
import re
import socketserver
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

API_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
HTTP_PORT = int(os.environ.get("USENET_HTTP_PORT", "9081"))
NNTP_PORT = int(os.environ.get("USENET_NNTP_PORT", "119"))
HOST_NAME = os.environ.get("USENET_HOST", "usenet")
GROUP = "alt.binaries.solarr"
PUB_DATE = "Mon, 03 Feb 2025 12:00:00 +0000"
PAYLOAD_SIZE = 65536
MEDIA_FILE = os.environ.get("FIXTURE_MEDIA_FILE", "")
CATALOGUE_DIR = os.environ.get("FIXTURE_CATALOGUE_DIR", "")
DELAY_FILE = os.environ.get("FIXTURE_DELAY_FILE", "")
CATEGORIES = (2000, 5000)
# The decoy carries the better source and the higher score; the correct
# release is the one claim resolution accepts, which is the point.
DECOY_SUFFIX = ".1080p.BluRay.x264-GRP"
CORRECT_SUFFIX = ".1080p.WEB-DL.x265-GRP"


# An empty Matroska file whose padding claims more than the payload holds. ffprobe
# calls it cut short, not invalid, so a host with ffprobe still imports it (ADR-0070).
MATROSKA_HEADER = bytes.fromhex(
    "1a45dfa387428284" + b"webm".hex() + "1853806701ffffffffffffff" + "ec0101000000000000"
)


def payload_bytes(seed: str) -> bytes:
    if MEDIA_FILE:
        return Path(MEDIA_FILE).read_bytes()
    out = bytearray(MATROSKA_HEADER)
    counter = 0
    while len(out) < PAYLOAD_SIZE:
        out += hashlib.sha256(f"{seed}:{counter}".encode()).digest()
        counter += 1
    return bytes(out[:PAYLOAD_SIZE])


def yenc(name: str, payload: bytes) -> bytes:
    """One single-part yEnc article body, as an article's lines.

    Only the four bytes yEnc requires escaping are escaped; SABnzbd accepts a
    conservative encoder, and a fixture that escaped more would still decode.
    """

    encoded = bytearray()
    column = 0
    for byte in payload:
        value = (byte + 42) % 256
        if value in (0x00, 0x0A, 0x0D, 0x3D):
            encoded += b"=" + bytes([(value + 64) % 256])
            column += 2
        else:
            encoded.append(value)
            column += 1
        if column >= 128:
            encoded += b"\r\n"
            column = 0
    if column:
        encoded += b"\r\n"
    header = f"=ybegin line=128 size={len(payload)} name={name}\r\n".encode()
    trailer = f"=yend size={len(payload)} crc32={zlib.crc32(payload):08x}\r\n".encode()
    return header + bytes(encoded) + trailer


class Catalogue:
    """Releases keyed by a stable id, with their article and payload."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_id: dict[str, tuple[str, bytes]] = {}
        self._by_message: dict[str, bytes] = {}

    def register(self, title: str) -> str:
        release_id = hashlib.sha1(title.encode()).hexdigest()[:16]
        with self._lock:
            if release_id not in self._by_id:
                payload = payload_bytes(title)
                article = yenc(f"{title}.mkv", payload)
                message_id = f"<{release_id}@{HOST_NAME}>"
                self._by_id[release_id] = (message_id, article)
                self._by_message[message_id] = article
                if CATALOGUE_DIR:
                    directory = Path(CATALOGUE_DIR)
                    directory.mkdir(parents=True, exist_ok=True)
                    entry = directory / release_id
                    if not entry.exists():
                        entry.write_text(title)
        return release_id

    def _restore(self, release_id: str) -> None:
        if CATALOGUE_DIR and re.fullmatch(r"[0-9a-f]{16}", release_id):
            entry = Path(CATALOGUE_DIR) / release_id
            if entry.is_file():
                self.register(entry.read_text())

    def nzb(self, release_id: str) -> bytes | None:
        self._restore(release_id)
        with self._lock:
            entry = self._by_id.get(release_id)
        if entry is None:
            return None
        message_id, article = entry
        # NZB carries the message id without its angle brackets.
        reference = escape(message_id[1:-1])
        return (
            '<?xml version="1.0" encoding="iso-8859-1" ?>'
            '<nzb xmlns="http://www.newzbin.com/DTD/2003/nzb">'
            f'<file poster="fixture@{HOST_NAME}" date="1738584000" subject="{release_id}">'
            f"<groups><group>{GROUP}</group></groups>"
            f'<segments><segment bytes="{len(article)}" number="1">'
            f"{reference}</segment></segments>"
            "</file></nzb>"
        ).encode()

    def article(self, message_id: str) -> bytes | None:
        self._restore(message_id.removeprefix("<").split("@", 1)[0])
        with self._lock:
            return self._by_message.get(message_id)


CATALOGUE = Catalogue()


def search_items(query: str) -> list[str]:
    dotted = re.sub(r"\s+", ".", query.strip()) or "Fixture.Release"
    decoy = dotted.replace("1982", "1990").replace("S01E02", "S05E09") + DECOY_SUFFIX
    items: list[str] = []
    for title in (decoy, dotted + CORRECT_SUFFIX):
        url = f"http://{HOST_NAME}:{HTTP_PORT}/n/{CATALOGUE.register(title)}.nzb"
        attributes = "".join(
            f'<newznab:attr name="category" value="{code}"/>' for code in CATEGORIES
        )
        items.append(
            f"<item><title>{escape(title)}</title>"
            f"<guid>{escape(url)}</guid>"
            f"<link>{escape(url)}</link>"
            f"<pubDate>{PUB_DATE}</pubDate>"
            f'<enclosure url="{escape(url)}" length="{PAYLOAD_SIZE}"'
            ' type="application/x-nzb"/>'
            f"{attributes}"
            f'<newznab:attr name="size" value="{PAYLOAD_SIZE}"/></item>'
        )
    return items


CAPS_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    "<caps>"
    '<server title="solarr-exit-usenet"/>'
    '<limits max="100" default="100"/>'
    "<searching>"
    '<search available="yes" supportedParams="q"/>'
    '<tv-search available="yes" supportedParams="q,season,ep"/>'
    '<movie-search available="yes" supportedParams="q"/>'
    "</searching>"
    "<categories>"
    '<category id="2000" name="Movies"/>'
    '<category id="5000" name="TV"/>'
    "</categories>"
    "</caps>"
)


class HttpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        print(f"usenet-http: {self.address_string()} {format % args}", flush=True)

    def _send(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        if parts.path == "/newznab/api":
            self._newznab(parse_qs(parts.query))
            return
        if parts.path.startswith("/n/") and parts.path.endswith(".nzb"):
            nzb = CATALOGUE.nzb(parts.path[len("/n/") : -len(".nzb")])
            if nzb is None:
                self._send(404, "text/plain", b"unknown nzb")
                return
            self._send(200, "application/x-nzb", nzb)
            return
        self._send(404, "text/plain", b"not found")

    def _newznab(self, query: dict[str, list[str]]) -> None:
        if query.get("apikey", [""])[0] != API_KEY:
            self._send(401, "text/plain", b"invalid API key")
            return
        mode = query.get("t", [""])[0]
        if mode == "caps":
            self._send(200, "application/xml", CAPS_XML.encode())
            return
        if mode in ("search", "movie", "tvsearch"):
            term = query.get("q", [""])[0]
            if mode == "tvsearch" and "season" in query and "ep" in query:
                term += f" S{int(query['season'][0]):02d}E{int(query['ep'][0]):02d}"
            items = "".join(search_items(term))
            body = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<rss version="2.0" xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">'
                f"<channel>{items}</channel></rss>"
            )
            self._send(200, "application/rss+xml", body.encode())
            return
        self._send(400, "text/plain", b"unsupported operation")


class NntpHandler(socketserver.StreamRequestHandler):
    """Exactly the commands SABnzbd issues to fetch one article by id."""

    def handle(self) -> None:
        self._respond("200 solarr exit fixture ready")
        while True:
            line = self.rfile.readline()
            if not line:
                return
            command = line.decode("latin-1").strip()
            print(f"usenet-nntp: {command}", flush=True)
            verb, _, argument = command.partition(" ")
            verb = verb.upper()
            if verb == "QUIT":
                self._respond("205 closing connection")
                return
            if verb in ("AUTHINFO",):
                keyword = argument.split(" ", 1)[0].upper()
                # A fixture has no accounts: the user is accepted and the
                # password completes the exchange SABnzbd expects.
                self._respond("381 password required" if keyword == "USER" else "281 accepted")
                continue
            if verb in ("MODE", "DATE", "CAPABILITIES"):
                self._respond("200 reader mode acknowledged")
                continue
            if verb == "GROUP":
                self._respond(f"211 1 1 1 {argument or GROUP}")
                continue
            if verb in ("ARTICLE", "BODY", "STAT", "HEAD"):
                self._article(verb, argument.strip())
                continue
            self._respond("500 unsupported command")

    def _article(self, verb: str, reference: str) -> None:
        message_id = reference if reference.startswith("<") else f"<{reference}>"
        article = CATALOGUE.article(message_id)
        if article is None:
            self._respond("430 no such article")
            return
        if verb == "STAT":
            self._respond(f"223 0 {message_id}")
            return
        code = {"ARTICLE": 220, "BODY": 222, "HEAD": 221}[verb]
        self._respond(f"{code} 0 {message_id}")
        if verb == "HEAD":
            self._write(f"Message-ID: {message_id}\r\nNewsgroups: {GROUP}\r\n".encode())
            self._terminate()
            return
        if DELAY_FILE and Path(DELAY_FILE).is_file():
            time.sleep(min(30.0, max(0.0, float(Path(DELAY_FILE).read_text()))))
        self._write(_dot_stuffed(article))
        self._terminate()

    def _respond(self, text: str) -> None:
        self._write(f"{text}\r\n".encode())

    def _terminate(self) -> None:
        self._write(b".\r\n")

    def _write(self, data: bytes) -> None:
        self.wfile.write(data)
        self.wfile.flush()


def _dot_stuffed(body: bytes) -> bytes:
    """NNTP's own escaping: a line that starts with a dot gets another."""

    return b"".join(
        (b"." + line if line.startswith(b".") else line) + b"\r\n"
        for line in body.replace(b"\r\n", b"\n").split(b"\n")
        if line
    )


class NntpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    nntp = NntpServer(("0.0.0.0", NNTP_PORT), NntpHandler)
    threading.Thread(target=nntp.serve_forever, daemon=True).start()
    print(f"usenet: nntp on :{NNTP_PORT}, http on :{HTTP_PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), HttpHandler).serve_forever()


if __name__ == "__main__":
    main()
