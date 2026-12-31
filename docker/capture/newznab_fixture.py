"""Controlled Newznab (usenet) endpoint for the Prowlarr capture stack.

The Phase 1C.3 Torznab fixture is torrent-shaped, and a real Prowlarr refuses
to save a usenet indexer whose feed advertises torrent enclosures. Capturing
the usenet side of application sync therefore needs its own minimal surface:
Prowlarr only fetches ``t=caps`` and one test search before it saves, so this
server answers those two and nothing else. Stdlib only; capture-time fixture,
never production code.
"""

from __future__ import annotations

import os
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

API_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
PORT = int(os.environ.get("NEWZNAB_PORT", "9081"))
HOST_NAME = os.environ.get("NEWZNAB_HOST", "newznab")
PUB_DATE = "Mon, 03 Feb 2025 12:00:00 +0000"
PAYLOAD_SIZE = 65536
# The Newznab categories the caps and every release state.
CATEGORIES = tuple(
    int(code) for code in os.environ.get("FIXTURE_CATEGORIES", "2000,5000").split(",")
)
CATEGORY_NAMES = {2000: "Movies", 3030: "Audio/Audiobook", 5000: "TV", 7020: "Books/EBook"}

CAPS_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    "<caps>"
    '<server title="solarr-newznab-fixture"/>'
    '<limits max="100" default="100"/>'
    "<searching>"
    '<search available="yes" supportedParams="q"/>'
    '<tv-search available="yes" supportedParams="q,season,ep"/>'
    '<movie-search available="yes" supportedParams="q"/>'
    "</searching>"
    "<categories>"
    + "".join(
        f'<category id="{code}" name="{CATEGORY_NAMES.get(code, code)}"/>' for code in CATEGORIES
    )
    + "</categories>"
    "</caps>"
)


def search_feed(query: str) -> bytes:
    title = (query.strip() or "Fixture.Usenet.Release") + ".1080p.WEB-DL.x264-GRP"
    url = f"http://{HOST_NAME}:{PORT}/n/{zlib.crc32(title.encode()):08x}.nzb"
    attributes = "".join(f'<newznab:attr name="category" value="{code}"/>' for code in CATEGORIES)
    item = (
        f"<item><title>{escape(title)}</title>"
        f"<guid>{escape(url)}</guid>"
        f"<link>{escape(url)}</link>"
        f"<pubDate>{PUB_DATE}</pubDate>"
        f'<enclosure url="{escape(url)}" length="{PAYLOAD_SIZE}" type="application/x-nzb"/>'
        f"{attributes}"
        f'<newznab:attr name="size" value="{PAYLOAD_SIZE}"/>'
        "</item>"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" '
        'xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">'
        f"<channel><title>solarr-newznab-fixture</title>{item}</channel></rss>"
    ).encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        print(f"newznab: {self.address_string()} {format % args}", flush=True)

    def _send(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            _ = self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        query = parse_qs(parts.query)
        if parts.path != "/api":
            self._send(404, "text/plain", b"not found")
            return
        if query.get("apikey", [""])[0] != API_KEY:
            self._send(401, "text/plain", b"invalid API key")
            return
        mode = query.get("t", [""])[0]
        if mode == "caps":
            self._send(200, "application/xml", CAPS_XML.encode())
            return
        if mode in {"search", "tvsearch", "movie"}:
            self._send(200, "application/rss+xml", search_feed(query.get("q", [""])[0]))
            return
        self._send(400, "text/plain", b"unsupported operation")


def main() -> None:
    print(f"newznab: serving on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
