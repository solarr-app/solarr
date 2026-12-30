"""Incremental metadata updates gating scheduled catalog refreshes (ADR-0083)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Event
from urllib.parse import parse_qsl, urlparse

from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.builtins._tvdb import _MAX_UPDATE_PAGES, TvdbMetadataProvider
from solarr.host import WriteCoordinator
from solarr.library.catalog_refresh import CatalogRefreshService
from solarr.library.missing_files import ScanOutcome
from solarr.library.writes import CatalogFetch, RefreshOutcome
from solarr.media import LibraryTarget, MediaItem
from solarr.media.presentation import ItemPresentation, TargetPresentation
from solarr.plugins.channel import ChannelLimits, ProcessPluginChannel
from solarr.plugins.metadata import MetadataProviderService
from solarr.plugins.registry import ActivationError, HostPlugins, discover_metadata_providers
from solarr.plugins.runtime import AdapterRuntime
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.metadata import StoredTargetMetadata
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.system.scheduler import StopSignal
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    EpisodeMetadata,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataResult,
    MetadataUpdates,
)

from .conftest import QuietHandler, entry_point, serve

API_KEY = "incremental-updates-test-key"
HEADERS = {"X-Api-Key": API_KEY}


def _series_presentation(key: str, aired: date) -> TargetPresentation:
    target = LibraryTarget("tv", key)
    return TargetPresentation(
        target=target,
        kind="series",
        title=f"Show {key}",
        sort_title=f"show {key}",
        year=aired.year,
        items=(
            ItemPresentation(
                item=MediaItem(target, "s01e01"),
                label="S01E01",
                ordering=(1, 1),
                dated=aired,
            ),
        ),
    )


def _stored_series(
    key: str, tvdb_id: int, provider_key: str, refreshed: datetime
) -> StoredTargetMetadata:
    return StoredTargetMetadata(
        LibraryTarget("tv", key),
        MetadataResult(
            MetadataKind.SERIES,
            f"Show {key}",
            (MetadataIdentifier("tvdb", str(tvdb_id)),),
            year=2025,
            episodes=(
                EpisodeMetadata(
                    MetadataIdentifier("tvdb", f"{tvdb_id}01"), 1, 1, "Pilot", date(2025, 1, 1)
                ),
            ),
        ),
        provider_key,
        refreshed,
    )


# -- TheTVDB adapter & plugin runtime ----------------------------------------


def test_tvdb_updated_since_paginates_filters_and_caps_pages() -> None:
    requests_seen: list[tuple[str, dict[str, str]]] = []
    mode = ["paged"]

    class TvdbHandler(QuietHandler):
        def do_POST(self) -> None:
            body = json.dumps({"data": {"token": "jwt-token"}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            query = dict(parse_qsl(parsed.query))
            requests_seen.append((parsed.path, query))
            page = int(query.get("page", "0"))
            if mode[0] == "404":
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if mode[0] == "infinite":
                body = json.dumps(
                    {
                        "data": [{"entityType": "series", "recordId": 1000 + page}],
                        "links": {"next": f"https://api4.thetvdb.com/v4/updates?page={page + 1}"},
                    }
                ).encode()
            elif page == 0:
                body = json.dumps(
                    {
                        "data": [
                            {"entityType": "series", "recordId": 81189},
                            {"entityType": "episodes", "recordId": 999999},
                            {"entityType": "series", "recordId": 70726, "mergeToId": 70727},
                        ],
                        "links": {"next": "https://api4.thetvdb.com/v4/updates?page=1"},
                    }
                ).encode()
            else:
                body = json.dumps(
                    {
                        "data": [
                            {"entityType": "series", "recordId": 12345},
                            {"entityType": "series", "recordId": 81189},
                        ],
                        "links": {"next": None},
                    }
                ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(TvdbHandler) as url:
        adapter = TvdbMetadataProvider({"api_key": "k", "base_url": url})
        since = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
        updates = adapter.updated_since(since)
        assert updates == MetadataUpdates(
            (
                MetadataIdentifier("tvdb", "12345"),
                MetadataIdentifier("tvdb", "70726"),
                MetadataIdentifier("tvdb", "70727"),
                MetadataIdentifier("tvdb", "81189"),
            )
        )
        assert len(requests_seen) == 2
        assert requests_seen[0][1]["type"] == "series"
        assert requests_seen[0][1]["since"] == str(int(since.timestamp()))

        # 404 on page 0 means no updates in window (not fallback).
        requests_seen.clear()
        mode[0] = "404"
        assert adapter.updated_since(since) == MetadataUpdates(())

        # Exceeding _MAX_UPDATE_PAGES returns MetadataUpdates(None) for fallback.
        requests_seen.clear()
        mode[0] = "infinite"
        assert adapter.updated_since(since) == MetadataUpdates(None)
        assert len(requests_seen) == _MAX_UPDATE_PAGES


def test_updated_since_round_trips_over_process_channel_and_degrades_for_non_incremental(
    tmp_path: Path,
) -> None:
    class _PlainAdapter:
        pass

    runtime = AdapterRuntime(_PlainAdapter(), METADATA_PROVIDER_KIND)
    assert runtime.invoke("updated_since", (datetime(2026, 6, 1, tzinfo=UTC),), {}, 5.0) == (
        MetadataUpdates(None)
    )

    class TvdbHandler(QuietHandler):
        def do_POST(self) -> None:
            body = json.dumps({"data": {"token": "jwt-token"}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            body = json.dumps(
                {
                    "data": [{"entityType": "series", "recordId": 4242}],
                    "links": {"next": None},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    db_path = tmp_path / "library.db"
    migrate(db_path)
    engine = create_library_engine(db_path)
    registry = discover_metadata_providers(
        (entry_point("tvdb", "solarr.builtins.tvdb:definition", "solarr.metadata_providers"),)
    )
    channel = ProcessPluginChannel(ChannelLimits(call=5.0, grace=1.0))
    service = MetadataProviderService(
        registry,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=channel,
    )
    try:
        with serve(TvdbHandler) as url:
            service.add(
                PluginInstance(
                    None, "tvdb", "TheTVDB", "org.solarr.tvdb", 1, {"api_key": "k", "base_url": url}
                )
            )
            result = service.updated_since("tvdb", datetime(2026, 6, 1, tzinfo=UTC))
            assert result == MetadataUpdates((MetadataIdentifier("tvdb", "4242"),))
    finally:
        service.shutdown()
        engine.dispose()


# -- CatalogRefreshService incremental gating --------------------------------


class _StubStored:
    def __init__(self, rows: dict[LibraryTarget, StoredTargetMetadata]) -> None:
        self.rows = rows

    def get(self, target: LibraryTarget) -> StoredTargetMetadata | None:
        return self.rows.get(target)

    def refreshed_all(self) -> dict[LibraryTarget, datetime]:
        return {target: row.refreshed for target, row in self.rows.items()}

    def mark_checked(self, targets: Sequence[LibraryTarget], refreshed: datetime) -> None:
        for target in targets:
            row = self.rows[target]
            self.rows[target] = StoredTargetMetadata(
                row.target, row.result, row.provider_instance_key, refreshed
            )


class _StubLookups:
    def __init__(self, updates: MetadataUpdates | Exception) -> None:
        self.updates = updates
        self.updates_calls: list[tuple[str, datetime]] = []

    def capable_keys(self, required: frozenset[str]) -> tuple[str, ...]:
        if required <= frozenset({"lookup", "series", "tvdb", "updates"}):
            return ("tvdb",)
        return ()

    def lookup(self, key: str, request: MetadataLookup) -> MetadataResult | None:
        del key, request
        return None

    def updated_since(self, key: str, since: datetime) -> MetadataUpdates:
        self.updates_calls.append((key, since))
        if isinstance(self.updates, Exception):
            raise self.updates
        return self.updates


def test_scheduled_refresh_skips_unchanged_series_but_rescans_and_bumps_checked() -> None:
    now = [datetime(2026, 6, 2, 12, 0, tzinfo=UTC)]
    twelve_hours_ago = now[0] - timedelta(hours=12)
    ten_days_ago = now[0] - timedelta(days=10)

    # 3 active shows (12h old): show-2 changed, show-1 & show-3 unchanged.
    # 1 dormant show (10d old): outside 7-day updates window -> refreshes directly
    # without widening the /updates since timestamp.
    presentations = [
        _series_presentation("show-1", date(2026, 6, 1)),
        _series_presentation("show-2", date(2026, 6, 1)),
        _series_presentation("show-3", date(2026, 6, 1)),
        _series_presentation("dormant", date(2026, 6, 1)),
    ]
    stored = _StubStored(
        {
            LibraryTarget("tv", "show-1"): _stored_series("show-1", 101, "tvdb", twelve_hours_ago),
            LibraryTarget("tv", "show-2"): _stored_series("show-2", 102, "tvdb", twelve_hours_ago),
            LibraryTarget("tv", "show-3"): _stored_series("show-3", 103, "tvdb", twelve_hours_ago),
            LibraryTarget("tv", "dormant"): _stored_series("dormant", 104, "tvdb", ten_days_ago),
        }
    )
    lookups = _StubLookups(MetadataUpdates((MetadataIdentifier("tvdb", "102"),)))
    refreshed_targets: list[LibraryTarget] = []
    scanned_targets: list[LibraryTarget] = []

    def refresher(target: LibraryTarget, fetch: CatalogFetch, moment: datetime) -> RefreshOutcome:
        del fetch
        refreshed_targets.append(target)
        stored.mark_checked((target,), moment)
        return RefreshOutcome(target, target.key, 0, 0)

    def rescan(target: LibraryTarget) -> ScanOutcome:
        scanned_targets.append(target)
        return ScanOutcome((), None)

    service = CatalogRefreshService(
        {"tv": refresher},
        lambda: presentations,
        lookups,
        stored,
        clock=lambda: now[0],
        rescan=rescan,
        mark_checked=stored.mark_checked,
    )

    result = service.refresh_many(None, StopSignal(Event()), scheduled=True)
    assert result["refreshed"] == 2
    assert result["skipped"] == 2
    assert set(refreshed_targets) == {
        LibraryTarget("tv", "show-2"),
        LibraryTarget("tv", "dormant"),
    }
    # All 4 shows were rescanned locally for missing files.
    assert len(scanned_targets) == 4
    # /updates was called once with twelve_hours_ago - 5m (NOT ten_days_ago).
    assert lookups.updates_calls == [("tvdb", twelve_hours_ago - timedelta(minutes=5))]
    # Unchanged shows had their refreshed timestamp advanced to now.
    assert stored.rows[LibraryTarget("tv", "show-1")].refreshed == now[0]
    assert stored.rows[LibraryTarget("tv", "show-3")].refreshed == now[0]

    # One hour later: nothing is due, so /updates is not called at all.
    now[0] += timedelta(hours=1)
    refreshed_targets.clear()
    lookups.updates_calls.clear()
    second = service.refresh_many(None, StopSignal(Event()), scheduled=True)
    assert second["refreshed"] == 0
    assert second["skipped"] == 4
    assert lookups.updates_calls == []

    # Manual refresh bypasses /updates and refreshes every named title directly.
    manual = service.refresh_many(None, StopSignal(Event()), scheduled=False)
    assert manual["refreshed"] == 4
    assert lookups.updates_calls == []


def test_updates_error_or_none_falls_back_to_direct_refresh() -> None:
    now = datetime(2026, 6, 2, 12, 0, tzinfo=UTC)
    twelve_hours_ago = now - timedelta(hours=12)
    presentations = [_series_presentation("show-1", date(2026, 6, 1))]

    for updates_outcome in (MetadataUpdates(None), ActivationError("tvdb down")):
        stored = _StubStored(
            {LibraryTarget("tv", "show-1"): _stored_series("show-1", 101, "tvdb", twelve_hours_ago)}
        )
        lookups = _StubLookups(updates_outcome)
        refreshed: list[LibraryTarget] = []

        def refresher(
            target: LibraryTarget,
            fetch: CatalogFetch,
            moment: datetime,
            bucket: list[LibraryTarget] = refreshed,
        ) -> RefreshOutcome:
            del fetch, moment
            bucket.append(target)
            return RefreshOutcome(target, target.key, 0, 0)

        service = CatalogRefreshService(
            {"tv": refresher},
            lambda: presentations,
            lookups,
            stored,
            clock=lambda: now,
            mark_checked=stored.mark_checked,
        )
        result = service.refresh_many(None, StopSignal(Event()), scheduled=True)
        assert result["refreshed"] == 1
        assert refreshed == [LibraryTarget("tv", "show-1")]


def test_host_scheduled_refresh_uses_tvdb_updates_end_to_end(tmp_path: Path) -> None:
    database = tmp_path / "solarr.db"
    root = tmp_path / "media"
    root.mkdir()
    paths_seen: list[str] = []

    class TvdbHandler(QuietHandler):
        def do_POST(self) -> None:
            body = json.dumps({"data": {"token": "jwt-token"}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            paths_seen.append(parsed.path)
            if parsed.path.endswith("/updates"):
                body = json.dumps(
                    {
                        "data": [{"entityType": "series", "recordId": 202}],
                        "links": {"next": None},
                    }
                ).encode()
            else:
                # /series/202/extended
                body = json.dumps(
                    {
                        "data": {
                            "id": 202,
                            "name": "Changed Show Updated",
                            "originalLanguage": "eng",
                            "firstAired": "2026-01-01",
                            "episodes": [
                                {
                                    "id": 20201,
                                    "seasonNumber": 1,
                                    "number": 1,
                                    "name": "Pilot",
                                    "aired": "2026-01-01",
                                }
                            ],
                        }
                    }
                ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    plugins = HostPlugins(
        metadata_providers=discover_metadata_providers(
            (entry_point("tvdb", "solarr.builtins.tvdb:definition", "solarr.metadata_providers"),)
        )
    )
    with serve(TvdbHandler) as url:
        app = create_app(database, API_KEY, plugins=plugins)
        with TestClient(app) as client:
            client.post(
                "/api/v1/root-folders", headers=HEADERS, json={"name": "media", "path": str(root)}
            ).raise_for_status()
            client.post(
                "/api/v1/metadata-providers",
                headers=HEADERS,
                json={
                    "key": "tvdb",
                    "name": "TheTVDB",
                    "plugin_id": "org.solarr.tvdb",
                    "configuration": {"api_key": "k", "base_url": url},
                },
            ).raise_for_status()
            recent_air = (datetime.now(UTC) - timedelta(days=2)).date()
            for slug, tvdb_id in (("unchanged", 201), ("changed", 202)):
                client.post(
                    "/api/v1/series",
                    headers=HEADERS,
                    json={
                        "key": slug,
                        "title": f"Show {slug}",
                        "tvdb_id": tvdb_id,
                        "details": {"path": str(root / slug), "root_folder": str(root)},
                        "episodes": [
                            {
                                "key": "s01e01",
                                "season": 1,
                                "number": 1,
                                "title": "Pilot",
                                "air_date": recent_air.isoformat(),
                            }
                        ],
                    },
                ).raise_for_status()

            runtime = app.state.runtime
            stale = datetime.now(UTC) - timedelta(hours=12)
            for slug, tvdb_id in (("unchanged", 201), ("changed", 202)):
                runtime.target_metadata.record(_stored_series(slug, tvdb_id, "tvdb", stale))

            paths_seen.clear()
            runtime.catalog_refresh.run_scheduled(StopSignal(Event()))

            assert paths_seen == ["/updates", "/series/202/extended"]
            refreshed_map = runtime.target_metadata.refreshed_all()
            assert refreshed_map[LibraryTarget("tv", "unchanged")] > stale
            assert refreshed_map[LibraryTarget("tv", "changed")] > stale
            changed_stored = runtime.target_metadata.get(LibraryTarget("tv", "changed"))
            assert changed_stored is not None
            assert changed_stored.result.title == "Changed Show Updated"
