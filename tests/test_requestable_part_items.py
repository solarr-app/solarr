"""Tests for RequestablePartItem projections, browse/bridge codecs, and MetadataProviderService."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from sqlalchemy import Engine

from solarr.host import WriteCoordinator
from solarr.media import (
    AudiobookEdition,
    AudiobookModule,
    AudiobookRecord,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    RequestableModule,
    RequestablePartItem,
    TvModule,
    TvRecord,
)
from solarr.plugins.channel import ChannelLimits, InProcessPluginChannel, ProcessPluginChannel
from solarr.plugins.metadata import AnswerCache, MetadataProviderService, NoMetadataSource
from solarr.plugins.registry import ActivationError, discover_metadata_providers
from solarr.plugins.results import decode_result, encode_result
from solarr.plugins.runtime import AdapterRuntime
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigField,
    DiscoveryFeed,
    EpisodeMetadata,
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataDiscoveryPage,
    MetadataDiscoveryQuery,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
)

from .conftest import QuietHandler, entry_point, serve

SERIES = LibraryTarget("tv", "series")
MOVIE = LibraryTarget("movie", "film")
BOOK = LibraryTarget("audiobook", "book")


def _tv_module() -> TvModule:
    episodes = (EpisodeRecord(MediaItem(SERIES, "s01e01"), 1, 1, air_date=date(2020, 1, 1)),)
    return TvModule("tv", (TvRecord(SERIES, "A Series", (), episodes),))


def _movie_module() -> MovieModule:
    edition = MovieEdition(MediaItem(MOVIE, "default"), is_default=True)
    return MovieModule("movie", (MovieRecord(MOVIE, "A Film", (), 2000, (edition,)),))


def _audiobook_module() -> AudiobookModule:
    edition = AudiobookEdition(MediaItem(BOOK, "default"), is_default=True)
    return AudiobookModule("audiobook", (AudiobookRecord(BOOK, "A Book", (), 2000, (edition,)),))


# -- RequestablePartItem & RequestableModule.request_part_items ---------------


def test_requestable_part_item_fields_and_immutability() -> None:
    item = RequestablePartItem(
        code="S01E02",
        number=2,
        title="The Kingsroad",
        air_date=date(2011, 4, 24),
        runtime_minutes=56,
        overview="Bran awakens.",
    )
    assert item.code == "S01E02"
    assert item.number == 2
    assert item.title == "The Kingsroad"
    assert item.air_date == date(2011, 4, 24)
    assert item.runtime_minutes == 56
    assert item.overview == "Bran awakens."

    minimal = RequestablePartItem("S01E01", 1, "Pilot", None, None, "")
    assert minimal.air_date is None
    assert minimal.runtime_minutes is None
    assert minimal.overview == ""

    with pytest.raises(AttributeError):
        item.title = "Other"  # ty: ignore[invalid-assignment] -- asserts immutability


def test_every_media_module_satisfies_requestable_protocol() -> None:
    for module in (_tv_module(), _movie_module(), _audiobook_module()):
        assert isinstance(module, RequestableModule)


def test_tv_request_part_items_orders_projects_and_excludes_specials() -> None:
    metadata = MetadataResult(
        MetadataKind.SERIES,
        "Game of Thrones",
        (MetadataIdentifier("tvdb", "121361"),),
        runtime_minutes=60,
        episodes=(
            EpisodeMetadata(
                MetadataIdentifier("tvdb", "3436411"),
                1,
                2,
                "The Kingsroad",
                air_date=date(2011, 4, 24),
                overview="While Bran recovers, Ned heads south.",
                runtime_minutes=56,
            ),
            EpisodeMetadata(
                MetadataIdentifier("tvdb", "4000000"),
                0,
                1,
                "Inside Game of Thrones",
                air_date=date(2011, 2, 1),
            ),
            EpisodeMetadata(
                MetadataIdentifier("tvdb", "3254641"),
                1,
                1,
                "Winter Is Coming",
                air_date=date(2011, 4, 17),
            ),
            EpisodeMetadata(
                MetadataIdentifier("tvdb", "3436412"),
                2,
                1,
                "The North Remembers",
                air_date=None,
                runtime_minutes=53,
                overview="Tyrion arrives in King's Landing.",
            ),
        ),
    )
    module = _tv_module()

    season_1 = module.request_part_items(metadata, "season-1")
    assert season_1 == (
        RequestablePartItem(
            code="S01E01",
            number=1,
            title="Winter Is Coming",
            air_date=date(2011, 4, 17),
            runtime_minutes=None,
            overview="",
        ),
        RequestablePartItem(
            code="S01E02",
            number=2,
            title="The Kingsroad",
            air_date=date(2011, 4, 24),
            runtime_minutes=56,
            overview="While Bran recovers, Ned heads south.",
        ),
    )
    assert module.request_part_items(metadata, "season-2") == (
        RequestablePartItem(
            code="S02E01",
            number=1,
            title="The North Remembers",
            air_date=None,
            runtime_minutes=53,
            overview="Tyrion arrives in King's Landing.",
        ),
    )
    assert module.request_part_items(metadata, "specials") == ()
    assert module.request_part_items(metadata, "season-9") == ()


def test_movie_and_audiobook_request_part_items_return_empty() -> None:
    movie_metadata = MetadataResult(
        MetadataKind.MOVIE, "The Matrix", (MetadataIdentifier("tmdb", "603"),)
    )
    book_metadata = MetadataResult(
        MetadataKind.AUDIOBOOK, "Dune", (MetadataIdentifier("audible", "us:B002V1OF70"),)
    )
    assert _movie_module().request_part_items(movie_metadata, "season-1") == ()
    assert _audiobook_module().request_part_items(book_metadata, "season-1") == ()


# -- Plugin result codecs & AdapterRuntime fallbacks --------------------------


def test_results_codec_round_trips_candidate_rating_backdrop_browse_and_bridge() -> None:
    candidate = MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", "603"),
        "The Matrix",
        year=1999,
        overview="A computer hacker learns about the true nature of reality.",
        poster_url="https://image.tmdb.org/t/p/original/poster.jpg",
        rating=8.7,
        backdrop_url="https://image.tmdb.org/t/p/original/backdrop.jpg",
    )
    zero_rated = MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", "604"),
        "Unrated Preview",
        rating=0.0,
        backdrop_url="",
    )
    encoded_search = encode_result("metadata provider", "search", (candidate, zero_rated))
    assert decode_result("metadata provider", "search", encoded_search) == (candidate, zero_rated)

    page = MetadataDiscoveryPage((candidate, zero_rated), has_more=True)
    encoded_page = encode_result("metadata provider", "browse", page)
    assert decode_result("metadata provider", "browse", encoded_page) == page

    empty_page = MetadataDiscoveryPage(())
    encoded_empty = encode_result("metadata provider", "browse", empty_page)
    assert decode_result("metadata provider", "browse", encoded_empty) == empty_page

    bridge = MetadataBridgeResult(
        "Game of Thrones",
        (MetadataIdentifier("tmdb", "1399"), MetadataIdentifier("tvdb", "121361")),
        year=2011,
        overview="Nine noble families fight for control.",
        genres=("Drama", "Fantasy"),
        runtime_minutes=60,
        rating=8.4,
        rating_votes=24000,
        images=(
            MetadataImage("poster", "https://image.tmdb.org/t/p/original/p.jpg"),
            MetadataImage("fanart", "https://image.tmdb.org/t/p/original/b.jpg"),
        ),
        trailer_id="rlR4PJn8b8I",
        network="HBO",
        status="Ended",
    )
    encoded_bridge = encode_result("metadata provider", "bridge_identifier", bridge)
    assert decode_result("metadata provider", "bridge_identifier", encoded_bridge) == bridge

    encoded_none = encode_result("metadata provider", "bridge_identifier", None)
    assert decode_result("metadata provider", "bridge_identifier", encoded_none) is None

    legacy_candidate_json = (
        '[{"kind":"movie","identifier":{"namespace":"tmdb","value":"120"},"title":"Legacy Film"}]'
    )
    assert decode_result("metadata provider", "search", legacy_candidate_json) == (
        MetadataCandidate(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "120"), "Legacy Film"),
    )


def test_adapter_runtime_degrades_browse_and_bridge_for_plain_adapter() -> None:
    class _PlainAdapter:
        pass

    runtime = AdapterRuntime(_PlainAdapter(), METADATA_PROVIDER_KIND)
    query = MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TRENDING)
    lookup = MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "1399"))

    assert runtime.invoke("browse", (query,), {}, 5.0) == MetadataDiscoveryPage(())
    assert runtime.invoke("bridge_identifier", (lookup,), {}, 5.0) is None


# -- MetadataProviderService browse / supports_browse / bridge_identifier -----


class _FakeState:
    def __init__(self) -> None:
        self.browse_calls: list[tuple[str, MetadataDiscoveryQuery]] = []
        self.bridge_calls: list[tuple[str, MetadataLookup]] = []
        self.lookup_calls: list[tuple[str, MetadataLookup]] = []
        self.browse_pages: dict[str, MetadataDiscoveryPage] = {}
        self.bridge_results: dict[str, MetadataBridgeResult | None] = {}
        self.lookup_results: dict[str, MetadataResult | None] = {}
        self.failures: set[str] = set()

    def reset(self) -> None:
        self.browse_calls.clear()
        self.bridge_calls.clear()
        self.lookup_calls.clear()
        self.browse_pages.clear()
        self.bridge_results.clear()
        self.lookup_results.clear()
        self.failures.clear()


_STATE = _FakeState()


class _FakeProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._label = configuration["label"]

    def probe(self) -> ProbeResult:
        return ProbeResult(True, self._label)

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        _STATE.lookup_calls.append((self._label, request))
        if self._label in _STATE.failures:
            raise RuntimeError(f"{self._label} lookup boom")
        return _STATE.lookup_results.get(self._label)

    def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage:
        _STATE.browse_calls.append((self._label, request))
        if self._label in _STATE.failures:
            raise RuntimeError(f"{self._label} browse boom")
        return _STATE.browse_pages.get(self._label, MetadataDiscoveryPage(()))

    def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None:
        _STATE.bridge_calls.append((self._label, request))
        if self._label in _STATE.failures:
            raise RuntimeError(f"{self._label} bridge boom")
        return _STATE.bridge_results.get(self._label)


fake_browse_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.browse-bridge",
        1,
        "1.0.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "movie",
                "series",
                "tmdb",
                "browse:movie",
                "bridge:series",
            }
        ),
        (ConfigField("label", True),),
        kind=METADATA_PROVIDER_KIND,
    ),
    _FakeProvider,
)

fake_plain_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.plain",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "movie", "tmdb"}),
        (ConfigField("label", True),),
        kind=METADATA_PROVIDER_KIND,
    ),
    _FakeProvider,
)


def _service(tmp_path: Path) -> tuple[MetadataProviderService, Engine]:
    db_path = tmp_path / "library.db"
    migrate(db_path)
    engine = create_library_engine(db_path)
    registry = discover_metadata_providers(
        (
            entry_point(
                "browse-bridge",
                f"{__name__}:fake_browse_definition",
                "solarr.metadata_providers",
            ),
            entry_point(
                "plain",
                f"{__name__}:fake_plain_definition",
                "solarr.metadata_providers",
            ),
        )
    )
    service = MetadataProviderService(
        registry,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    return service, engine


def test_supports_browse_and_browse_error_when_unconfigured(tmp_path: Path) -> None:
    _STATE.reset()
    service, engine = _service(tmp_path)
    try:
        assert service.supports_browse(MetadataKind.MOVIE) is False
        assert service.supports_browse(MetadataKind.SERIES) is False
        with pytest.raises(NoMetadataSource):
            service.browse(MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TRENDING))

        service.add(
            PluginInstance(
                None, "plain", "Plain", "test.plain", 1, {"label": "plain"}, enabled=True
            )
        )
        assert service.supports_browse(MetadataKind.MOVIE) is False

        service.add(
            PluginInstance(
                None,
                "disabled",
                "Disabled",
                "test.browse-bridge",
                1,
                {"label": "disabled"},
                enabled=False,
            )
        )
        assert service.supports_browse(MetadataKind.MOVIE) is False

        service.add(
            PluginInstance(
                None,
                "browse-a",
                "Browse A",
                "test.browse-bridge",
                1,
                {"label": "a"},
                enabled=True,
            )
        )
        assert service.supports_browse(MetadataKind.MOVIE) is True
        assert service.supports_browse(MetadataKind.SERIES) is False
        assert service.supports_browse(MetadataKind.AUDIOBOOK) is False
    finally:
        service.shutdown()
        engine.dispose()


def test_browse_merges_deduplicates_caches_non_empty_and_skips_failure(tmp_path: Path) -> None:
    _STATE.reset()
    service, engine = _service(tmp_path)
    try:
        service.add(PluginInstance(None, "p1", "P1", "test.browse-bridge", 1, {"label": "p1"}))
        service.add(PluginInstance(None, "p2", "P2", "test.browse-bridge", 1, {"label": "p2"}))
        shared = MetadataCandidate(
            MetadataKind.MOVIE, MetadataIdentifier("tmdb", "1"), "Shared Film", rating=8.1
        )
        wrong_kind = MetadataCandidate(
            MetadataKind.SERIES, MetadataIdentifier("tmdb", "2"), "Wrong Kind"
        )
        second = MetadataCandidate(
            MetadataKind.MOVIE, MetadataIdentifier("tmdb", "3"), "Second Film", rating=7.4
        )
        third = MetadataCandidate(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "4"), "Third Film")
        _STATE.browse_pages["p1"] = MetadataDiscoveryPage((shared, wrong_kind), has_more=False)
        _STATE.browse_pages["p2"] = MetadataDiscoveryPage((shared, second, third), has_more=True)

        query = MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.POPULAR, limit=2, page=1)
        cache = AnswerCache()
        first = service.browse(query, answers=cache)
        assert first == MetadataDiscoveryPage((shared, second), has_more=True)
        assert len(_STATE.browse_calls) == 2

        # Second call with same AnswerCache is served from cache.
        assert service.browse(query, answers=cache) == first
        assert len(_STATE.browse_calls) == 2

        # Empty pages are NOT cached.
        _STATE.browse_calls.clear()
        _STATE.browse_pages["p1"] = MetadataDiscoveryPage(())
        _STATE.browse_pages["p2"] = MetadataDiscoveryPage(())
        empty_query = MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.UPCOMING, limit=5)
        assert service.browse(empty_query, answers=cache) == MetadataDiscoveryPage(())
        assert service.browse(empty_query, answers=cache) == MetadataDiscoveryPage(())
        assert len(_STATE.browse_calls) == 4

        # Failing first provider is skipped when second succeeds.
        _STATE.browse_calls.clear()
        _STATE.failures.add("p1")
        _STATE.browse_pages["p2"] = MetadataDiscoveryPage((second,), has_more=False)
        fallback_query = MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TOP_RATED)
        assert service.browse(fallback_query, answers=cache) == MetadataDiscoveryPage(
            (second,), has_more=False
        )

        # When all providers fail with no candidates, ActivationError is raised.
        _STATE.failures.add("p2")
        with pytest.raises(ActivationError):
            service.browse(
                MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TRENDING), answers=cache
            )
    finally:
        service.shutdown()
        engine.dispose()


def test_bridge_identifier_behavior_caching_and_no_cache_collision_with_lookup(
    tmp_path: Path,
) -> None:
    _STATE.reset()
    service, engine = _service(tmp_path)
    lookup = MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "1399"))
    bridge = MetadataBridgeResult(
        "Game of Thrones",
        (MetadataIdentifier("tmdb", "1399"), MetadataIdentifier("tvdb", "121361")),
    )
    resolved = MetadataResult(
        MetadataKind.SERIES,
        "Game of Thrones",
        (MetadataIdentifier("tmdb", "1399"),),
    )
    try:
        # No bridge provider configured returns None.
        assert service.bridge_identifier(lookup) is None

        service.add(PluginInstance(None, "p1", "P1", "test.browse-bridge", 1, {"label": "p1"}))
        service.add(PluginInstance(None, "p2", "P2", "test.browse-bridge", 1, {"label": "p2"}))
        cache = AnswerCache()

        # None is returned and not cached.
        assert service.bridge_identifier(lookup, answers=cache) is None
        assert service.bridge_identifier(lookup, answers=cache) is None
        assert len(_STATE.bridge_calls) == 4

        # Non-None result is cached and does not collide with resolve_with_provider on same lookup.
        _STATE.bridge_calls.clear()
        _STATE.bridge_results["p1"] = bridge
        _STATE.lookup_results["p1"] = resolved
        assert service.resolve_with_provider(lookup, answers=cache) == ("p1", resolved)
        assert service.bridge_identifier(lookup, answers=cache) == bridge
        assert service.bridge_identifier(lookup, answers=cache) == bridge
        assert len(_STATE.lookup_calls) == 1
        assert len(_STATE.bridge_calls) == 1

        # Failing first provider is skipped when second succeeds.
        _STATE.bridge_calls.clear()
        _STATE.failures.add("p1")
        _STATE.bridge_results["p2"] = bridge
        other_lookup = MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "94605"))
        assert service.bridge_identifier(other_lookup, answers=cache) == bridge

        # All providers failing raises ActivationError.
        _STATE.failures.add("p2")
        with pytest.raises(ActivationError):
            service.bridge_identifier(
                MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "1")),
                answers=cache,
            )
    finally:
        service.shutdown()
        engine.dispose()


# -- Real-process plugin round-trip test (Review Focus #2) --------------------


def test_browse_and_bridge_round_trip_over_process_channel(tmp_path: Path) -> None:
    class TmdbHandler(QuietHandler):
        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/3/trending/movie/week":
                payload = {
                    "page": 1,
                    "total_pages": 3,
                    "results": [
                        {
                            "id": 603,
                            "title": "The Matrix",
                            "original_title": "The Matrix",
                            "release_date": "1999-03-31",
                            "overview": "A hacker discovers reality is simulated.",
                            "poster_path": "/matrix-poster.jpg",
                            "backdrop_path": "/matrix-backdrop.jpg",
                            "vote_average": 8.7,
                            "vote_count": 25000,
                        }
                    ],
                }
                status = 200
            elif path == "/3/tv/1399":
                payload = {
                    "id": 1399,
                    "name": "Game of Thrones",
                    "first_air_date": "2011-04-17",
                    "overview": "Nine noble families fight for control.",
                    "genres": [{"id": 18, "name": "Drama"}],
                    "episode_run_time": [60],
                    "vote_average": 8.4,
                    "vote_count": 24000,
                    "poster_path": "/got-poster.jpg",
                    "backdrop_path": "/got-backdrop.jpg",
                    "networks": [{"id": 49, "name": "HBO"}],
                    "status": "Ended",
                    "external_ids": {"tvdb_id": 121361, "imdb_id": "tt0944947"},
                    "videos": {
                        "results": [{"site": "YouTube", "type": "Trailer", "key": "rlR4PJn8b8I"}]
                    },
                }
                status = 200
            else:
                payload = {"status_message": "not found"}
                status = 404
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    db_path = tmp_path / "library.db"
    migrate(db_path)
    engine = create_library_engine(db_path)
    registry = discover_metadata_providers(
        (entry_point("tmdb", "solarr.builtins.tmdb:definition", "solarr.metadata_providers"),)
    )
    channel = ProcessPluginChannel(ChannelLimits(call=5.0, grace=1.0))
    service = MetadataProviderService(
        registry,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=channel,
    )
    try:
        with serve(TmdbHandler) as url:
            service.add(
                PluginInstance(
                    None,
                    "tmdb",
                    "TMDB",
                    "org.solarr.tmdb",
                    1,
                    {
                        "api_token": "test-token",
                        "base_url": f"{url}/3",
                        "image_base_url": "https://image.example/original",
                    },
                )
            )
            assert service.supports_browse(MetadataKind.MOVIE) is True
            assert service.supports_browse(MetadataKind.SERIES) is True
            assert service.supports_browse(MetadataKind.AUDIOBOOK) is False

            page = service.browse(
                MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TRENDING, limit=10, page=1)
            )
            assert page == MetadataDiscoveryPage(
                (
                    MetadataCandidate(
                        MetadataKind.MOVIE,
                        MetadataIdentifier("tmdb", "603"),
                        "The Matrix",
                        year=1999,
                        original_title="The Matrix",
                        overview="A hacker discovers reality is simulated.",
                        poster_url="https://image.example/original/matrix-poster.jpg",
                        rating=8.7,
                        backdrop_url="https://image.example/w1280/matrix-backdrop.jpg",
                    ),
                ),
                has_more=True,
            )

            bridge = service.bridge_identifier(
                MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "1399"))
            )
            assert bridge == MetadataBridgeResult(
                "Game of Thrones",
                (
                    MetadataIdentifier("tmdb", "1399"),
                    MetadataIdentifier("tvdb", "121361"),
                    MetadataIdentifier("imdb", "tt0944947"),
                ),
                year=2011,
                overview="Nine noble families fight for control.",
                genres=("Drama",),
                runtime_minutes=60,
                rating=8.4,
                rating_votes=24000,
                images=(
                    MetadataImage("poster", "https://image.example/original/got-poster.jpg"),
                    MetadataImage("fanart", "https://image.example/w1280/got-backdrop.jpg"),
                ),
                trailer_id="rlR4PJn8b8I",
                network="HBO",
                status="Ended",
            )
    finally:
        service.shutdown()
        engine.dispose()
