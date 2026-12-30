"""Automatic per-episode scene numbering from TheXEM (ADR-0080)."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import override

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from solarr._version import __version__
from solarr.acquisition.upgrades import ItemFileService
from solarr.api.app import create_app
from solarr.compat.importers import UpstreamImporter
from solarr.host import WriteCoordinator
from solarr.library.naming import NamingService
from solarr.library.scene_numbering import (
    BACKOFF_BASE,
    HAVEMAP_TTL,
    SceneNumberingSettings,
    TheXemClient,
    XemError,
    XemLocator,
    XemMapping,
    merge_scene_numbers,
    parse_havemap,
    parse_series_mappings,
    resolve_xem_scene_numbers,
    urlopen_thexem,
)
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.library.writes import LibraryWriteService, item_key_from_external_ids
from solarr.media import (
    ClaimCoordinator,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    SceneNumber,
    TvModule,
    TvRecord,
)
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import DEFAULT_PROFILE, QualityRegistry
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.imports import ImportMappingStore
from solarr.storage.naming import NamingSettingsStore
from solarr.storage.quality import QualityProfileStore
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)
API_KEY = "test-xem-key"
HEADERS = {"X-Api-Key": API_KEY}


def _ep(
    season: int,
    number: int,
    *,
    key: str | None = None,
    absolute: int | None = None,
) -> EpisodeRecord:
    target = LibraryTarget("tv", "demo")
    item_key = key or f"s{season:02}e{number:02}"
    return EpisodeRecord(
        MediaItem(target, item_key),
        season,
        number,
        absolute_numbers=() if absolute is None else (absolute,),
    )


def _mapping(
    tvdb: tuple[int, int, int | None],
    scene: tuple[int, int, int | None],
) -> XemMapping:
    return XemMapping(XemLocator(*tvdb), XemLocator(*scene))


class _MemorySettings:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values: dict[str, str] = {} if values is None else dict(values)

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value


# -- Pure parsing & mapping tests --------------------------------------------


def test_parse_havemap_accepts_ints_and_strings_and_rejects_failures() -> None:
    ids = parse_havemap({"result": "success", "data": ["70726", 78107, "0", -5, True, "abc"]})
    assert ids == frozenset({70726, 78107})

    with pytest.raises(XemError):
        parse_havemap({"result": "failure", "data": []})
    with pytest.raises(XemError):
        parse_havemap({"result": "success", "data": "not-a-list"})


def test_parse_series_mappings_handles_tvdb2_scene2_and_sentinels() -> None:
    payload = {
        "result": "success",
        "data": [
            # Standard mapping with absolute=0 meaning absent
            {
                "tvdb": {"season": 1, "episode": 1, "absolute": 0},
                "scene": {"season": 1, "episode": 1, "absolute": 0},
            },
            # Two TVDB episodes merged into one scene episode via tvdb_2
            {
                "tvdb": {"season": 1, "episode": 2, "absolute": 2},
                "tvdb_2": {"season": 1, "episode": 3, "absolute": 3},
                "scene": {"season": 1, "episode": 2, "absolute": 2},
            },
            # Fallback to scene_2 when scene is null
            {
                "tvdb": {"season": 1, "episode": 4, "absolute": 4},
                "scene": None,
                "scene_2": {"season": 2, "episode": 1, "absolute": 4},
            },
            # Negative sentinel and empty (0, 0) placeholder ignored
            {
                "tvdb": {"season": -1, "episode": 1, "absolute": 0},
                "scene": {"season": 1, "episode": 5, "absolute": 0},
            },
            {
                "tvdb": {"season": 0, "episode": 0, "absolute": 0},
                "scene": {"season": 0, "episode": 0, "absolute": 0},
            },
        ],
    }
    mappings = parse_series_mappings(payload)
    assert mappings == (
        _mapping((1, 1, None), (1, 1, None)),
        _mapping((1, 2, 2), (1, 2, 2)),
        _mapping((1, 3, 3), (1, 2, 2)),
        _mapping((1, 4, 4), (2, 1, 4)),
    )


def test_resolve_split_season_keeps_only_differing_entries_and_matches_packs() -> None:
    episodes = tuple(_ep(1, n, absolute=n) for n in range(1, 5)) + (
        _ep(2, 1, absolute=5),
        _ep(2, 2, absolute=6),
    )
    mappings = (
        _mapping((1, 1, 1), (1, 1, 1)),
        _mapping((1, 2, 2), (1, 2, 2)),
        _mapping((1, 3, 3), (2, 1, 3)),
        _mapping((1, 4, 4), (2, 2, 4)),
        _mapping((2, 1, 5), (3, 1, 5)),
        _mapping((2, 2, 6), (3, 2, 6)),
    )
    resolved = resolve_xem_scene_numbers(episodes, mappings)
    assert resolved == (
        SceneNumber("s01e03", 2, 1, 3, source="thexem", unverified=False),
        SceneNumber("s01e04", 2, 2, 4, source="thexem", unverified=False),
        SceneNumber("s02e01", 3, 1, 5, source="thexem", unverified=False),
        SceneNumber("s02e02", 3, 2, 6, source="thexem", unverified=False),
    )

    record = TvRecord(
        LibraryTarget("tv", "demo"), "Demo Show", (), episodes, scene_numbers=resolved
    )
    coordinator = ClaimCoordinator((TvModule("tv", (record,)),))
    # Scene S02E01 resolves to TVDB S01E03; scene S01 pack is only S01E01-E02.
    ep_claim = coordinator.resolve("Demo.Show.S02E01.1080p")
    assert [item.key for claim in ep_claim for item in claim.items] == ["s01e03"]
    s1_pack = coordinator.resolve("Demo.Show.S01.1080p")
    assert [item.key for claim in s1_pack for item in claim.items] == ["s01e01", "s01e02"]
    s2_pack = coordinator.resolve("Demo.Show.S02.1080p")
    assert [item.key for claim in s2_pack for item in claim.items] == ["s01e03", "s01e04"]


def test_resolve_double_episode_merge_retains_colliding_identity_episode() -> None:
    episodes = (_ep(1, 1), _ep(1, 2), _ep(1, 3))
    mappings = (
        _mapping((1, 1, None), (1, 1, None)),
        _mapping((1, 2, None), (1, 1, None)),
        _mapping((1, 3, None), (1, 2, None)),
    )
    resolved = resolve_xem_scene_numbers(episodes, mappings)
    assert [entry.episode for entry in resolved] == ["s01e01", "s01e02", "s01e03"]

    record = TvRecord(
        LibraryTarget("tv", "demo"), "Demo Show", (), episodes, scene_numbers=resolved
    )
    coordinator = ClaimCoordinator((TvModule("tv", (record,)),))
    claims = coordinator.resolve("Demo.Show.S01E01.1080p")
    assert [item.key for claim in claims for item in claim.items] == ["s01e01", "s01e02"]


def test_resolve_identity_only_map_returns_empty() -> None:
    episodes = (_ep(1, 1, absolute=1), _ep(1, 2, absolute=2))
    mappings = (
        _mapping((1, 1, 1), (1, 1, 1)),
        _mapping((1, 2, 2), (1, 2, 2)),
    )
    assert resolve_xem_scene_numbers(episodes, mappings) == ()


def test_resolve_extrapolates_same_season_and_next_season_without_extrapolating_specials() -> None:
    episodes = (
        _ep(0, 1),
        _ep(1, 1, absolute=1),
        _ep(1, 2, absolute=2),
        _ep(1, 3, absolute=3),  # unmapped airing episode in same TVDB season
        _ep(2, 1, absolute=4),  # unmapped new TVDB season
    )
    mappings = (
        _mapping((1, 1, 1), (2, 1, 10)),
        _mapping((1, 2, 2), (2, 2, 11)),
    )
    resolved = resolve_xem_scene_numbers(episodes, mappings)
    assert resolved == (
        SceneNumber("s01e01", 2, 1, 10, source="thexem", unverified=False),
        SceneNumber("s01e02", 2, 2, 11, source="thexem", unverified=False),
        SceneNumber("s01e03", 2, 3, 12, source="thexem", unverified=True),
        SceneNumber("s02e01", 3, 1, 13, source="thexem", unverified=True),
    )


def test_parse_and_resolve_normalizes_zero_zero_absolute_only_and_skips_special_anchors() -> None:
    payload = {
        "result": "success",
        "data": [
            # Absolute-only entry using (0, 0) season/episode placeholder
            {
                "tvdb": {"season": 1, "episode": 1, "absolute": 1},
                "scene": {"season": 0, "episode": 0, "absolute": 14},
            },
            # Regular TVDB episode mapped to scene season 0 (Specials)
            {
                "tvdb": {"season": 1, "episode": 2, "absolute": 2},
                "scene": {"season": 0, "episode": 1, "absolute": 0},
            },
        ],
    }
    mappings = parse_series_mappings(payload)
    assert mappings == (
        XemMapping(XemLocator(1, 1, 1), XemLocator(None, None, 14)),
        XemMapping(XemLocator(1, 2, 2), XemLocator(0, 1, None)),
    )
    episodes = (_ep(1, 1, absolute=1), _ep(1, 2, absolute=2), _ep(1, 3, absolute=3), _ep(2, 1))
    resolved = resolve_xem_scene_numbers(episodes, mappings)
    # Neither (None, None) nor scene season 0 is used to extrapolate s01e03 or s02e01.
    assert resolved == (
        SceneNumber("s01e01", None, None, 14, source="thexem", unverified=False),
        SceneNumber("s01e02", 0, 1, None, source="thexem", unverified=False),
    )


def test_thexem_client_coalesces_concurrent_havemap_fetches() -> None:
    from threading import Barrier, Event

    entered = Event()
    release = Event()
    calls: list[str] = []

    def slow_fetch(url: str) -> bytes:
        calls.append(url)
        if "havemap" in url:
            entered.set()
            assert release.wait(timeout=30)
            return json.dumps({"result": "success", "data": []}).encode()
        return json.dumps({"result": "success", "data": []}).encode()

    settings = SceneNumberingSettings(_MemorySettings())
    client = TheXemClient(settings, fetch=slow_fetch)
    barrier = Barrier(3)
    results: list[tuple[XemMapping, ...] | None] = []

    def worker() -> None:
        barrier.wait(timeout=5.0)
        results.append(client.fetch_mappings(70726))

    threads = [Thread(target=worker) for _ in range(3)]
    for thread in threads:
        thread.start()
    assert entered.wait(timeout=30)
    release.set()
    for thread in threads:
        thread.join(timeout=5.0)

    assert results == [(), (), ()]
    assert calls == ["https://thexem.info/map/havemap?origin=tvdb"]


def test_merge_scene_numbers_preserves_manual_and_outages() -> None:
    episodes = (_ep(1, 1), _ep(1, 2), _ep(1, 3))
    held = (
        SceneNumber("s01e01", 2, 1, None, source="manual"),
        SceneNumber("s01e02", 2, 2, None, source="thexem"),
        SceneNumber("s01e09", 9, 9, None, source="manual"),  # dropped episode
    )
    # Outage (None): keeps all surviving entries regardless of source.
    assert merge_scene_numbers(held, None, episodes=episodes) == (
        SceneNumber("s01e01", 2, 1, None, source="manual"),
        SceneNumber("s01e02", 2, 2, None, source="thexem"),
    )
    # Healthy refresh: manual override beats TheXEM; TheXEM updates other episodes.
    fetched = (
        SceneNumber("s01e01", 3, 1, None, source="thexem"),
        SceneNumber("s01e02", 3, 2, None, source="thexem"),
        SceneNumber("s01e03", 3, 3, None, source="thexem", unverified=True),
    )
    assert merge_scene_numbers(held, fetched, episodes=episodes) == (
        SceneNumber("s01e01", 2, 1, None, source="manual"),
        SceneNumber("s01e02", 3, 2, None, source="thexem"),
        SceneNumber("s01e03", 3, 3, None, source="thexem", unverified=True),
    )
    # Healthy empty lookup clears stale TheXEM entries while keeping manual ones.
    assert merge_scene_numbers(held, (), episodes=episodes) == (
        SceneNumber("s01e01", 2, 1, None, source="manual"),
    )


# -- Client caching, backoff & transport tests -------------------------------


def test_thexem_client_caches_havemap_gates_unmapped_and_backs_off() -> None:
    now = 100.0
    calls: list[str] = []
    fail = False

    def fake_fetch(url: str) -> bytes:
        calls.append(url)
        if fail:
            raise XemError("HTTP 429")
        if "havemap" in url:
            return json.dumps({"result": "success", "data": ["70726"]}).encode()
        return json.dumps(
            {
                "result": "success",
                "data": [
                    {
                        "tvdb": {"season": 1, "episode": 14, "absolute": 14},
                        "scene": {"season": 2, "episode": 1, "absolute": 14},
                    }
                ],
            }
        ).encode()

    settings = SceneNumberingSettings(_MemorySettings())
    assert settings.enabled() is True
    client = TheXemClient(settings, fetch=fake_fetch, clock=lambda: now)

    # Unmapped TVDB ID fetches havemap once and skips /map/all.
    assert client.fetch_mappings(99999) == ()
    assert calls == ["https://thexem.info/map/havemap?origin=tvdb"]

    # Second call within TTL reuses cached havemap and fetches /map/all for mapped ID.
    mapped = client.fetch_mappings(70726)
    assert mapped == (_mapping((1, 14, 14), (2, 1, 14)),)
    assert calls == [
        "https://thexem.info/map/havemap?origin=tvdb",
        "https://thexem.info/map/all?id=70726&origin=tvdb",
    ]

    # Failure enters backoff and avoids hammering TheXEM until backoff expires.
    fail = True
    assert client.fetch_mappings(70726) is None
    after_fail = len(calls)
    assert client.fetch_mappings(70726) is None
    assert len(calls) == after_fail

    # Advancing past backoff allows recovery.
    now += BACKOFF_BASE.total_seconds() + 1.0
    fail = False
    assert client.fetch_mappings(70726) == (_mapping((1, 14, 14), (2, 1, 14)),)

    # Disabling makes zero outbound calls and returns None.
    now += HAVEMAP_TTL.total_seconds() + 1.0
    before_disabled = len(calls)
    settings.set_enabled(False)
    assert client.fetch_mappings(70726) is None
    assert len(calls) == before_disabled


def test_urlopen_thexem_sends_user_agent_and_handles_http_errors() -> None:
    seen_ua: list[str | None] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen_ua.append(self.headers.get("User-Agent"))
            if self.path.startswith("/ok"):
                body = b'{"result":"success","data":["70726"]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(429)
                self.end_headers()

        @override
        def log_message(self, format: str, *args: object) -> None:
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        body = urlopen_thexem(f"{base}/ok")
        assert json.loads(body) == {"result": "success", "data": ["70726"]}
        assert seen_ua[-1] == f"Solarr/{__version__}"
        with pytest.raises(XemError, match="HTTP 429"):
            urlopen_thexem(f"{base}/rate-limited")
    finally:
        server.shutdown()
        server.server_close()


# -- End-to-end add, refresh, manual overrides, compat & TVDB guard ----------


def _tvdb_result(tvdb_id: int, episodes: tuple[EpisodeMetadata, ...]) -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "Split Cour Anime",
        (MetadataIdentifier("tvdb", str(tvdb_id)),),
        episodes=episodes,
    )


def _tvmaze_result(tvdb_id: int, tvmaze_id: int) -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "Maze Anime",
        (
            MetadataIdentifier("tvmaze", str(tvmaze_id)),
            MetadataIdentifier("tvdb", str(tvdb_id)),
        ),
        episodes=(
            EpisodeMetadata(MetadataIdentifier("tvmaze", "101"), 1, 1, "Ep 1", date(2025, 1, 1)),
            EpisodeMetadata(MetadataIdentifier("tvmaze", "102"), 1, 2, "Ep 2", date(2025, 1, 8)),
        ),
    )


def test_add_and_refresh_populate_thexem_preserve_manual_and_guard_foreign_catalog(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    RootFolderStore(engine).add(RootFolder(None, "/media"))
    QualityProfileStore(engine).add(DEFAULT_PROFILE)

    xem_state: dict[str, object] = {
        "havemap": ["70726"],
        "map": [
            {
                "tvdb": {"season": 1, "episode": 1, "absolute": 1},
                "scene": {"season": 1, "episode": 1, "absolute": 1},
            },
            {
                "tvdb": {"season": 1, "episode": 2, "absolute": 2},
                "scene": {"season": 2, "episode": 1, "absolute": 2},
            },
        ],
        "down": False,
    }

    def fake_fetch(url: str) -> bytes:
        if xem_state["down"]:
            raise XemError("TheXEM down")
        if "havemap" in url:
            return json.dumps({"result": "success", "data": xem_state["havemap"]}).encode()
        return json.dumps({"result": "success", "data": xem_state["map"]}).encode()

    settings = SceneNumberingSettings(HostSettingsStore(engine))
    client = TheXemClient(settings, fetch=fake_fetch, havemap_ttl=0.0)
    writes = LibraryWriteService(engine, WriteCoordinator(), scene_numbers=client)
    store = LibraryStore(engine=engine)

    # 1. Adding a TVDB-numbered series populates TheXEM scene numbers immediately.
    ep1 = EpisodeMetadata(MetadataIdentifier("tvdb", "1001"), 1, 1, "One", date(2025, 1, 1), 1)
    ep2 = EpisodeMetadata(MetadataIdentifier("tvdb", "1002"), 1, 2, "Two", date(2025, 1, 8), 2)
    added = writes.add_series(
        _tvdb_result(70726, (ep1, ep2)),
        owner="tv",
        provider_instance_key="tvdb",
        refreshed=NOW,
        root_folder_key=RootFolderStore(engine).list()[0].key,
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Split Cour Anime",
    )
    ep2_key = item_key_from_external_ids((ep2.identifier,))
    assert store.tv_record(added.target).scene_numbers == (
        SceneNumber(ep2_key, 2, 1, 2, source="thexem", unverified=False),
    )

    # 2. A TVmaze-numbered series carrying the same tvdb_id is NOT scrambled by TheXEM.
    maze = writes.add_series(
        _tvmaze_result(70726, 555),
        owner="tv",
        provider_instance_key="tvmaze",
        refreshed=NOW,
        root_folder_key=RootFolderStore(engine).list()[0].key,
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Maze Anime",
    )
    assert store.tv_record(maze.target).scene_numbers == ()

    # 3. Refresh adds a newly aired ep3 -> extrapolated with unverified=True.
    ep3 = EpisodeMetadata(MetadataIdentifier("tvdb", "1003"), 1, 3, "Three", date(2025, 1, 15), 3)
    ep3_key = item_key_from_external_ids((ep3.identifier,))
    fresh_result = _tvdb_result(70726, (ep1, ep2, ep3))

    def fetch_catalog(
        _kind: MetadataKind,
        _ids: object,
        _preferred: str | None,
        _check: object,
        _native: object,
    ) -> tuple[str, MetadataResult]:
        return "tvdb", fresh_result

    writes.refresh_series(added.target, fetch_catalog, NOW)
    assert store.tv_record(added.target).scene_numbers == (
        SceneNumber(ep2_key, 2, 1, 2, source="thexem", unverified=False),
        SceneNumber(ep3_key, 2, 2, 3, source="thexem", unverified=True),
    )

    # 4. Manual override on ep2 survives a TheXEM update; ep3 still updates from TheXEM.
    current = store.tv_record(added.target)
    store.replace_tv(
        TvRecord(
            current.target,
            current.title,
            current.aliases,
            current.episodes,
            tvdb_id=current.tvdb_id,
            scene_numbers=(
                SceneNumber(ep2_key, 9, 9, None, source="manual"),
                SceneNumber(ep3_key, 2, 2, 3, source="thexem", unverified=True),
            ),
        )
    )
    xem_state["map"] = [
        {
            "tvdb": {"season": 1, "episode": 1, "absolute": 1},
            "scene": {"season": 1, "episode": 1, "absolute": 1},
        },
        {
            "tvdb": {"season": 1, "episode": 2, "absolute": 2},
            "scene": {"season": 2, "episode": 1, "absolute": 2},
        },
        {
            "tvdb": {"season": 1, "episode": 3, "absolute": 3},
            "scene": {"season": 2, "episode": 2, "absolute": 3},
        },
    ]
    writes.refresh_series(added.target, fetch_catalog, NOW)
    assert store.tv_record(added.target).scene_numbers == (
        SceneNumber(ep2_key, 9, 9, None, source="manual", unverified=False),
        SceneNumber(ep3_key, 2, 2, 3, source="thexem", unverified=False),
    )

    # 5. TheXEM outage during refresh does not fail refresh and keeps all held numbers.
    xem_state["down"] = True
    writes.refresh_series(added.target, fetch_catalog, NOW)
    assert store.tv_record(added.target).scene_numbers == (
        SceneNumber(ep2_key, 9, 9, None, source="manual", unverified=False),
        SceneNumber(ep3_key, 2, 2, 3, source="thexem", unverified=False),
    )

    # 6. Healthy havemap removing the series clears stale TheXEM entries but keeps manual ones.
    xem_state["down"] = False
    xem_state["havemap"] = []
    # Advance past backoff by replacing client with fresh one sharing the same DB settings.
    fresh_client = TheXemClient(settings, fetch=fake_fetch, havemap_ttl=0.0)
    writes_after = LibraryWriteService(engine, WriteCoordinator(), scene_numbers=fresh_client)
    writes_after.refresh_series(added.target, fetch_catalog, NOW)
    assert store.tv_record(added.target).scene_numbers == (
        SceneNumber(ep2_key, 9, 9, None, source="manual", unverified=False),
    )


def test_http_api_compat_and_settings_toggle_round_trip(tmp_path: Path) -> None:
    database = tmp_path / "host.db"

    def fake_fetch(url: str) -> bytes:
        if "havemap" in url:
            return json.dumps({"result": "success", "data": ["70726"]}).encode()
        return json.dumps(
            {
                "result": "success",
                "data": [
                    {
                        "tvdb": {"season": 1, "episode": 1, "absolute": 1},
                        "scene": {"season": 2, "episode": 1, "absolute": 10},
                    }
                ],
            }
        ).encode()

    app = create_app(database, api_key=API_KEY, scene_numbering_fetch=fake_fetch)
    with TestClient(app) as client:
        # Setting defaults to on and toggles cleanly.
        assert client.get("/api/v1/settings/scene-numbering", headers=HEADERS).json() == {
            "enabled": True
        }
        assert client.put(
            "/api/v1/settings/scene-numbering", headers=HEADERS, json={"enabled": False}
        ).json() == {"enabled": False}
        assert client.put(
            "/api/v1/settings/scene-numbering", headers=HEADERS, json={"enabled": True}
        ).json() == {"enabled": True}

        # Seed a TVDB series with an extrapolated second episode via TheXEM.
        runtime = app.state.runtime
        root = runtime.root_folders.add(RootFolder(None, str(tmp_path)))
        runtime.profiles.add(DEFAULT_PROFILE)
        ep1 = EpisodeMetadata(MetadataIdentifier("tvdb", "1"), 1, 1, "Ep 1", date(2025, 1, 1), 1)
        ep2 = EpisodeMetadata(MetadataIdentifier("tvdb", "2"), 1, 2, "Ep 2", date(2025, 1, 8), 2)
        added = runtime.library_writes.add_series(
            _tvdb_result(70726, (ep1, ep2)),
            owner="tv",
            provider_instance_key="tvdb",
            refreshed=NOW,
            root_folder_key=root.key,
            profile_key=DEFAULT_PROFILE.key,
            path=str(tmp_path / "Split Cour Anime"),
        )
        ep1_key = item_key_from_external_ids((ep1.identifier,))
        ep2_key = item_key_from_external_ids((ep2.identifier,))

        # Native API returns provenance and unverified flag.
        read = client.get(
            f"/api/v1/series/{added.target.key}/scene-numbers", headers=HEADERS
        ).json()
        assert read == {
            "key": added.target.key,
            "scene_numbers": [
                {
                    "episode": ep1_key,
                    "season": 2,
                    "number": 1,
                    "absolute": 10,
                    "source": "thexem",
                    "unverified": False,
                },
                {
                    "episode": ep2_key,
                    "season": 2,
                    "number": 2,
                    "absolute": 11,
                    "source": "thexem",
                    "unverified": True,
                },
            ],
        }

        # Compat API exposes useSceneNumbering and unverifiedSceneNumbering accurately.
        compat_series = client.get("/sonarr/api/v3/series", headers=HEADERS).json()
        assert compat_series[0]["useSceneNumbering"] is True
        series_id = compat_series[0]["id"]
        compat_eps = client.get(
            f"/sonarr/api/v3/episode?seriesId={series_id}", headers=HEADERS
        ).json()
        assert compat_eps[0]["sceneSeasonNumber"] == 2
        assert compat_eps[0]["sceneEpisodeNumber"] == 1
        assert compat_eps[0]["unverifiedSceneNumbering"] is False
        assert compat_eps[1]["sceneSeasonNumber"] == 2
        assert compat_eps[1]["sceneEpisodeNumber"] == 2
        assert compat_eps[1]["unverifiedSceneNumbering"] is True

        # Editing ep2 while sending source="thexem" on untouched ep1 keeps ep1 as thexem,
        # flips ep2 to manual, and downgrades forged source="thexem" on modified values.
        updated = client.put(
            f"/api/v1/series/{added.target.key}/scene-numbers",
            headers=HEADERS,
            json={
                "scene_numbers": [
                    {
                        "episode": ep1_key,
                        "season": 2,
                        "number": 1,
                        "absolute": 10,
                        "source": "thexem",
                    },
                    {
                        "episode": ep2_key,
                        "season": 3,
                        "number": 5,
                        "absolute": None,
                        "source": "thexem",  # forged on changed numbers -> stored as manual
                    },
                ]
            },
        ).json()
        assert updated["scene_numbers"] == [
            {
                "episode": ep1_key,
                "season": 2,
                "number": 1,
                "absolute": 10,
                "source": "thexem",
                "unverified": False,
            },
            {
                "episode": ep2_key,
                "season": 3,
                "number": 5,
                "absolute": None,
                "source": "manual",
                "unverified": False,
            },
        ]


def test_sonarr_db_import_carries_scene_numbers_and_preserves_manual_on_reimport(
    tmp_path: Path,
) -> None:
    sonarr_db = tmp_path / "sonarr.db"
    with closing(sqlite3.connect(sonarr_db)) as conn:
        conn.executescript(
            """
            CREATE TABLE CustomFormats (
                Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT
            );
            CREATE TABLE QualityProfiles (
                Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER, Items TEXT,
                MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT
            );
            CREATE TABLE RootFolders (Id INTEGER PRIMARY KEY, Path TEXT);
            CREATE TABLE Series (
                Id INTEGER PRIMARY KEY, Title TEXT, TitleSlug TEXT, SeriesType INTEGER,
                Year INTEGER, Path TEXT, Monitored INTEGER, Added TEXT,
                TvdbId INTEGER, TmdbId INTEGER, ImdbId TEXT,
                QualityProfileId INTEGER, MonitorNewItems INTEGER
            );
            CREATE TABLE Episodes (
                Id INTEGER PRIMARY KEY, SeriesId INTEGER, SeasonNumber INTEGER,
                EpisodeNumber INTEGER, AbsoluteEpisodeNumber INTEGER,
                EpisodeFileId INTEGER, Monitored INTEGER, AirDate TEXT, Title TEXT,
                SceneSeasonNumber INTEGER, SceneEpisodeNumber INTEGER,
                SceneAbsoluteEpisodeNumber INTEGER, UnverifiedSceneNumbering INTEGER
            );
            CREATE TABLE EpisodeFiles (
                Id INTEGER PRIMARY KEY, SeriesId INTEGER, RelativePath TEXT,
                Size INTEGER, Quality TEXT, SceneName TEXT, DateAdded TEXT
            );
            INSERT INTO RootFolders VALUES (1, '/media/tv');
            INSERT INTO Series VALUES (
                1, 'Anime Split', 'anime-split', 2, 2024, '/media/tv/Anime Split', 1,
                '2025-01-01T00:00:00Z', 70726, NULL, NULL, NULL, 0
            );
            INSERT INTO Episodes VALUES
                (1, 1, 1, 1, 1, 0, 1, '2025-01-01', 'Ep 1', 1, 1, 1, 0),
                (2, 1, 1, 2, 2, 0, 1, '2025-01-08', 'Ep 2', 2, 1, 2, 0),
                (3, 1, 1, 3, 3, 0, 1, '2025-01-15', 'Ep 3', 2, 2, 3, 1),
                (4, 1, 1, 4, 4, 0, 1, '2025-01-22', 'Ep 4', 0, 0, 14, 0);
            """
        )

    database = tmp_path / "solarr.db"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    library = LibraryStore(engine=engine)
    formats = CustomFormatService(CustomFormatStore(engine), writes, lambda: ("movie", "tv"))
    registry = QualityRegistry()
    profiles = QualityProfileService(registry, QualityProfileStore(engine), writes, formats)
    profiles.add(DEFAULT_PROFILE)
    importer = UpstreamImporter(
        library,
        profiles,
        formats,
        ItemFileService(ItemFileStore(engine), writes),
        ImportMappingStore(engine),
        RootFolderService(RootFolderStore(engine), writes),
        LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes),
        NamingService({}, NamingSettingsStore(engine), writes),
    )
    importer.run("sonarr", sonarr_db)

    target = LibraryTarget("tv", "anime-split")
    imported = library.tv_record(target)
    assert imported.scene_numbers == (
        SceneNumber("s01e02", 2, 1, 2, source="thexem", unverified=False),
        SceneNumber("s01e03", 2, 2, 3, source="thexem", unverified=True),
        SceneNumber("s01e04", None, None, 14, source="thexem", unverified=False),
    )

    # A manual override survives a re-import from Sonarr.
    library.replace_tv(
        TvRecord(
            imported.target,
            imported.title,
            imported.aliases,
            imported.episodes,
            preferred_shape=imported.preferred_shape,
            tvdb_id=imported.tvdb_id,
            year=imported.year,
            scene_numbers=(
                SceneNumber("s01e02", 5, 5, None, source="manual"),
                SceneNumber("s01e03", 2, 2, 3, source="thexem", unverified=True),
                SceneNumber("s01e04", None, None, 14, source="thexem", unverified=False),
            ),
        )
    )
    importer.run("sonarr", sonarr_db)
    assert library.tv_record(target).scene_numbers == (
        SceneNumber("s01e02", 5, 5, None, source="manual", unverified=False),
        SceneNumber("s01e03", 2, 2, 3, source="thexem", unverified=True),
        SceneNumber("s01e04", None, None, 14, source="thexem", unverified=False),
    )


def test_migration_0055_backfills_existing_scene_numbers_as_manual(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    database = tmp_path / "upgrade.db"
    config = Config()
    config.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[1] / "src" / "solarr" / "storage" / "migrations"),
    )
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database}")
    command.upgrade(config, "0054_library_summaries")

    with closing(sqlite3.connect(database)) as conn:
        conn.execute("INSERT INTO library_targets (id, owner, target_key) VALUES (1, 'tv', 'demo')")
        conn.execute("INSERT INTO tv_targets (target_id, title) VALUES (1, 'Demo')")
        conn.execute(
            "INSERT INTO media_items (id, target_id, item_key, position) VALUES (1, 1, 's01e01', 0)"
        )
        conn.execute(
            "INSERT INTO tv_episodes (item_id, season, number, daily_part, scene_season, scene_number) "
            "VALUES (1, 1, 1, 0, 2, 1)"
        )
        conn.commit()

    command.upgrade(config, "head")
    engine = create_library_engine(database)
    record = LibraryStore(engine=engine).tv_record(LibraryTarget("tv", "demo"))
    assert record.scene_numbers == (
        SceneNumber("s01e01", 2, 1, None, source="manual", unverified=False),
    )


def test_cli_scene_numbering_setting_and_offline_refusal(tmp_path: Path) -> None:
    database = tmp_path / "cli.db"
    offline = subprocess.run(
        [
            sys.executable,
            "-m",
            "solarr.cli",
            "--database",
            str(database),
            "settings",
            "scene-numbering",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert offline.returncode != 0

    import socket
    import time

    import uvicorn

    app = create_app(database, api_key=API_KEY)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # Uvicorn would set up its loggers for this whole process and mute later tests'.
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False)
    )
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 30
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        env = {**os.environ, "SOLARR_URL": f"http://127.0.0.1:{port}", "SOLARR_API_KEY": API_KEY}
        before = subprocess.run(
            [sys.executable, "-m", "solarr.cli", "settings", "scene-numbering"],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        assert json.loads(before.stdout) == {"enabled": True}

        disabled = subprocess.run(
            [sys.executable, "-m", "solarr.cli", "settings", "set-scene-numbering", "--no-enabled"],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        assert json.loads(disabled.stdout) == {"enabled": False}
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)


def test_a_thexem_answer_that_drips_is_given_up_at_the_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each byte beats the socket timeout, so only the whole call's limit ends it."""

    from time import monotonic, sleep

    from solarr.library import scene_numbering

    from .conftest import QuietHandler, serve

    monkeypatch.setattr(scene_numbering, "THEXEM_TIMEOUT_SECONDS", 0.5)

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            try:
                for byte in b"HTTP/1.0 200 OK\r\nX-Slow: " + b"x" * 15:
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    sleep(0.05)
            except OSError:
                pass

    with serve(Handler) as url:
        started = monotonic()
        with pytest.raises(scene_numbering.XemError, match="request failed"):
            scene_numbering.urlopen_thexem(url)
        assert monotonic() - started < 1.5
