"""Cover art is this host's to fetch, cache and serve (ADR-0038).

The browser loads every image from a native route on this host and is never
handed a provider's CDN address, so these tests drive the two poster routes over
HTTP and assert what a reader's browser would actually receive. The fetch itself
is injected: what is under test is the host's policy — what it will store, what
it refuses, and what it says when a provider has nothing — not urllib.
"""

from __future__ import annotations

import asyncio
import os
import socket
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast, override

import pytest
from anyio import to_thread
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.library.artwork import (
    ARTWORK_RETRY_SECONDS,
    MAX_ARTWORK_BYTES,
    Artwork,
    ArtworkFetchError,
    ArtworkService,
    ArtworkSourceDown,
    LocalPosterIndex,
    PosterDirectory,
    urlopen_artwork,
)
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.metadata import MetadataProviderService
from solarr.plugins.registry import HostPlugins, discover_metadata_providers

from .conftest import entry_point

HEADERS = {"X-Api-Key": "api-secret"}

PROFILE: dict[str, Any] = {"key": "web", "name": "Web", "groups": [["webdl-1080p"]]}

#: The smallest thing a browser will render, so the fixtures carry real bytes
#: rather than a string that only looks like an image in an assertion.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000a49444154789c6360000002000100ffff0300000600"
    "0557bfabd40000000049454e44ae426082"
)


class RecordingFetch:
    """A provider CDN that answers a fixed image and counts who asked."""

    def __init__(self, content_type: str = "image/png", body: bytes = PNG) -> None:
        self.content_type = content_type
        self.body = body
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[str, bytes]:
        self.urls.append(url)
        return self.content_type, self.body


class FailingFetch:
    def __call__(self, url: str) -> tuple[str, bytes]:
        raise ArtworkFetchError(f"the provider refused {url}")


@pytest.fixture
def fetch() -> RecordingFetch:
    return RecordingFetch()


@pytest.fixture
def client(tmp_path: Path, any_root_folder: None, fetch: RecordingFetch) -> Iterator[TestClient]:
    """A host whose only metadata provider is the controlled two-kind one."""

    provider = entry_point(
        "controlled-metadata",
        "tests.discovery_provider:definition",
        "solarr.metadata_providers",
    )
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        artwork_fetch=fetch,
        plugins=HostPlugins(
            metadata_providers=discover_metadata_providers((provider,)),
            channel=InProcessPluginChannel(),
        ),
    )
    with TestClient(app) as started:
        assert (
            started.post("/api/v1/quality-profiles", headers=HEADERS, json=PROFILE).status_code
            == 201
        )
        assert (
            started.post(
                "/api/v1/root-folders",
                headers=HEADERS,
                json={"path": "/library"},
            ).status_code
            == 201
        )
        assert (
            started.post(
                "/api/v1/metadata-providers",
                headers=HEADERS,
                json={
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": {},
                },
            ).status_code
            == 200
        )
        yield started


def _added(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": "movie",
            "namespace": "tmdb",
            "id": "78",
            "root_folder": "/library",
            "profile": "web",
        },
    )
    assert response.status_code == 201
    return response.json()


def _added_at(client: TestClient, folder: Path) -> dict[str, Any]:
    """A discovered target whose files live in a folder the test controls.

    Under its own root folder, because a target's path must sit inside one.
    """

    assert (
        client.post(
            "/api/v1/root-folders",
            headers=HEADERS,
            json={"path": str(folder.parent)},
        ).status_code
        == 201
    )
    response = client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": "movie",
            "namespace": "tmdb",
            "id": "78",
            "root_folder": str(folder.parent),
            "profile": "web",
            "path": str(folder),
        },
    )
    assert response.status_code == 201, response.json()
    return response.json()


def _unresolved_at(client: TestClient, key: str, folder: Path) -> None:
    """A target added directly, so the host recorded no provider artwork."""

    assert (
        client.post(
            "/api/v1/movies",
            headers=HEADERS,
            json={
                "key": key,
                "title": "Unknown",
                "details": {"path": str(folder)},
                "editions": [{"key": "default", "aliases": [], "is_default": True}],
            },
        ).status_code
        == 200
    )


# -- the service's own policy ---------------------------------------------


def test_artwork_is_fetched_once_and_then_served_from_disk(tmp_path: Path) -> None:
    fetch = RecordingFetch()
    root = tmp_path / "artwork"
    service = ArtworkService(root, fetch=fetch)

    first = service.get("https://images.invalid/78.jpg")
    second = service.get("https://images.invalid/78.jpg")
    other = service.get("https://images.invalid/81189.jpg")

    assert first.body == PNG
    assert first.content_type == "image/png"
    assert second == first
    # One fetch for the repeated URL: the second answer came off the disk.
    assert fetch.urls == ["https://images.invalid/78.jpg", "https://images.invalid/81189.jpg"]
    # Content-addressed on the source URL, which is what makes serving the
    # bytes immutably honest.
    assert other.digest != first.digest
    cold = RecordingFetch()
    served = ArtworkService(root, fetch=cold).get("https://images.invalid/78.jpg")
    assert served.body == PNG
    assert cold.urls == []

    parameterized = ArtworkService(
        tmp_path / "parameterized", fetch=RecordingFetch("IMAGE/PNG; charset=utf-8")
    ).get("https://images.invalid/parameterized.png")
    assert parameterized.content_type == "image/png"


@pytest.mark.parametrize(
    "url",
    [
        "http://images.invalid/78.jpg",
        "file:///etc/passwd",
        "data:image/png;base64,AAAA",
        "https://images.invalid/78.jpg".replace("https", "ftp"),
    ],
)
def test_only_https_artwork_is_ever_fetched(tmp_path: Path, url: str) -> None:
    """A provider cannot point this host at its own filesystem or downgrade a page."""

    fetch = RecordingFetch()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch)

    with pytest.raises(ArtworkFetchError):
        service.get(url)
    assert fetch.urls == []


@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        ("text/html", b"<script>alert(1)</script>"),
        ("application/pdf", PNG),
        ("image/svg+xml", b"<svg onload='alert(1)'/>"),
        ("image/png", b""),
        ("image/png", b"x" * (MAX_ARTWORK_BYTES + 1)),
    ],
    # Named because the oversize body would otherwise become a megabytes-long
    # test id, which xdist workers then compare and print in full.
    ids=["html", "pdf-labelled-png", "svg", "empty", "oversize"],
)
def test_what_is_not_a_storable_image_is_refused(
    tmp_path: Path, content_type: str, body: bytes
) -> None:
    """The allowlist is what keeps an ``<img>`` from becoming a document."""

    service = ArtworkService(tmp_path / "artwork", fetch=RecordingFetch(content_type, body))

    with pytest.raises(ArtworkFetchError):
        service.get("https://images.invalid/78.jpg")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class ScriptedFetch:
    """A CDN whose answer per URL is set by the test, counting who asked."""

    def __init__(self, failures: dict[str, ArtworkFetchError]) -> None:
        self.failures = failures
        self.urls: list[str] = []
        #: Run while a fetch is out, as another request arriving meanwhile.
        self.during: Callable[[], None] | None = None

    def __call__(self, url: str) -> tuple[str, bytes]:
        self.urls.append(url)
        if self.during is not None:
            during, self.during = self.during, None
            during()
        failure = self.failures.get(url)
        if failure is not None:
            raise failure
        return "image/png", PNG


def test_an_image_host_that_did_not_answer_fails_its_art_at_once_for_a_minute(
    tmp_path: Path,
) -> None:
    """A page of posters waits out one timeout, not one per poster."""

    down = "https://down.invalid/1.jpg"
    fetch = ScriptedFetch({down: ArtworkSourceDown("timed out")})
    clock = Clock()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch, clock=clock)

    with pytest.raises(ArtworkFetchError):
        service.get(down)
    with pytest.raises(ArtworkFetchError, match="down.invalid did not answer"):
        service.get("https://down.invalid/2.jpg")
    # Another image host is not held to this one's failure.
    assert service.get("https://up.invalid/1.jpg").body == PNG
    assert fetch.urls == [down, "https://up.invalid/1.jpg"]

    # Once the minute is over the host is asked again, and art it serves is
    # served.
    clock.now += ARTWORK_RETRY_SECONDS
    fetch.failures.clear()
    assert service.get("https://down.invalid/2.jpg").body == PNG
    assert fetch.urls[-1] == "https://down.invalid/2.jpg"


@pytest.mark.parametrize(
    ("failure", "answer"),
    [
        (ArtworkFetchError("404 not found"), None),
        (None, ("text/html", b"<p>gone</p>")),
    ],
    ids=["refused", "not-an-image"],
)
def test_a_url_refused_or_not_an_image_fails_alone_for_a_minute(
    tmp_path: Path, failure: ArtworkFetchError | None, answer: tuple[str, bytes] | None
) -> None:
    bad = "https://images.invalid/gone.jpg"
    asked: list[str] = []

    def fetch(url: str) -> tuple[str, bytes]:
        asked.append(url)
        if url == bad and failure is not None:
            raise failure
        if url == bad and answer is not None:
            return answer
        return "image/png", PNG

    clock = Clock()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch, clock=clock)

    for _ in range(2):
        with pytest.raises(ArtworkFetchError):
            service.get(bad)
    # The same host's other art is fetched as usual.
    assert service.get("https://images.invalid/fine.jpg").body == PNG
    assert asked == [bad, "https://images.invalid/fine.jpg"]

    clock.now += ARTWORK_RETRY_SECONDS
    with pytest.raises(ArtworkFetchError):
        service.get(bad)
    assert asked[-1] == bad


class _Answer(BaseHTTPRequestHandler):
    """An image host answering the status its path names (``/503``)."""

    def do_GET(self) -> None:
        self.send_response(int(self.path.strip("/").split(".")[0]))
        self.end_headers()

    @override
    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def image_host() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Answer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    ("path", "down"),
    [("/404.jpg", False), ("/503.jpg", True), ("/429.jpg", True), ("/a b.jpg", False)],
    ids=["404", "503", "429", "unsendable"],
)
def test_a_failed_fetch_says_whether_the_image_host_itself_is_down(
    image_host: str, path: str, down: bool
) -> None:
    with pytest.raises(ArtworkFetchError) as caught:
        urlopen_artwork(image_host + path)
    assert isinstance(caught.value, ArtworkSourceDown) is down


def test_an_image_host_that_refuses_connections_is_down() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        closed = probe.getsockname()[1]
    with pytest.raises(ArtworkSourceDown):
        urlopen_artwork(f"http://127.0.0.1:{closed}/1.jpg")


@pytest.mark.parametrize("target", ["http://127.0.0.1:1/plain.jpg", "file:///etc/passwd"])
def test_artwork_refuses_non_https_redirects(target: str) -> None:
    """Redirects downgrading from HTTPS must fail as ArtworkFetchError."""

    from typing import override

    class _Redirect(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", target)
            self.end_headers()

        @override
        def log_message(self, format: str, *args: object) -> None:
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Redirect)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/redirect.jpg"
        with pytest.raises(ArtworkFetchError, match="must be https|is not allowed") as caught:
            urlopen_artwork(url)
    finally:
        server.shutdown()
        server.server_close()
    assert not isinstance(caught.value, ArtworkSourceDown)


def test_after_the_minute_one_request_tries_the_host_while_the_rest_wait(
    tmp_path: Path,
) -> None:
    fetch = ScriptedFetch({"https://down.invalid/1.jpg": ArtworkSourceDown("timed out")})
    clock = Clock()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch, clock=clock)
    with pytest.raises(ArtworkSourceDown):
        service.get("https://down.invalid/1.jpg")
    # Still remembered just before the minute is over.
    clock.now += ARTWORK_RETRY_SECONDS - 1
    with pytest.raises(ArtworkFetchError, match="down.invalid did not answer"):
        service.get("https://down.invalid/2.jpg")
    assert fetch.urls == ["https://down.invalid/1.jpg"]

    clock.now += 1
    # The first request after the minute asks again. While its fetch is out,
    # another request for the host is answered from memory rather than
    # joining it, and once it fails the host is remembered again.
    during: list[str] = []

    def meanwhile() -> None:
        try:
            service.get("https://down.invalid/2.jpg")
        except ArtworkSourceDown:
            during.append("fetched")
        except ArtworkFetchError:
            during.append("remembered")

    fetch.during = meanwhile
    with pytest.raises(ArtworkSourceDown):
        service.get("https://down.invalid/1.jpg")
    fetch.during = None
    assert during == ["remembered"]
    with pytest.raises(ArtworkFetchError):
        service.get("https://down.invalid/2.jpg")
    assert fetch.urls == ["https://down.invalid/1.jpg"] * 2


def test_a_fetch_from_a_host_that_succeeds_clears_its_failure(tmp_path: Path) -> None:
    fetch = ScriptedFetch({"https://cdn.invalid/miss.jpg": ArtworkSourceDown("502")})
    clock = Clock()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch, clock=clock)
    with pytest.raises(ArtworkSourceDown):
        service.get("https://cdn.invalid/miss.jpg")
    clock.now += ARTWORK_RETRY_SECONDS
    assert service.get("https://cdn.invalid/hit.jpg").body == PNG
    # The host answered, so its other art is asked for at once.
    clock.now += 1
    with pytest.raises(ArtworkSourceDown):
        service.get("https://cdn.invalid/miss.jpg")
    assert fetch.urls[-1] == "https://cdn.invalid/miss.jpg"


def test_a_malformed_artwork_url_is_a_failed_fetch(tmp_path: Path) -> None:
    fetch = RecordingFetch()
    with pytest.raises(ArtworkFetchError, match="malformed"):
        ArtworkService(tmp_path / "artwork", fetch=fetch).get("https://[::1/x.jpg")
    assert fetch.urls == []


# -- the discovered-title route -------------------------------------------


def test_a_candidate_poster_is_served_from_what_the_search_already_answered(
    client: TestClient, fetch: RecordingFetch
) -> None:
    """Twenty thumbnails cost no further provider calls."""

    search = client.get("/api/v1/metadata/search", headers=HEADERS, params={"query": "blade"})
    poster = client.get("/api/v1/metadata/tmdb/78/poster", headers=HEADERS)

    assert search.status_code == 200
    # The provider's own URL is deliberately absent from what the browser sees.
    candidate = search.json()["candidates"][0]
    assert candidate["poster"] is True
    assert "poster_url" not in candidate
    assert poster.status_code == 200
    assert poster.content == PNG
    assert poster.headers["content-type"] == "image/png"
    assert poster.headers["cache-control"] == "public, max-age=86400"
    assert poster.headers["etag"]
    assert fetch.urls == ["https://images.invalid/78.jpg"]
    unchanged = client.get(
        "/api/v1/metadata/tmdb/78/poster",
        headers={**HEADERS, "If-None-Match": poster.headers["etag"]},
    )
    assert unchanged.status_code == 304
    assert unchanged.headers["etag"] == poster.headers["etag"]


def test_a_candidate_poster_is_resolved_without_a_prior_search(
    client: TestClient, fetch: RecordingFetch
) -> None:
    """A bookmarked page still shows artwork: the identifier is looked up."""

    poster = client.get("/api/v1/metadata/tvdb/81189/poster", headers=HEADERS)
    unknown = client.get("/api/v1/metadata/tmdb/999999/poster", headers=HEADERS)

    assert poster.status_code == 200
    assert fetch.urls == ["https://images.invalid/81189.jpg"]
    assert unknown.status_code == 404


# -- the library route -----------------------------------------------------


def test_the_library_and_target_reads_say_whether_artwork_can_be_served(
    client: TestClient, fetch: RecordingFetch
) -> None:
    """A flag, not a URL: the browser is never given a CDN address."""

    added = _added(client)

    library = client.get("/api/v1/library", headers=HEADERS)
    target = client.get(f"/api/v1/library/{added['owner']}/{added['key']}", headers=HEADERS)

    row = library.json()["items"][0]
    assert row["poster"] is True
    assert target.json()["poster"] is True
    for document in (row, target.json()):
        assert not [name for name in document if name.endswith("_url")]
    poster = client.get(f"/api/v1/library/{added['owner']}/{added['key']}/poster", headers=HEADERS)
    assert poster.status_code == 200
    assert poster.content == PNG
    assert poster.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert fetch.urls == ["https://images.invalid/78.jpg"]


def test_library_posters_vary_by_cookie(client: TestClient) -> None:
    """A browser must not show one account's cached poster to the next."""

    added = _added(client)
    url = f"/api/v1/library/{added['owner']}/{added['key']}/poster"

    poster = client.get(url, headers=HEADERS)
    unchanged = client.get(url, headers={**HEADERS, "If-None-Match": poster.headers["etag"]})

    assert (poster.status_code, unchanged.status_code) == (200, 304)
    assert "Cookie" in poster.headers["vary"].split(", ")
    assert "Cookie" in unchanged.headers["vary"].split(", ")


def test_a_provider_cdn_that_fails_is_a_bad_gateway_rather_than_a_missing_poster(
    tmp_path: Path,
) -> None:
    """ "No poster" is cacheable; "the CDN did not answer" is a retry."""

    provider = entry_point(
        "controlled-metadata",
        "tests.discovery_provider:definition",
        "solarr.metadata_providers",
    )
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        artwork_fetch=FailingFetch(),
        plugins=HostPlugins(
            metadata_providers=discover_metadata_providers((provider,)),
            channel=InProcessPluginChannel(),
        ),
    )
    with TestClient(app) as started:
        assert (
            started.post(
                "/api/v1/metadata-providers",
                headers=HEADERS,
                json={
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": {},
                },
            ).status_code
            == 200
        )
        assert started.get("/api/v1/metadata/tmdb/78/poster", headers=HEADERS).status_code == 502


def test_a_poster_waiting_on_its_image_host_holds_up_no_other_request(tmp_path: Path) -> None:
    # The poster routes await the fetch; one that blocked the event loop or a
    # worker while its image host stayed silent would stall the page.
    provider = entry_point(
        "controlled-metadata",
        "tests.discovery_provider:definition",
        "solarr.metadata_providers",
    )
    held = HeldFetch()
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        artwork_fetch=held,
        plugins=HostPlugins(
            metadata_providers=discover_metadata_providers((provider,)),
            channel=InProcessPluginChannel(),
        ),
    )
    with TestClient(app) as started, ThreadPoolExecutor(1) as pool:
        assert (
            started.post(
                "/api/v1/metadata-providers",
                headers=HEADERS,
                json={
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": {},
                },
            ).status_code
            == 200
        )
        # One worker for every sync route, as when a page's posters had taken
        # the rest: the poster must not be holding it.
        assert started.portal is not None
        started.portal.call(_one_default_thread)
        poster = pool.submit(started.get, "/api/v1/metadata/tmdb/78/poster", headers=HEADERS)
        try:
            deadline = time.monotonic() + 30
            while not held.urls and time.monotonic() < deadline:
                time.sleep(0.01)
            assert held.urls
            asked = time.monotonic()
            assert started.get("/api/v1/health", headers=HEADERS).status_code == 200
            assert time.monotonic() - asked < 2
        finally:
            held.release.set()
        assert poster.result(timeout=10).status_code == 200


def _one_default_thread() -> None:
    to_thread.current_default_thread_limiter().total_tokens = 1


def test_a_poster_route_is_authenticated(client: TestClient) -> None:
    assert client.get("/api/v1/metadata/tmdb/78/poster").status_code == 401
    assert client.get("/api/v1/library/movie/anything/poster").status_code == 401


# -- the remembered candidates --------------------------------------------


def test_the_poster_directory_forgets_its_oldest_terms(tmp_path: Path) -> None:
    """A session's searches are a cache, not a record that grows forever."""

    del tmp_path
    calls: list[str] = []

    class NoProviders:
        def resolve(self, request: object) -> None:
            calls.append(repr(request))
            raise LookupError("no provider")

    from solarr_plugin_api import MetadataCandidate, MetadataIdentifier, MetadataKind

    # Only ``resolve`` is reached, so the stand-in implements just that.
    providers = cast(MetadataProviderService, NoProviders())
    directory = PosterDirectory(providers, lambda: (), capacity=2)
    directory.remember(
        MetadataCandidate(
            MetadataKind.MOVIE,
            MetadataIdentifier("tmdb", str(number)),
            f"Film {number}",
            poster_url=f"https://images.invalid/{number}.jpg",
        )
        for number in (1, 2, 3)
    )

    assert directory.poster_url(MetadataIdentifier("tmdb", "1")) == ""
    assert directory.poster_url(MetadataIdentifier("tmdb", "3")) == "https://images.invalid/3.jpg"
    # No kind is registered, so the evicted identifier had nowhere to fall back
    # to — which is the point: eviction is a cache miss, not a wrong answer.
    assert calls == []


def test_posters_found_one_by_one_keep_the_poster_directory_bound() -> None:
    """An answer looked up on a miss is held to the same bound."""

    from solarr_plugin_api import (
        MetadataIdentifier,
        MetadataImage,
        MetadataLookup,
        MetadataResult,
    )

    asked: list[str] = []

    class Provider:
        def resolve(self, request: MetadataLookup) -> MetadataResult:
            asked.append(request.identifier.value)
            return MetadataResult(
                request.kind,
                "Film",
                (request.identifier,),
                images=(
                    MetadataImage(
                        "poster", f"https://images.invalid/{request.identifier.value}.jpg"
                    ),
                ),
            )

    directory = PosterDirectory(
        cast(MetadataProviderService, Provider()), lambda: ("movie",), capacity=2
    )
    for number in ("1", "2", "3", "3", "2", "1"):
        url = directory.poster_url(MetadataIdentifier("tmdb", number))
        assert url == f"https://images.invalid/{number}.jpg"

    # 3 and 2 were still held; 1 had been evicted and is looked up again.
    assert asked == ["1", "2", "3", "1"]


# -- artwork the library already has ---------------------------------------


def test_the_first_name_the_ecosystem_writes_wins(tmp_path: Path) -> None:
    """Precedence is by name, so two conventions in one folder are not a coin toss."""

    index = LocalPosterIndex()
    (tmp_path / "cover.jpg").write_bytes(PNG)

    assert index.path(str(tmp_path)) == tmp_path / "cover.jpg"
    (tmp_path / "folder.jpg").write_bytes(PNG)
    assert index.path(str(tmp_path)) == tmp_path / "folder.jpg"
    (tmp_path / "poster.png").write_bytes(PNG)
    assert index.path(str(tmp_path)) == tmp_path / "poster.png"


def test_a_folder_is_searched_once_until_something_in_it_changes(tmp_path: Path) -> None:
    """A ten-thousand-row page must cost a `stat` per folder, not a dozen probes."""

    searched: list[Path] = []

    class CountingIndex(LocalPosterIndex):
        @staticmethod
        @override
        def _search(folder: Path) -> Path | None:
            searched.append(folder)
            return LocalPosterIndex._search(folder)

    index = CountingIndex()
    (tmp_path / "poster.jpg").write_bytes(PNG)

    assert [index.has(str(tmp_path)) for _ in range(5)] == [True] * 5
    assert searched == [tmp_path]
    # Adding a file changes the folder's own modification time, which is what
    # the memo is keyed on, so the next question is answered afresh.
    (tmp_path / "extra.txt").write_text("x")
    assert index.has(str(tmp_path))
    assert searched == [tmp_path, tmp_path]


@pytest.mark.parametrize(
    ("name", "body"),
    (
        # The extension is a claim; the bytes are the evidence.
        ("poster.jpg", b"<script>alert(1)</script>"),
        ("poster.png", b"%PDF-1.4"),
        ("poster.webp", b""),
        ("poster.jpg", b"\xff\xd8\xff" + b"x" * MAX_ARTWORK_BYTES),
    ),
)
def test_what_is_not_a_storable_image_on_disk_is_not_served(
    tmp_path: Path, name: str, body: bytes
) -> None:
    index = LocalPosterIndex()
    (tmp_path / name).write_bytes(body)

    # Found, because the name matched — but not servable, so the caller falls
    # through to the provider rather than being handed a failure.
    assert index.path(str(tmp_path)) == tmp_path / name
    assert index.read(str(tmp_path)) is None


def test_art_beside_the_media_is_answered_before_any_provider_is_asked(
    client: TestClient, fetch: RecordingFetch, tmp_path: Path
) -> None:
    """The only art anyone chose beats whatever the provider currently vends."""

    folder = tmp_path / "Blade Runner (1982)"
    folder.mkdir()
    (folder / "poster.jpg").write_bytes(PNG)
    added = _added_at(client, folder)

    poster = client.get(f"/api/v1/library/{added['owner']}/{added['key']}/poster", headers=HEADERS)

    assert poster.status_code == 200
    assert poster.content == PNG
    # Revalidated rather than immutable: the operator can replace this file.
    assert poster.headers["cache-control"] == "no-cache"
    # The provider vended a URL for this title and was never asked for it.
    assert fetch.urls == []
    route = f"/api/v1/library/{added['owner']}/{added['key']}/poster"
    repeated = client.get(route, headers={**HEADERS, "If-None-Match": poster.headers["etag"]})
    (folder / "poster.jpg").write_bytes(PNG + b"\x00")
    changed = client.get(route, headers={**HEADERS, "If-None-Match": poster.headers["etag"]})

    assert repeated.status_code == 304
    assert changed.status_code == 200
    assert changed.headers["etag"] != poster.headers["etag"]


def test_a_library_row_shows_art_no_provider_vended(client: TestClient, tmp_path: Path) -> None:
    """Otherwise the feature is invisible: the row decides whether to ask at all."""

    with_art = tmp_path / "With Art"
    with_art.mkdir()
    (with_art / "poster.jpg").write_bytes(PNG)
    without = tmp_path / "Without"
    without.mkdir()
    missing = tmp_path / "Unmounted"
    _unresolved_at(client, "with-art", with_art)
    _unresolved_at(client, "without", without)
    _unresolved_at(client, "missing", missing)
    assert (
        client.post(
            "/api/v1/movies",
            headers=HEADERS,
            json={
                "key": "no-path",
                "title": "No Path",
                "editions": [{"key": "default", "aliases": [], "is_default": True}],
            },
        ).status_code
        == 200
    )

    rows = {
        row["key"]: row["poster"]
        for row in client.get("/api/v1/library", headers=HEADERS).json()["items"]
    }
    target = client.get("/api/v1/library/movie/with-art", headers=HEADERS)
    poster = client.get("/api/v1/library/movie/with-art/poster", headers=HEADERS)

    assert rows == {"missing": False, "no-path": False, "with-art": True, "without": False}
    assert target.json()["poster"] is True
    assert poster.status_code == 200
    assert poster.content == PNG
    assert client.get("/api/v1/library/movie/without/poster", headers=HEADERS).status_code == 404
    assert client.get("/api/v1/library/movie/missing/poster", headers=HEADERS).status_code == 404
    assert client.get("/api/v1/library/movie/no-path/poster", headers=HEADERS).status_code == 404


def test_a_library_page_checks_local_art_only_for_returned_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pagination bounds filesystem work as well as the response body."""

    app = create_app(tmp_path / "library.db", "api-secret")
    folders = {title: tmp_path / title for title in ("Alpha", "Beta", "Gamma")}
    for folder in folders.values():
        folder.mkdir()
    (folders["Beta"] / "poster.jpg").write_bytes(PNG)

    with TestClient(app) as started:
        for title, folder in folders.items():
            _unresolved_at(started, title.casefold(), folder)

        checked: list[str | None] = []
        local_posters = app.state.runtime.local_posters
        original = local_posters.has

        def counted(directory: str | None) -> bool:
            checked.append(directory)
            return original(directory)

        monkeypatch.setattr(local_posters, "has", counted)
        page = started.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"page": 2, "page_size": 1},
        )

    assert page.status_code == 200
    assert [(row["title"], row["poster"]) for row in page.json()["items"]] == [("Unknown", True)]
    assert checked == [str(folders["Beta"])]


def test_a_mis_named_local_file_falls_through_to_the_provider(
    client: TestClient, fetch: RecordingFetch, tmp_path: Path
) -> None:
    folder = tmp_path / "Blade Runner (1982)"
    folder.mkdir()
    (folder / "poster.jpg").write_bytes(b"<html>not an image</html>")
    added = _added_at(client, folder)

    poster = client.get(f"/api/v1/library/{added['owner']}/{added['key']}/poster", headers=HEADERS)

    assert poster.status_code == 200
    assert poster.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert fetch.urls == ["https://images.invalid/78.jpg"]


class HeldFetch:
    """An image host that answers only once released, counting fetches in flight."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.in_flight = 0
        self.most = 0
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[str, bytes]:
        with self.lock:
            self.urls.append(url)
            self.in_flight += 1
            self.most = max(self.most, self.in_flight)
        try:
            self.release.wait(10)
            return "image/png", PNG
        finally:
            with self.lock:
                self.in_flight -= 1


def test_an_image_host_is_asked_a_few_fetches_at_a_time_and_a_stalled_one_fails_the_rest_now(
    tmp_path: Path,
) -> None:
    # A page asks for fifty posters at once. At the start of an outage each
    # waited out the timeout on a worker and one of the tab's connections: now three ask the host,
    # and the rest fail once those have
    # gone unanswered for the stall time.
    fetch = HeldFetch()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch, host_fetches=3, stall_seconds=0.3)

    async def run() -> list[Artwork | BaseException]:
        posters = [
            asyncio.create_task(service.serve(f"https://images.invalid/{index}.jpg"))
            for index in range(12)
        ]
        # The other host is not held up by this one's.
        other = asyncio.create_task(service.serve("https://elsewhere.invalid/1.jpg"))
        async with asyncio.timeout(5):
            while len(fetch.urls) < 4:  # noqa: ASYNC110 -- counted by the fetch threads
                await asyncio.sleep(0.01)
            done, _ = await asyncio.wait(posters, timeout=2)
        failed = [task for task in done if task.exception() is not None]
        assert len(failed) == 9
        assert all("is not answering yet" in str(task.exception()) for task in failed)
        fetch.release.set()
        return await asyncio.gather(*posters, other, return_exceptions=True)

    outcomes = asyncio.run(run())

    assert fetch.most == 4
    assert sum(isinstance(outcome, Artwork) for outcome in outcomes) == 4
    assert len([url for url in fetch.urls if "images.invalid" in url]) == 3


def test_a_cold_cache_from_a_host_that_answers_is_fetched_whole(tmp_path: Path) -> None:
    # Waiting for a slot is not a stall while the host keeps answering.
    fetch = RecordingFetch()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch, host_fetches=2, stall_seconds=1)

    async def run() -> list[Artwork]:
        return await asyncio.gather(
            *(service.serve(f"https://images.invalid/{index}.jpg") for index in range(30))
        )

    assert len(asyncio.run(run())) == 30
    assert len(fetch.urls) == 30


def test_posters_waiting_on_their_host_leave_the_worker_pool_to_page_reads(
    tmp_path: Path,
) -> None:
    # FastAPI runs a page's reads on anyio's default threads; posters waiting
    # for a host that does not answer must not take them.
    fetch = HeldFetch()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch, stall_seconds=5)

    async def run() -> str:
        to_thread.current_default_thread_limiter().total_tokens = 1
        posters = [
            asyncio.create_task(service.serve(f"https://images.invalid/{index}.jpg"))
            for index in range(6)
        ]
        async with asyncio.timeout(5):
            while len(fetch.urls) < 3:  # noqa: ASYNC110 -- counted by the fetch threads
                await asyncio.sleep(0.01)
        try:
            async with asyncio.timeout(2):
                return await to_thread.run_sync(lambda: "page read")
        finally:
            fetch.release.set()
            await asyncio.gather(*posters, return_exceptions=True)

    assert asyncio.run(run()) == "page read"


def test_art_known_to_fail_is_refused_without_waiting_for_its_host(tmp_path: Path) -> None:
    # The host's one slot is held by a fetch that has not answered; a URL that
    # already failed is answered from memory rather than queued behind it.
    held = HeldFetch()

    def fetch(url: str) -> tuple[str, bytes]:
        if url.endswith("refused.jpg"):
            raise ArtworkFetchError("the provider refused it")
        return held(url)

    service = ArtworkService(tmp_path / "artwork", fetch=fetch, host_fetches=1, stall_seconds=5)

    async def run() -> None:
        with pytest.raises(ArtworkFetchError, match="refused it"):
            await service.serve("https://images.invalid/refused.jpg")
        holder = asyncio.create_task(service.serve("https://images.invalid/held.jpg"))
        async with asyncio.timeout(5):
            while not held.urls:  # noqa: ASYNC110 -- counted by the fetch thread
                await asyncio.sleep(0.01)
        try:
            async with asyncio.timeout(1):
                with pytest.raises(ArtworkFetchError, match="not asked again yet"):
                    await service.serve("https://images.invalid/refused.jpg")
        finally:
            held.release.set()
            await holder

    asyncio.run(run())


def test_a_retry_that_ends_on_one_refused_url_does_not_shut_its_host_out(tmp_path: Path) -> None:
    # After an outage's minute the first request to try again hit a URL the
    # host refused (a 404); that ends the retry without clearing the host,
    # and a later poster from the host must still be asked for, not refused
    # for good.
    clock = [0.0]
    down = [True]
    fetched: list[str] = []

    def fetch(url: str) -> tuple[str, bytes]:
        fetched.append(url)
        if down[0]:
            raise ArtworkSourceDown("timed out")
        if url.endswith("gone.jpg"):
            raise ArtworkFetchError("HTTP Error 404: Not Found")
        return "image/png", PNG

    service = ArtworkService(tmp_path / "artwork", fetch=fetch, clock=lambda: clock[0])

    async def run() -> Artwork:
        with pytest.raises(ArtworkSourceDown):
            await service.serve("https://images.invalid/1.jpg")
        down[0] = False
        clock[0] = ARTWORK_RETRY_SECONDS + 1
        with pytest.raises(ArtworkFetchError, match="404"):
            await service.serve("https://images.invalid/gone.jpg")
        clock[0] += 600
        return await service.serve("https://images.invalid/2.jpg")

    assert asyncio.run(run()).body == PNG
    assert fetched[-1] == "https://images.invalid/2.jpg"


def test_one_slow_image_does_not_fail_a_host_that_keeps_answering(tmp_path: Path) -> None:
    # An original-size poster can take seconds; the host answering the
    # others meanwhile is not stalled.
    def fetch(url: str) -> tuple[str, bytes]:
        time.sleep(1.5 if url.endswith("/0.jpg") else 0.05)
        return "image/png", PNG

    service = ArtworkService(tmp_path / "artwork", fetch=fetch, host_fetches=3, stall_seconds=0.5)

    async def run() -> list[Artwork]:
        return await asyncio.gather(
            *(service.serve(f"https://images.invalid/{index}.jpg") for index in range(30))
        )

    assert len(asyncio.run(run())) == 30


def test_in_flight_locks_are_released_after_sequential_and_concurrent_fetches(
    tmp_path: Path,
) -> None:
    """ArtworkService._in_flight must not retain completed digest locks."""

    fetch = HeldFetch()
    service = ArtworkService(tmp_path / "artwork", fetch=fetch)

    async def run() -> tuple[Artwork, Artwork]:
        first = asyncio.create_task(service.serve("https://images.invalid/shared.jpg"))
        second = asyncio.create_task(service.serve("https://images.invalid/shared.jpg"))
        async with asyncio.timeout(5):
            while len(fetch.urls) < 1:  # noqa: ASYNC110 -- waited on fetch thread
                await asyncio.sleep(0.01)
            fetch.release.set()
            return await asyncio.gather(first, second)

    results = asyncio.run(run())
    assert len(results) == 2
    assert len(fetch.urls) == 1
    assert service._in_flight == {}


def _url(number: int) -> str:
    return f"https://images.invalid/{number}.png"


def _files(root: Path) -> set[str]:
    return {path.name for path in root.glob("*/*")}


def _age(root: Path, artwork: Artwork, seconds: int) -> None:
    """Make a cached image look last used this long ago."""

    then = time.time() - seconds
    os.utime(root / artwork.digest[:2] / f"{artwork.digest}.png", (then, then))


def test_a_limited_cache_drops_what_was_used_longest_ago(tmp_path: Path) -> None:
    fetch = RecordingFetch()
    service = ArtworkService(tmp_path, fetch=fetch, max_bytes=2 * len(PNG))
    first, second = service.get(_url(1)), service.get(_url(2))
    _age(tmp_path, first, 200)
    _age(tmp_path, second, 100)
    # Read again, the older one is now the one in use.
    service.get(_url(1))

    third = service.get(_url(3))

    assert _files(tmp_path) == {f"{first.digest}.png", f"{third.digest}.png"}


def test_a_limited_cache_clears_what_a_broken_write_left(tmp_path: Path) -> None:
    left = tmp_path / "ab" / "abcd.png.pending"
    left.parent.mkdir()
    left.write_bytes(PNG)
    service = ArtworkService(tmp_path, fetch=RecordingFetch(), max_bytes=10 * len(PNG))

    stored = service.get(_url(1))

    assert _files(tmp_path) == {f"{stored.digest}.png"}


def test_a_cache_that_cannot_be_pruned_still_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    service = ArtworkService(tmp_path, fetch=RecordingFetch(), max_bytes=0)

    def refuse(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(f"cannot remove {path} {missing_ok}")

    monkeypatch.setattr(Path, "unlink", refuse)

    assert service.get(_url(1)).body == PNG
    assert "pruned" in caplog.text


def test_a_limited_cache_serves_concurrent_requests(tmp_path: Path) -> None:
    service = ArtworkService(tmp_path, fetch=RecordingFetch(), max_bytes=3 * len(PNG))

    with ThreadPoolExecutor(8) as pool:
        served = list(pool.map(lambda n: service.get(_url(n % 12)).body, range(200)))

    assert served == [PNG] * 200
    assert len(_files(tmp_path)) <= 3
