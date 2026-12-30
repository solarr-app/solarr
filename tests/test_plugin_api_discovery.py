from __future__ import annotations

import pytest

import solarr_plugin_api
from solarr_plugin_api import (
    DiscoveryFeed,
    DiscoveryMetadataProvider,
    IdentifierBridgeProvider,
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataDiscoveryPage,
    MetadataDiscoveryQuery,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
)


def test_discovery_feed_values() -> None:
    assert DiscoveryFeed.TRENDING == "trending"
    assert DiscoveryFeed.POPULAR == "popular"
    assert DiscoveryFeed.UPCOMING == "upcoming"
    assert DiscoveryFeed.TOP_RATED == "top_rated"
    assert list(DiscoveryFeed) == [
        DiscoveryFeed.TRENDING,
        DiscoveryFeed.POPULAR,
        DiscoveryFeed.UPCOMING,
        DiscoveryFeed.TOP_RATED,
    ]


def test_metadata_discovery_query_defaults_and_validation() -> None:
    query = MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TRENDING)
    assert query.kind is MetadataKind.MOVIE
    assert query.feed is DiscoveryFeed.TRENDING
    assert query.limit == 20
    assert query.page == 1

    custom = MetadataDiscoveryQuery(MetadataKind.SERIES, DiscoveryFeed.TOP_RATED, limit=50, page=3)
    assert custom.limit == 50
    assert custom.page == 3

    with pytest.raises(AttributeError):
        query.limit = 10  # ty: ignore[invalid-assignment] -- asserts immutability

    for bad_limit in (0, -1):
        with pytest.raises(ValueError, match="limit"):
            MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.POPULAR, limit=bad_limit)

    for bad_page in (0, -2):
        with pytest.raises(ValueError, match="page"):
            MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.POPULAR, page=bad_page)


def test_metadata_discovery_page_defaults_and_immutability() -> None:
    candidate = MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", "120"),
        "The Fellowship of the Ring",
    )
    page = MetadataDiscoveryPage((candidate,))
    assert page.candidates == (candidate,)
    assert page.has_more is False

    more_page = MetadataDiscoveryPage((candidate,), has_more=True)
    assert more_page.has_more is True

    with pytest.raises(AttributeError):
        page.has_more = True  # ty: ignore[invalid-assignment] -- asserts immutability


def test_metadata_candidate_rating_and_backdrop_defaults_and_validation() -> None:
    identifier = MetadataIdentifier("tmdb", "603")
    plain = MetadataCandidate(MetadataKind.MOVIE, identifier, "The Matrix")
    assert plain.rating is None
    assert plain.backdrop_url == ""

    zero_rated = MetadataCandidate(
        MetadataKind.MOVIE,
        identifier,
        "The Matrix",
        rating=0.0,
        backdrop_url="https://image.tmdb.org/t/p/original/backdrop.jpg",
    )
    assert zero_rated.rating == 0.0
    assert zero_rated.backdrop_url == "https://image.tmdb.org/t/p/original/backdrop.jpg"

    with pytest.raises(ValueError, match="rating"):
        MetadataCandidate(MetadataKind.MOVIE, identifier, "The Matrix", rating=-0.1)


def test_discovery_metadata_provider_is_runtime_checkable() -> None:
    class NotDiscovery:
        pass

    class Discovery:
        def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage:
            del request
            return MetadataDiscoveryPage(())

    assert not isinstance(NotDiscovery(), DiscoveryMetadataProvider)
    assert isinstance(Discovery(), DiscoveryMetadataProvider)


def test_metadata_bridge_result_defaults_and_validation() -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1399")
    tvdb_id = MetadataIdentifier("tvdb", "121361")

    minimal = MetadataBridgeResult("Game of Thrones", (tmdb_id,))
    assert minimal.title == "Game of Thrones"
    assert minimal.identifiers == (tmdb_id,)
    assert minimal.year is None
    assert minimal.overview == ""
    assert minimal.genres == ()
    assert minimal.runtime_minutes is None
    assert minimal.rating is None
    assert minimal.rating_votes == 0
    assert minimal.images == ()
    assert minimal.trailer_id == ""
    assert minimal.network == ""
    assert minimal.status == ""

    rich = MetadataBridgeResult(
        "Game of Thrones",
        (tmdb_id, tvdb_id),
        year=2011,
        overview="Nine noble families fight for control over the lands of Westeros.",
        genres=("Drama", "Fantasy"),
        runtime_minutes=60,
        rating=8.4,
        rating_votes=24000,
        images=(MetadataImage("poster", "https://example.invalid/poster.jpg"),),
        trailer_id="rlR4PJn8b8I",
        network="HBO",
        status="Ended",
    )
    assert rich.year == 2011
    assert rich.genres == ("Drama", "Fantasy")
    assert rich.runtime_minutes == 60
    assert rich.rating == 8.4
    assert rich.rating_votes == 24000
    assert rich.trailer_id == "rlR4PJn8b8I"
    assert rich.network == "HBO"
    assert rich.status == "Ended"

    with pytest.raises(AttributeError):
        minimal.title = "Other"  # ty: ignore[invalid-assignment] -- asserts immutability
    with pytest.raises(ValueError, match="non-blank"):
        MetadataBridgeResult("   ", (tmdb_id,))
    with pytest.raises(ValueError, match="at least one identifier"):
        MetadataBridgeResult("Title", ())
    with pytest.raises(ValueError, match="unique"):
        MetadataBridgeResult("Title", (tmdb_id, tmdb_id))
    with pytest.raises(ValueError, match="year"):
        MetadataBridgeResult("Title", (tmdb_id,), year=0)
    with pytest.raises(ValueError, match="runtime"):
        MetadataBridgeResult("Title", (tmdb_id,), runtime_minutes=-1)
    with pytest.raises(ValueError, match="rating"):
        MetadataBridgeResult("Title", (tmdb_id,), rating=-0.5)
    with pytest.raises(ValueError, match="rating votes"):
        MetadataBridgeResult("Title", (tmdb_id,), rating_votes=-1)


def test_identifier_bridge_provider_is_runtime_checkable() -> None:
    class NotBridge:
        pass

    class Bridge:
        def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None:
            del request
            return None

    assert not isinstance(NotBridge(), IdentifierBridgeProvider)
    assert isinstance(Bridge(), IdentifierBridgeProvider)


def test_discovery_contracts_are_in_package_all() -> None:
    expected = {
        "DiscoveryFeed",
        "DiscoveryMetadataProvider",
        "IdentifierBridgeProvider",
        "MetadataBridgeResult",
        "MetadataDiscoveryPage",
        "MetadataDiscoveryQuery",
    }
    assert expected <= set(solarr_plugin_api.__all__)
