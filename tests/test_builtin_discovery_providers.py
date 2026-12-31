"""Built-in provider discovery feeds, TMDB series bridge, TVDB fanart/trailers, and Audible ratings."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import ClassVar, cast
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins._audible import AudibleMetadataProvider
from solarr.builtins._tmdb import TmdbMetadataProvider
from solarr.builtins._tvdb import TvdbMetadataProvider
from solarr.builtins.audible import definition as audible_definition
from solarr.builtins.tmdb import definition as tmdb_definition
from solarr.compat.metadata import apply_series_metadata, series_lookup_payload
from solarr_plugin_api import (
    DiscoveryFeed,
    DiscoveryMetadataProvider,
    IdentifierBridgeProvider,
    MetadataDiscoveryQuery,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataQuery,
)

from .conftest import QuietHandler, serve


class _RecordingHandler(QuietHandler):
    routes: ClassVar[dict[str, tuple[int, dict[str, object]]]] = {}
    paths: ClassVar[list[str]] = []

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or "0"))
        self._send(200, {"data": {"token": "issued-token"}})

    def do_GET(self) -> None:
        type(self).paths.append(self.path)
        parsed = urlsplit(self.path)
        status, body = type(self).routes.get(parsed.path, (404, {"error": "not found"}))
        self._send(status, body)

    def _send(self, status: int, body: dict[str, object]) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def server_url() -> Iterator[str]:
    _RecordingHandler.routes = {}
    _RecordingHandler.paths = []
    with serve(_RecordingHandler) as url:
        yield url


def _tmdb(base_url: str, *, image_base_url: str | None = None) -> TmdbMetadataProvider:
    config = {"api_token": "test-token", "base_url": f"{base_url}/3"}
    if image_base_url is not None:
        config["image_base_url"] = image_base_url
    return TmdbMetadataProvider(config)


def test_provider_manifests_and_protocol_conformance(server_url: str) -> None:
    assert {
        "browse:movie",
        "browse:series",
        "bridge:series",
    } <= tmdb_definition.manifest.capabilities
    assert "series" not in tmdb_definition.manifest.capabilities
    assert "browse:audiobook" in audible_definition.manifest.capabilities

    tmdb = _tmdb(server_url)
    audible = AudibleMetadataProvider({"region": "com", "base_url": server_url})
    assert isinstance(tmdb, DiscoveryMetadataProvider)
    assert isinstance(tmdb, IdentifierBridgeProvider)
    assert isinstance(audible, DiscoveryMetadataProvider)


@pytest.mark.parametrize(
    ("feed", "expected_path", "extra_query"),
    [
        (DiscoveryFeed.TRENDING, "/3/trending/movie/week", {}),
        (DiscoveryFeed.POPULAR, "/3/movie/popular", {}),
        (
            DiscoveryFeed.UPCOMING,
            "/3/discover/movie",
            {
                "primary_release_date.gte": [
                    (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
                ],
                "sort_by": ["popularity.desc"],
            },
        ),
        (DiscoveryFeed.TOP_RATED, "/3/movie/top_rated", {}),
    ],
)
def test_tmdb_browse_movies_covers_all_feeds_and_w1280_backdrops(
    server_url: str,
    feed: DiscoveryFeed,
    expected_path: str,
    extra_query: dict[str, list[str]],
) -> None:
    _RecordingHandler.routes[expected_path] = (
        200,
        {
            "page": 2,
            "total_pages": 5,
            "results": [
                {
                    "id": 603,
                    "title": "The Matrix",
                    "original_title": "The Matrix",
                    "release_date": "1999-03-30",
                    "overview": "A hacker learns the truth.",
                    "poster_path": "/poster.jpg",
                    "backdrop_path": "/backdrop.jpg",
                    "vote_average": 8.2,
                    "vote_count": 25000,
                },
                {
                    "id": 604,
                    "title": "Unrated Preview",
                    "release_date": "2027-01-10",
                    "vote_average": 0.0,
                    "vote_count": 0,
                },
                {"id": 605, "title": ""},
            ],
        },
    )

    page = _tmdb(server_url).browse(
        MetadataDiscoveryQuery(MetadataKind.MOVIE, feed, limit=10, page=2)
    )

    assert len(_RecordingHandler.paths) == 1
    parsed = urlsplit(_RecordingHandler.paths[0])
    query = parse_qs(parsed.query)
    assert parsed.path == expected_path
    assert query["include_adult"] == ["false"]
    assert query["page"] == ["2"]
    for key, expected in extra_query.items():
        assert query[key] == expected

    assert page.has_more is True
    assert len(page.candidates) == 2
    first, second = page.candidates
    assert first.kind is MetadataKind.MOVIE
    assert first.identifier == MetadataIdentifier("tmdb", "603")
    assert first.title == "The Matrix"
    assert first.year == 1999
    assert first.rating == 8.2
    assert first.poster_url == "https://image.tmdb.org/t/p/original/poster.jpg"
    assert first.backdrop_url == "https://image.tmdb.org/t/p/w1280/backdrop.jpg"
    assert second.rating is None


@pytest.mark.parametrize(
    ("feed", "expected_path", "extra_query"),
    [
        (DiscoveryFeed.TRENDING, "/3/trending/tv/week", {}),
        (DiscoveryFeed.POPULAR, "/3/tv/popular", {}),
        (
            DiscoveryFeed.UPCOMING,
            "/3/discover/tv",
            {
                "first_air_date.gte": [(datetime.now(UTC).date() + timedelta(days=1)).isoformat()],
                "sort_by": ["popularity.desc"],
            },
        ),
        (DiscoveryFeed.TOP_RATED, "/3/tv/top_rated", {}),
    ],
)
def test_tmdb_browse_series_covers_all_feeds(
    server_url: str,
    feed: DiscoveryFeed,
    expected_path: str,
    extra_query: dict[str, list[str]],
) -> None:
    _RecordingHandler.routes[expected_path] = (
        200,
        {
            "page": 3,
            "total_pages": 3,
            "results": [
                {
                    "id": 1396,
                    "name": "Breaking Bad",
                    "original_name": "Breaking Bad",
                    "first_air_date": "2008-01-20",
                    "overview": "A chemistry teacher turns to crime.",
                    "poster_path": "/bb-poster.jpg",
                    "backdrop_path": "/bb-backdrop.jpg",
                    "vote_average": 8.9,
                    "vote_count": 14000,
                }
            ],
        },
    )

    page = _tmdb(server_url, image_base_url="https://proxy.example/img/original").browse(
        MetadataDiscoveryQuery(MetadataKind.SERIES, feed, limit=5, page=3)
    )

    parsed = urlsplit(_RecordingHandler.paths[0])
    query = parse_qs(parsed.query)
    assert parsed.path == expected_path
    assert query["include_adult"] == ["false"]
    assert query["page"] == ["3"]
    for key, expected in extra_query.items():
        assert query[key] == expected

    assert page.has_more is False
    assert len(page.candidates) == 1
    candidate = page.candidates[0]
    assert candidate.kind is MetadataKind.SERIES
    assert candidate.identifier == MetadataIdentifier("tmdb", "1396")
    assert candidate.title == "Breaking Bad"
    assert candidate.year == 2008
    assert candidate.rating == 8.9
    assert candidate.poster_url == "https://proxy.example/img/original/bb-poster.jpg"
    assert candidate.backdrop_url == "https://proxy.example/img/w1280/bb-backdrop.jpg"


def test_tmdb_browse_limit_custom_image_base_and_edge_cases(server_url: str) -> None:
    _RecordingHandler.routes["/3/movie/popular"] = (
        200,
        {
            "page": 1,
            "total_pages": 4,
            "results": [
                {"id": 1, "title": "One", "backdrop_path": "/one.jpg"},
                {"id": 2, "title": "Two", "backdrop_path": "/two.jpg"},
            ],
        },
    )
    provider = _tmdb(server_url, image_base_url="https://cdn.example/w780")

    limited = provider.browse(
        MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.POPULAR, limit=1, page=1)
    )
    assert len(limited.candidates) == 1
    assert limited.has_more is True
    assert limited.candidates[0].backdrop_url == "https://cdn.example/w780/one.jpg"

    # Unsupported kind makes no request.
    _RecordingHandler.paths.clear()
    empty_kind = provider.browse(
        MetadataDiscoveryQuery(MetadataKind.AUDIOBOOK, DiscoveryFeed.POPULAR)
    )
    assert empty_kind.candidates == ()
    assert empty_kind.has_more is False
    assert _RecordingHandler.paths == []

    # 404 yields an empty page.
    _RecordingHandler.routes.clear()
    missing = provider.browse(MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TOP_RATED))
    assert missing.candidates == ()
    assert missing.has_more is False


def test_tmdb_movie_lookup_uses_w1280_for_fanart(server_url: str) -> None:
    _RecordingHandler.routes["/3/movie/603"] = (
        200,
        {
            "id": 603,
            "title": "The Matrix",
            "poster_path": "/poster.jpg",
            "backdrop_path": "/backdrop.jpg",
            "videos": {
                "results": [
                    {"site": "YouTube", "type": "Trailer", "key": "bad"},
                    {"site": "YouTube", "type": "Trailer", "key": "vKQi3bBA1y8"},
                ]
            },
        },
    )

    result = _tmdb(server_url).lookup(
        MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "603"))
    )

    assert result is not None
    assert result.images == (
        MetadataImage("poster", "https://image.tmdb.org/t/p/original/poster.jpg"),
        MetadataImage("fanart", "https://image.tmdb.org/t/p/w1280/backdrop.jpg"),
    )
    assert result.trailer_id == "vKQi3bBA1y8"


def test_tmdb_bridge_identifier_maps_tvdb_imdb_w1280_fanart_and_trailer(server_url: str) -> None:
    _RecordingHandler.routes["/3/tv/1396"] = (
        200,
        {
            "id": 1396,
            "name": "Breaking Bad",
            "first_air_date": "2008-01-20",
            "overview": "A chemistry teacher diagnosed with cancer.",
            "genres": [{"id": 18, "name": "Drama"}, {"id": 80, "name": "Crime"}],
            "episode_run_time": [47, 50],
            "vote_average": 8.9,
            "vote_count": 14000,
            "poster_path": "/poster.jpg",
            "backdrop_path": "/backdrop.jpg",
            "networks": [{"id": 174, "name": "AMC"}],
            "status": "Ended",
            "external_ids": {"tvdb_id": 81189, "imdb_id": "tt0903747"},
            "videos": {
                "results": [
                    {"site": "Vimeo", "type": "Trailer", "key": "12345678901"},
                    {"site": "YouTube", "type": "Teaser", "key": "aaaaaaaaaaa"},
                    {"site": "YouTube", "type": "Trailer", "key": "too-short"},
                    {"site": "YouTube", "type": "Trailer", "key": "HhesaQXLuRY"},
                ]
            },
        },
    )

    result = _tmdb(server_url).bridge_identifier(
        MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "1396"))
    )

    assert _RecordingHandler.paths == ["/3/tv/1396?append_to_response=external_ids,videos"]
    assert result is not None
    assert result.title == "Breaking Bad"
    assert result.identifiers == (
        MetadataIdentifier("tmdb", "1396"),
        MetadataIdentifier("tvdb", "81189"),
        MetadataIdentifier("imdb", "tt0903747"),
    )
    assert result.year == 2008
    assert result.overview == "A chemistry teacher diagnosed with cancer."
    assert result.genres == ("Drama", "Crime")
    assert result.runtime_minutes == 47
    assert result.rating == 8.9
    assert result.rating_votes == 14000
    assert result.images == (
        MetadataImage("poster", "https://image.tmdb.org/t/p/original/poster.jpg"),
        MetadataImage("fanart", "https://image.tmdb.org/t/p/w1280/backdrop.jpg"),
    )
    assert result.trailer_id == "HhesaQXLuRY"
    assert result.network == "AMC"
    assert result.status == "Ended"


def test_tmdb_bridge_identifier_without_tvdb_id_and_invalid_trailers(server_url: str) -> None:
    _RecordingHandler.routes["/3/tv/99999"] = (
        200,
        {
            "id": 99999,
            "name": "No TVDB Yet",
            "external_ids": {"tvdb_id": None, "imdb_id": "tt9999999"},
            "videos": {
                "results": [
                    {"site": "YouTube", "type": "Trailer", "key": "HhesaQXLuRY\n"},
                    {"site": "YouTube", "type": "Trailer", "key": "bad!key1234"},
                    {"site": "YouTube", "type": "Trailer", "key": "twelvechars1"},
                ]
            },
        },
    )
    provider = _tmdb(server_url)

    result = provider.bridge_identifier(
        MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "99999"))
    )
    assert result is not None
    assert result.identifiers == (
        MetadataIdentifier("tmdb", "99999"),
        MetadataIdentifier("imdb", "tt9999999"),
    )
    assert result.trailer_id == ""

    _RecordingHandler.paths.clear()
    assert (
        provider.bridge_identifier(
            MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "99999"))
        )
        is None
    )
    assert (
        provider.bridge_identifier(
            MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "81189"))
        )
        is None
    )
    assert _RecordingHandler.paths == []
    assert (
        provider.bridge_identifier(
            MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "404"))
        )
        is None
    )


def test_tvdb_lookup_extracts_fanart_youtube_trailer_and_compat_projects(
    server_url: str,
) -> None:
    _RecordingHandler.routes["/v4/series/81189/extended"] = (
        200,
        {
            "data": {
                "id": 81189,
                "name": "Breaking Bad",
                "originalLanguage": "eng",
                "firstAired": "2008-01-20",
                "image": "https://artworks.thetvdb.com/poster.jpg",
                "artworks": [
                    {
                        "type": 2,
                        "image": "https://artworks.thetvdb.com/other-poster.jpg",
                        "score": 999999,
                    },
                    {"type": 3, "image": "   ", "score": 500},
                    {
                        "type": 3,
                        "image": "https://artworks.thetvdb.com/fanart-low.jpg",
                        "score": 100,
                    },
                    {
                        "type": 3,
                        "image": "https://artworks.thetvdb.com/fanart-best.jpg",
                        "score": 250,
                    },
                ],
                "trailers": [
                    {"url": "https://vimeo.com/123456789", "language": "eng"},
                    {"url": "https://youtube.com.evil.example/watch?v=HhesaQXLuRY"},
                    {"url": "https://www.youtube.com/watch?v=too-short", "language": "eng"},
                    {"url": "https://youtu.be/dQw4w9WgXcQ?t=10", "language": "spa"},
                    {
                        "url": "https://www.youtube.com/watch?v=HhesaQXLuRY&feature=share",
                        "language": "eng",
                    },
                ],
                "remoteIds": [{"sourceName": "TheMovieDB.com", "id": "1396"}],
                "status": {"name": "Ended"},
            }
        },
    )
    provider = TvdbMetadataProvider({"api_key": "k", "base_url": f"{server_url}/v4"})

    result = provider.lookup(
        MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "81189"))
    )

    assert result is not None
    assert result.images == (
        MetadataImage("poster", "https://artworks.thetvdb.com/poster.jpg"),
        MetadataImage("fanart", "https://artworks.thetvdb.com/fanart-best.jpg"),
    )
    assert result.trailer_id == "HhesaQXLuRY"

    lookup_payload = series_lookup_payload(result)
    lookup_images = cast(list[dict[str, str]], lookup_payload["images"])
    assert [image["coverType"] for image in lookup_images] == ["poster", "fanart"]
    assert lookup_payload["remotePoster"] == "https://artworks.thetvdb.com/poster.jpg"

    stored_payload = apply_series_metadata({"id": 7}, result)
    stored_images = cast(list[dict[str, str]], stored_payload["images"])
    assert [image["coverType"] for image in stored_images] == ["poster", "fanart"]
    assert stored_images[1]["url"] == "/MediaCover/7/fanart.jpg"


@pytest.mark.parametrize(
    ("trailers", "expected"),
    [
        ([{"url": "https://youtu.be/abcdefghijk"}], "abcdefghijk"),
        ([{"url": "https://www.youtube.com/embed/0123456789_"}], "0123456789_"),
        ([{"url": "https://m.youtube.com/watch?v=AbCdEfGhIjK"}], "AbCdEfGhIjK"),
        ([{"url": "https://www.youtube.com/watch?v=short"}], ""),
        ([{"url": "https://www.youtube.com/watch?v=twelvechars1"}], ""),
        ([{"url": "https://www.youtube.com/watch?v=bad!chars12"}], ""),
        ([{"url": "https://vimeo.com/abcdefghijk"}], ""),
    ],
)
def test_tvdb_trailer_validation(
    server_url: str, trailers: list[dict[str, object]], expected: str
) -> None:
    _RecordingHandler.routes["/v4/series/1/extended"] = (
        200,
        {"data": {"id": 1, "name": "Test", "originalLanguage": "eng", "trailers": trailers}},
    )
    provider = TvdbMetadataProvider({"api_key": "k", "base_url": f"{server_url}/v4"})

    result = provider.lookup(MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "1")))
    assert result is not None
    assert result.trailer_id == expected


def test_audible_upcoming_lists_only_unreleased_books_and_ends_at_today(server_url: str) -> None:
    today = datetime.now(UTC).date()

    def product(asin: str, days: int | None) -> dict[str, object]:
        dated = {} if days is None else {"release_date": (today + timedelta(days=days)).isoformat()}
        return {"asin": asin, "title": asin, **dated}

    def answer(*products: dict[str, object]) -> None:
        _RecordingHandler.routes["/1.0/catalog/products"] = (
            200,
            {"total_results": 5000, "products": list(products)},
        )

    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})
    query = MetadataDiscoveryQuery(MetadataKind.AUDIOBOOK, DiscoveryFeed.UPCOMING, limit=10)

    answer(product("LATER", 90), product("UNDATED", None), product("TOMORROW", 1))
    page = provider.browse(query)
    # Audible refuses any sort it does not list; this one is the latest release first.
    sent = parse_qs(urlsplit(_RecordingHandler.paths[0]).query)
    assert sent["products_sort_by"] == ["-ReleaseDate"]
    assert [candidate.title for candidate in page.candidates] == ["LATER", "TOMORROW"]
    assert page.has_more is True

    answer(product("TOMORROW", 1), product("TODAY", 0), product("OLD", -1))
    page = provider.browse(query)
    assert [candidate.title for candidate in page.candidates] == ["TOMORROW"]
    assert page.has_more is False


@pytest.mark.parametrize(
    ("feed", "expected_sort"),
    [
        (DiscoveryFeed.TRENDING, "BestSellers"),
        (DiscoveryFeed.POPULAR, "BestSellers"),
        (DiscoveryFeed.TOP_RATED, "AvgRating"),
    ],
)
def test_audible_browse_maps_feeds_pagination_and_ratings(
    server_url: str, feed: DiscoveryFeed, expected_sort: str
) -> None:
    _RecordingHandler.routes["/1.0/catalog/products"] = (
        200,
        {
            "total_results": 25,
            "products": [
                {
                    "asin": "B00PODCAST",
                    "title": "Podcast",
                    "content_delivery_type": "PodcastParent",
                },
                {
                    "asin": "B08G9PRS1K",
                    "title": "Project Hail Mary",
                    "content_delivery_type": "SinglePartBook",
                    "release_date": "2021-05-04",
                    "product_images": {"1000": "https://img.example/1000.jpg"},
                    "authors": [{"name": "Andy Weir"}],
                    "narrators": [{"name": "Ray Porter"}],
                    "rating": {
                        "overall_distribution": {"average_rating": 4.85, "num_ratings": 1200}
                    },
                },
            ],
        },
    )
    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})

    page = provider.browse(MetadataDiscoveryQuery(MetadataKind.AUDIOBOOK, feed, limit=10, page=2))

    assert len(_RecordingHandler.paths) == 1
    query = parse_qs(urlsplit(_RecordingHandler.paths[0]).query)
    assert "rating" in query["response_groups"][0].split(",")
    assert query["products_sort_by"] == [expected_sort]
    assert query["num_results"] == ["10"]
    assert query["page"] == ["1"]

    assert page.has_more is True
    assert len(page.candidates) == 1
    assert page.candidates[0].identifier == MetadataIdentifier("audible", "com:B08G9PRS1K")
    assert page.candidates[0].rating == 9.7

    # Final page reports has_more=False.
    last_page = provider.browse(
        MetadataDiscoveryQuery(MetadataKind.AUDIOBOOK, feed, limit=10, page=3)
    )
    assert last_page.has_more is False


def test_audible_search_requests_and_maps_rating(server_url: str) -> None:
    _RecordingHandler.routes["/1.0/catalog/products"] = (
        200,
        {
            "products": [
                {
                    "asin": "B0001",
                    "title": "Rated Book",
                    "content_delivery_type": "SinglePartBook",
                    "rating": {"overall_distribution": {"average_rating": 4.5, "num_ratings": 10}},
                },
                {
                    "asin": "B0002",
                    "title": "Unrated Book",
                    "content_delivery_type": "SinglePartBook",
                    "rating": {"overall_distribution": {"average_rating": 0.0, "num_ratings": 0}},
                },
            ]
        },
    )
    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})

    hits = provider.search(MetadataQuery(MetadataKind.AUDIOBOOK, "book", limit=5))

    query = parse_qs(urlsplit(_RecordingHandler.paths[0]).query)
    assert "rating" in query["response_groups"][0].split(",")
    assert [hit.rating for hit in hits] == [9.0, None]
