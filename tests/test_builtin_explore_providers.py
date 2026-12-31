"""Built-in provider tests for title exploration and person lookups."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins._audible import AudibleMetadataProvider
from solarr.builtins._tmdb import TmdbMetadataProvider
from solarr.builtins._tvdb import TvdbMetadataProvider
from solarr.builtins._tvmaze import TvmazeMetadataProvider
from solarr_plugin_api import (
    MetadataExploreQuery,
    MetadataExternalLink,
    MetadataIdentifier,
    MetadataKind,
    MetadataPersonLookup,
    PersonMetadataProvider,
    TitleExploreProvider,
)

from .conftest import QuietHandler, serve


class _RouterHandler(QuietHandler):
    routes: ClassVar[dict[str, tuple[int, object]]] = {}
    paths: ClassVar[list[str]] = []

    def do_POST(self) -> None:
        self._dispatch()

    def do_GET(self) -> None:
        self._dispatch()

    def _dispatch(self) -> None:
        type(self).paths.append(self.path)
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)
        key = f"{parsed.path}?{parsed.query}"
        hit = type(self).routes.get(key)
        if hit is None:
            hit = type(self).routes.get(parsed.path)
        if hit is None:
            # Allow matching by a distinctive query parameter for Audible/TMDB stubs.
            for param in ("external_source", "author", "narrator", "asins"):
                if param in query:
                    hit = type(self).routes.get(f"{parsed.path}?{param}={query[param][0]}")
                    if hit is not None:
                        break
        status, body = hit if hit is not None else (404, {"error": "not found"})
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def server_url() -> Iterator[str]:
    _RouterHandler.routes = {}
    _RouterHandler.paths = []
    with serve(_RouterHandler) as url:
        yield url


def test_builtin_providers_satisfy_explore_and_person_protocols(server_url: str) -> None:
    for provider in (
        TmdbMetadataProvider({"api_token": "tok", "base_url": server_url}),
        TvdbMetadataProvider({"api_key": "key", "base_url": server_url}),
        TvmazeMetadataProvider({"base_url": server_url}),
        AudibleMetadataProvider({"region": "com", "base_url": server_url}),
    ):
        assert isinstance(provider, TitleExploreProvider)
        assert isinstance(provider, PersonMetadataProvider)


def test_tmdb_explore_movie_sizes_portraits_filters_adult_and_orders_collection(
    server_url: str,
) -> None:
    _RouterHandler.routes["/movie/693134"] = (
        200,
        {
            "id": 693134,
            "title": "Dune: Part Two",
            "original_title": "Dune: Part Two",
            "original_language": "en",
            "origin_country": ["US"],
            "tagline": "Long live the fighters.",
            "budget": 190000000,
            "revenue": 714600000,
            "homepage": "https://www.dunemovie.com/",
            "belongs_to_collection": {"id": 726871, "name": "Dune Collection"},
            "external_ids": {"imdb_id": "tt15239678"},
            "credits": {
                "cast": [
                    {
                        "id": 1190668,
                        "name": "Timothée Chalamet",
                        "character": "Paul Atreides",
                        "profile_path": "/tim.jpg",
                        "order": 0,
                    }
                ],
                "crew": [
                    {
                        "id": 137427,
                        "name": "Jon Spaihts",
                        "job": "Screenplay",
                        "profile_path": "/jon.jpg",
                    },
                    {
                        "id": 137426,
                        "name": "Denis Villeneuve",
                        "job": "Director",
                        "profile_path": "/denis.jpg",
                    },
                ],
            },
            "recommendations": {
                "results": [
                    {
                        "id": 335984,
                        "title": "Blade Runner 2049",
                        "release_date": "2017-10-04",
                        "poster_path": "/br.jpg",
                        "vote_average": 7.6,
                        "vote_count": 13000,
                    },
                    {
                        "id": 999,
                        "title": "Adult Skip",
                        "adult": True,
                        "release_date": "2020-01-01",
                    },
                ]
            },
            "similar": {
                "results": [
                    {
                        "id": 335984,
                        "title": "Blade Runner 2049",
                        "release_date": "2017-10-04",
                    },
                    {
                        "id": 329865,
                        "title": "Arrival",
                        "release_date": "2016-11-10",
                        "poster_path": "/arrival.jpg",
                    },
                ]
            },
        },
    )
    _RouterHandler.routes["/collection/726871"] = (
        200,
        {
            "id": 726871,
            "name": "Dune Collection",
            "overview": "Paul's journey.",
            "parts": [
                {
                    "id": 693134,
                    "title": "Dune: Part Two",
                    "release_date": "2024-02-27",
                },
                {
                    "id": 438631,
                    "title": "Dune",
                    "release_date": "2021-09-15",
                },
            ],
        },
    )
    provider = TmdbMetadataProvider(
        {
            "api_token": "tok",
            "base_url": server_url,
            "image_base_url": "https://image.tmdb.org/t/p/original",
        }
    )

    result = provider.explore_title(
        MetadataExploreQuery(MetadataKind.MOVIE, (MetadataIdentifier("tmdb", "693134"),))
    )
    assert result is not None
    assert result.tagline == "Long live the fighters."
    assert result.budget == 190000000
    assert result.revenue == 714600000
    assert result.original_country == "US"
    assert result.cast[0].image_url == "https://image.tmdb.org/t/p/w185/tim.jpg"
    assert [(m.name, m.role) for m in result.crew] == [
        ("Denis Villeneuve", "Director"),
        ("Jon Spaihts", "Screenplay"),
    ]
    assert [c.title for c in result.recommendations] == ["Blade Runner 2049"]
    assert [c.title for c in result.similar] == ["Arrival"]
    assert result.collection is not None
    assert [c.title for c in result.collection.items] == ["Dune", "Dune: Part Two"]
    assert MetadataExternalLink("imdb", "https://www.imdb.com/title/tt15239678/") in (
        result.external_links
    )


def test_tmdb_explore_series_falls_back_through_find_and_person_dedupes_credits(
    server_url: str,
) -> None:
    _RouterHandler.routes["/find/81189?external_source=tvdb_id"] = (
        200,
        {"tv_results": [{"id": 1396, "adult": False}]},
    )
    _RouterHandler.routes["/tv/1396"] = (
        200,
        {
            "id": 1396,
            "name": "Breaking Bad",
            "original_name": "Breaking Bad",
            "original_language": "en",
            "origin_country": ["US"],
            "created_by": [{"id": 66633, "name": "Vince Gilligan", "profile_path": "/vg.jpg"}],
            "aggregate_credits": {
                "cast": [
                    {
                        "id": 17419,
                        "name": "Bryan Cranston",
                        "order": 0,
                        "total_episode_count": 62,
                        "roles": [{"character": "Walter White"}],
                        "profile_path": "/bc.jpg",
                    }
                ],
                "crew": [],
            },
            "recommendations": {
                "results": [
                    {"id": 60059, "name": "Better Call Saul", "first_air_date": "2015-02-08"}
                ]
            },
            "similar": {"results": []},
            "external_ids": {"imdb_id": "tt0903747", "tvdb_id": 81189},
        },
    )
    _RouterHandler.routes["/person/17419"] = (
        200,
        {
            "id": 17419,
            "name": "Bryan Cranston",
            "biography": "American actor.",
            "known_for_department": "Acting",
            "birthday": "1956-03-07",
            "place_of_birth": "Hollywood, California",
            "profile_path": "/bc.jpg",
            "external_ids": {"imdb_id": "nm0186505"},
            "combined_credits": {
                "cast": [
                    {
                        "id": 1396,
                        "media_type": "tv",
                        "name": "Breaking Bad",
                        "character": "Walter White",
                        "popularity": 100.0,
                    },
                    {
                        "id": 1396,
                        "media_type": "tv",
                        "name": "Breaking Bad",
                        "character": "Heisenberg",
                        "popularity": 120.0,
                    },
                    {
                        "id": 777,
                        "media_type": "person",
                        "name": "Ignored",
                    },
                ],
                "crew": [
                    {
                        "id": 1396,
                        "media_type": "tv",
                        "name": "Breaking Bad",
                        "job": "Producer",
                        "popularity": 80.0,
                    }
                ],
            },
        },
    )

    provider = TmdbMetadataProvider(
        {
            "api_token": "tok",
            "base_url": server_url,
            "image_base_url": "https://image.tmdb.org/t/p/original",
        }
    )

    explored = provider.explore_title(
        MetadataExploreQuery(MetadataKind.SERIES, (MetadataIdentifier("tvdb", "81189"),))
    )
    assert explored is not None
    assert explored.cast[0].character == "Walter White"
    assert explored.cast[0].episode_count == 62
    assert explored.crew[0].name == "Vince Gilligan"
    assert explored.recommendations[0].title == "Better Call Saul"
    assert MetadataExternalLink("tvdb", "https://thetvdb.com/dereferrer/series/81189") in (
        explored.external_links
    )

    person = provider.lookup_person(MetadataPersonLookup(MetadataIdentifier("tmdb", "17419")))
    assert person is not None
    assert person.image_url == "https://image.tmdb.org/t/p/w342/bc.jpg"
    assert person.birthday == date(1956, 3, 7)
    cast_credits = [c for c in person.credits if c.department == "cast"]
    assert len(cast_credits) == 1
    assert cast_credits[0].role == "Walter White, Heisenberg"


def test_tvdb_explore_and_person(server_url: str) -> None:
    _RouterHandler.routes["/login"] = (200, {"data": {"token": "jwt"}})
    _RouterHandler.routes["/series/81189/extended"] = (
        200,
        {
            "data": {
                "id": 81189,
                "originalLanguage": "eng",
                "originalCountry": "usa",
                "remoteIds": [
                    {"sourceName": "IMDB", "id": "tt0903747"},
                    {"sourceName": "TheMovieDB.com", "id": "1396"},
                ],
                "characters": [
                    {
                        "peopleId": 200,
                        "personName": "Bryan Cranston",
                        "peopleType": "Actor",
                        "name": "Walter White",
                        "personImgURL": "/banners/bc.jpg",
                        "sort": 1,
                    },
                    {
                        "peopleId": 201,
                        "personName": "Vince Gilligan",
                        "peopleType": "Creator",
                        "sort": 0,
                    },
                ],
            }
        },
    )
    _RouterHandler.routes["/people/200/extended"] = (
        200,
        {
            "data": {
                "id": 200,
                "name": "Bryan Cranston",
                "biographies": [{"language": "eng", "biography": "Actor bio."}],
                "birth": "1956-03-07",
                "birthPlace": "Hollywood",
                "image": "/banners/bc.jpg",
                "remoteIds": [{"sourceName": "IMDB", "id": "nm0186505"}],
                "characters": [
                    {
                        "seriesId": 81189,
                        "seriesName": "Breaking Bad",
                        "peopleType": "Actor",
                        "name": "Walter White",
                    }
                ],
            }
        },
    )
    provider = TvdbMetadataProvider({"api_key": "k", "base_url": server_url})
    explored = provider.explore_title(
        MetadataExploreQuery(MetadataKind.SERIES, (MetadataIdentifier("tvdb", "81189"),))
    )
    assert explored is not None
    assert explored.cast[0].image_url == "https://artworks.thetvdb.com/banners/bc.jpg"
    assert explored.crew[0].name == "Vince Gilligan"
    person = provider.lookup_person(MetadataPersonLookup(MetadataIdentifier("tvdb", "200")))
    assert person is not None
    assert person.biography == "Actor bio."
    assert person.credits[0].candidate.title == "Breaking Bad"


def test_tvmaze_explore_and_person_includes_crewcredits(server_url: str) -> None:
    _RouterHandler.routes["/shows/169"] = (
        200,
        {
            "id": 169,
            "language": "English",
            "externals": {"imdb": "tt0903747", "thetvdb": 81189},
            "officialSite": "https://www.amc.com/shows/breaking-bad",
            "_embedded": {
                "cast": [
                    {
                        "person": {
                            "id": 1,
                            "name": "Bryan Cranston",
                            "image": {"original": "https://img/bc.jpg"},
                        },
                        "character": {"name": "Walter White"},
                    }
                ],
                "crew": [
                    {
                        "type": "Creator",
                        "person": {"id": 2, "name": "Vince Gilligan"},
                    }
                ],
            },
        },
    )
    _RouterHandler.routes["/people/2"] = (
        200,
        {"id": 2, "name": "Vince Gilligan", "country": {"name": "United States"}},
    )
    _RouterHandler.routes["/people/2/castcredits"] = (200, [])
    _RouterHandler.routes["/people/2/crewcredits"] = (
        200,
        [
            {
                "type": "Creator",
                "_embedded": {
                    "show": {"id": 169, "name": "Breaking Bad", "premiered": "2008-01-20"}
                },
            }
        ],
    )
    provider = TvmazeMetadataProvider({"base_url": server_url})
    explored = provider.explore_title(
        MetadataExploreQuery(MetadataKind.SERIES, (MetadataIdentifier("tvmaze", "169"),))
    )
    assert explored is not None
    assert explored.cast[0].name == "Bryan Cranston"
    assert explored.crew[0].name == "Vince Gilligan"

    person = provider.lookup_person(MetadataPersonLookup(MetadataIdentifier("tvmaze", "2")))
    assert person is not None
    assert person.place_of_birth == "United States"
    assert [(c.department, c.role, c.candidate.title) for c in person.credits] == [
        ("crew", "Creator", "Breaking Bad")
    ]


def test_audible_explore_sims_series_and_empty_person_returns_none(server_url: str) -> None:
    _RouterHandler.routes["/1.0/catalog/products/B0BOOK1"] = (
        200,
        {
            "product": {
                "asin": "B0BOOK1",
                "title": "Book One",
                "language": "english",
                "authors": [{"name": "A/B Author"}],
                "narrators": [{"name": "Ray Porter"}],
                "series": [{"asin": "B0SERIES", "title": "Saga", "sequence": "1"}],
            }
        },
    )
    _RouterHandler.routes["/1.0/catalog/products/B0SERIES"] = (
        200,
        {
            "product": {
                "asin": "B0SERIES",
                "relationships": [
                    {
                        "relationship_type": "series",
                        "relationship_to_product": "child",
                        "asin": "B0BOOK2",
                        "sort": "2",
                    },
                    {
                        "relationship_type": "series",
                        "relationship_to_product": "child",
                        "asin": "B0BOOK1",
                        "sort": "1",
                    },
                ],
            }
        },
    )
    _RouterHandler.routes["/1.0/catalog/products?asins=B0BOOK1,B0BOOK2"] = (
        200,
        {
            "products": [
                {"asin": "B0BOOK2", "title": "Book Two"},
                {"asin": "B0BOOK1", "title": "Book One"},
            ]
        },
    )
    _RouterHandler.routes["/1.0/catalog/products/B0BOOK1/sims"] = (
        200,
        {"products": [{"asin": "B0SIM1", "title": "Similar Book"}]},
    )
    _RouterHandler.routes["/1.0/catalog/products?author=A B Author"] = (
        200,
        {"products": [{"asin": "B0BOOK1", "title": "Book One"}]},
    )
    _RouterHandler.routes["/1.0/catalog/products?author=Nobody"] = (
        200,
        {"products": []},
    )

    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})
    explored = provider.explore_title(
        MetadataExploreQuery(
            MetadataKind.AUDIOBOOK, (MetadataIdentifier("audible", "com:B0BOOK1"),)
        )
    )
    assert explored is not None
    assert explored.crew[0].identifier == MetadataIdentifier("audible", "com:author:A B Author")
    assert explored.collection is not None
    assert [c.title for c in explored.collection.items] == ["Book One", "Book Two"]
    assert [c.title for c in explored.similar] == ["Similar Book"]

    found = provider.lookup_person(
        MetadataPersonLookup(MetadataIdentifier("audible", "com:author:A B Author"))
    )
    assert found is not None
    assert found.credits[0].candidate.title == "Book One"

    assert (
        provider.lookup_person(
            MetadataPersonLookup(MetadataIdentifier("audible", "com:author:Nobody"))
        )
        is None
    )
