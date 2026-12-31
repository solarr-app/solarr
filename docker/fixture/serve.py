"""Controlled Torznab indexer, TMDB metadata, and BEP-19 webseed origin.

Stdlib-only. One HTTP server exposes four surfaces:

- ``/torznab/api`` — a minimal Torznab endpoint (``t=caps`` and ``t=search``)
  guarded by an API key. Every search answers with a high-seeder decoy that
  must be rejected by claim resolution plus one correct release, mirroring
  the in-process pipeline fake so the Docker run proves the same decision.
- ``/t/<id>.torrent`` — bencoded single-file torrents whose ``url-list``
  webseed points back at this server, so qBittorrent completes the transfer
  with no external network and no peers.
- ``/content/<id>.mkv`` — the deterministic payload bytes, with HTTP Range
  support because libtorrent fetches webseeds piecewise.
- ``/tmdb/3/authentication`` and ``/tmdb/3/movie/78`` — the narrow official
  TMDB-shaped surface used by the Phase 2 compatibility verifier. The fixture
  still requires bearer authentication, so it exercises the real built-in
  metadata provider rather than bypassing it.
- ``/tvdb/v4/login``, ``/tvdb/v4/search`` and ``/tvdb/v4/series/5001/extended``
  — the equally narrow TVDB-shaped surface the web qualification run adds a
  series through. Login issues the bearer token the other two demand, so the
  built-in TVDB provider is exercised rather than bypassed.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

API_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
PORT = int(os.environ.get("FIXTURE_PORT", "9080"))
HOST_NAME = os.environ.get("FIXTURE_HOST", "fixture")
PIECE_LENGTH = 16384
PAYLOAD_SIZE = 65536
RELEASE_SUFFIX = ".1080p.BluRay.x264-GRP"
# The size the feed states for a release. The payload itself stays tiny, but a
# host enforcing upstream's default size limits (ADR-0048) rightly refuses a
# 64 KiB 1080p episode, so a lane that searches automatically states a
# plausible size here. Unset, the feed states the payload's real size.
RELEASE_SIZE = int(os.environ.get("FIXTURE_RELEASE_SIZE", str(PAYLOAD_SIZE)))
# Real Torznab feeds always carry a pubDate, and Prowlarr rejects feeds
# without one; a constant keeps the fixture deterministic.
PUB_DATE = "Mon, 03 Feb 2025 12:00:00 +0000"
# 2000/5000 are the Newznab/Torznab movie and TV parent categories; the
# fixture advertises both so a real Prowlarr accepts the feed.
TORZNAB_CATEGORIES = tuple(
    int(code) for code in os.environ.get("FIXTURE_CATEGORIES", "2000,5000").split(",")
)
CATEGORY_NAMES = {2000: "Movies", 3030: "Audio/Audiobook", 5000: "TV", 7020: "Books/EBook"}
TMDB_TOKEN = os.environ.get("FIXTURE_TMDB_TOKEN", "fixture-tmdb-token")
TMDB_MOVIE_ID = 78
MEDIA_FILE = os.environ.get("FIXTURE_MEDIA_FILE", "")
CATALOGUE_DIR = os.environ.get("FIXTURE_CATALOGUE_DIR", "")
DELAY_FILE = os.environ.get("FIXTURE_DELAY_FILE", "")
SEARCH_DELAY = min(30.0, max(0.0, float(os.environ.get("FIXTURE_SEARCH_DELAY", "0"))))
# Artwork is served over TLS, because the host refuses to fetch a provider's
# image over plain HTTP (a provider must not be able to downgrade the page it
# appears on). The certificate is generated per run and trusted by the Solarr
# container only, so the rig exercises the real fetch-and-cache path instead of
# only its refusal.
TLS_PORT = int(os.environ.get("FIXTURE_TLS_PORT", "9443"))
TLS_CERT = os.environ.get("FIXTURE_TLS_CERT", "")
TLS_KEY = os.environ.get("FIXTURE_TLS_KEY", "")
IMAGE_BASE_URL = (
    f"https://{HOST_NAME}:{TLS_PORT}/images" if TLS_CERT else f"http://{HOST_NAME}:{PORT}/images"
)
# What ``/tmdb/3/search/movie`` answers with. The detail document under
# ``/tmdb/3/movie/78`` stays the authority; a search result is the summary TMDB
# really returns, which is a strict subset of it.
MOVIE_SUMMARY: dict[str, object] = {
    "adult": False,
    "id": TMDB_MOVIE_ID,
    "original_language": "en",
    "original_title": "Blade Runner",
    "overview": "A blade runner must pursue and terminate four replicants.",
    "popularity": 99.0,
    "poster_path": "/blade-runner-poster.jpg",
    "release_date": "1982-06-25",
    "title": "Blade Runner",
    "vote_average": 7.9,
    "vote_count": 14000,
}
MOVIE_WORDS = frozenset({"blade", "runner", "1982"})
# The TVDB-shaped surface, for the series half of the web qualification run.
# The same shape the built-in provider reads: a login that issues a bearer
# token, a typed search, and one extended record carrying its episodes.
TVDB_SERIES_ID = 5001
TVDB_TOKEN = os.environ.get("FIXTURE_TVDB_TOKEN", "fixture-tvdb-token")
TVDB_API_KEY = os.environ.get("FIXTURE_TVDB_API_KEY", "fixture-tvdb-key")
SERIES_TITLE = "Show Name"
SERIES_WORDS = frozenset({"show", "name"})
SERIES_EPISODES: tuple[dict[str, object], ...] = (
    {
        "aired": "1994-01-26",
        "id": 900101,
        "name": "First Episode",
        "number": 1,
        "runtime": 45,
        "seasonNumber": 1,
    },
    {
        "aired": "1994-01-31",
        "id": 900102,
        "name": "Second Episode",
        "number": 2,
        "runtime": 45,
        "seasonNumber": 1,
    },
)
# One opaque black pixel, as PNG. Everything the metadata surface points at
# under /images resolves to this.
PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def _names(term: str, vocabulary: frozenset[str]) -> bool:
    """Whether a search term plausibly names the one record behind ``vocabulary``.

    Every word has to be one of the title's own, so a term the fixture does not
    know answers with nothing rather than with the only record it holds.
    """

    words = [word for word in re.split(r"\W+", term.lower()) if word]
    return bool(words) and all(word in vocabulary for word in words)


# An empty Matroska file whose padding claims more than the payload holds. ffprobe
# calls it cut short, not invalid, so a host with ffprobe still imports it (ADR-0070).
MATROSKA_HEADER = bytes.fromhex(
    "1a45dfa387428284" + b"webm".hex() + "1853806701ffffffffffffff" + "ec0101000000000000"
)


def payload_bytes(seed: str) -> bytes:
    if MEDIA_FILE:
        with open(MEDIA_FILE, "rb") as handle:
            return handle.read()
    out = bytearray(MATROSKA_HEADER)
    counter = 0
    while len(out) < PAYLOAD_SIZE:
        out += hashlib.sha256(f"{seed}:{counter}".encode()).digest()
        counter += 1
    return bytes(out[:PAYLOAD_SIZE])


def bencode(value: object) -> bytes:
    if isinstance(value, bytes):
        return b"%d:%s" % (len(value), value)
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, list):
        return b"l" + b"".join(bencode(item) for item in cast(list[object], value)) + b"e"
    if isinstance(value, dict):
        encoded = b""
        mapping = cast(dict[bytes, object], value)
        for key in sorted(mapping):
            assert isinstance(key, bytes)
            encoded += bencode(key) + bencode(mapping[key])
        return b"d" + encoded + b"e"
    raise TypeError(f"cannot bencode {type(value)!r}")


def make_torrent(file_name: str, payload: bytes, webseed_url: str) -> bytes:
    pieces = b"".join(
        hashlib.sha1(payload[start : start + PIECE_LENGTH]).digest()
        for start in range(0, len(payload), PIECE_LENGTH)
    )
    return bencode(
        {
            b"info": {
                b"name": file_name.encode(),
                b"length": len(payload),
                b"piece length": PIECE_LENGTH,
                b"pieces": pieces,
            },
            b"url-list": webseed_url.encode(),
        }
    )


class Catalogue:
    """Lazily materialized releases keyed by a stable id per title."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_id: dict[str, tuple[bytes, bytes]] = {}

    def register(self, title: str) -> str:
        release_id = hashlib.sha1(title.encode()).hexdigest()[:16]
        with self._lock:
            if release_id not in self._by_id:
                payload = payload_bytes(title)
                webseed = f"http://{HOST_NAME}:{PORT}/content/{release_id}.mkv"
                self._by_id[release_id] = (
                    make_torrent(f"{title}.mkv", payload, webseed),
                    payload,
                )
                if CATALOGUE_DIR:
                    directory = Path(CATALOGUE_DIR)
                    directory.mkdir(parents=True, exist_ok=True)
                    entry = directory / release_id
                    if not entry.exists():
                        entry.write_text(title)
        return release_id

    def _restore(self, release_id: str) -> None:
        # Only generated identifiers may select a persisted catalogue entry.
        if CATALOGUE_DIR and re.fullmatch(r"[0-9a-f]{16}", release_id):
            entry = Path(CATALOGUE_DIR) / release_id
            if entry.is_file():
                self.register(entry.read_text())

    def torrent(self, release_id: str) -> bytes | None:
        self._restore(release_id)
        with self._lock:
            entry = self._by_id.get(release_id)
        return entry[0] if entry else None

    def payload(self, release_id: str) -> bytes | None:
        self._restore(release_id)
        with self._lock:
            entry = self._by_id.get(release_id)
        return entry[1] if entry else None


CATALOGUE = Catalogue()


def search_items(query: str) -> list[str]:
    """A decoy the library must reject, then the correct release (low seeders)."""

    dotted = re.sub(r"\s+", ".", query.strip()) + RELEASE_SUFFIX
    decoy = dotted.replace("1982", "1990").replace("S01E02", "S05E09")
    items: list[str] = []
    for title, seeders in ((decoy, 99), (dotted, 5)):
        url = f"http://{HOST_NAME}:{PORT}/t/{CATALOGUE.register(title)}.torrent"
        categories = "".join(f"<category>{code}</category>" for code in TORZNAB_CATEGORIES)
        attributes = "".join(
            f'<torznab:attr name="category" value="{code}"/>' for code in TORZNAB_CATEGORIES
        )
        items.append(
            f"<item><title>{escape(title)}</title>"
            f"<guid>{escape(url)}</guid>"
            f"<link>{escape(url)}</link>"
            f'<enclosure url="{escape(url)}" length="{RELEASE_SIZE}"'
            ' type="application/x-bittorrent"/>'
            f"<size>{RELEASE_SIZE}</size>"
            f"{categories}"
            f"<pubDate>{PUB_DATE}</pubDate>"
            f"{attributes}"
            f'<torznab:attr name="size" value="{RELEASE_SIZE}"/>'
            f'<torznab:attr name="seeders" value="{seeders}"/>'
            f'<torznab:attr name="peers" value="{seeders}"/></item>'
        )
    return items


CAPS_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    "<caps>"
    '<server title="solarr-fixture"/>'
    '<limits max="100" default="100"/>'
    "<searching>"
    '<search available="yes" supportedParams="q"/>'
    '<tv-search available="yes" supportedParams="q,season,ep"/>'
    '<movie-search available="yes" supportedParams="q"/>'
    "</searching>"
    "<categories>"
    + "".join(
        f'<category id="{code}" name="{CATEGORY_NAMES.get(code, code)}"/>'
        for code in TORZNAB_CATEGORIES
    )
    + "</categories>"
    "</caps>"
)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        print(f"fixture: {self.address_string()} {format % args}", flush=True)

    def _send(
        self, code: int, content_type: str, body: bytes, extra: dict[str, str] | None = None
    ) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        if parts.path == "/tmdb/3/authentication":
            self._tmdb({"success": True, "status_code": 1, "status_message": "Success."})
            return
        if parts.path == f"/tmdb/3/movie/{TMDB_MOVIE_ID}":
            self._tmdb(
                {
                    "adult": False,
                    "alternative_titles": {"titles": []},
                    "backdrop_path": "/blade-runner-backdrop.jpg",
                    "belongs_to_collection": None,
                    "genres": [{"id": 878, "name": "Science Fiction"}],
                    "homepage": "https://example.invalid/blade-runner",
                    "id": TMDB_MOVIE_ID,
                    "imdb_id": "tt0083658",
                    "keywords": {"keywords": [{"id": 310, "name": "android"}]},
                    "original_language": "en",
                    "original_title": "Blade Runner",
                    "overview": "A blade runner must pursue and terminate four replicants.",
                    "popularity": 99.0,
                    "poster_path": "/blade-runner-poster.jpg",
                    "production_companies": [{"id": 33, "name": "Warner Bros."}],
                    "release_date": "1982-06-25",
                    "release_dates": {
                        "results": [
                            {
                                "iso_3166_1": "US",
                                "release_dates": [
                                    {
                                        "certification": "R",
                                        "release_date": "1982-06-25T00:00:00.000Z",
                                        "type": 3,
                                    }
                                ],
                            }
                        ]
                    },
                    "runtime": 118,
                    "status": "Released",
                    "title": "Blade Runner",
                    "videos": {"results": []},
                    "vote_average": 7.9,
                    "vote_count": 14000,
                }
            )
            return
        if parts.path.startswith("/tmdb/3/movie/"):
            self._tmdb({"status_code": 34, "status_message": "The resource was not found."}, 404)
            return
        if parts.path == "/tmdb/3/search/movie":
            self._tmdb(self._movie_search(parse_qs(parts.query).get("query", [""])[0]))
            return
        if parts.path.startswith("/images/"):
            # Artwork the host can really fetch and cache (ADR-0038), reached
            # over this fixture's TLS port because the host refuses a provider
            # image over plain HTTP. A single opaque pixel: the bytes are never
            # looked at, only their round trip through the artwork cache is.
            self._send(200, "image/png", PIXEL_PNG, {"Cache-Control": "max-age=3600"})
            return
        if parts.path == "/tvdb/v4/search":
            if not self._tvdb_authorized():
                self._json({"status": "failure", "message": "Unauthorized"}, 401)
                return
            self._json(self._series_search(parse_qs(parts.query).get("query", [""])[0]))
            return
        if parts.path == f"/tvdb/v4/series/{TVDB_SERIES_ID}/extended":
            if not self._tvdb_authorized():
                self._json({"status": "failure", "message": "Unauthorized"}, 401)
                return
            self._json(self._series_record())
            return
        if parts.path.startswith("/tvdb/v4/series/"):
            self._json({"status": "failure", "message": "Not Found"}, 404)
            return
        if parts.path == "/torznab/api":
            self._torznab(parse_qs(parts.query))
            return
        if parts.path.startswith("/t/") and parts.path.endswith(".torrent"):
            torrent = CATALOGUE.torrent(parts.path[len("/t/") : -len(".torrent")])
            if torrent is None:
                self._send(404, "text/plain", b"unknown torrent")
                return
            self._send(200, "application/x-bittorrent", torrent)
            return
        if parts.path.startswith("/content/") and parts.path.endswith(".mkv"):
            payload = CATALOGUE.payload(parts.path[len("/content/") : -len(".mkv")])
            if payload is None:
                self._send(404, "text/plain", b"unknown content")
                return
            self._content(payload)
            return
        self._send(404, "text/plain", b"not found")

    def do_POST(self) -> None:
        """The one write this fixture takes: TVDB's login, which issues a token."""

        parts = urlsplit(self.path)
        if parts.path != "/tvdb/v4/login":
            self._send(404, "text/plain", b"not found")
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            body = {}
        if (
            not isinstance(body, dict)
            or cast(dict[str, object], body).get("apikey") != TVDB_API_KEY
        ):
            self._json({"status": "failure", "message": "Unauthorized"}, 401)
            return
        self._json({"status": "success", "data": {"token": TVDB_TOKEN}})

    def _series_search(self, term: str) -> dict[str, object]:
        """The one series this fixture knows, when the term plausibly names it."""

        if not _names(term, SERIES_WORDS):
            return {"data": []}
        return {
            "data": [
                {
                    "image_url": f"{IMAGE_BASE_URL}/show-name-poster.jpg",
                    "name": SERIES_TITLE,
                    "overview": "A controlled series, for the qualification run.",
                    "objectID": f"series-{TVDB_SERIES_ID}",
                    "tvdb_id": str(TVDB_SERIES_ID),
                    "year": "1994",
                }
            ]
        }

    def _series_record(self) -> dict[str, object]:
        return {
            "data": {
                "averageRuntime": 45,
                "episodes": list(SERIES_EPISODES),
                "firstAired": "1994-01-26",
                "genres": [{"id": 1, "name": "Science Fiction"}],
                "id": TVDB_SERIES_ID,
                "image": f"{IMAGE_BASE_URL}/show-name-poster.jpg",
                "name": SERIES_TITLE,
                "originalNetwork": {"name": "Controlled Network"},
                "overview": "A controlled series, for the qualification run.",
                "remoteIds": [],
                "status": {"name": "Ended"},
            }
        }

    def _tvdb_authorized(self) -> bool:
        return self.headers.get("Authorization", "") == f"Bearer {TVDB_TOKEN}"

    def _movie_search(self, term: str) -> dict[str, object]:
        """The one title this fixture knows, when the term plausibly names it.

        Kept as narrow as the rest of the surface: a search that matched
        anything would let a client asking for the wrong thing still succeed.
        """

        matched = [MOVIE_SUMMARY] if _names(term, MOVIE_WORDS) else []
        return {
            "page": 1,
            "results": matched,
            "total_pages": 1,
            "total_results": len(matched),
        }

    def _json(self, document: dict[str, object], status: int = 200) -> None:
        """A JSON answer with no bearer check: TVDB's own auth is its login."""

        self._send(status, "application/json", json.dumps(document).encode())

    def _tmdb(self, document: dict[str, object], status: int = 200) -> None:
        if self.headers.get("Authorization") != f"Bearer {TMDB_TOKEN}":
            self._send(
                401,
                "application/json",
                b'{"status_code":7,"status_message":"Invalid API key"}',
            )
            return
        self._send(status, "application/json", json.dumps(document).encode())

    def _torznab(self, query: dict[str, list[str]]) -> None:
        if query.get("apikey", [""])[0] != API_KEY:
            self._send(401, "text/plain", b"invalid API key")
            return
        mode = query.get("t", [""])[0]
        if mode == "caps":
            self._send(200, "application/xml", CAPS_XML.encode())
            return
        if mode in ("search", "movie", "tvsearch"):
            if SEARCH_DELAY:
                time.sleep(SEARCH_DELAY)
            term = query.get("q", [""])[0]
            if mode == "tvsearch" and "season" in query and "ep" in query:
                term += f" S{int(query['season'][0]):02d}E{int(query['ep'][0]):02d}"
            items = "".join(search_items(term))
            body = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<rss version="2.0" xmlns:torznab="http://torznab.com/schemas/2015/feed">'
                f"<channel>{items}</channel></rss>"
            )
            self._send(200, "application/rss+xml", body.encode())
            return
        self._send(400, "text/plain", b"unsupported operation")

    def _content(self, payload: bytes) -> None:
        if DELAY_FILE and Path(DELAY_FILE).is_file():
            time.sleep(min(30.0, max(0.0, float(Path(DELAY_FILE).read_text()))))
        header = self.headers.get("Range")
        if header is None:
            self._send(200, "application/octet-stream", payload, {"Accept-Ranges": "bytes"})
            return
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
        if match is None:
            self._send(416, "text/plain", b"unsupported range")
            return
        start_text, end_text = match.groups()
        if not start_text:
            # A suffix range asks for the trailing ``end_text`` bytes.
            start = len(payload) - int(end_text) if end_text else 0
            end = len(payload) - 1
        else:
            start = int(start_text)
            end = int(end_text) if end_text else len(payload) - 1
        if start >= len(payload) or start > end:
            self._send(416, "text/plain", b"range out of bounds")
            return
        end = min(end, len(payload) - 1)
        self._send(
            206,
            "application/octet-stream",
            payload[start : end + 1],
            {
                "Content-Range": f"bytes {start}-{end}/{len(payload)}",
                "Accept-Ranges": "bytes",
            },
        )


def main() -> None:
    if TLS_CERT and TLS_KEY:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(TLS_CERT, TLS_KEY)
        secure = ThreadingHTTPServer(("0.0.0.0", TLS_PORT), Handler)
        secure.socket = context.wrap_socket(secure.socket, server_side=True)
        threading.Thread(target=secure.serve_forever, daemon=True).start()
        print(f"fixture: serving TLS on :{TLS_PORT}", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"fixture: serving on :{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
