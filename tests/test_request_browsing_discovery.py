"""Discovery feeds, TMDB->TVDB bridging, backdrops, part items, and rollup status."""

from __future__ import annotations

import logging
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import anyio
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.accounts.service import RequestAllowance
from solarr.acquisition.search_operations import SearchOperation, SearchOutcome, SearchPhase
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.files.records import ItemFile
from solarr.library.artwork import fanart_url_of
from solarr.media import LibraryTarget
from solarr.media.presentation import presented_items
from solarr.media.requesting import RequestablePartItem
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import (
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_metadata_providers,
)
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.requests.browsing import (
    BridgeIdentifierCache,
    BrowsedFeed,
    RequestBrowser,
    SourceUnavailable,
    resolve_requestable,
)
from solarr.requests.service import RequestRefused
from solarr.requests.status import Holding
from solarr.storage.database import create_library_engine
from solarr.storage.requests import NewRequest, RequestStore
from solarr.system.jobs import JobState
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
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

from .conftest import enable_audiobooks, enable_requests, entry_point

HEADERS = {"X-Api-Key": "api-secret"}
PASSWORD = "correct horse battery"
OLD = date(2001, 1, 1)
FUTURE = date(2999, 1, 1)
IMAGE = b"\xff\xd8\xff-artwork"
POSTER_URL = "https://images.invalid/poster.jpg"
FANART_URL = "https://images.invalid/fanart.jpg"
NATIVE_FANART_URL = "https://images.invalid/native-fanart.jpg"
TRAILER_ID = "HhesaQXLuRY"
NATIVE_TRAILER_ID = "dQw4w9WgXcQ"


@dataclass
class DualSource:
    """Shared state for stubbed TMDB-like, TVDB-like, and Audible-like providers."""

    tmdb_movies: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    tmdb_bridges: dict[MetadataIdentifier, MetadataBridgeResult] = field(default_factory=dict)
    tmdb_pages: dict[tuple[MetadataKind, DiscoveryFeed, int], MetadataDiscoveryPage] = field(
        default_factory=dict
    )
    tmdb_candidates: list[MetadataCandidate] = field(default_factory=list)
    tmdb_failure: Exception | None = None
    tmdb_browse_failure: Exception | None = None
    tmdb_bridge_failure: Exception | None = None
    tmdb_lookups: list[MetadataIdentifier] = field(default_factory=list)
    tmdb_bridges_called: list[MetadataIdentifier] = field(default_factory=list)
    tmdb_browse_calls: list[MetadataDiscoveryQuery] = field(default_factory=list)

    tvdb_series: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    tvdb_candidates: list[MetadataCandidate] = field(default_factory=list)
    tvdb_failure: Exception | None = None
    tvdb_lookups: list[MetadataIdentifier] = field(default_factory=list)

    audible_books: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    audible_candidates: list[MetadataCandidate] = field(default_factory=list)

    def reset(self) -> None:
        vars(self).update(vars(DualSource()))


DUAL = DualSource()


class _TmdbStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "tmdb stub")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        if DUAL.tmdb_failure is not None:
            raise DUAL.tmdb_failure
        return tuple(
            c
            for c in DUAL.tmdb_candidates
            if c.kind is request.kind and request.term.casefold() in c.title.casefold()
        )[: request.limit]

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        DUAL.tmdb_lookups.append(request.identifier)
        if DUAL.tmdb_failure is not None:
            raise DUAL.tmdb_failure
        if request.kind is not MetadataKind.MOVIE:
            return None
        return DUAL.tmdb_movies.get(request.identifier)

    def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage:
        DUAL.tmdb_browse_calls.append(request)
        if DUAL.tmdb_browse_failure is not None:
            raise DUAL.tmdb_browse_failure
        return DUAL.tmdb_pages.get(
            (request.kind, request.feed, request.page), MetadataDiscoveryPage((), has_more=False)
        )

    def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None:
        DUAL.tmdb_bridges_called.append(request.identifier)
        if DUAL.tmdb_bridge_failure is not None:
            raise DUAL.tmdb_bridge_failure
        if request.kind is not MetadataKind.SERIES or request.identifier.namespace != "tmdb":
            return None
        return DUAL.tmdb_bridges.get(request.identifier)


class _TvdbStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "tvdb stub")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        if DUAL.tvdb_failure is not None:
            raise DUAL.tvdb_failure
        return tuple(
            c
            for c in DUAL.tvdb_candidates
            if c.kind is request.kind and request.term.casefold() in c.title.casefold()
        )[: request.limit]

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        DUAL.tvdb_lookups.append(request.identifier)
        if DUAL.tvdb_failure is not None:
            raise DUAL.tvdb_failure
        if request.kind is not MetadataKind.SERIES:
            return None
        return DUAL.tvdb_series.get(request.identifier)


class _AudibleStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "audible stub")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        return tuple(
            c
            for c in DUAL.audible_candidates
            if c.kind is request.kind and request.term.casefold() in c.title.casefold()
        )[: request.limit]

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        if request.kind is not MetadataKind.AUDIOBOOK:
            return None
        return DUAL.audible_books.get(request.identifier)


tmdb_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.discovery-tmdb",
        1,
        "1.0.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "movie",
                "tmdb",
                "browse:movie",
                "browse:series",
                "bridge:series",
            }
        ),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _TmdbStub,
)

tvdb_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.discovery-tvdb",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "series", "tvdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _TvdbStub,
)

audible_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.discovery-audible",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "audiobook", "audible"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _AudibleStub,
)


def _film(number: int = 10, **changes: Any) -> MetadataResult:
    return replace(
        MetadataResult(
            MetadataKind.MOVIE,
            f"Film {number}",
            (MetadataIdentifier("tmdb", str(number)),),
            year=2024,
            digital_release=OLD,
            images=(
                MetadataImage("poster", POSTER_URL),
                MetadataImage("fanart", FANART_URL),
            ),
        ),
        **changes,
    )


def _show(
    tvdb_id: str = "81189",
    title: str = "Breaking Bad",
    seasons: Mapping[int, tuple[date, ...]] | None = None,
    **changes: Any,
) -> MetadataResult:
    catalog = seasons or {0: (OLD,), 1: (OLD, OLD), 2: (OLD, OLD), 3: (FUTURE,)}
    return replace(
        MetadataResult(
            MetadataKind.SERIES,
            title,
            (MetadataIdentifier("tvdb", tvdb_id),),
            year=2008,
            images=(MetadataImage("poster", POSTER_URL),),
            episodes=tuple(
                EpisodeMetadata(
                    MetadataIdentifier("tvdb", f"{tvdb_id}{season:02d}{number:02d}"),
                    season,
                    number,
                    f"Episode S{season}E{number}",
                    aired,
                    overview=f"Overview S{season}E{number}",
                    runtime_minutes=45,
                    image_url=FANART_URL if number == 1 else "",
                )
                for season, dates in catalog.items()
                for number, aired in enumerate(dates, 1)
            ),
        ),
        **changes,
    )


def _book(asin: str = "us:B000000001") -> MetadataResult:
    return MetadataResult(
        MetadataKind.AUDIOBOOK,
        "The Book",
        (MetadataIdentifier("audible", asin),),
        year=2020,
        release_date=OLD,
    )


def _fetch(url: str) -> tuple[str, bytes]:
    del url
    return "image/jpeg", IMAGE


@dataclass
class DiscoveryHost:
    client: TestClient
    runtime: Runtime
    engine: Engine
    live_records: list[AcquisitionRecord]
    active_searches: list[SearchOperation]

    @property
    def store(self) -> RequestStore:
        return RequestStore(self.engine)

    @property
    def browser(self) -> RequestBrowser:
        return self.runtime.request_browser

    def person(
        self,
        name: str = "sam",
        *,
        allowed: tuple[str, ...] = ("movie", "series", "audiobook"),
        **limits: int | None,
    ) -> tuple[int, str]:
        accounts = self.runtime.accounts
        account = accounts.create(
            name,
            PASSWORD,
            "requester",
            requests=[
                RequestAllowance(kind, kind in allowed, limits.get(kind))
                for kind in ("movie", "series", "audiobook")
            ],
        )
        return account.id, accounts.open_session(account.id)

    def seasons(self, result: MetadataResult) -> dict[int, str]:
        module = self.runtime.media_types.module_for("tv", "")
        assert module is not None
        groups = cast(Any, module).request_parts(result)
        return {group.number: group.key for group in groups}

    def items(self, target: LibraryTarget) -> dict[str, str]:
        module = self.runtime.media_types.module_for(target.owner, target.key)
        return {entry.label: entry.item.key for entry in presented_items(module, target)}

    def has_file(self, target: LibraryTarget, label: str) -> None:
        key = self.items(target)[label]
        path = f"/library/{target.key}/{key}.mkv"
        self.runtime.item_files.record(ItemFile(None, target, key, path, "webdl-1080p", size=1))

    def held_titles(self) -> list[LibraryTarget]:
        return sorted(self.runtime.details.all_details(), key=lambda target: target.key)

    def profile(self, kind: MetadataKind) -> str:
        if kind is not MetadataKind.AUDIOBOOK:
            return "web"
        return next(p.key for p in self.runtime.profiles.list() if p.domain == "audiobook")


@contextmanager
def discovery_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, artwork_fetch: Any = _fetch
) -> Generator[DiscoveryHost]:
    DUAL.reset()
    enable_audiobooks(tmp_path / "library.db")
    enable_requests(tmp_path / "library.db")
    plugins = HostPlugins(
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "discovery-tmdb", f"{__name__}:tmdb_definition", "solarr.metadata_providers"
                ),
                entry_point(
                    "discovery-tvdb", f"{__name__}:tvdb_definition", "solarr.metadata_providers"
                ),
                entry_point(
                    "discovery-audible",
                    f"{__name__}:audible_definition",
                    "solarr.metadata_providers",
                ),
            )
        ),
        indexers=discover_indexers(
            (
                entry_point(
                    "pipeline-indexer",
                    "tests.fake_pipeline_plugins:indexer_definition",
                    "solarr.indexers",
                ),
            )
        ),
        download_clients=discover_download_clients(
            (
                entry_point(
                    "pipeline-client",
                    "tests.fake_pipeline_plugins:download_client_definition",
                    "solarr.download_clients",
                ),
            )
        ),
        channel=InProcessPluginChannel(),
    )
    engine = create_library_engine(tmp_path / "library.db")
    try:
        app = create_app(
            tmp_path / "library.db", "api-secret", plugins=plugins, artwork_fetch=artwork_fetch
        )
        with TestClient(app) as client:
            runtime = cast(Runtime, cast(Any, client.app).state.runtime)

            def post(path: str, body: object) -> None:
                answer = client.post(path, headers=HEADERS, json=body)
                assert answer.status_code in (200, 201), answer.text

            post(
                "/api/v1/quality-profiles",
                {"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
            )
            post("/api/v1/root-folders", {"path": "/library"})
            post(
                "/api/v1/metadata-providers",
                {
                    "key": "tmdb-main",
                    "name": "TMDB",
                    "plugin_id": "test.discovery-tmdb",
                    "configuration": {},
                },
            )
            post(
                "/api/v1/metadata-providers",
                {
                    "key": "tvdb-main",
                    "name": "TVDB",
                    "plugin_id": "test.discovery-tvdb",
                    "configuration": {},
                },
            )
            post(
                "/api/v1/metadata-providers",
                {
                    "key": "audible-main",
                    "name": "Audible",
                    "plugin_id": "test.discovery-audible",
                    "configuration": {},
                },
            )
            runtime.accounts.create("admin", PASSWORD, "admin")
            live_records: list[AcquisitionRecord] = []
            active_searches: list[SearchOperation] = []
            monkeypatch.setattr(runtime.search_operations, "submit", lambda _t, _k: None)
            monkeypatch.setattr(runtime.acquisitions, "live", lambda: tuple(live_records))
            monkeypatch.setattr(
                runtime.search_operations, "list_active", lambda: tuple(active_searches)
            )
            monkeypatch.setattr(runtime.request_status, "_live", lambda: tuple(live_records))
            monkeypatch.setattr(runtime.request_status, "_searches", lambda: tuple(active_searches))

            host = DiscoveryHost(client, runtime, engine, live_records, active_searches)
            for kind in (MetadataKind.MOVIE, MetadataKind.SERIES, MetadataKind.AUDIOBOOK):
                runtime.title_requests.defaults.set(
                    kind.value, root_folder_key="/library", profile_key=host.profile(kind)
                )
            yield host
    finally:
        engine.dispose()


@pytest.fixture
def host(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> Generator[DiscoveryHost]:
    with discovery_host(tmp_path, monkeypatch) as started:
        yield started


def _acquisition(target: LibraryTarget, item_key: str) -> AcquisitionRecord:
    return AcquisitionRecord(
        id=f"acq-{item_key}",
        target=target,
        item_keys=(item_key,),
        state=AcquisitionState.GRABBED,
        query=f"Release {item_key}",
        message="grabbed",
    )


def _search_op(target: LibraryTarget, item_key: str) -> SearchOperation:
    now = datetime.now(UTC)
    return SearchOperation(
        id=f"op-{item_key}",
        job_id=1,
        target=target,
        item_keys=(item_key,),
        category="series",
        state=JobState.RUNNING,
        phase=SearchPhase.SEARCHING,
        generation=1,
        created=now,
        started=now,
        ended=None,
        deadline=now,
        cancel_requested=False,
        message="searching",
        outcome=SearchOutcome.PENDING,
    )


def test_fanart_url_of_returns_fanart_or_empty() -> None:
    assert fanart_url_of(_film()) == FANART_URL
    assert fanart_url_of(_show()) == ""


def test_bridge_cache_bounds_lru() -> None:
    cache = BridgeIdentifierCache(size=2)
    a, a_native = MetadataIdentifier("tmdb", "1"), MetadataIdentifier("tvdb", "101")
    b, b_native = MetadataIdentifier("tmdb", "2"), MetadataIdentifier("tvdb", "102")
    c, c_native = MetadataIdentifier("tmdb", "3"), MetadataIdentifier("tvdb", "103")
    cache.put("series", a, a_native)
    cache.put("series", b, b_native)
    # Touch a so b becomes least recently used.
    assert cache.get("series", a) == a_native
    cache.put("series", c, c_native)
    assert cache.get("series", b) is None
    assert cache.get("series", a) == a_native
    assert cache.get("series", c) == c_native


def test_resolve_requestable_native_hit_skips_bridge(host: DiscoveryHost) -> None:
    show = _show()
    tvdb_id = show.identifiers[0]
    DUAL.tvdb_series[tvdb_id] = show
    descriptor = host.runtime.media_types.of_kind("series")
    cache = BridgeIdentifierCache()

    resolved = resolve_requestable(
        host.runtime.metadata_providers,
        descriptor,
        tvdb_id,
        answers=None,
        bridge_cache=cache,
    )

    assert resolved is not None
    assert resolved.requestable is True
    assert resolved.provider_key == "tvdb-main"
    assert resolved.native_identifier == tvdb_id
    assert resolved.metadata == show
    assert DUAL.tmdb_bridges_called == []


def test_resolve_requestable_overlays_only_missing_fanart_and_trailer(host: DiscoveryHost) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1396")
    tvdb_id = MetadataIdentifier("tvdb", "81189")
    DUAL.tvdb_series[tvdb_id] = _show(
        "81189",
        images=(MetadataImage("poster", POSTER_URL), MetadataImage("fanart", NATIVE_FANART_URL)),
        trailer_id="",
    )
    DUAL.tmdb_bridges[tmdb_id] = MetadataBridgeResult(
        "Breaking Bad",
        (tmdb_id, tvdb_id, MetadataIdentifier("imdb", "tt0903747")),
        year=2008,
        images=(
            MetadataImage("poster", "https://tmdb/other-poster.jpg"),
            MetadataImage("fanart", FANART_URL),
        ),
        trailer_id=TRAILER_ID,
    )
    descriptor = host.runtime.media_types.of_kind("series")
    cache = BridgeIdentifierCache()

    resolved = resolve_requestable(
        host.runtime.metadata_providers,
        descriptor,
        tmdb_id,
        answers=None,
        bridge_cache=cache,
    )

    assert resolved is not None
    assert resolved.requestable is True
    assert resolved.provider_key == "tvdb-main"
    assert resolved.native_identifier == tvdb_id
    assert resolved.metadata is not None
    # Identifiers are NEVER merged across providers.
    assert resolved.metadata.identifiers == (tvdb_id,)
    # Native fanart and poster are preserved; missing trailer_id is overlaid.
    assert fanart_url_of(resolved.metadata) == NATIVE_FANART_URL
    assert resolved.metadata.images == (
        MetadataImage("poster", POSTER_URL),
        MetadataImage("fanart", NATIVE_FANART_URL),
    )
    assert resolved.metadata.trailer_id == TRAILER_ID
    assert cache.get("series", tmdb_id) == tvdb_id

    assert (
        resolve_requestable(
            host.runtime.metadata_providers,
            descriptor,
            MetadataIdentifier("tmdb", "40404"),
            answers=None,
            bridge_cache=cache,
        )
        is None
    )

    unmatched_tmdb = MetadataIdentifier("tmdb", "77777")
    DUAL.tmdb_bridges[unmatched_tmdb] = MetadataBridgeResult(
        "Missing On TVDB",
        (unmatched_tmdb, MetadataIdentifier("tvdb", "777770")),
        year=2026,
    )
    unmatched = resolve_requestable(
        host.runtime.metadata_providers,
        descriptor,
        unmatched_tmdb,
        answers=None,
        bridge_cache=cache,
    )
    assert unmatched is not None
    assert unmatched.requestable is False
    assert unmatched.bridge_summary == DUAL.tmdb_bridges[unmatched_tmdb]
    assert cache.get("series", unmatched_tmdb) is None


def test_tmdb_series_discover_open_request_and_dedupe_with_tvdb(host: DiscoveryHost) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1396")
    tvdb_id = MetadataIdentifier("tvdb", "81189")
    show = _show("81189")
    DUAL.tvdb_series[tvdb_id] = show
    DUAL.tmdb_bridges[tmdb_id] = MetadataBridgeResult(
        "Breaking Bad",
        (tmdb_id, tvdb_id),
        year=2008,
        overview="Chemistry teacher turns chemist.",
        images=(MetadataImage("poster", POSTER_URL), MetadataImage("fanart", FANART_URL)),
        trailer_id=TRAILER_ID,
    )
    DUAL.tmdb_pages[(MetadataKind.SERIES, DiscoveryFeed.TRENDING, 1)] = MetadataDiscoveryPage(
        (
            MetadataCandidate(
                MetadataKind.SERIES,
                tmdb_id,
                "Breaking Bad",
                year=2008,
                poster_url=POSTER_URL,
                backdrop_url=FANART_URL,
                rating=9.2,
            ),
        ),
        has_more=False,
    )
    DUAL.tvdb_candidates = [
        MetadataCandidate(MetadataKind.SERIES, tvdb_id, "Breaking Bad", year=2008)
    ]
    user, token = host.person(series=2)
    season_1 = host.seasons(show)[1]

    # 1. Discover via TMDB (must NOT eagerly call bridge_identifier).
    feed = host.browser.browse(user, "series", DiscoveryFeed.TRENDING)
    assert len(feed.items) == 1
    assert feed.items[0].candidate.identifier == tmdb_id
    assert feed.items[0].holding is None
    assert feed.items[0].request_status is None
    assert DUAL.tmdb_bridges_called == []

    # 2. Open via TMDB ID: bridges to TVDB, overlays fanart + trailer, keeps TVDB ids.
    opened = host.browser.title(user, "series", tmdb_id)
    assert opened.requestable is True
    assert opened.has_backdrop is True
    assert opened.metadata.identifiers == (tvdb_id,)
    assert fanart_url_of(opened.metadata) == FANART_URL
    assert opened.metadata.trailer_id == TRAILER_ID
    assert DUAL.tmdb_bridges_called == [tmdb_id]

    # 3. Request via TMDB ID: creates ONE library title under tvdb-main, charges 1 quota.
    (first_row,) = host.runtime.title_requests.request(token, "series", tmdb_id, (season_1,))
    assert len(host.held_titles()) == 1
    target = host.held_titles()[0]
    meta_record = host.runtime.target_metadata.get(target)
    assert meta_record is not None
    assert meta_record.provider_instance_key == "tvdb-main"
    assert meta_record.result.identifiers == (tvdb_id,)
    (remaining_after_first,) = [
        r for r in host.runtime.title_requests.remaining(user) if r.kind == "series"
    ]
    assert remaining_after_first.left == 1

    # 4. Request again via TVDB ID: returns existing request, 1 title, 1 quota charge.
    (second_row,) = host.runtime.title_requests.request(token, "series", tvdb_id, (season_1,))
    assert second_row.id == first_row.id
    assert len(host.held_titles()) == 1
    (remaining_after_second,) = [
        r for r in host.runtime.title_requests.remaining(user) if r.kind == "series"
    ]
    assert remaining_after_second.left == 1

    # 5. Discovery card now matches held TVDB target and existing request via cached bridge ID.
    host.has_file(target, "S01E01")
    host.has_file(target, "S01E02")
    refreshed = host.browser.browse(user, "series", DiscoveryFeed.TRENDING)
    assert refreshed.items[0].holding == Holding("partly_available", False, 2, 5)
    assert refreshed.items[0].request_status == "available"


def test_tvdb_request_deduped_with_tmdb_request_and_discovery_card(host: DiscoveryHost) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1396")
    tvdb_id = MetadataIdentifier("tvdb", "81189")
    show = _show("81189")
    DUAL.tvdb_series[tvdb_id] = show
    DUAL.tmdb_bridges[tmdb_id] = MetadataBridgeResult("Breaking Bad", (tmdb_id, tvdb_id), year=2008)
    DUAL.tmdb_candidates = [
        MetadataCandidate(MetadataKind.SERIES, tmdb_id, "Breaking Bad", year=2008)
    ]
    DUAL.tvdb_candidates = [
        MetadataCandidate(MetadataKind.SERIES, tvdb_id, "Breaking Bad", year=2008)
    ]
    user, token = host.person(series=2)
    season_1 = host.seasons(show)[1]

    (first_row,) = host.runtime.title_requests.request(token, "series", tvdb_id, (season_1,))
    (second_row,) = host.runtime.title_requests.request(token, "series", tmdb_id, (season_1,))
    assert second_row.id == first_row.id
    assert len(host.held_titles()) == 1
    assert [r.left for r in host.runtime.title_requests.remaining(user) if r.kind == "series"] == [
        1
    ]

    # Once bridged, searching both sources deduplicates the held title once.
    found = host.browser.search(user, "series", "Breaking")
    assert len(found) == 1
    assert found[0].request_status == "not_found_yet"


def test_missing_tvdb_id_is_read_only_on_browse_and_refused_on_request(host: DiscoveryHost) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "99999")
    DUAL.tmdb_bridges[tmdb_id] = MetadataBridgeResult(
        "Brand New Show",
        (tmdb_id,),
        year=2026,
        overview="Not on TVDB yet.",
        genres=("Drama",),
        runtime_minutes=50,
        rating=8.4,
        rating_votes=120,
        images=(MetadataImage("poster", POSTER_URL), MetadataImage("fanart", FANART_URL)),
        trailer_id=TRAILER_ID,
        network="HBO",
        status="Upcoming",
    )
    user, token = host.person()

    opened = host.browser.title(user, "series", tmdb_id)
    assert opened.requestable is False
    assert opened.has_backdrop is True
    assert opened.metadata.title == "Brand New Show"
    assert opened.metadata.trailer_id == TRAILER_ID
    assert opened.parts == ()
    assert opened.holding is None
    assert opened.part_holdings == {}
    assert host.browser.part_items(user, "series", tmdb_id, "season-1") == ()
    assert anyio.run(host.browser.poster, user, "series", tmdb_id).body == IMAGE
    assert anyio.run(host.browser.backdrop, user, "series", tmdb_id).body == IMAGE

    with pytest.raises(RequestRefused) as refusal:
        host.runtime.title_requests.request(token, "series", tmdb_id, ())
    assert refusal.value.code == "not_requestable"
    assert host.held_titles() == []


def test_bridge_failure_raises_source_unavailable_without_leaking(
    host: DiscoveryHost, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, "solarr.requests.browsing")
    tmdb_id = MetadataIdentifier("tmdb", "555")
    DUAL.tmdb_bridge_failure = RuntimeError("secret token xyz987 failed")
    user, token = host.person()

    with pytest.raises(SourceUnavailable) as err:
        host.browser.title(user, "series", tmdb_id)
    assert "xyz987" not in str(err.value)
    assert err.value.__cause__ is None and err.value.__suppress_context__
    assert any(
        "xyz987" in rec.getMessage() and rec.name == "solarr.requests.browsing"
        for rec in caplog.records
    )

    with pytest.raises(RequestRefused) as refusal:
        host.runtime.title_requests.request(token, "series", tmdb_id, ())
    assert refusal.value.code == "not_requestable"


def test_request_status_rollup_precedence_and_partial_series_holding(host: DiscoveryHost) -> None:
    # 5 seasons: S1 available, S2 partly available, S3 missing aired, S4 future, S5 unmonitored.
    show = _show(
        "900",
        "Multi Season",
        seasons={
            1: (OLD, OLD),
            2: (OLD, OLD),
            3: (OLD,),
            4: (FUTURE,),
            5: (OLD,),
        },
    )
    tvdb_id = show.identifiers[0]
    DUAL.tvdb_series[tvdb_id] = show
    DUAL.tvdb_candidates = [
        MetadataCandidate(MetadataKind.SERIES, tvdb_id, "Multi Season", year=2008)
    ]
    user, token = host.person()
    seasons = host.seasons(show)

    # Request S1 and mark it completely available. Whole-series holding is still partly_available.
    host.runtime.title_requests.request(token, "series", tvdb_id, (seasons[1],))
    (target,) = host.held_titles()
    host.has_file(target, "S01E01")
    host.has_file(target, "S01E02")
    # Also record a removed request row for the same title — it must be ignored in rollup.
    host.store.record(
        [
            NewRequest(
                user,
                None,
                "series",
                (tvdb_id,),
                show.title,
                show.year,
                seasons[2],
                "Season 2",
                datetime.now(UTC),
            )
        ]
    )

    (found,) = host.browser.search(user, "series", "Multi")
    assert found.holding is not None and found.holding.status == "partly_available"
    assert found.request_status == "available"

    # Add S4 (not_out_yet): not_out_yet > available.
    host.runtime.title_requests.request(token, "series", tvdb_id, (seasons[4],))
    (found,) = host.browser.search(user, "series", "Multi")
    assert found.request_status == "not_out_yet"

    # Add S3 (not_found_yet): not_found_yet > not_out_yet.
    host.runtime.title_requests.request(token, "series", tvdb_id, (seasons[3],))
    (found,) = host.browser.search(user, "series", "Multi")
    assert found.request_status == "not_found_yet"

    # Add S2 with 1 of 2 files (partly_available): partly_available > not_found_yet.
    host.runtime.title_requests.request(token, "series", tvdb_id, (seasons[2],))
    host.has_file(target, "S02E01")
    (found,) = host.browser.search(user, "series", "Multi")
    assert found.request_status == "partly_available"

    # Add S5 unmonitored (on_hold): on_hold > partly_available.
    host.runtime.title_requests.request(token, "series", tvdb_id, (seasons[5],))
    items = host.items(target)
    host.runtime.details.set_monitoring(target, items={items["S05E01"]: False})
    (found,) = host.browser.search(user, "series", "Multi")
    assert found.request_status == "on_hold"

    # Active search on S03E01 (searching): searching > on_hold.
    host.active_searches.append(_search_op(target, items["S03E01"]))
    (found,) = host.browser.search(user, "series", "Multi")
    assert found.request_status == "searching"

    # Active download on S03E01 (downloading): downloading > searching.
    host.live_records.append(_acquisition(target, items["S03E01"]))
    (found,) = host.browser.search(user, "series", "Multi")
    assert found.request_status == "downloading"


def test_browse_paging_interleaving_unsupported_and_unavailable_kinds(host: DiscoveryHost) -> None:
    m1 = MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", "1"),
        "Movie 1",
        poster_url=POSTER_URL,
        backdrop_url=FANART_URL,
    )
    m2 = MetadataCandidate(
        MetadataKind.MOVIE, MetadataIdentifier("tmdb", "2"), "Movie 2", poster_url=POSTER_URL
    )
    s1 = MetadataCandidate(
        MetadataKind.SERIES, MetadataIdentifier("tmdb", "10"), "Series 1", backdrop_url=FANART_URL
    )
    s2 = MetadataCandidate(MetadataKind.SERIES, MetadataIdentifier("tmdb", "11"), "Series 2")
    DUAL.tmdb_pages[(MetadataKind.MOVIE, DiscoveryFeed.POPULAR, 1)] = MetadataDiscoveryPage(
        (m1,), has_more=True
    )
    DUAL.tmdb_pages[(MetadataKind.SERIES, DiscoveryFeed.POPULAR, 1)] = MetadataDiscoveryPage(
        (s1,), has_more=False
    )
    DUAL.tmdb_pages[(MetadataKind.MOVIE, DiscoveryFeed.POPULAR, 2)] = MetadataDiscoveryPage(
        (m2,), has_more=False
    )
    DUAL.tmdb_pages[(MetadataKind.SERIES, DiscoveryFeed.POPULAR, 2)] = MetadataDiscoveryPage(
        (s2,), has_more=False
    )
    user, _ = host.person()

    # Audible stub does not declare browse:audiobook -> lands in unsupported_kinds.
    page1 = host.browser.browse(user, "all", DiscoveryFeed.POPULAR, page=1)
    assert isinstance(page1, BrowsedFeed)
    assert [f.candidate.identifier.value for f in page1.items] == ["1", "10"]
    assert page1.has_more is True
    assert page1.unsupported_kinds == ("audiobook",)
    assert page1.unavailable_kinds == ()

    page2 = host.browser.browse(user, "all", DiscoveryFeed.POPULAR, page=2)
    assert [f.candidate.identifier.value for f in page2.items] == ["2", "11"]
    assert page2.has_more is False
    assert [q.page for q in DUAL.tmdb_browse_calls] == [1, 1, 2, 2]

    # Remembered backdrop from page 1 serves with zero lookups.
    assert (
        anyio.run(host.browser.backdrop, user, "series", MetadataIdentifier("tmdb", "10")).body
        == IMAGE
    )
    assert DUAL.tmdb_bridges_called == []

    # When browse fails for movie/series, they land in unavailable_kinds instead of raising.
    DUAL.tmdb_browse_failure = RuntimeError("tmdb down")
    degraded = host.browser.browse(user, "all", DiscoveryFeed.TOP_RATED, page=1)
    assert degraded.items == ()
    assert degraded.has_more is False
    assert degraded.unsupported_kinds == ("audiobook",)
    assert set(degraded.unavailable_kinds) == {"movie", "series"}


def test_browse_and_search_kind_all_respect_allowances_and_setup(host: DiscoveryHost) -> None:
    m1 = MetadataCandidate(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "1"), "Star One")
    s1 = MetadataCandidate(MetadataKind.SERIES, MetadataIdentifier("tvdb", "2"), "Star Two")
    a1 = MetadataCandidate(
        MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "us:B1"), "Star Three"
    )
    DUAL.tmdb_candidates = [m1]
    DUAL.tvdb_candidates = [s1]
    DUAL.audible_candidates = [a1]
    DUAL.tmdb_pages[(MetadataKind.MOVIE, DiscoveryFeed.TRENDING, 1)] = MetadataDiscoveryPage((m1,))
    DUAL.tmdb_pages[(MetadataKind.SERIES, DiscoveryFeed.TRENDING, 1)] = MetadataDiscoveryPage((s1,))

    # Only movie allowed and set up; series disallowed; audiobook unset.
    user, _ = host.person(allowed=("movie", "audiobook"))
    host.runtime.title_requests.defaults.set("audiobook", root_folder_key=None, profile_key=None)

    found = host.browser.search(user, "all", "Star")
    assert [f.candidate.identifier.value for f in found] == ["1"]

    browsed = host.browser.browse(user, "all", DiscoveryFeed.TRENDING)
    assert [f.candidate.identifier.value for f in browsed.items] == ["1"]
    assert browsed.unsupported_kinds == ()

    # User with no allowed kinds raises LookupError.
    blocked, _ = host.person("blocked", allowed=())
    with pytest.raises(LookupError):
        host.browser.search(blocked, "all", "Star")
    with pytest.raises(LookupError):
        host.browser.browse(blocked, "all", DiscoveryFeed.TRENDING)


def test_search_kind_all_interleaves_and_tolerates_one_failing_source(host: DiscoveryHost) -> None:
    m1 = MetadataCandidate(
        MetadataKind.MOVIE, MetadataIdentifier("tmdb", "1"), "Alpha Movie", backdrop_url=FANART_URL
    )
    s1 = MetadataCandidate(MetadataKind.SERIES, MetadataIdentifier("tvdb", "2"), "Alpha Series")
    DUAL.tmdb_candidates = [m1]
    DUAL.tvdb_candidates = [s1]
    user, _ = host.person()

    found = host.browser.search(user, "all", "Alpha")
    assert [f.candidate.kind for f in found] == [MetadataKind.MOVIE, MetadataKind.SERIES]
    assert anyio.run(host.browser.backdrop, user, "movie", m1.identifier).body == IMAGE
    assert DUAL.tmdb_lookups == []

    m2 = MetadataCandidate(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "3"), "Beta Movie")
    s2 = MetadataCandidate(MetadataKind.SERIES, MetadataIdentifier("tvdb", "4"), "Beta Series")
    DUAL.tmdb_candidates.append(m2)
    DUAL.tvdb_candidates.append(s2)
    DUAL.tvdb_failure = RuntimeError("tvdb outage")
    partial = host.browser.search(user, "all", "Beta")
    assert [f.candidate.kind for f in partial] == [MetadataKind.MOVIE]


def test_part_items_projects_episodes_for_tvdb_and_bridged_tmdb(host: DiscoveryHost) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1396")
    tvdb_id = MetadataIdentifier("tvdb", "81189")
    show = _show("81189")
    film = _film(10)
    DUAL.tvdb_series[tvdb_id] = show
    DUAL.tmdb_movies[film.identifiers[0]] = film
    DUAL.tmdb_bridges[tmdb_id] = MetadataBridgeResult("Breaking Bad", (tmdb_id, tvdb_id), year=2008)
    season_1 = host.seasons(show)[1]
    user, _ = host.person()
    blocked, _ = host.person("blocked", allowed=())

    from_tvdb = host.browser.part_items(user, "series", tvdb_id, season_1)
    from_tmdb = host.browser.part_items(user, "series", tmdb_id, season_1)
    assert from_tvdb == from_tmdb
    assert [item.code for item in from_tvdb] == ["S01E01", "S01E02"]
    assert all(isinstance(item, RequestablePartItem) for item in from_tvdb)
    assert from_tvdb[0].overview == "Overview S1E1"
    assert host.browser.part_items(user, "series", tvdb_id, "missing") == ()
    assert host.browser.part_items(user, "movie", film.identifiers[0], "season-1") == ()

    with pytest.raises(LookupError):
        host.browser.part_items(blocked, "series", tvdb_id, season_1)


def test_backdrop_falls_back_to_resolver_and_enforces_errors(
    host: DiscoveryHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1396")
    tvdb_id = MetadataIdentifier("tvdb", "81189")
    show_no_fanart = _show("81189")
    film_no_fanart = _film(99, images=(MetadataImage("poster", POSTER_URL),))
    DUAL.tvdb_series[tvdb_id] = show_no_fanart
    DUAL.tmdb_movies[film_no_fanart.identifiers[0]] = film_no_fanart
    DUAL.tmdb_bridges[tmdb_id] = MetadataBridgeResult(
        "Breaking Bad",
        (tmdb_id, tvdb_id),
        year=2008,
        images=(MetadataImage("fanart", FANART_URL),),
    )
    user, _ = host.person()
    blocked, _ = host.person("blocked", allowed=())

    # Overlaid fanart from bridge serves via backdrop().
    assert anyio.run(host.browser.backdrop, user, "series", tmdb_id).body == IMAGE
    # Missing fanart -> LookupError.
    with pytest.raises(LookupError):
        anyio.run(host.browser.backdrop, user, "movie", film_no_fanart.identifiers[0])
    # Disallowed user -> LookupError.
    with pytest.raises(LookupError):
        anyio.run(host.browser.backdrop, blocked, "series", tmdb_id)

    # Fetch error -> SourceUnavailable.
    bad_film = _film(100, images=(MetadataImage("fanart", "http://images.invalid/bad.jpg"),))
    DUAL.tmdb_movies[bad_film.identifiers[0]] = bad_film
    with pytest.raises(SourceUnavailable):
        anyio.run(host.browser.backdrop, user, "movie", bad_film.identifiers[0])

    # Backdrop cache honors BACKDROPS_HELD LRU bound.
    monkeypatch.setattr("solarr.requests.browsing.BACKDROPS_HELD", 1)
    c1 = MetadataCandidate(
        MetadataKind.MOVIE, MetadataIdentifier("tmdb", "201"), "Bg 1", backdrop_url=FANART_URL
    )
    c2 = MetadataCandidate(
        MetadataKind.MOVIE, MetadataIdentifier("tmdb", "202"), "Bg 2", backdrop_url=FANART_URL
    )
    DUAL.tmdb_candidates = [c1, c2]
    DUAL.tmdb_lookups.clear()
    host.browser.search(user, "movie", "Bg")
    assert anyio.run(host.browser.backdrop, user, "movie", c2.identifier).body == IMAGE
    assert DUAL.tmdb_lookups == []
    with pytest.raises(LookupError):
        anyio.run(host.browser.backdrop, user, "movie", c1.identifier)
    assert DUAL.tmdb_lookups == [c1.identifier]
