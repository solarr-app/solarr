"""Host composition tests for the audiobook media type, and the acquisition opt-out."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.cli import _on_database
from solarr.library.media_types import MediaTypeDescriptor
from solarr.media import ClaimCoordinator, ClaimScopedModule, LibraryTarget
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import (
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_metadata_providers,
)
from solarr.quality.definitions import AUDIOBOOK_DOMAIN, QualityGroup, QualityProfile
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.folders import RootFolder
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    INDEXER_KIND,
    METADATA_PROVIDER_KIND,
    DownloadClientDefinition,
    DownloadHandle,
    DownloadRequest,
    DownloadState,
    DownloadStatus,
    FeedRequest,
    IndexerDefinition,
    IndexerQuery,
    MetadataAlternateTitle,
    MetadataCandidate,
    MetadataCredit,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
    Release,
)

from .conftest import enable_audiobooks, entry_point

HEADERS = {"X-Api-Key": "api-secret"}
NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

_FEED_REQUESTS: list[FeedRequest] = []
_SEARCH_QUERIES: list[IndexerQuery] = []
_FEED_RELEASES: tuple[Release, ...] = ()
_SEARCH_RELEASES: tuple[Release, ...] = ()
_GRABBED: list[DownloadRequest] = []
_METADATA_CATALOG: dict[tuple[str, str], MetadataResult] = {}
_METADATA_SEARCH_RESULTS: tuple[MetadataCandidate, ...] = ()


class _RecordingIndexer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ready")

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        _SEARCH_QUERIES.append(query)
        return _SEARCH_RELEASES

    def search_with_timeout(self, query: IndexerQuery, _timeout: float) -> tuple[Release, ...]:
        return self.search(query)

    def recent(self, request: FeedRequest, timeout: float) -> tuple[Release, ...]:
        del timeout
        _FEED_REQUESTS.append(request)
        return _FEED_RELEASES


class _RecordingDownloadClient:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ready")

    def add(self, request: DownloadRequest) -> DownloadHandle:
        _GRABBED.append(request)
        return DownloadHandle(f"dl-{len(_GRABBED)}")

    def add_with_timeout(self, request: DownloadRequest, _timeout: float) -> DownloadHandle:
        return self.add(request)

    def status(self, handle: DownloadHandle) -> DownloadStatus:
        return DownloadStatus(handle, DownloadState.DOWNLOADING, "downloading")

    def remove(self, handle: DownloadHandle, *, delete_data: bool = False) -> None:
        del handle, delete_data


class _CatalogMetadataProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ready")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return _METADATA_SEARCH_RESULTS

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        return _METADATA_CATALOG.get((request.identifier.namespace, request.identifier.value))


indexer_definition = IndexerDefinition(
    PluginManifest(
        "tests.audiobook_host.indexer",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search", "rss"}),
        (),
        kind=INDEXER_KIND,
    ),
    _RecordingIndexer,
)

download_client_definition = DownloadClientDefinition(
    PluginManifest(
        "tests.audiobook_host.client",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "download", "torrent", "usenet"}),
        (),
        kind=DOWNLOAD_CLIENT_KIND,
    ),
    _RecordingDownloadClient,
)

metadata_definition = MetadataProviderDefinition(
    PluginManifest(
        "tests.audiobook_host.metadata",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "audiobook", "audible"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _CatalogMetadataProvider,
)


def _plugins() -> HostPlugins:
    return HostPlugins(
        indexers=discover_indexers(
            (
                entry_point(
                    "recording-indexer",
                    "tests.test_audiobook_host:indexer_definition",
                    "solarr.indexers",
                ),
            )
        ),
        download_clients=discover_download_clients(
            (
                entry_point(
                    "recording-client",
                    "tests.test_audiobook_host:download_client_definition",
                    "solarr.download_clients",
                ),
            )
        ),
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "catalog-metadata",
                    "tests.test_audiobook_host:metadata_definition",
                    "solarr.metadata_providers",
                ),
            )
        ),
        channel=InProcessPluginChannel(),
    )


def _dune_movie() -> MetadataResult:
    return MetadataResult(
        kind=MetadataKind.MOVIE,
        title="Dune",
        year=2021,
        identifiers=(
            MetadataIdentifier("tmdb", "438631"),
            MetadataIdentifier("imdb", "tt1160419"),
        ),
        release_date=date(2021, 10, 22),
        digital_release=date(2021, 10, 22),
    )


def _dune_audiobook(
    region: str = "com",
    asin: str = "B002V1OF70",
    *,
    title: str = "Dune",
    year: int = 1965,
) -> MetadataResult:
    return MetadataResult(
        kind=MetadataKind.AUDIOBOOK,
        title=title,
        year=year,
        identifiers=(MetadataIdentifier("audible", f"{region}:{asin}"),),
        credits=(
            MetadataCredit("author", "Frank Herbert"),
            MetadataCredit("narrator", "Scott Brick"),
        ),
        release_date=date(2007, 1, 2),
        abridged=False,
        runtime_minutes=1262,
    )


def _configure_providers(database: Path, *, with_metadata: bool = False) -> None:
    enable_audiobooks(database)
    engine = create_library_engine(database)
    try:
        PluginInstanceStore(engine, kind=INDEXER_KIND).add(
            PluginInstance(None, "feed", "Feed", "tests.audiobook_host.indexer", 1, {})
        )
        PluginInstanceStore(engine, kind=DOWNLOAD_CLIENT_KIND).add(
            PluginInstance(None, "client", "Client", "tests.audiobook_host.client", 1, {})
        )
        if with_metadata:
            PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND).add(
                PluginInstance(
                    None,
                    "audible-test",
                    "Audible Test",
                    "tests.audiobook_host.metadata",
                    1,
                    {},
                )
            )
    finally:
        engine.dispose()


def _seed_profiles(runtime: Runtime) -> tuple[str, str]:
    existing = {profile.key for profile in runtime.profiles.list()}
    if "video-hd" not in existing:
        runtime.profiles.add(
            QualityProfile(
                None,
                "video-hd",
                "Video HD",
                (QualityGroup(("bluray-1080p",)),),
            )
        )
    if "audio-std" not in existing:
        runtime.profiles.add(
            QualityProfile(
                None,
                "audio-std",
                "Audio Std",
                (QualityGroup(("m4b-standard",)), QualityGroup(("m4b-high",))),
                domain=AUDIOBOOK_DOMAIN,
            )
        )
    return "video-hd", "audio-std"


def _seed_dune_pair(app: FastAPI, root_path: Path) -> tuple[LibraryTarget, LibraryTarget]:
    root_path.mkdir(parents=True, exist_ok=True)
    root = str(root_path)
    runtime = cast(Runtime, app.state.runtime)
    video_profile, audio_profile = _seed_profiles(runtime)
    runtime.root_folders.add(RootFolder(None, root))
    movie = runtime.library_writes.add_movie(
        _dune_movie(),
        owner="movie",
        provider_instance_key="tmdb",
        refreshed=NOW,
        root_folder_key=root,
        profile_key=video_profile,
        path=f"{root}/Dune (2021)",
        monitored=True,
    )
    audiobook = runtime.library_writes.add_audiobook(
        _dune_audiobook(),
        owner="audiobook",
        provider_instance_key="audible-test",
        refreshed=NOW,
        root_folder_key=root,
        profile_key=audio_profile,
        path=f"{root}/Frank Herbert/Dune {{Scott Brick}}",
        monitored=True,
    )
    return movie.target, audiobook.target


def _opt_out_of_acquisition(monkeypatch: pytest.MonkeyPatch) -> None:
    """Compose the third kind as one that is never searched for, to keep that gate covered."""

    def descriptor(*, owner: str, **bindings: Any) -> MediaTypeDescriptor:
        built = MediaTypeDescriptor(owner=owner, **bindings)
        return replace(built, acquisition_enabled=False) if owner == "audiobook" else built

    monkeypatch.setattr("solarr.api.services.MediaTypeDescriptor", descriptor)


def _reset_recordings() -> None:
    global _FEED_RELEASES, _SEARCH_RELEASES, _METADATA_SEARCH_RESULTS
    _FEED_REQUESTS.clear()
    _SEARCH_QUERIES.clear()
    _FEED_RELEASES = ()
    _SEARCH_RELEASES = ()
    _GRABBED.clear()
    _METADATA_CATALOG.clear()
    _METADATA_SEARCH_RESULTS = ()


def _table_count(database: Path, table: str) -> int:
    with sqlite3.connect(database) as connection:
        row = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        return int(row[0]) if row is not None else 0


@pytest.mark.parametrize(
    "movie_categories",
    [(5070,), (8010,), ()],
)
def test_search_sweep_upgrade_run_and_rss_sync_skip_audiobooks_and_isolate_category_3030(
    tmp_path: Path, movie_categories: tuple[int, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    global _FEED_RELEASES, _SEARCH_RELEASES
    _opt_out_of_acquisition(monkeypatch)
    _reset_recordings()
    _SEARCH_RELEASES = ()
    database = tmp_path / "library.db"
    _configure_providers(database)
    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        movie_target, audiobook_target = _seed_dune_pair(app, tmp_path / "library")

        # Sweep skips the monitored audiobook without failing and only searches the movie.
        sweep_summary = runtime.search_sweep.run()
        assert "1 of 1 due item" in sweep_summary
        assert len(_SEARCH_QUERIES) >= 1
        assert all(3030 not in query.categories for query in _SEARCH_QUERIES)

        # Mixed UpgradeService.run() also skips the audiobook without failing.
        _SEARCH_QUERIES.clear()
        records = runtime.upgrades.run()
        assert all(record.target != audiobook_target for record in records)
        assert {record.target for record in records} == {movie_target}
        assert all(3030 not in query.categories for query in _SEARCH_QUERIES)

        # RSS pass 1: unsolicited 3030 and 3000+3030 Dune releases yield zero claims/grabs.
        _FEED_RELEASES = (
            Release(
                "Dune.2021.1080p.BluRay.x264-AB1",
                "http://feed.invalid/t/ab1.torrent",
                protocol="torrent",
                categories=(3030,),
            ),
            Release(
                "Dune.2021.1080p.BluRay.x264-AB2",
                "http://feed.invalid/t/ab2.torrent",
                protocol="torrent",
                categories=(3000, 3030),
            ),
        )
        blocked_summary = runtime.rss_sync.run()
        assert _FEED_REQUESTS[-1].categories == (2000, 5000)
        assert _GRABBED == []
        assert "0 of 0 matches judged" in blocked_summary

        # RSS pass 2: anime, unknown, and uncategorized Dune movie releases still grab the movie.
        movie_release = Release(
            "Dune.2021.1080p.BluRay.x264-MOV",
            "http://feed.invalid/t/mov.torrent",
            protocol="torrent",
            categories=movie_categories,
        )
        _FEED_RELEASES = (movie_release,)
        matched_summary = runtime.rss_sync.run()
        assert _FEED_REQUESTS[-1].categories == (2000, 5000)
        assert "1 grabbed" in matched_summary
        assert [req.release.title for req in _GRABBED] == [movie_release.title]
        assert not any(
            record.target == audiobook_target
            for record in runtime.acquisitions.list(rejections=True)
        )


def test_direct_search_candidates_grab_and_operations_refuse_opted_out_media_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_out_of_acquisition(monkeypatch)
    _reset_recordings()
    database = tmp_path / "library.db"
    _configure_providers(database)
    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app) as client:
        runtime = cast(Runtime, app.state.runtime)
        _movie_target, audiobook_target = _seed_dune_pair(app, tmp_path / "library")
        spec = f"{audiobook_target.owner}/{audiobook_target.key}"

        acq = client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": spec, "items": ["default"]},
        )
        op = client.post(
            "/api/v1/search-operations",
            headers=HEADERS,
            json={"target": spec, "items": ["default"]},
        )
        releases = client.get(
            "/api/v1/releases",
            headers=HEADERS,
            params={"target": spec, "items": ["default"]},
        )

        assert acq.status_code == 422, acq.text
        assert op.status_code == 422, op.text
        assert releases.status_code == 422, releases.text
        assert "disabled" in acq.json()["detail"].lower()
        assert "disabled" in op.json()["detail"].lower()
        assert "disabled" in releases.json()["detail"].lower()

        with pytest.raises(ValueError, match="disabled"):
            runtime.acquisitions.grab(
                audiobook_target,
                ("default",),
                Release("Dune.m4b", "http://feed.invalid/t/ab.torrent", protocol="torrent"),
                "feed",
            )

        assert _table_count(database, "search_operations") == 0
        assert _table_count(database, "acquisitions") == 0


def test_audiobook_targets_and_profiles_never_leak_to_sonarr_or_radarr_compat(
    tmp_path: Path,
) -> None:
    _reset_recordings()
    database = tmp_path / "library.db"
    enable_audiobooks(database)
    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app) as client:
        runtime = cast(Runtime, app.state.runtime)
        _movie_target, audiobook_target = _seed_dune_pair(app, tmp_path / "library")
        runtime.profiles.add(
            QualityProfile(
                None,
                "audio-hq",
                "Audio HQ",
                (QualityGroup(("m4b-high",)),),
                domain=AUDIOBOOK_DOMAIN,
            )
        )
        runtime.profiles.assign(audiobook_target, "audio-hq")

        # Read compat endpoints on both surfaces.
        for path in (
            "/sonarr/api/v3/series",
            "/sonarr/api/v3/qualityprofile",
            "/sonarr/api/v3/customformat",
            "/radarr/api/v3/qualityprofile",
            "/radarr/api/v3/customformat",
        ):
            answer = client.get(path, headers=HEADERS)
            assert answer.status_code == 200, (path, answer.text)
            assert "Audio HQ" not in answer.text
            assert "audio-hq" not in answer.text
            assert "Audio Std" not in answer.text
            assert "audio-std" not in answer.text
            assert audiobook_target.key not in answer.text

        movies = client.get("/radarr/api/v3/movie", headers=HEADERS)
        assert movies.status_code == 200, movies.text
        assert [row["title"] for row in movies.json()] == ["Dune"]
        assert audiobook_target.key not in movies.text

        with sqlite3.connect(database) as connection:
            leaked = connection.execute(
                "SELECT surface, resource, remote_id, native_key FROM compat_resource_ids "
                "WHERE native_key LIKE 'audiobook/%' "
                "OR native_key = ? "
                "OR native_key IN ('audio-std', 'audio-hq', 'default-audiobook')",
                (audiobook_target.key,),
            ).fetchall()
        assert leaked == []


def test_discovery_disambiguates_colliding_audiobook_folders_and_routes_and_cli_use_registry(
    tmp_path: Path,
) -> None:
    import argparse

    _reset_recordings()
    us = _dune_audiobook("com", "B00US00001")
    de = _dune_audiobook("de", "B00US00001")
    _METADATA_CATALOG[("audible", "com:B00US00001")] = us
    _METADATA_CATALOG[("audible", "de:B00US00001")] = de

    database = tmp_path / "library.db"
    root_path = tmp_path / "library"
    root_path.mkdir(parents=True, exist_ok=True)
    root = str(root_path)
    _configure_providers(database, with_metadata=True)
    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app) as client:
        runtime = cast(Runtime, app.state.runtime)
        _video_profile, audio_profile = _seed_profiles(runtime)
        runtime.root_folders.add(RootFolder(None, root))

        first = runtime.discovery.add(
            "audiobook",
            MetadataIdentifier("audible", "com:B00US00001"),
            root_folder_key=root,
            profile_key=audio_profile,
        )
        second = runtime.discovery.add(
            "audiobook",
            MetadataIdentifier("audible", "de:B00US00001"),
            root_folder_key=root,
            profile_key=audio_profile,
        )
        assert first.created and second.created
        first_details = runtime.details.get(first.target)
        second_details = runtime.details.get(second.target)
        assert first_details is not None and second_details is not None
        assert first_details.path == f"{root}/Frank Herbert/Dune {{Scott Brick}} [B00US00001]"
        assert second_details.path == f"{first_details.path} [de-B00US00001]"

        resolved = client.post(
            "/api/v1/resolve-path",
            headers=HEADERS,
            json={"input": f"{root}/Frank Herbert/Dune {{Scott Brick}} [B00US00001]/Dune.m4b"},
        )
        assert resolved.status_code == 200, resolved.text
        assert {claim["target"] for claim in resolved.json()["claims"]} == {
            f"{added.target.owner}/{added.target.key}" for added in (first, second)
        }

        assert runtime.media_types.owners == ("movie", "tv", "audiobook")
        assert tuple(m.owner for m in runtime.media_types.acquirable_modules()) == (
            "movie",
            "tv",
            "audiobook",
        )
        assert runtime.media_types.acquisition_enabled_for("movie") is True
        assert runtime.media_types.acquisition_enabled_for("tv") is True
        assert runtime.media_types.acquisition_enabled_for("audiobook") is True
        assert "audiobook" in runtime.naming.owners()

    # Offline CLI helpers expose audiobook resolution and definitions.
    defs = _on_database(
        argparse.Namespace(kind="quality-profile", action="definitions"),
        "quality-profile",
        database,
    )
    assert isinstance(defs, list)
    assert any(item["id"] == "m4b-high" for item in defs)
    cli_resolved = _on_database(
        argparse.Namespace(
            kind="resolve-path",
            release=f"{root}/Frank Herbert/Dune {{Scott Brick}} [B00US00001]/Dune.m4b",
            target=[],
        ),
        "resolve-path",
        database,
    )
    assert isinstance(cli_resolved, dict)
    assert len(cast(list[object], cli_resolved["claims"])) == 2


def test_quality_profiles_and_definitions_expose_and_preserve_domain(tmp_path: Path) -> None:
    _reset_recordings()
    database = tmp_path / "library.db"
    enable_audiobooks(database)
    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app) as client:
        movie_target, audiobook_target = _seed_dune_pair(app, tmp_path / "library")

        definitions = client.get("/api/v1/quality-definitions", headers=HEADERS)
        assert definitions.status_code == 200, definitions.text
        def_rows = definitions.json()
        domains = [row["domain"] for row in def_rows]
        first_audio = domains.index("audiobook")
        assert set(domains[:first_audio]) == {"video"}
        assert set(domains[first_audio:]) == {"audiobook"}
        assert any(row["domain"] == "video" and row["id"] == "bluray-1080p" for row in def_rows)
        assert any(row["domain"] == "audiobook" and row["id"] == "m4b-high" for row in def_rows)

        created = client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={
                "key": "audio-lossless",
                "name": "Audio Lossless",
                "domain": "audiobook",
                "groups": [["m4b-high"], ["flac"]],
            },
        )
        assert created.status_code == 201, created.text
        assert created.json()["domain"] == "audiobook"

        updated = client.put(
            "/api/v1/quality-profiles/audio-lossless",
            headers=HEADERS,
            json={
                "name": "Audio Preferred",
                "groups": [["m4b-standard"], ["m4b-high"], ["flac"]],
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["domain"] == "audiobook"
        assert updated.json()["name"] == "Audio Preferred"

        mismatched = client.put(
            "/api/v1/quality-profiles/audio-lossless",
            headers=HEADERS,
            json={
                "name": "Audio Preferred",
                "domain": "video",
                "groups": [["bluray-1080p"]],
            },
        )
        assert mismatched.status_code == 422, mismatched.text

        reserved_audio = client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={
                "key": "default-audiobook",
                "name": "Reserved Audio",
                "domain": "audiobook",
                "groups": [["m4b-high"]],
            },
        )
        assert reserved_audio.status_code == 422, reserved_audio.text

        derived_audio = client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={
                "name": "Default Audiobook",
                "domain": "audiobook",
                "groups": [["m4b-high"]],
            },
        )
        assert derived_audio.status_code == 201, derived_audio.text
        assert derived_audio.json()["key"] == "default-audiobook-2"

        audio_to_movie = client.put(
            "/api/v1/quality-profile-assignments",
            headers=HEADERS,
            json={
                "target": f"{movie_target.owner}/{movie_target.key}",
                "profile": "audio-lossless",
            },
        )
        assert audio_to_movie.status_code == 422, audio_to_movie.text

        video_to_audio = client.put(
            "/api/v1/quality-profile-assignments",
            headers=HEADERS,
            json={
                "target": f"{audiobook_target.owner}/{audiobook_target.key}",
                "profile": "video-hd",
            },
        )
        assert video_to_audio.status_code == 422, video_to_audio.text

        unknown_create = client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={
                "key": "podcast-profile",
                "name": "Podcast Profile",
                "domain": "podcast",
                "groups": [["mp3-standard"]],
            },
        )
        assert unknown_create.status_code == 422, unknown_create.text

        unknown_update = client.put(
            "/api/v1/quality-profiles/audio-lossless",
            headers=HEADERS,
            json={
                "name": "Audio Preferred",
                "domain": "podcast",
                "groups": [["m4b-high"]],
            },
        )
        assert unknown_update.status_code == 422, unknown_update.text


def test_media_kinds_and_metadata_search_expose_audiobook_fields(tmp_path: Path) -> None:
    global _METADATA_SEARCH_RESULTS
    _reset_recordings()
    _METADATA_SEARCH_RESULTS = (
        MetadataCandidate(
            kind=MetadataKind.AUDIOBOOK,
            identifier=MetadataIdentifier("audible", "com:B002V1OF70"),
            title="Dune",
            year=2007,
            authors=("Frank Herbert",),
            narrators=("Scott Brick", "Orlagh Cassidy"),
            abridged=False,
        ),
    )
    database = tmp_path / "library.db"
    _configure_providers(database, with_metadata=True)
    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app) as client:
        kinds = client.get("/api/v1/media-kinds", headers=HEADERS)
        assert kinds.status_code == 200, kinds.text
        assert kinds.json() == [
            {
                "id": "movie",
                "presentation_kind": "movie",
                "quality_domain": "video",
                "acquisition_enabled": True,
                "enabled": True,
                "optional": False,
                "cover_aspect": "poster",
                "default_library_views": {
                    "table_columns": ["year", "items", "files", "missing", "monitored"],
                    "list_facts": ["files", "missing"],
                    "poster_facts": [],
                },
            },
            {
                "id": "tv",
                "presentation_kind": "series",
                "quality_domain": "video",
                "acquisition_enabled": True,
                "enabled": True,
                "optional": False,
                "cover_aspect": "poster",
                "default_library_views": {
                    "table_columns": ["year", "items", "files", "missing", "monitored"],
                    "list_facts": ["files", "missing"],
                    "poster_facts": [],
                },
            },
            {
                "id": "audiobook",
                "presentation_kind": "audiobook",
                "quality_domain": "audiobook",
                "acquisition_enabled": True,
                "enabled": True,
                "optional": True,
                "cover_aspect": "square",
                "default_library_views": {
                    "table_columns": [
                        "author",
                        "narrator",
                        "runtime",
                        "year",
                        "files",
                        "monitored",
                    ],
                    "list_facts": ["author", "narrator", "runtime", "files", "missing"],
                    "poster_facts": ["author", "narrator", "runtime"],
                },
            },
        ]

        answer = client.get(
            "/api/v1/metadata/search",
            headers=HEADERS,
            params={"query": "Dune", "kind": "audiobook"},
        )
        assert answer.status_code == 200, answer.text
        (candidate,) = answer.json()["candidates"]
        assert candidate["kind"] == "audiobook"
        assert candidate["authors"] == ["Frank Herbert"]
        assert candidate["narrators"] == ["Scott Brick", "Orlagh Cassidy"]
        assert candidate["abridged"] is False


screen_definition = MetadataProviderDefinition(
    PluginManifest(
        "tests.audiobook_host.screen",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "movie", "series", "tmdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _CatalogMetadataProvider,
)


def _screen_plugins() -> HostPlugins:
    plugins = _plugins()
    return replace(
        plugins,
        metadata_providers=discover_metadata_providers(
            tuple(
                entry_point(
                    name,
                    f"tests.test_audiobook_host:{name}_definition",
                    "solarr.metadata_providers",
                )
                for name in ("metadata", "screen")
            )
        ),
    )


@pytest.mark.parametrize("with_audible", [False, True])
def test_a_search_naming_no_kind_asks_for_audiobooks_too(
    tmp_path: Path, with_audible: bool
) -> None:
    global _METADATA_SEARCH_RESULTS
    _reset_recordings()
    database = tmp_path / "library.db"
    _configure_providers(database, with_metadata=with_audible)
    engine = create_library_engine(database)
    try:
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND).add(
            PluginInstance(None, "screen", "Screen", "tests.audiobook_host.screen", 1, {})
        )
    finally:
        engine.dispose()
    _METADATA_SEARCH_RESULTS = tuple(
        MetadataCandidate(kind, MetadataIdentifier(namespace, value), "Dune", year=year)
        for kind, namespace, value, year in (
            (MetadataKind.MOVIE, "tmdb", "438631", 2021),
            (MetadataKind.AUDIOBOOK, "audible", "com:B002V1OF70", 2007),
        )
    )
    app = create_app(database, "api-secret", plugins=_screen_plugins())
    with TestClient(app) as client:

        def search(**params: str) -> dict[str, object]:
            answer = client.get(
                "/api/v1/metadata/search", headers=HEADERS, params={"query": "Dune", **params}
            )
            assert answer.status_code == 200, answer.text
            return answer.json()

        unfiltered = search()
        missing = cast(list[dict[str, str]], unfiltered["unavailable"])
        hits = [hit["kind"] for hit in cast(list[dict[str, str]], unfiltered["candidates"])]
        if with_audible:
            assert (hits, missing) == (["movie", "audiobook"], [])
        else:
            assert hits == ["movie"]
            assert [entry["kind"] for entry in missing] == ["audiobook"]

        asked = search(kind="audiobook")
        kinds = [hit["kind"] for hit in cast(list[dict[str, str]], asked["candidates"])]
        reasons = cast(list[dict[str, str]], asked["unavailable"])
        if with_audible:
            assert (kinds, reasons) == (["audiobook"], [])
        else:
            assert kinds == []
            assert [entry["kind"] for entry in reasons] == ["audiobook"]


def test_the_default_video_key_cannot_be_taken_by_another_domain(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    with TestClient(create_app(database, "api-secret")) as client:
        body = {
            "key": "default",
            "name": "Books",
            "items": [{"qualities": ["m4b-high"]}],
        }
        refused = client.post(
            "/api/v1/quality-profiles", headers=HEADERS, json={**body, "domain": "audiobook"}
        )
        assert refused.status_code == 422, refused.text
        held = client.get("/api/v1/quality-profiles/default", headers=HEADERS)
        assert held.status_code == 404 or held.json()["domain"] == "video"


def test_audible_subtitle_survives_add_refresh_and_restart(tmp_path: Path) -> None:
    _reset_recordings()
    database = tmp_path / "library.db"
    _configure_providers(database, with_metadata=True)

    def answer(subtitle: str) -> MetadataResult:
        result = replace(
            _dune_audiobook(),
            alternate_titles=(MetadataAlternateTitle(f"Dune: {subtitle}", "audible"),),
        )
        _METADATA_CATALOG[("audible", "com:B002V1OF70")] = result
        return result

    def assert_read(runtime: Runtime, target: LibraryTarget) -> None:
        assert runtime.library.audiobook_record(target).aliases == ("Dune: The Desert Planet",)
        module = runtime.media_types.module_for("audiobook")
        assert module is not None
        name = "Frank Herbert - Dune: The Desert Planet [M4B]"
        claims = ClaimCoordinator((module,)).resolve(name, scope=(target,))
        assert isinstance(module, ClaimScopedModule)
        (claim,) = claims
        assert module.claim_refusal(claim, frozenset(claim.items), NOW.date()) is None

    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        root = tmp_path / "library"
        root.mkdir()
        _video, audio = _seed_profiles(runtime)
        runtime.root_folders.add(RootFolder(None, str(root)))
        target = runtime.library_writes.add_audiobook(
            answer("Book One"),
            owner="audiobook",
            provider_instance_key="audible-test",
            refreshed=NOW,
            root_folder_key=str(root),
            profile_key=audio,
            path=f"{root}/Dune",
        ).target
        assert runtime.library.audiobook_record(target).aliases == ("Dune: Book One",)

        answer("The Desert Planet")
        runtime.catalog_refresh.refresh(target)
        assert_read(runtime, target)

    restarted = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(restarted):
        runtime = cast(Runtime, restarted.state.runtime)
        assert_read(runtime, target)


def test_unreadable_metadata_costs_a_book_only_its_aliases(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _reset_recordings()
    database = tmp_path / "library.db"
    enable_audiobooks(database)
    app = create_app(database, "api-secret", plugins=_plugins())
    with TestClient(app):
        _movie_target, target = _seed_dune_pair(app, tmp_path / "library")
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE target_metadata SET result_json = '{' WHERE owner = 'audiobook'")
    engine = create_library_engine(database)
    try:
        with caplog.at_level("INFO", logger="solarr.storage.metadata"):
            assert LibraryStore(engine=engine).audiobook_record(target).aliases == ()
    finally:
        engine.dispose()
    assert target.key in caplog.text
