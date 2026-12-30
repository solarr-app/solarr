"""Focused transport contract tests for Phase 2.4 compatibility writes."""

from __future__ import annotations

import asyncio
import sqlite3
import sys
import time
from collections.abc import Callable, Coroutine, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NoReturn, cast

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.requests import Request
from starlette.responses import Response
from starlette.testclient import TestClient

from solarr.api.app import create_app
from solarr.compat.metadata import series_lookup_payload
from solarr.compat.writes import (
    _history_payload,
    _job_payload,
    _lookup,
    routes,
)
from solarr.files.records import ItemFile
from solarr.media import LibraryTarget
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins.registry import ActivationError, HostPlugins, discover_metadata_providers
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    AcquisitionTransition,
    SearchFailure,
)
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import LibraryStore, create_library_engine
from solarr.storage.metadata import StoredTargetMetadata
from solarr.storage.projection import CompatResourceStore
from solarr.system.jobs import Job, JobState
from solarr_parser import Revision
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    EpisodeMetadata,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
)

from .conftest import entry_point
from .held_reads import warm_held_reads


def test_every_write_route_rejects_an_invalid_api_key_before_resolving() -> None:
    def unresolved(_request: object) -> Any:
        raise AssertionError("authentication must run before service resolution")

    for route in routes(unresolved, lambda _request: False, {}):
        endpoint = cast("Callable[[Request], Coroutine[Any, Any, Response]]", route.endpoint)
        request = Request({"type": "http", "method": "GET", "path": "/", "headers": []})
        response = asyncio.run(endpoint(request))
        assert response.status_code == 401
        assert response.body == b""


def test_lookup_selects_by_direct_capability_and_projects_provider_neutral_series() -> None:
    metadata = MetadataResult(
        MetadataKind.SERIES,
        "Example Show",
        (MetadataIdentifier("tvdb", "81189"),),
        year=2008,
        episodes=(EpisodeMetadata(MetadataIdentifier("tvdb", "1"), 1, 1, "Pilot"),),
    )

    class Providers:
        def resolve_with_provider(self, request: object) -> tuple[str, MetadataResult]:
            lookup = cast(Any, request)
            assert lookup.kind is MetadataKind.SERIES
            assert lookup.identifier == MetadataIdentifier("tvdb", "81189")
            return "configured-tvdb", metadata

    runtime = SimpleNamespace(
        metadata_providers=Providers(),
        library=SimpleNamespace(tv_keys_by_tvdb=lambda _owner, _ext_id: ()),
    )
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "query_string": b"term=tvdb%3A81189",
        }
    )
    provider_key, result = cast(
        "tuple[str, MetadataResult]",
        _lookup(cast(Any, runtime), MetadataKind.SERIES, "tvdb", request),
    )
    assert provider_key == "configured-tvdb"
    assert series_lookup_payload(result)["tvdbId"] == 81189


def test_series_lookup_has_the_pinned_series_resource_keys() -> None:
    metadata = MetadataResult(
        MetadataKind.SERIES,
        "Show",
        (MetadataIdentifier("tvdb", "1"),),
        episodes=(EpisodeMetadata(MetadataIdentifier("tvdb", "2"), 1, 1, "Pilot"),),
    )
    assert set(series_lookup_payload(metadata)) == {
        "addOptions",
        "added",
        "airTime",
        "alternateTitles",
        "certification",
        "cleanTitle",
        "ended",
        "episodesChanged",
        "firstAired",
        "folder",
        "genres",
        "id",
        "images",
        "imdbId",
        "languageProfileId",
        "lastAired",
        "monitorNewItems",
        "monitored",
        "network",
        "nextAiring",
        "originalLanguage",
        "overview",
        "path",
        "previousAiring",
        "profileName",
        "qualityProfileId",
        "ratings",
        "remotePoster",
        "rootFolderPath",
        "runtime",
        "seasonFolder",
        "seasons",
        "seriesType",
        "sortTitle",
        "statistics",
        "status",
        "tags",
        "title",
        "titleSlug",
        "tmdbId",
        "tvMazeId",
        "tvRageId",
        "tvdbId",
        "useSceneNumbering",
        "year",
    }


def test_command_polling_shape_exposes_completion_result_and_failure() -> None:
    now = datetime.now(UTC)
    completed = _job_payload(
        Job(
            1,
            "MoviesSearch",
            {"movieIds": [2]},
            JobState.COMPLETED,
            now,
            now,
            now,
            result={"acquisitionId": "acq-1"},
        )
    )
    failed = _job_payload(
        Job(
            2,
            "EpisodeSearch",
            {"episodeIds": [3]},
            JobState.FAILED,
            now,
            now,
            now,
            message="no indexer returned candidates",
        )
    )
    assert completed["status"] == "completed"
    assert completed["result"] == {"acquisitionId": "acq-1"}
    assert failed["status"] == "failed"
    assert failed["exception"] == "no indexer returned candidates"


def test_compat_history_reads_only_the_page_it_answers(tmp_path: Path) -> None:
    """A history page costs the same however much history the host holds."""

    database = tmp_path / "library.db"
    statements: list[str] = []

    def record(*args: Any) -> None:
        if args[0].engine.url.database == str(database):
            statements.append(args[2])

    def page() -> dict[str, Any]:
        statements.clear()
        event.listen(Engine, "before_cursor_execute", record)
        try:
            response = client.get(
                "/radarr/api/v3/history", headers=AUTH, params={"pageSize": 2, "page": 2}
            )
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return response.json()

    app = create_app(database, API_KEY)
    with TestClient(app) as client:
        app.state.runtime.search_operations.shutdown()
        app.state.runtime.acquisition_monitor.shutdown()
        store = AcquisitionStore(create_library_engine(database))

        def grow(count: int) -> None:
            for index in range(count):
                store.add(
                    AcquisitionRecord(
                        "",
                        LibraryTarget("movie", f"movie-{index}"),
                        ("default",),
                        AcquisitionState.FAILED,
                        f"query {index}",
                        "no release",
                    ),
                    None,
                )

        grow(4)
        small = page()
        small_cost = len(statements)
        grow(40)
        large = page()
        large_cost = len(statements)

    assert small["totalRecords"] == 4
    assert large["totalRecords"] == 44
    assert [row["sourceTitle"] for row in large["records"]] == ["query 2", "query 3"]
    assert large_cost == small_cost


@pytest.mark.parametrize(
    ("surface", "owner", "resource", "id_field"),
    [("radarr", "movie", "movie", "movieId"), ("sonarr", "tv", "series", "seriesId")],
)
def test_compat_history_costs_the_same_whatever_the_page_size(
    tmp_path: Path, surface: str, owner: str, resource: str, id_field: str
) -> None:
    """A page reads its acquisitions, removed entries and target ids together."""

    database = tmp_path / "library.db"
    statements: list[str] = []

    def record(*args: Any) -> None:
        if args[0].engine.url.database == str(database):
            statements.append(args[2])

    def page(size: int) -> tuple[dict[str, Any], int]:
        statements.clear()
        event.listen(Engine, "before_cursor_execute", record)
        try:
            response = client.get(
                f"/{surface}/api/v3/history", headers=AUTH, params={"pageSize": size}
            )
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return response.json(), len(statements)

    app = create_app(database, API_KEY)
    with TestClient(app) as client:
        app.state.runtime.search_operations.shutdown()
        app.state.runtime.acquisition_monitor.shutdown()
        engine = create_library_engine(database)
        store = AcquisitionStore(engine)
        ids = CompatResourceStore(engine)
        expected: list[tuple[str, int, int, list[str], str]] = []
        for index in range(60):
            stored = store.add(
                AcquisitionRecord(
                    "",
                    LibraryTarget(owner, f"title-{index}"),
                    ("default",),
                    AcquisitionState.GRABBED,
                    f"query {index}",
                    "grabbed",
                    format_score=index,
                    matched_formats=("second", "first"),
                    download_client="client",
                    handle=f"handle-{index}",
                ),
                None,
            )
            # Every third title left the library, so nothing numbers it any more.
            numbered = index % 3 != 0
            remote_id = ids.allocate(surface, resource, f"{owner}/title-{index}") if numbered else 0
            removed = index % 2 == 1
            if removed:
                store.remove(stored.id)
            expected.append(
                (
                    f"query {index}",
                    index,
                    remote_id,
                    [] if removed else ["second", "first"],
                    "" if removed else f"handle-{index}",
                )
            )
        # A removal from before migration 0052 left its transitions alone.
        with sqlite3.connect(database) as connection:
            connection.execute(
                "INSERT INTO acquisition_history (acquisition_id, state, message)"
                " VALUES (9999, 'failed', 'no video file')"
            )
        expected.append(("", 0, 0, [], ""))

        _, one = page(1)
        _, ten = page(10)
        whole, all_of_them = page(100)

    assert whole["totalRecords"] == 61
    assert [
        (
            row["sourceTitle"],
            row["customFormatScore"],
            row[id_field],
            row["customFormats"],
            row["downloadId"],
        )
        for row in whole["records"]
    ] == expected
    assert one == ten == all_of_them
    assert not any("acquisition_rejections" in statement for statement in statements)


def test_compat_history_refuses_a_page_that_is_not_a_number(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", API_KEY)) as client:
        response = client.get("/radarr/api/v3/history", headers=AUTH, params={"page": "x"})

    assert response.status_code == 400
    assert "page and pageSize must be integers" in response.text


def test_compat_history_carries_the_recorded_time_without_inventing_legacy_dates() -> None:
    recorded = datetime(2026, 8, 25, 12, 34, 56, tzinfo=UTC)

    dated = _history_payload(
        "sonarr",
        AcquisitionTransition(1, "acq-1", AcquisitionState.GRABBED, "grabbed", recorded),
        None,
        None,
        {},
    )
    undated = _history_payload(
        "sonarr",
        AcquisitionTransition(2, "acq-2", AcquisitionState.IMPORTED, "imported"),
        None,
        None,
        {},
    )

    assert dated["date"] == "2026-08-25T12:34:56Z"
    assert undated["date"] == ""


# --- The Seerr request flow, end to end -------------------------------------
#
# Jellyseerr (server/api/servarr/{radarr,sonarr}.ts) always looks a title up by
# `term=tmdb:N` / `term=tvdb:N` first and branches on the answer's `id`: a
# title already in the library is PUT back (`PUT /movie`, `PUT /series`, no id
# in the path) with the requested seasons monitored; a new one is POSTed with
# every season `monitored: false` except the requested ones. These tests drive
# that exact sequence against a real host.

API_KEY = "0123456789abcdef0123456789abcdef"
AUTH = {"X-Api-Key": API_KEY}
SEERR_TVDB = 900
SEERR_TMDB = 78
_TODAY = datetime.now(UTC).date()


def _seerr_series(tvdb_id: int = SEERR_TVDB, title: str = "Seerr Show") -> MetadataResult:
    """Three aired seasons of two episodes, a special, and one unaired episode."""

    aired = date(2010, 1, 1)
    episodes = [EpisodeMetadata(MetadataIdentifier("tvdb", "9000"), 0, 1, "Special", aired)]
    for season in (1, 2, 3):
        for number in (1, 2):
            episodes.append(
                EpisodeMetadata(
                    MetadataIdentifier("tvdb", f"9{season}{number:02d}"),
                    season,
                    number,
                    f"S{season}E{number}",
                    aired,
                )
            )
    episodes.append(
        EpisodeMetadata(
            # Dated today: upstream counts an episode aired once `AirDateUtc <
            # now`, and a date with no time has not provably aired yet today.
            MetadataIdentifier("tvdb", "9303"),
            3,
            3,
            "Airs today",
            _TODAY,
        )
    )
    return MetadataResult(
        MetadataKind.SERIES,
        title,
        (MetadataIdentifier("tvdb", str(tvdb_id)),),
        year=2010,
        episodes=tuple(episodes),
    )


def _seerr_movie(tmdb_id: int = SEERR_TMDB, title: str = "Blade Runner") -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        title,
        (MetadataIdentifier("tmdb", str(tmdb_id)),),
        year=1982,
    )


# Further titles the fixture provider answers, for a test that adds more than
# the one series and one movie Seerr requests elsewhere.
_EXTRA_RESULTS: tuple[MetadataResult, ...] = ()


class _SeerrProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "seerr fixture available")

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        for result in (_seerr_series(), _seerr_movie(), *_EXTRA_RESULTS):
            if request.kind is result.kind and request.identifier in result.identifiers:
                return result
        return None

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()


seerr_provider = MetadataProviderDefinition(
    PluginManifest(
        "test.seerr-metadata",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "movie", "series", "tmdb", "tvdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _SeerrProvider,
)


@dataclass
class _Host:
    client: TestClient
    tv_root: Path
    movie_root: Path
    profile_id: int
    searched: list[tuple[LibraryTarget, tuple[str, ...]]]
    # Scopes `start()` answers without a grab, standing in for "no pack found".
    ungrabbed: set[int]
    live: list[Any]
    # Per-scope behaviour, keyed by (season, episode) pairs: an exception to
    # raise, or the message of an acquisition that grabbed nothing.
    outcomes: dict[frozenset[tuple[int, int]], Exception | SearchFailure]
    # What a grab of a scope covered, when not the scope itself.
    grabs: dict[frozenset[tuple[int, int]], frozenset[tuple[int, int]]]
    channel: ScriptedPluginChannel


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Host]:
    tv_root, movie_root = tmp_path / "tv", tmp_path / "movies"
    channel = ScriptedPluginChannel()
    plugins = HostPlugins(
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "seerr-metadata",
                    "tests.test_compat_writes:seerr_provider",
                    "solarr.metadata_providers",
                ),
            )
        ),
        channel=channel,
    )
    with TestClient(create_app(tmp_path / "library.db", API_KEY, plugins=plugins)) as client:
        for name, path in (("tv", tv_root), ("movies", movie_root)):
            path.mkdir()
            created = client.post(
                "/api/v1/root-folders", headers=AUTH, json={"name": name, "path": str(path)}
            )
            assert created.status_code == 201, created.text
        profile = {"key": "hd", "name": "HD", "groups": [["bluray-1080p"]]}
        assert (
            client.post("/api/v1/quality-profiles", headers=AUTH, json=profile).status_code == 201
        )
        # A root folder reaches a surface through what is stored under it, so
        # each root holds one unrelated title before Seerr arrives.
        for path, body in (
            (
                "/api/v1/series",
                {
                    "key": "other-show",
                    "title": "Other Show",
                    "tvdb_id": 1,
                    "details": {"path": str(tv_root / "Other Show"), "root_folder": str(tv_root)},
                    "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
                },
            ),
            (
                "/api/v1/movies",
                {
                    "key": "other-movie",
                    "title": "Other Movie",
                    "year": 2000,
                    "tmdb_id": 1,
                    "details": {
                        "path": str(movie_root / "Other Movie"),
                        "root_folder": str(movie_root),
                    },
                    "editions": [{"key": "theatrical", "is_default": True}],
                },
            ),
        ):
            seeded = client.post(path, headers=AUTH, json=body)
            assert seeded.status_code == 200, seeded.text
        configured = client.post(
            "/api/v1/metadata-providers",
            headers=AUTH,
            json={
                "key": "seerr",
                "name": "Seerr fixture",
                "plugin_id": "test.seerr-metadata",
                "configuration": {},
            },
        )
        assert configured.status_code == 200, configured.text
        profiles = client.get("/sonarr/api/v3/qualityprofile", headers=AUTH).json()
        searched: list[tuple[LibraryTarget, tuple[str, ...]]] = []
        ungrabbed: set[int] = set()
        live: list[Any] = []
        outcomes: dict[frozenset[tuple[int, int]], Exception | SearchFailure] = {}
        grabs: dict[frozenset[tuple[int, int]], frozenset[tuple[int, int]]] = {}
        runtime = cast(Any, client.app).state.runtime

        def start(target: LibraryTarget, items: tuple[str, ...], category: str = "") -> Any:
            del category
            searched.append((target, tuple(items)))
            record = runtime.library.tv_record(target)
            by_key = {
                episode.item.key: (episode.season, episode.number) for episode in record.episodes
            }
            outcome = outcomes.get(frozenset(by_key[item] for item in items))
            if isinstance(outcome, Exception):
                raise outcome
            if outcome is None and len(items) in ungrabbed:
                outcome = SearchFailure.NOTHING_ACCEPTED
            state = AcquisitionState.GRABBED if outcome is None else AcquisitionState.FAILED
            return SimpleNamespace(
                id=f"acq-{len(searched)}",
                state=state,
                # Display text only: what a caller decides on is the failure code.
                message="grabbed" if outcome is None else "the search chose no release",
                search_failure=outcome,
                item_keys=tuple(
                    key
                    for key, pair in by_key.items()
                    if pair in grabs.get(frozenset(by_key[item] for item in items), frozenset())
                )
                or items,
            )

        # These tests own how a compat command fans out and reports searches, so this
        # controls and records each search and fixes what is live. test_acquisition.py
        # owns running a search; test_readmodel.py reads live acquisitions.
        monkeypatch.setattr(runtime.acquisitions, "start", start)
        monkeypatch.setattr(runtime.acquisitions, "live", lambda: tuple(live))
        yield _Host(
            client,
            tv_root,
            movie_root,
            int(profiles[0]["id"]),
            searched,
            ungrabbed,
            live,
            outcomes,
            grabs,
            channel,
        )


def _ok(answer: Any, status: int = 200) -> Any:
    assert answer.status_code == status, answer.text
    return answer.json()


def _settle(client: TestClient, surface: str, job: Mapping[str, Any]) -> Mapping[str, Any]:
    for _ in range(200):
        polled = _ok(client.get(f"/{surface}/api/v3/command/{job['id']}", headers=AUTH))
        if polled["status"] in {"completed", "failed"}:
            return cast("Mapping[str, Any]", polled)
        time.sleep(0.01)
    raise AssertionError(f"command {job['id']} never settled")


def _episode_flags(client: TestClient, series_id: int) -> dict[tuple[int, int], bool]:
    rows = _ok(client.get(f"/sonarr/api/v3/episode?seriesId={series_id}", headers=AUTH))
    return {(row["seasonNumber"], row["episodeNumber"]): row["monitored"] for row in rows}


def _searched_episodes(host: _Host) -> set[tuple[int, int]]:
    runtime = cast(Any, host.client.app).state.runtime
    found: set[tuple[int, int]] = set()
    for target, items in host.searched:
        record = runtime.library.tv_record(target)
        by_key = {episode.item.key: (episode.season, episode.number) for episode in record.episodes}
        found.update(by_key[item] for item in items)
    return found


def _scopes(host: _Host) -> list[set[tuple[int, int]]]:
    """Each scope `start()` was given, in order, as (season, episode) pairs."""

    runtime = cast(Any, host.client.app).state.runtime
    scopes: list[set[tuple[int, int]]] = []
    for target, items in host.searched:
        record = runtime.library.tv_record(target)
        by_key = {episode.item.key: (episode.season, episode.number) for episode in record.episodes}
        scopes.append({by_key[item] for item in items})
    return scopes


def _wait_for_search(host: _Host, count: int) -> None:
    for _ in range(300):
        if len(host.searched) >= count:
            break
        time.sleep(0.01)
    time.sleep(0.05)


def _missing_search(host: _Host, **body: object) -> Mapping[str, Any]:
    job = _ok(
        host.client.post(
            "/sonarr/api/v3/command",
            headers=AUTH,
            json={"name": "MissingEpisodeSearch", **body},
        )
    )
    settled = _settle(host.client, "sonarr", job)
    assert settled["status"] == "completed", settled
    return cast("Mapping[str, Any]", settled["result"])


def _seerr_add_series(
    host: _Host, seasons: list[int], *, search: bool, **extra: object
) -> Mapping[str, Any]:
    """Exactly the body `SonarrAPI.addSeries` POSTs for a title Sonarr lacks."""

    (looked_up,) = _ok(
        host.client.get(f"/sonarr/api/v3/series/lookup?term=tvdb:{SEERR_TVDB}", headers=AUTH)
    )
    assert not looked_up.get("id")
    body: dict[str, object] = {
        "tvdbId": SEERR_TVDB,
        "title": looked_up["title"],
        "qualityProfileId": host.profile_id,
        "languageProfileId": 1,
        "seasons": [
            {"seasonNumber": season["seasonNumber"], "monitored": season["seasonNumber"] in seasons}
            for season in looked_up["seasons"]
        ],
        "tags": [],
        "seasonFolder": True,
        "monitored": True,
        "monitorNewItems": "none",
        "rootFolderPath": str(host.tv_root),
        "seriesType": "standard",
        "addOptions": {"ignoreEpisodesWithFiles": True, "searchForMissingEpisodes": search},
        **extra,
    }
    return cast(
        "Mapping[str, Any]",
        _ok(host.client.post("/sonarr/api/v3/series", headers=AUTH, json=body), 201),
    )


def test_an_add_whose_metadata_source_fails_states_the_reason(host: _Host) -> None:
    """Upstream's add lets the failure through as a 500 ``ErrorModel`` with its text."""

    roots = _ok(host.client.get("/sonarr/api/v3/rootfolder", headers=AUTH))

    def refused(_call: object) -> object:
        raise ActivationError("the source refused")

    host.channel.scripts[("seerr", "lookup")] = refused
    answer = host.client.post(
        "/sonarr/api/v3/series",
        headers=AUTH,
        json={
            "tvdbId": SEERR_TVDB,
            "title": "Seerr Show",
            "qualityProfileId": host.profile_id,
            "rootFolderPath": roots[0]["path"],
        },
    )

    assert answer.status_code == 500
    assert "the source refused" in answer.json()["message"]


def test_a_seerr_season_request_monitors_and_searches_only_that_season(host: _Host) -> None:
    created = _seerr_add_series(host, [1], search=True)
    flags = _episode_flags(host.client, created["id"])
    assert {key for key, monitored in flags.items() if monitored} == {(1, 1), (1, 2)}
    seasons = {season["seasonNumber"]: season["monitored"] for season in created["seasons"]}
    assert seasons == {0: False, 1: True, 2: False, 3: False}
    # `searchForMissingEpisodes` is upstream's MissingEpisodeSearchCommand:
    # monitored, fileless, aired episodes of this series and nothing else.
    for _ in range(200):
        if host.searched:
            break
        time.sleep(0.01)
    assert _searched_episodes(host) == {(1, 1), (1, 2)}


def test_monitor_new_items_is_stored_and_refresh_series_runs_as_a_command(host: _Host) -> None:
    """Sonarr stores `monitorNewItems` on add and PUT; `RefreshSeries` re-reads a series."""

    created = _seerr_add_series(host, [1], search=False)
    url = f"/sonarr/api/v3/series/{created['id']}"
    assert _ok(host.client.get(url, headers=AUTH))["monitorNewItems"] == "none"

    edited = {**_ok(host.client.get(url, headers=AUTH)), "monitorNewItems": "all"}
    _ok(host.client.put(url, headers=AUTH, json=edited), 202)
    assert _ok(host.client.get(url, headers=AUTH))["monitorNewItems"] == "all"
    # A PUT without the field keeps it.
    edited.pop("monitorNewItems")
    _ok(host.client.put(url, headers=AUTH, json=edited), 202)
    assert _ok(host.client.get(url, headers=AUTH))["monitorNewItems"] == "all"
    refused = host.client.put(url, headers=AUTH, json={**edited, "monitorNewItems": "future"})
    assert refused.status_code == 400
    # Sonarr's enum converter is case-blind, and null leaves the value alone.
    _ok(host.client.put(url, headers=AUTH, json={**edited, "monitorNewItems": "None"}), 202)
    assert _ok(host.client.get(url, headers=AUTH))["monitorNewItems"] == "none"
    _ok(host.client.put(url, headers=AUTH, json={**edited, "monitorNewItems": None}), 202)
    assert _ok(host.client.get(url, headers=AUTH))["monitorNewItems"] == "none"
    _ok(host.client.put(url, headers=AUTH, json={**edited, "monitorNewItems": "all"}), 202)

    flags = _episode_flags(host.client, created["id"])
    for body in ({"seriesIds": [created["id"]]}, {"seriesId": created["id"]}, dict[str, object]()):
        job = _ok(
            host.client.post(
                "/sonarr/api/v3/command", headers=AUTH, json={"name": "RefreshSeries", **body}
            )
        )
        assert _settle(host.client, "sonarr", job)["status"] == "completed"
    # The provider lists nothing new, so nothing about the series changed.
    assert _episode_flags(host.client, created["id"]) == flags
    unknown = host.client.post(
        "/sonarr/api/v3/command", headers=AUTH, json={"name": "RefreshSeries", "seriesIds": [999]}
    )
    assert unknown.status_code == 400


def _refresh(host: _Host, surface: str, body: Mapping[str, Any]) -> Mapping[str, Any]:
    job = _ok(host.client.post(f"/{surface}/api/v3/command", headers=AUTH, json=body))
    return _settle(host.client, surface, job)


def test_refresh_series_adds_a_new_season_by_monitor_new_items(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = _seerr_add_series(host, [1], search=False)
    url = f"/sonarr/api/v3/series/{created['id']}"
    listed = _seerr_series()
    season_four = EpisodeMetadata(MetadataIdentifier("tvdb", "9401"), 4, 1, "S4E1", None)
    monkeypatch.setattr(
        sys.modules[__name__],
        "_seerr_series",
        lambda: replace(listed, episodes=(*listed.episodes, season_four)),
    )

    # Added with monitorNewItems none: the new season arrives unmonitored.
    refreshed = _refresh(host, "sonarr", {"name": "RefreshSeries", "seriesIds": [created["id"]]})
    assert refreshed["status"] == "completed"
    assert _episode_flags(host.client, created["id"])[(4, 1)] is False

    # With all, a further new season arrives monitored.
    edited = {**_ok(host.client.get(url, headers=AUTH)), "monitorNewItems": "all"}
    _ok(host.client.put(url, headers=AUTH, json=edited), 202)
    season_five = EpisodeMetadata(MetadataIdentifier("tvdb", "9501"), 5, 1, "S5E1", None)
    monkeypatch.setattr(
        sys.modules[__name__],
        "_seerr_series",
        lambda: replace(listed, episodes=(*listed.episodes, season_four, season_five)),
    )
    _refresh(host, "sonarr", {"name": "RefreshSeries", "seriesIds": [created["id"]]})
    flags = _episode_flags(host.client, created["id"])
    assert (flags[(4, 1)], flags[(5, 1)]) == (False, True)

    # A refresh in which no title could be read fails, as upstream's does.
    def unlisted(call: ScriptedCall) -> None:
        del call

    host.channel.scripts[("*", "lookup")] = unlisted
    failed = _refresh(host, "sonarr", {"name": "RefreshSeries", "seriesIds": [created["id"]]})
    assert failed["status"] == "failed"


def _seerr_movie_body(host: _Host, **extra: object) -> dict[str, object]:
    return {
        "title": "Blade Runner",
        "qualityProfileId": host.profile_id,
        "tmdbId": SEERR_TMDB,
        "year": 1982,
        "rootFolderPath": str(host.movie_root),
        "monitored": True,
        "tags": [],
        **extra,
    }


def test_a_movie_s_minimum_availability_is_stored_answered_and_edited(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Radarr's `minimumAvailability` and `isAvailable` (ADR-0060)."""

    movie = _seerr_movie()
    # In cinemas ten days ago; no home release dated yet.
    monkeypatch.setattr(
        sys.modules[__name__],
        "_seerr_movie",
        lambda: replace(movie, theatrical_release=_TODAY - timedelta(days=10)),
    )
    body = _seerr_movie_body(host, addOptions={"searchForMovie": True})
    created = _ok(host.client.post("/radarr/api/v3/movie", headers=AUTH, json=body), 201)
    url = f"/radarr/api/v3/movie/{created['id']}"

    # Absent on the add, it is the resource's default; the read restates it.
    read = _ok(host.client.get(url, headers=AUTH))
    assert (read["minimumAvailability"], read["isAvailable"]) == ("released", False)
    # The post-add search is not user-invoked, so a movie that is not yet
    # available is not searched (Radarr's `MoviesSearchCommand` filter).
    time.sleep(0.1)
    assert host.searched == []

    edited = _ok(
        host.client.put(url, headers=AUTH, json={**read, "minimumAvailability": "inCinemas"}), 202
    )
    assert (edited["minimumAvailability"], edited["isAvailable"]) == ("inCinemas", True)
    listed = _ok(host.client.get("/radarr/api/v3/movie", headers=AUTH))
    (row,) = [item for item in listed if item["id"] == created["id"]]
    assert (row["minimumAvailability"], row["isAvailable"]) == ("inCinemas", True)

    refused = host.client.put(url, headers=AUTH, json={**read, "minimumAvailability": "soon"})
    assert refused.status_code == 400
    assert refused.json()[0]["propertyName"] == "minimumAvailability"
    assert _ok(host.client.get(url, headers=AUTH))["minimumAvailability"] == "inCinemas"

    # A PUT that leaves it out stores upstream's resource default.
    omitted = {key: value for key, value in read.items() if key != "minimumAvailability"}
    _ok(host.client.put(url, headers=AUTH, json=omitted), 202)
    assert _ok(host.client.get(url, headers=AUTH))["minimumAvailability"] == "released"


def test_a_series_type_is_stored_answered_and_edited(host: _Host) -> None:
    """Sonarr's `seriesType`, which Seerr sends as `anime` for a series it takes for one."""

    created = _seerr_add_series(host, [1], search=False, seriesType="anime")
    url = f"/sonarr/api/v3/series/{created['id']}"
    read = _ok(host.client.get(url, headers=AUTH))
    assert (created["seriesType"], read["seriesType"]) == ("anime", "anime")

    edited = _ok(host.client.put(url, headers=AUTH, json={**read, "seriesType": "Daily"}), 202)
    assert edited["seriesType"] == "daily"

    # Upstream's enum converter reads the number as well.
    numbered = _ok(host.client.put(url, headers=AUTH, json={**read, "seriesType": 2}), 202)
    assert numbered["seriesType"] == "anime"
    _ok(host.client.put(url, headers=AUTH, json=edited), 202)

    refused = host.client.put(url, headers=AUTH, json={**read, "seriesType": "cartoon"})
    assert refused.status_code == 400
    assert refused.json()[0]["propertyName"] == "seriesType"
    assert _ok(host.client.get(url, headers=AUTH))["seriesType"] == "daily"

    # A PUT that leaves it out stores upstream's resource default.
    omitted = {key: value for key, value in read.items() if key != "seriesType"}
    _ok(host.client.put(url, headers=AUTH, json=omitted), 202)
    assert _ok(host.client.get(url, headers=AUTH))["seriesType"] == "standard"


def test_an_add_that_states_a_series_type_is_not_numbered_by_its_metadata(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Upstream detects no anime: what the client sends, or `standard`, is stored."""

    show = replace(_seerr_series(), genres=("Anime",))
    monkeypatch.setattr(sys.modules[__name__], "_seerr_series", lambda *_args: show)

    assert _seerr_add_series(host, [1], search=False)["seriesType"] == "standard"


@pytest.mark.parametrize("stage", ("announced", "inCinemas", "tba"))
def test_a_movie_available_on_add_is_searched(
    host: _Host, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    movie = _seerr_movie()
    monkeypatch.setattr(
        sys.modules[__name__],
        "_seerr_movie",
        lambda: replace(movie, theatrical_release=_TODAY - timedelta(days=10)),
    )
    body = _seerr_movie_body(host, minimumAvailability=stage, addOptions={"searchForMovie": True})

    created = _ok(host.client.post("/radarr/api/v3/movie", headers=AUTH, json=body), 201)

    _wait_for_search(host, 1)
    assert [target.owner for target, _items in host.searched] == ["movie"]
    # Radarr's TBA gates exactly as announced, and is stored as that.
    assert created["minimumAvailability"] == ("announced" if stage == "tba" else stage)
    assert created["isAvailable"] is True


def test_refresh_movie_reads_the_movie_again(host: _Host, monkeypatch: pytest.MonkeyPatch) -> None:
    body: dict[str, object] = {
        "title": _seerr_movie().title,
        "qualityProfileId": host.profile_id,
        "tmdbId": SEERR_TMDB,
        "year": 1982,
        "rootFolderPath": str(host.movie_root),
        "monitored": True,
        "tags": [],
        "addOptions": {"searchForMovie": False},
    }
    created = _ok(host.client.post("/radarr/api/v3/movie", headers=AUTH, json=body), 201)
    movie = _seerr_movie()
    monkeypatch.setattr(
        sys.modules[__name__], "_seerr_movie", lambda: replace(movie, title="Retitled")
    )

    for command in ({"movieIds": [created["id"]]}, dict[str, object]()):
        refreshed = _refresh(host, "radarr", {"name": "RefreshMovie", **command})
        assert refreshed["status"] == "completed"
    url = f"/radarr/api/v3/movie/{created['id']}"
    assert _ok(host.client.get(url, headers=AUTH))["title"] == "Retitled"
    unknown = host.client.post(
        "/radarr/api/v3/command", headers=AUTH, json={"name": "RefreshMovie", "movieIds": [999]}
    )
    assert unknown.status_code == 400


def test_add_options_monitor_overrides_the_season_flags_like_upstream(host: _Host) -> None:
    (looked_up,) = _ok(
        host.client.get(f"/sonarr/api/v3/series/lookup?term=tvdb:{SEERR_TVDB}", headers=AUTH)
    )
    body = {
        "tvdbId": SEERR_TVDB,
        "title": looked_up["title"],
        "qualityProfileId": host.profile_id,
        "rootFolderPath": str(host.tv_root),
        "monitored": True,
        "seasons": [{"seasonNumber": n, "monitored": True} for n in (0, 1, 2, 3)],
        "addOptions": {"monitor": "lastSeason", "searchForMissingEpisodes": False},
    }
    created = _ok(host.client.post("/sonarr/api/v3/series", headers=AUTH, json=body), 201)
    flags = _episode_flags(host.client, created["id"])
    assert {key for key, monitored in flags.items() if monitored} == {(3, 1), (3, 2), (3, 3)}
    assert host.searched == []

    rejected = host.client.post(
        "/sonarr/api/v3/series",
        headers=AUTH,
        json={**body, "addOptions": {"monitor": "everything"}},
    )
    assert rejected.status_code == 400


def test_lookup_projects_the_library_series_and_put_without_an_id_updates_it(
    host: _Host,
) -> None:
    created = _seerr_add_series(host, [1], search=False)
    (looked_up,) = _ok(
        host.client.get(f"/sonarr/api/v3/series/lookup?term=tvdb:{SEERR_TVDB}", headers=AUTH)
    )
    # SkyHookProxy.SearchForNewSeries returns `FindByTvdbId` when the series is
    # in the library, so the lookup carries its id, path and season flags.
    assert looked_up["id"] == created["id"]
    assert looked_up["path"] == created["path"]
    assert looked_up["monitored"] is True
    seasons = {season["seasonNumber"]: season["monitored"] for season in looked_up["seasons"]}
    assert seasons == {0: False, 1: True, 2: False, 3: False}
    assert all("statistics" in season for season in looked_up["seasons"])

    # Seerr's re-request for season 2: `buildSeasonList` flips the requested
    # season on and PUTs the lookup answer back to `/series` with no path id.
    looked_up["seasons"] = [
        {**season, "monitored": season["monitored"] or season["seasonNumber"] == 2}
        for season in looked_up["seasons"]
    ]
    updated = _ok(host.client.put("/sonarr/api/v3/series", headers=AUTH, json=looked_up), 202)
    assert updated["id"] == created["id"]
    flags = _episode_flags(host.client, created["id"])
    assert {key for key, monitored in flags.items() if monitored} == {
        (1, 1),
        (1, 2),
        (2, 1),
        (2, 2),
    }

    # Unmonitoring a season unmonitors its episodes (SetEpisodeMonitoredBySeason).
    looked_up["seasons"] = [
        {**season, "monitored": season["seasonNumber"] == 2} for season in looked_up["seasons"]
    ]
    _ok(
        host.client.put(f"/sonarr/api/v3/series/{created['id']}", headers=AUTH, json=looked_up), 202
    )
    flags = _episode_flags(host.client, created["id"])
    assert {key for key, monitored in flags.items() if monitored} == {(2, 1), (2, 2)}

    # No id anywhere: upstream's PutValidator (`RuleFor(r => r.Id).ValidId()`).
    unaddressed = host.client.put(
        "/sonarr/api/v3/series", headers=AUTH, json={**looked_up, "id": 0}
    )
    assert unaddressed.status_code == 400
    (failure,) = unaddressed.json()
    assert failure["propertyName"] == "Id"
    assert failure["errorMessage"] == "'Id' must be greater than '0'."
    unknown = host.client.put("/sonarr/api/v3/series", headers=AUTH, json={**looked_up, "id": 999})
    assert unknown.status_code == 404
    negative = host.client.put("/sonarr/api/v3/series", headers=AUTH, json={**looked_up, "id": -5})
    assert negative.status_code == 400
    assert negative.json()[0]["propertyName"] == "Id"


def test_a_seerr_movie_rerequest_takes_the_put_path_not_a_duplicate_post(host: _Host) -> None:
    (fresh,) = _ok(
        host.client.get(f"/radarr/api/v3/movie/lookup?term=tmdb:{SEERR_TMDB}", headers=AUTH)
    )
    assert not fresh.get("id")
    body: dict[str, object] = {
        "title": fresh["title"],
        "qualityProfileId": host.profile_id,
        "tmdbId": SEERR_TMDB,
        "year": 1982,
        "rootFolderPath": str(host.movie_root),
        "monitored": False,
        "tags": [],
        "addOptions": {"searchForMovie": False},
    }
    created = _ok(host.client.post("/radarr/api/v3/movie", headers=AUTH, json=body), 201)

    (existing,) = _ok(
        host.client.get(f"/radarr/api/v3/movie/lookup?term=tmdb:{SEERR_TMDB}", headers=AUTH)
    )
    assert existing["id"] == created["id"]
    assert existing["monitored"] is False
    assert existing["hasFile"] is False
    assert existing["path"] == created["path"]

    # RadarrAPI.addMovie: `movie.id && !movie.monitored` → PUT /movie.
    updated = _ok(
        host.client.put(
            "/radarr/api/v3/movie",
            headers=AUTH,
            json={**existing, "monitored": True, "addOptions": {"searchForMovie": False}},
        ),
        202,
    )
    assert updated["id"] == created["id"]
    assert updated["monitored"] is True

    # A duplicate POST is still refused in upstream's validation shape.
    duplicate = host.client.post("/radarr/api/v3/movie", headers=AUTH, json=body)
    assert duplicate.status_code == 400, duplicate.text
    (failure,) = duplicate.json()
    assert failure["propertyName"] == "TmdbId"
    assert failure["errorMessage"] == "This movie has already been added"


def test_refresh_monitored_downloads_is_an_accepted_command(host: _Host) -> None:
    # Seerr's download tracker posts this before every GET /queue and gives up
    # on the queue when it is refused.
    for surface in ("radarr", "sonarr"):
        job = _ok(
            host.client.post(
                f"/{surface}/api/v3/command",
                headers=AUTH,
                json={"name": "RefreshMonitoredDownloads"},
            )
        )
        assert job["name"] == "RefreshMonitoredDownloads"
        assert _settle(host.client, surface, job)["status"] == "completed"


def test_missing_episode_search_searches_monitored_missing_aired_episodes(host: _Host) -> None:
    created = _seerr_add_series(host, [3], search=False)
    assert host.searched == []
    job = _ok(
        host.client.post(
            "/sonarr/api/v3/command",
            headers=AUTH,
            json={"name": "MissingEpisodeSearch", "seriesId": created["id"]},
        )
    )
    assert job["name"] == "MissingEpisodeSearch"
    assert _settle(host.client, "sonarr", job)["status"] == "completed"
    # The unaired S3E3 is monitored but has not aired, so upstream skips it.
    assert _searched_episodes(host) == {(3, 1), (3, 2)}


# --- Search scopes: Sonarr's EpisodeSearchService.SearchForBulkEpisodes ------
#
# Upstream groups the wanted episodes by series and season and runs a season
# search for a group of several, an episode search for a group of one; its
# season search takes any release touching a requested episode, a pack
# included. A Solarr acquisition grabs one release, so the episodes
# its grab did not cover fall back to one scope each.


def test_a_multi_season_request_searches_each_season_as_its_own_scope(host: _Host) -> None:
    _seerr_add_series(host, [1, 2], search=True)
    _wait_for_search(host, 2)
    assert _scopes(host) == [{(1, 1), (1, 2)}, {(2, 1), (2, 2)}]


def test_a_partial_season_is_still_a_season_search(host: _Host) -> None:
    # S3E3 has not aired, so it is not wanted; the two aired episodes are
    # still a group of several, as upstream groups them.
    _seerr_add_series(host, [3], search=True)
    _wait_for_search(host, 1)
    assert _scopes(host) == [{(3, 1), (3, 2)}]


def test_episodes_a_season_grab_did_not_cover_are_searched_alone(host: _Host) -> None:
    host.grabs[frozenset({(1, 1), (1, 2)})] = frozenset({(1, 1)})
    created = _seerr_add_series(host, [1], search=False)
    _missing_search(host, seriesId=created["id"])
    assert _scopes(host) == [{(1, 1), (1, 2)}, {(1, 2)}]


def test_a_season_scope_that_grabs_nothing_falls_back_to_episodes(host: _Host) -> None:
    host.ungrabbed.add(2)
    _seerr_add_series(host, [1], search=True)
    _wait_for_search(host, 3)
    assert _scopes(host) == [{(1, 1), (1, 2)}, {(1, 1)}, {(1, 2)}]


def test_missing_search_skips_episodes_with_a_live_acquisition(host: _Host) -> None:
    created = _seerr_add_series(host, [1], search=False)
    runtime = cast(Any, host.client.app).state.runtime
    record = next(
        record for record in runtime.library.tv_records("tv") if record.tvdb_id == SEERR_TVDB
    )
    first = next(
        episode for episode in record.episodes if (episode.season, episode.number) == (1, 1)
    )
    host.live.append(SimpleNamespace(target=record.target, item_keys=(first.item.key,)))
    _missing_search(host, seriesId=created["id"])
    assert _scopes(host) == [{(1, 2)}]


def test_missing_search_honors_monitored_false(host: _Host) -> None:
    # `MissingEpisodeSearchCommand.Monitored` selects `e.Monitored == monitored`.
    created = _seerr_add_series(host, [1], search=False)
    _missing_search(host, seriesId=created["id"], monitored=False)
    assert _scopes(host) == [{(0, 1)}, {(2, 1), (2, 2)}, {(3, 1), (3, 2)}]


def test_a_post_for_a_title_held_under_another_key_is_already_added(host: _Host) -> None:
    # Imported targets keep their upstream slug keys, so the duplicate check
    # has to be by external id, as upstream's Movie/SeriesExistsValidator is.
    for path, body in (
        (
            "/api/v1/movies",
            {
                "key": "blade-runner",
                "title": "Blade Runner",
                "year": 1982,
                "tmdb_id": SEERR_TMDB,
                "details": {
                    "path": str(host.movie_root / "Blade Runner"),
                    "root_folder": str(host.movie_root),
                },
                "editions": [{"key": "theatrical", "is_default": True}],
            },
        ),
        (
            "/api/v1/series",
            {
                "key": "seerr-show",
                "title": "Seerr Show",
                "tvdb_id": SEERR_TVDB,
                "details": {
                    "path": str(host.tv_root / "Seerr Show"),
                    "root_folder": str(host.tv_root),
                },
                "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
            },
        ),
    ):
        assert host.client.post(path, headers=AUTH, json=body).status_code == 200
    common = {"qualityProfileId": host.profile_id, "monitored": True}
    for path, extra, field, message in (
        (
            "/radarr/api/v3/movie",
            {"tmdbId": SEERR_TMDB, "title": "Blade Runner", "rootFolderPath": str(host.movie_root)},
            "TmdbId",
            "This movie has already been added",
        ),
        (
            "/sonarr/api/v3/series",
            {"tvdbId": SEERR_TVDB, "title": "Seerr Show", "rootFolderPath": str(host.tv_root)},
            "TvdbId",
            "This series has already been added",
        ),
    ):
        answer = host.client.post(path, headers=AUTH, json={**common, **extra})
        assert answer.status_code == 400, answer.text
        (failure,) = answer.json()
        assert (failure["propertyName"], failure["errorMessage"]) == (field, message)


def test_a_key_collision_with_a_different_title_is_not_called_already_added(host: _Host) -> None:
    from solarr.library.writes import target_key_from_external_ids

    taken = host.client.post(
        "/api/v1/movies",
        headers=AUTH,
        json={
            "key": target_key_from_external_ids(_seerr_movie()),
            "title": "Some Other Film",
            "year": 1990,
            "tmdb_id": 4242,
            "details": {
                "path": str(host.movie_root / "Other Film"),
                "root_folder": str(host.movie_root),
            },
            "editions": [{"key": "theatrical", "is_default": True}],
        },
    )
    assert taken.status_code == 200, taken.text
    answer = host.client.post(
        "/radarr/api/v3/movie",
        headers=AUTH,
        json={
            "tmdbId": SEERR_TMDB,
            "title": "Blade Runner",
            "qualityProfileId": host.profile_id,
            "rootFolderPath": str(host.movie_root),
        },
    )
    assert answer.status_code == 400
    (failure,) = answer.json()
    assert failure["errorMessage"] != "This movie has already been added"


def test_refresh_monitored_downloads_reuses_one_command(host: _Host) -> None:
    # Seerr fires this every minute per server and ignores the answer;
    # upstream's CommandQueueManager answers a duplicate with the existing
    # command rather than queueing another.
    runtime = cast(Any, host.client.app).state.runtime
    first = _ok(
        host.client.post(
            "/radarr/api/v3/command", headers=AUTH, json={"name": "RefreshMonitoredDownloads"}
        )
    )
    _settle(host.client, "radarr", first)
    rows = len(runtime.jobs.list())
    for surface in ("radarr", "sonarr", "radarr"):
        again = _ok(
            host.client.post(
                f"/{surface}/api/v3/command",
                headers=AUTH,
                json={"name": "RefreshMonitoredDownloads"},
            )
        )
        assert again["id"] == first["id"]
        assert again["name"] == "RefreshMonitoredDownloads"
    assert len(runtime.jobs.list()) == rows
    assert _settle(host.client, "sonarr", first)["status"] == "completed"


# --- Bulk search robustness --------------------------------------------------


def test_one_failing_group_does_not_abort_the_rest_of_the_search(host: _Host) -> None:
    # Upstream wraps each group's search in try/catch, logs, and continues.
    # A pack that raised may still have dispatched, so it gets no episode
    # fallback (no double grab).
    created = _seerr_add_series(host, [1, 2], search=False)
    host.outcomes[frozenset({(1, 1), (1, 2)})] = RuntimeError("download dispatch status is unknown")
    result = _missing_search(host, seriesId=created["id"])
    assert _scopes(host) == [{(1, 1), (1, 2)}, {(2, 1), (2, 2)}]
    assert result["acquisitionIds"] == ["acq-2"]
    assert [error["message"] for error in result["errors"]] == [
        "download dispatch status is unknown"
    ]


def test_one_failing_episode_does_not_stop_its_siblings(host: _Host) -> None:
    host.ungrabbed.add(2)
    created = _seerr_add_series(host, [3], search=False)
    host.outcomes[frozenset({(3, 1)})] = LookupError("search items are busy")
    result = _missing_search(host, seriesId=created["id"])
    assert _scopes(host) == [{(3, 1), (3, 2)}, {(3, 1)}, {(3, 2)}]
    assert result["acquisitionIds"] == ["acq-1", "acq-3"]
    assert len(result["errors"]) == 1


@pytest.mark.parametrize(
    "failure", [SearchFailure.INDEXERS_UNAVAILABLE, SearchFailure.NO_ELIGIBLE_INDEXERS]
)
def test_no_episode_fan_out_when_no_indexer_answered(host: _Host, failure: SearchFailure) -> None:
    created = _seerr_add_series(host, [1, 2], search=False)
    host.outcomes[frozenset({(1, 1), (1, 2)})] = failure
    result = _missing_search(host, seriesId=created["id"])
    # Nothing answered, so neither the S1 episodes nor S2 are worth asking now;
    # they stay monitored and missing for the next search.
    assert _scopes(host) == [{(1, 1), (1, 2)}]
    assert len(result["deferred"]) == 4


def test_searches_per_job_are_capped_and_the_rest_deferred(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    import solarr.compat.writes as compat_writes

    monkeypatch.setattr(compat_writes, "MAX_SEARCHES_PER_JOB", 3)
    host.ungrabbed.add(2)
    created = _seerr_add_series(host, [1, 2, 3], search=False)
    result = _missing_search(host, seriesId=created["id"])
    assert _scopes(host) == [{(1, 1), (1, 2)}, {(1, 1)}, {(1, 2)}]
    assert len(result["deferred"]) == 4


def test_a_failed_shared_refresh_command_is_replaced(host: _Host) -> None:
    runtime = cast(Any, host.client.app).state.runtime
    first = _ok(
        host.client.post(
            "/radarr/api/v3/command", headers=AUTH, json={"name": "RefreshMonitoredDownloads"}
        )
    )
    settled = _settle(host.client, "radarr", first)
    assert settled["status"] == "completed"
    stored = runtime.jobs.get(first["id"])
    # A restart interrupts a running job into FAILED; stand that in directly.
    runtime.jobs._store.update(replace(stored, state=JobState.FAILED))
    again = _ok(
        host.client.post(
            "/radarr/api/v3/command", headers=AUTH, json={"name": "RefreshMonitoredDownloads"}
        )
    )
    assert again["id"] != first["id"]
    assert _settle(host.client, "radarr", again)["status"] == "completed"


def test_series_search_searches_only_the_monitored_episodes(host: _Host) -> None:
    """Sonarr's ``SeriesSearch`` skips unmonitored seasons and episodes.

    ``SeriesSearchService.Execute`` runs ``SeasonSearch(monitoredOnly: true)``
    for each monitored season only. A series monitored for its last season
    alone (Batman: TAS with only season 4 wanted) searched every episode.
    """

    created = _seerr_add_series(host, [3], search=False)
    flags = _episode_flags(host.client, created["id"])
    wanted = {key for key, monitored in flags.items() if monitored}
    assert wanted and {season for season, _ in wanted} == {3}
    job = _ok(
        host.client.post(
            "/sonarr/api/v3/command",
            headers=AUTH,
            json={"name": "SeriesSearch", "seriesId": created["id"]},
        )
    )
    settled = _settle(host.client, "sonarr", job)
    assert settled["status"] == "completed"
    assert _scopes(host) == [wanted]
    assert settled["result"] == {"acquisitionId": "acq-1"}


def test_series_search_of_an_unmonitored_series_searches_nothing(host: _Host) -> None:
    # `MonitoredEpisodeSpecification` refuses every release of an unmonitored
    # series under a `monitoredOnly` season search, whoever started it.
    created = _seerr_add_series(host, [1], search=False)
    _ok(
        host.client.put(
            f"/sonarr/api/v3/series/{created['id']}",
            headers=AUTH,
            json={**created, "monitored": False},
        ),
        202,
    )
    job = _ok(
        host.client.post(
            "/sonarr/api/v3/command",
            headers=AUTH,
            json={"name": "SeriesSearch", "seriesId": created["id"]},
        )
    )
    settled = _settle(host.client, "sonarr", job)
    assert settled["status"] == "completed"
    assert host.searched == []
    assert settled["result"] == {"acquisitionIds": []}


def test_a_multi_series_search_answers_a_list_of_what_it_started(host: _Host) -> None:
    # One series asked for answers its one acquisition; more than one always
    # answers a list, even when an unmonitored series in it started nothing.
    created = _seerr_add_series(host, [3], search=False)
    (other,) = _ok(host.client.get("/sonarr/api/v3/series?tvdbId=1", headers=AUTH))
    _ok(
        host.client.put(
            f"/sonarr/api/v3/series/{other['id']}",
            headers=AUTH,
            json={**other, "monitored": False},
        ),
        202,
    )
    job = _ok(
        host.client.post(
            "/sonarr/api/v3/command",
            headers=AUTH,
            json={"name": "SeriesSearch", "seriesIds": [created["id"], other["id"]]},
        )
    )
    settled = _settle(host.client, "sonarr", job)
    assert settled["status"] == "completed"
    assert settled["result"] == {"acquisitionIds": ["acq-1"]}
    assert len(host.searched) == 1


def test_an_external_id_list_skips_a_title_removed_while_it_was_read(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `?tvdbId=`/`?tmdbId=` read the matching keys, then each record; a title
    # deleted in between is not listed rather than failing the whole answer.
    # A race (docs/development.md#test-seams): no parameter reaches that window, so
    # the public key read answers as it would just before the delete.
    keys_by_tvdb = LibraryStore.tv_keys_by_tvdb
    keys_by_tmdb = LibraryStore.movie_keys_by_tmdb

    def tv_keys(store: LibraryStore, owner: str, tvdb_id: int) -> tuple[str, ...]:
        return (*keys_by_tvdb(store, owner, tvdb_id), "removed")

    def movie_keys(store: LibraryStore, owner: str, tmdb_id: int) -> tuple[str, ...]:
        return (*keys_by_tmdb(store, owner, tmdb_id), "removed")

    monkeypatch.setattr(LibraryStore, "tv_keys_by_tvdb", tv_keys)
    monkeypatch.setattr(LibraryStore, "movie_keys_by_tmdb", movie_keys)
    (series,) = _ok(host.client.get("/sonarr/api/v3/series?tvdbId=1", headers=AUTH))
    (movie,) = _ok(host.client.get("/radarr/api/v3/movie?tmdbId=1", headers=AUTH))
    assert (series["title"], movie["title"]) == ("Other Show", "Other Movie")


def test_single_title_reads_and_writes_cost_the_same_whatever_the_library_holds(
    host: _Host, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One title's compat reads and write answers read that title alone.

    A single movie or series, a series' episodes, one episode, and the bodies
    POST and PUT answer were built by listing the whole library and picking
    one row, so each cost as much as the full list and Seerr's 10 s timeout
    failed requests Solarr had completed. Counting statements keeps the claim
    exact: ten times the unrelated titles must cost the same reads. Each body
    must still be the list's row for the same title.
    """

    runtime = cast(Any, host.client.app).state.runtime
    # Count these requests only, without the watchdog's expiry queries or the
    # download monitor's reconcile passes landing inside a window.
    runtime.search_operations.shutdown()
    runtime.acquisition_monitor.shutdown()
    monkeypatch.setattr(
        sys.modules[__name__],
        "_EXTRA_RESULTS",
        tuple(
            result
            for index in (1, 2)
            for result in (
                _seerr_series(SEERR_TVDB + index, f"Seerr Show {index}"),
                _seerr_movie(SEERR_TMDB + index, f"Blade Runner {index}"),
            )
        ),
    )
    database = str(tmp_path / "library.db")
    statements: list[str] = []

    def record(*args: Any) -> None:
        # The listener is process-wide: count only this host's database.
        if args[0].engine.url.database == database:
            statements.append(str(args[2]))

    def grow(start: int, stop: int) -> None:
        for index in range(start, stop):
            for path, body in (
                (
                    "/api/v1/series",
                    {
                        "key": f"series-{index}",
                        "title": f"Series {index}",
                        "tvdb_id": 10_000 + index,
                        "details": {"path": str(host.tv_root / f"Series {index}")},
                        "episodes": [
                            {"key": f"s01e{number:02d}", "season": 1, "number": number}
                            for number in range(1, 5)
                        ],
                    },
                ),
                (
                    "/api/v1/movies",
                    {
                        "key": f"movie-{index}",
                        "title": f"Movie {index}",
                        "year": 2000,
                        "tmdb_id": 10_000 + index,
                        "details": {"path": str(host.movie_root / f"Movie {index}")},
                        "editions": [{"key": "default", "is_default": True}],
                    },
                ),
            ):
                _ok(host.client.post(path, headers=AUTH, json=body))

    def refuse(*_: object) -> NoReturn:
        raise AssertionError("one title read the whole library")

    def counted(method: str, url: str, status: int, body: object = None) -> tuple[Any, int]:
        # Loading every record is a fixed number of statements however large
        # the library is, so the statement count alone would not see it. The
        # patch is class-wide, so it relies on the background tasks stopped
        # above: nothing else may load the library while it is in place.
        with monkeypatch.context() as scoped:
            scoped.setattr(LibraryStore, "tv_records", refuse)
            scoped.setattr(LibraryStore, "movie_records", refuse)
            event.listen(Engine, "before_cursor_execute", record)
            try:
                statements.clear()
                answer = _ok(host.client.request(method, url, headers=AUTH, json=body), status)
                return answer, len(statements)
            finally:
                event.remove(Engine, "before_cursor_execute", record)

    def cost(index: int) -> dict[str, int]:
        movie, add_movie = counted(
            "POST",
            "/radarr/api/v3/movie",
            201,
            {
                "title": f"Blade Runner {index}",
                "qualityProfileId": host.profile_id,
                "tmdbId": SEERR_TMDB + index,
                "year": 1982,
                "rootFolderPath": str(host.movie_root),
                "monitored": True,
                "tags": [],
                "addOptions": {"searchForMovie": False},
            },
        )
        series, add_series = counted(
            "POST",
            "/sonarr/api/v3/series",
            201,
            {
                "tvdbId": SEERR_TVDB + index,
                "title": f"Seerr Show {index}",
                "qualityProfileId": host.profile_id,
                "languageProfileId": 1,
                "seasons": [{"seasonNumber": 1, "monitored": True}],
                "tags": [],
                "monitored": True,
                "rootFolderPath": str(host.tv_root),
                "addOptions": {"searchForMissingEpisodes": False},
            },
        )
        got_movie, get_movie = counted("GET", f"/radarr/api/v3/movie/{movie['id']}", 200)
        got_series, get_series = counted("GET", f"/sonarr/api/v3/series/{series['id']}", 200)
        episodes, list_episodes = counted(
            "GET", f"/sonarr/api/v3/episode?seriesId={series['id']}", 200
        )
        episode, get_episode = counted("GET", f"/sonarr/api/v3/episode/{episodes[-1]['id']}", 200)
        put_movie_body, put_movie = counted(
            "PUT", f"/radarr/api/v3/movie/{movie['id']}", 202, got_movie
        )
        put_series_body, put_series = counted(
            "PUT", f"/sonarr/api/v3/series/{series['id']}", 202, got_series
        )

        # The bodies are the list's rows for the same titles.
        (listed_movie,) = _ok(
            host.client.get(f"/radarr/api/v3/movie?tmdbId={SEERR_TMDB + index}", headers=AUTH)
        )
        (listed_series,) = _ok(
            host.client.get(f"/sonarr/api/v3/series?tvdbId={SEERR_TVDB + index}", headers=AUTH)
        )
        assert listed_movie == next(
            row
            for row in _ok(host.client.get("/radarr/api/v3/movie", headers=AUTH))
            if row["id"] == movie["id"]
        )
        assert listed_series == next(
            row
            for row in _ok(host.client.get("/sonarr/api/v3/series", headers=AUTH))
            if row["id"] == series["id"]
        )
        assert got_movie == put_movie_body == listed_movie
        assert got_series == put_series_body == listed_series
        assert movie == {**listed_movie, "addOptions": {"searchForMovie": False}}
        assert series == {**listed_series, "addOptions": {"searchForMissingEpisodes": False}}
        assert episode == episodes[-1]
        return {
            "POST movie": add_movie,
            "POST series": add_series,
            "GET movie/{id}": get_movie,
            "GET series/{id}": get_series,
            "GET episode?seriesId": list_episodes,
            "GET episode/{id}": get_episode,
            "PUT movie/{id}": put_movie,
            "PUT series/{id}": put_series,
        }

    grow(0, 3)
    small = cost(1)
    grow(3, 30)
    large = cost(2)
    assert large == small


def test_the_library_lists_cost_the_same_whatever_the_library_holds(
    host: _Host, tmp_path: Path
) -> None:
    """The compat movie and series lists read each kind of fact once.

    Both lists read every title's compat ids, details, item flags, files,
    effective profile, tags and metadata one title at a time: thousands of
    statements and seconds per request on a real library. Ten times the
    titles, items and files must now cost the same statements, and every
    listed row must still be the body the single-title read (which loads that
    title alone) answers for the same id.
    """

    runtime = cast(Any, host.client.app).state.runtime
    runtime.search_operations.shutdown()
    runtime.acquisition_monitor.shutdown()
    tag = runtime.tags.add("kids")
    database = str(tmp_path / "library.db")
    statements: list[str] = []

    def record(*args: Any) -> None:
        if args[0].engine.url.database == database:
            statements.append(str(args[2]))

    def grow(start: int, stop: int) -> None:
        for index in range(start, stop):
            series = LibraryTarget("tv", f"series-{index}")
            movie = LibraryTarget("movie", f"movie-{index}")
            _ok(
                host.client.post(
                    "/api/v1/series",
                    headers=AUTH,
                    json={
                        "key": series.key,
                        "title": f"Series {index}",
                        "tvdb_id": 10_000 + index,
                        "details": {
                            "path": str(host.tv_root / f"Series {index}"),
                            "root_folder": str(host.tv_root),
                        },
                        "episodes": [
                            {"key": f"s01e{number:02d}", "season": 1, "number": number}
                            for number in range(1, 5)
                        ],
                    },
                )
            )
            _ok(
                host.client.post(
                    "/api/v1/movies",
                    headers=AUTH,
                    json={
                        "key": movie.key,
                        "title": f"Movie {index}",
                        "year": 2000,
                        "tmdb_id": 10_000 + index,
                        "details": {
                            "path": str(host.movie_root / f"Movie {index}"),
                            "root_folder": str(host.movie_root),
                        },
                        "editions": [{"key": "default", "is_default": True}],
                    },
                )
            )
            for target, item, root, metadata in (
                (series, "s01e01", host.tv_root, _seerr_series(10_000 + index, series.key)),
                (movie, "default", host.movie_root, _seerr_movie(10_000 + index, movie.key)),
            ):
                runtime.profiles.assign(target, "hd")
                runtime.tags.replace(target, [tag.id])
                runtime.details.monitor_item(target, item, monitored=False)
                runtime.item_files.record(
                    ItemFile(
                        None,
                        target,
                        item,
                        str(root / target.key / f"{item}.mkv"),
                        "bluray-1080p",
                        Revision(),
                        size=1_000,
                        release_title=f"{target.key}.1080p.BluRay.x264-GRP",
                    )
                )
                runtime.target_metadata.record(
                    StoredTargetMetadata(
                        target, metadata, "seerr", datetime(2026, 8, 25, tzinfo=UTC)
                    )
                )

    def counted(url: str) -> tuple[list[dict[str, Any]], int]:
        event.listen(Engine, "before_cursor_execute", record)
        try:
            statements.clear()
            rows = _ok(host.client.get(url, headers=AUTH))
            return rows, len(statements)
        finally:
            event.remove(Engine, "before_cursor_execute", record)

    def cost() -> tuple[int, int]:
        movies, movie_cost = counted("/radarr/api/v3/movie")
        series, series_cost = counted("/sonarr/api/v3/series")
        for path, rows in (("radarr/api/v3/movie", movies), ("sonarr/api/v3/series", series)):
            for row in rows:
                assert row == _ok(host.client.get(f"/{path}/{row['id']}", headers=AUTH))
        # Every kind of fact reached the rows.
        listed = next(row for row in series if row["tvdbId"] == 10_000)
        assert listed["tags"] and listed["rootFolderPath"] == str(host.tv_root)
        assert listed["qualityProfileId"] == host.profile_id
        assert listed["statistics"]["episodeFileCount"] == 1
        filed = next(row for row in movies if row["tmdbId"] == 10_000)
        assert filed["hasFile"] and filed["movieFile"]["relativePath"] == "default.mkv"
        return movie_cost, series_cost

    # The held whole-library reads are a whole read first and a read of the
    # changed targets after a write (ADR-0079); warmed, both counts pay for
    # what each list asks of the store itself.
    grow(0, 3)
    warm_held_reads(runtime)
    small = cost()
    grow(3, 30)
    warm_held_reads(runtime)
    large = cost()
    assert large == small


def test_held_title_lookups_answer_from_stored_metadata_without_asking_the_source(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Disable the 5-minute in-memory answer cache so this test proves held-title
    # lookups answer from target_metadata rather than from _Answers.
    monkeypatch.setattr("solarr.plugins.metadata.ANSWER_LIFETIME", 0.0)
    runtime = cast(Any, host.client.app).state.runtime
    asked: list[MetadataLookup] = []

    def count_lookup(call: ScriptedCall) -> object:
        asked.append(cast(MetadataLookup, call.arguments[0]))
        return call.proceed()

    host.channel.scripts[("seerr", "lookup")] = count_lookup

    # Positive control: unheld movie and series lookups hit the metadata provider.
    assert _ok(host.client.get(f"/radarr/api/v3/movie/lookup?term=tmdb:{SEERR_TMDB}", headers=AUTH))
    assert _ok(
        host.client.get(f"/sonarr/api/v3/series/lookup?term=tvdb:{SEERR_TVDB}", headers=AUTH)
    )
    assert len(asked) == 2

    # Add both titles so the library holds them with stored target_metadata.
    movie_added = _ok(
        host.client.post(
            "/radarr/api/v3/movie",
            headers=AUTH,
            json={
                "tmdbId": SEERR_TMDB,
                "title": "Seerr Film",
                "qualityProfileId": host.profile_id,
                "rootFolderPath": str(host.movie_root),
                "monitored": True,
            },
        ),
        201,
    )
    series_added = _ok(
        host.client.post(
            "/sonarr/api/v3/series",
            headers=AUTH,
            json={
                "tvdbId": SEERR_TVDB,
                "title": "Seerr Show",
                "qualityProfileId": host.profile_id,
                "rootFolderPath": str(host.tv_root),
                "monitored": True,
                "seasons": [{"seasonNumber": 1, "monitored": True}],
            },
        ),
        201,
    )
    asked.clear()

    # Held lookups answer from target_metadata with zero provider calls.
    held_movie = _ok(
        host.client.get(f"/radarr/api/v3/movie/lookup?term=tmdb:{SEERR_TMDB}", headers=AUTH)
    )[0]
    held_series = _ok(
        host.client.get(f"/sonarr/api/v3/series/lookup?term=tvdb:{SEERR_TVDB}", headers=AUTH)
    )[0]
    assert held_movie["id"] == movie_added["id"]
    assert held_movie["tmdbId"] == SEERR_TMDB
    assert held_movie["monitored"] is True
    assert held_series["id"] == series_added["id"]
    assert held_series["tvdbId"] == SEERR_TVDB
    assert held_series["monitored"] is True
    assert asked == []

    # Even if stored target_metadata lacks the original tmdb/tvdb ID (e.g. IMDb-only refresh),
    # lookup still merges the held library resource with zero provider calls.
    movie_key = runtime.library.movie_keys_by_tmdb("movie", SEERR_TMDB)[0]
    series_key = runtime.library.tv_keys_by_tvdb("tv", SEERR_TVDB)[0]
    now = datetime.now(UTC)
    runtime.target_metadata.record(
        StoredTargetMetadata(
            LibraryTarget("movie", movie_key),
            MetadataResult(
                MetadataKind.MOVIE,
                "Seerr Film",
                (MetadataIdentifier("imdb", "tt0000001"),),
                year=2025,
            ),
            "seerr",
            now,
        )
    )
    runtime.target_metadata.record(
        StoredTargetMetadata(
            LibraryTarget("tv", series_key),
            MetadataResult(
                MetadataKind.SERIES,
                "Seerr Show",
                (MetadataIdentifier("imdb", "tt0000002"),),
                year=2025,
            ),
            "seerr",
            now,
        )
    )
    held_movie_no_id = _ok(
        host.client.get(f"/radarr/api/v3/movie/lookup?term=tmdb:{SEERR_TMDB}", headers=AUTH)
    )[0]
    held_series_no_id = _ok(
        host.client.get(f"/sonarr/api/v3/series/lookup?term=tvdb:{SEERR_TVDB}", headers=AUTH)
    )[0]
    assert held_movie_no_id["id"] == movie_added["id"]
    assert held_movie_no_id["tmdbId"] == SEERR_TMDB
    assert held_series_no_id["id"] == series_added["id"]
    assert held_series_no_id["tvdbId"] == SEERR_TVDB
    assert asked == []

    # A held title with no target_metadata row falls back to the metadata provider.
    runtime.target_metadata.forget(LibraryTarget("movie", movie_key))
    fallback_movie = _ok(
        host.client.get(f"/radarr/api/v3/movie/lookup?term=tmdb:{SEERR_TMDB}", headers=AUTH)
    )[0]
    assert fallback_movie["id"] == movie_added["id"]
    assert len(asked) == 1

    # Oversized numeric terms return HTTP 400 validation errors instead of 500.
    huge = host.client.get(
        "/radarr/api/v3/movie/lookup?term=tmdb:999999999999999999999999", headers=AUTH
    )
    assert huge.status_code == 400
    extreme = host.client.get(f"/sonarr/api/v3/series/lookup?term=tvdb:{'9' * 5000}", headers=AUTH)
    assert extreme.status_code == 400
