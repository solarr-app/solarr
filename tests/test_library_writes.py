from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from solarr.events import EventBus, TargetAdded
from solarr.host import WriteCoordinator
from solarr.library_writes import LibraryWriteService
from solarr.quality import DEFAULT_PROFILE
from solarr.storage import (
    ItemMonitoringStore,
    LibraryStore,
    QualityProfileStore,
    RootFolder,
    RootFolderStore,
    StoredTargetMetadata,
    TargetDetailStore,
    TargetMetadataStore,
    create_library_engine,
    migrate,
)
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataAlternateTitle,
    MetadataCollection,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataRating,
    MetadataResult,
)
from tests.conftest import refuse_writes


def _engine(tmp_path: Path) -> Engine:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    RootFolderStore(engine).add(RootFolder(None, "/media"))
    QualityProfileStore(engine).add(DEFAULT_PROFILE)
    return engine


def _movie() -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        "Blade Runner",
        (MetadataIdentifier("tmdb", "78"), MetadataIdentifier("imdb", "tt0083658")),
        original_title="Blade Runner",
        original_language="en",
        year=1982,
        overview="A blade runner must pursue and terminate replicants.",
        runtime_minutes=117,
        genres=("Science Fiction",),
        alternate_titles=(MetadataAlternateTitle("Blade Runner: The Final Cut", "tmdb"),),
        status="released",
        theatrical_release=date(1982, 6, 25),
        images=(MetadataImage("poster", "https://images.invalid/poster.jpg"),),
        website="https://example.invalid/blade-runner",
        studio="Warner Bros.",
        certification="R",
        keywords=("replicant",),
        ratings=(MetadataRating("tmdb", 8.2, 14000),),
        collection=MetadataCollection(
            "Blade Runner Collection", MetadataIdentifier("tmdb", "422837")
        ),
        popularity=95.5,
    )


def _series() -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "Show Name",
        (MetadataIdentifier("tvdb", "123"), MetadataIdentifier("imdb", "tt1234567")),
        year=2024,
        alternate_titles=(MetadataAlternateTitle("Show Alias", "tvdb"),),
        network="Network",
        original_country="US",
        episodes=(
            EpisodeMetadata(
                MetadataIdentifier("tvdb", "1001"),
                1,
                1,
                "Pilot",
                date(2024, 1, 1),
                1,
                "The beginning.",
                45,
            ),
            EpisodeMetadata(
                MetadataIdentifier("tvdb", "1002"),
                1,
                2,
                "Second",
                date(2024, 1, 8),
                2,
            ),
        ),
    )


def test_atomic_library_writes_round_trip_every_stored_fact(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    service = LibraryWriteService(engine, WriteCoordinator())
    refreshed = datetime(2026, 8, 23, 10, 30, tzinfo=UTC)

    movie = service.add_movie(
        _movie(),
        owner="movie",
        provider_instance_key="tmdb-main",
        refreshed=refreshed,
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Blade Runner (1982)",
        monitored=False,
        item_monitoring=True,
    )
    series = service.add_series(
        _series(),
        owner="tv",
        provider_instance_key="tvdb-main",
        refreshed=refreshed,
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Show Name",
        item_monitoring={
            service_key: monitored
            for service_key, monitored in zip(
                (
                    "item:v1:W1sidHZkYiIsIjEwMDEiXV0",
                    "item:v1:W1sidHZkYiIsIjEwMDIiXV0",
                ),
                (True, False),
                strict=True,
            )
        },
    )

    assert LibraryStore(engine=engine).movie_record(movie.target) == movie
    assert LibraryStore(engine=engine).tv_record(series.target) == series
    assert series.original_country == "US"
    details = TargetDetailStore(engine)
    movie_details = details.get(movie.target)
    assert movie_details is not None
    assert movie_details.path == "/media/Blade Runner (1982)"
    assert movie_details.monitored is False
    series_details = details.get(series.target)
    assert series_details is not None
    assert series_details.root_folder == "/media"
    profiles = QualityProfileStore(engine)
    assert profiles.assignment(movie.target) == DEFAULT_PROFILE.key
    assert profiles.assignment(series.target) == DEFAULT_PROFILE.key
    monitoring = ItemMonitoringStore(engine)
    assert monitoring.get(movie.target, movie.editions[0].item.key) is True
    assert tuple(state.monitored for state in monitoring.list(series.target)) == (True, False)
    metadata = TargetMetadataStore(engine)
    assert metadata.get(movie.target) == StoredTargetMetadata(
        movie.target, _movie(), "tmdb-main", refreshed
    )
    assert metadata.get(series.target) == StoredTargetMetadata(
        series.target, _series(), "tvdb-main", refreshed
    )

    with sqlite3.connect(tmp_path / "library.db") as connection:
        resources = connection.execute(
            "SELECT resource FROM compat_resource_ids WHERE native_key LIKE ? ORDER BY resource",
            (f"%/{series.target.key}%",),
        ).fetchall()
    assert resources == [("episode",), ("episode",), ("series",)]


def test_a_metadata_document_stored_before_the_country_reads_as_unknown(tmp_path: Path) -> None:
    """``original_country`` was added to the strict document; one written
    before it has no such key and must still load."""

    engine = _engine(tmp_path)
    series = LibraryWriteService(engine, WriteCoordinator()).add_series(
        _series(),
        owner="tv",
        provider_instance_key="tvdb-main",
        refreshed=datetime(2026, 8, 23, tzinfo=UTC),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Show Name",
    )
    with sqlite3.connect(tmp_path / "library.db") as connection:
        connection.execute(
            "UPDATE target_metadata SET result_json = json_remove(result_json, '$.original_country')"
        )

    stored = TargetMetadataStore(engine).get(series.target)

    assert stored is not None
    assert stored.result == replace(_series(), original_country="")


def test_movie_add_ignores_duplicate_normalized_aliases_but_preserves_metadata(
    tmp_path: Path,
) -> None:
    engine = _engine(tmp_path)
    service = LibraryWriteService(engine, WriteCoordinator())
    duplicate = MetadataAlternateTitle("Blade-Runner", "tmdb")
    repeated = MetadataAlternateTitle("Blade Runner: The Final Cut!", "tmdb")
    unicode_alias = MetadataAlternateTitle("วิญญาณตามติด หลุดจากนรก", "tmdb")
    metadata = replace(
        _movie(),
        alternate_titles=(*_movie().alternate_titles, duplicate, repeated, unicode_alias),
    )

    movie = service.add_movie(
        metadata,
        owner="movie",
        provider_instance_key="tmdb-main",
        refreshed=datetime(2026, 8, 25, tzinfo=UTC),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Blade Runner (1982)",
    )

    assert movie.aliases == (
        "Blade Runner: The Final Cut",
        "วิญญาณตามติด หลุดจากนรก",
    )
    stored = TargetMetadataStore(engine).get(movie.target)
    assert stored is not None
    assert stored.result.alternate_titles == metadata.alternate_titles


def test_series_add_prioritizes_original_title_and_keeps_distinct_provider_aliases(
    tmp_path: Path,
) -> None:
    engine = _engine(tmp_path)
    service = LibraryWriteService(engine, WriteCoordinator())
    metadata = replace(
        _series(),
        original_title="최애의 사원",
        alternate_titles=(
            MetadataAlternateTitle("Show-Name", "tvdb"),
            MetadataAlternateTitle("Show Alias", "tvdb"),
            MetadataAlternateTitle("Show Alias!", "tvdb"),
            MetadataAlternateTitle("최애의 사원", "tvdb"),
            MetadataAlternateTitle("!!!", "tvdb"),
            MetadataAlternateTitle("9-1-1", "tvdb"),
        ),
    )

    series = service.add_series(
        metadata,
        owner="tv",
        provider_instance_key="tvdb-main",
        refreshed=datetime(2026, 10, 10, tzinfo=UTC),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Show Name",
    )

    assert tuple(alias.title for alias in series.aliases) == ("최애의 사원", "Show Alias")
    stored = TargetMetadataStore(engine).get(series.target)
    assert stored is not None
    assert stored.result.original_title == metadata.original_title
    assert stored.result.alternate_titles == metadata.alternate_titles


def _assert_no_target_rows(database: Path) -> None:
    target_tables = (
        "library_targets",
        "movie_targets",
        "movie_editions",
        "target_details",
        "target_quality_profiles",
        "item_monitoring",
        "target_metadata",
    )
    with sqlite3.connect(database) as connection:
        for table in target_tables:
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
        # The two default-profile projections predate the attempted target.
        assert connection.execute("SELECT count(*) FROM compat_resource_ids").fetchone() == (2,)


def test_failure_after_detail_write_rolls_back_every_projection(
    tmp_path: Path,
) -> None:
    engine = _engine(tmp_path)
    service = LibraryWriteService(engine, WriteCoordinator())
    refuse_writes(tmp_path / "library.db", "target_details", "injected after details")
    with pytest.raises(IntegrityError, match="after details"):
        service.add_movie(
            _movie(),
            owner="movie",
            provider_instance_key="tmdb-main",
            refreshed=datetime.now(UTC),
            root_folder_key="/media",
            profile_key=DEFAULT_PROFILE.key,
            path="/media/Blade Runner",
        )

    _assert_no_target_rows(tmp_path / "library.db")


def test_failure_after_metadata_write_rolls_back_every_projection(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    service = LibraryWriteService(engine, WriteCoordinator())
    refuse_writes(tmp_path / "library.db", "target_metadata", "injected after metadata")
    with pytest.raises(IntegrityError, match="after metadata"):
        service.add_movie(
            _movie(),
            owner="movie",
            provider_instance_key="tmdb-main",
            refreshed=datetime.now(UTC),
            root_folder_key="/media",
            profile_key=DEFAULT_PROFILE.key,
            path="/media/Blade Runner",
        )

    _assert_no_target_rows(tmp_path / "library.db")


def test_target_added_is_published_only_after_the_atomic_commit(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    events = EventBus()
    published: list[TargetAdded] = []

    def capture(event: TargetAdded) -> None:
        assert LibraryStore(engine=engine).movie_record(event.record.target) == event.record
        published.append(event)

    events.subscribe(TargetAdded, capture)
    service = LibraryWriteService(engine, WriteCoordinator(), events)

    record = service.add_movie(
        _movie(),
        owner="movie",
        provider_instance_key="tmdb-main",
        refreshed=datetime.now(UTC),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Blade Runner",
    )

    assert published == [TargetAdded(record)]
    assert LibraryStore(engine=engine).movie_record(record.target) == record


def test_failed_library_add_publishes_no_event(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    events = EventBus()
    published: list[TargetAdded] = []
    events.subscribe(TargetAdded, published.append)
    service = LibraryWriteService(engine, WriteCoordinator(), events)

    with pytest.raises(LookupError, match="unknown root folder"):
        service.add_movie(
            _movie(),
            owner="movie",
            provider_instance_key="tmdb-main",
            refreshed=datetime.now(UTC),
            root_folder_key="missing",
            profile_key=DEFAULT_PROFILE.key,
            path="/missing/Blade Runner",
        )

    assert published == []
