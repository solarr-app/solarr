from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from solarr.acquisition.upgrades import ItemFileService
from solarr.events import EventBus, TargetAdded
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.library.discovery import DiscoveryService, FolderTaken, KindBinding
from solarr.library.scene_numbering import XemLocator, XemMapping
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.library.target_removal import TargetRemovalService
from solarr.library.writes import LibraryWriteService, RefreshRefusedError
from solarr.media import (
    AUDIOBOOK_NAMING,
    AudiobookEdition,
    MediaItem,
)
from solarr.media._naming import resolve_values
from solarr.policy.profiles import QualityProfileService
from solarr.quality.definitions import (
    AUDIOBOOK_DOMAIN,
    DEFAULT_AUDIOBOOK_PROFILE,
    DEFAULT_PROFILE,
    QualityCatalog,
)
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.storage.quality import QualityProfileStore
from solarr_parser import Revision
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataAlternateTitle,
    MetadataCollection,
    MetadataCredit,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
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


def _audiobook_result(
    region: str,
    asin: str,
    *,
    title: str = "Dune",
    author: str = "Frank Herbert",
    narrators: tuple[str, ...] = ("Scott Brick",),
    abridged: bool | None = False,
    runtime_minutes: int | None = 1262,
    language: str = "english",
    release_date: date | None = date(2007, 1, 2),
    series: str = "",
    series_position: str = "",
) -> MetadataResult:
    credits = (
        MetadataCredit("author", author),
        *(MetadataCredit("narrator", name) for name in narrators),
    )
    collection = (
        MetadataCollection(
            series, MetadataIdentifier("audible", f"{region}:SERIES1"), series_position
        )
        if series
        else None
    )
    return MetadataResult(
        MetadataKind.AUDIOBOOK,
        title,
        (MetadataIdentifier("audible", f"{region}:{asin}"),),
        original_language=language,
        year=1965,
        runtime_minutes=runtime_minutes,
        credits=credits,
        collection=collection,
        publisher="Macmillan Audio",
        release_date=release_date,
        abridged=abridged,
    )


class _StubProviders:
    def __init__(self, answers: dict[tuple[str, str], MetadataResult]) -> None:
        self._answers = answers

    def resolve_with_provider(
        self, lookup: MetadataLookup, *, answers: object = None
    ) -> tuple[str, MetadataResult | None]:
        del answers
        key = (lookup.identifier.namespace, lookup.identifier.value)
        return f"audible-{lookup.identifier.value.split(':', 1)[0]}", self._answers.get(key)


def test_library_writes_add_refresh_and_folder_disambiguation(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        QualityProfileStore(engine).add(DEFAULT_AUDIOBOOK_PROFILE)
        library = LibraryStore(engine=engine)
        details = TargetDetailStore(engine)
        service = LibraryWriteService(engine, WriteCoordinator())
        refreshed = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)

        # Cross-domain profile assignments are rejected atomically for every kind.
        with pytest.raises(ValueError, match="domain"):
            service.add_movie(
                _movie(),
                owner="movie",
                provider_instance_key="tmdb-main",
                refreshed=refreshed,
                root_folder_key="/media",
                profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
                path="/media/Blade Runner (1982)",
            )
        with pytest.raises(ValueError, match="domain"):
            service.add_audiobook(
                _audiobook_result("com", "B00BADPROF"),
                owner="audiobook",
                provider_instance_key="audible-com",
                refreshed=refreshed,
                root_folder_key="/media",
                profile_key=DEFAULT_PROFILE.key,
                path="/media/Frank Herbert/Dune",
            )
        assert library.movie_records("movie") == ()
        assert library.audiobook_records("audiobook") == ()

        # Distinct recordings with omitted/identical narrators, US vs DE, abridged vs unabridged.
        us_omitted = _audiobook_result("com", "B00USOMIT1", narrators=(), abridged=False)
        de_omitted = _audiobook_result("de", "B00DEOMIT1", narrators=(), abridged=False)
        us_narrated = _audiobook_result(
            "com", "B00USNARR1", narrators=("Scott Brick",), abridged=False
        )
        us_abridged = _audiobook_result(
            "com", "B00USABRD1", narrators=("Scott Brick",), abridged=True
        )

        # The same recording sold in another region has the same ASIN.
        uk_abridged = _audiobook_result(
            "uk", "B00USABRD1", narrators=("Scott Brick",), abridged=True
        )

        # Folders that state no ASIN, so that these recordings collide.
        naming_values = resolve_values(
            AUDIOBOOK_NAMING.fields, {"book_folder": "{Book Title} {{{Narrator}}}"}
        )
        providers = _StubProviders(
            {
                ("audible", "com:B00USOMIT1"): us_omitted,
                ("audible", "de:B00DEOMIT1"): de_omitted,
                ("audible", "com:B00USNARR1"): us_narrated,
                ("audible", "com:B00USABRD1"): us_abridged,
                ("audible", "uk:B00USABRD1"): uk_abridged,
            }
        )
        discovery = DiscoveryService(
            cast("Any", providers),
            RootFolderService(RootFolderStore(engine), WriteCoordinator()),
            {
                MetadataKind.AUDIOBOOK: KindBinding(
                    "audiobook",
                    service.add_audiobook,
                    folder=lambda meta: AUDIOBOOK_NAMING.metadata_folder(naming_values, meta),
                    disambiguated_folders=lambda meta: AUDIOBOOK_NAMING.disambiguated_folders(
                        naming_values, meta
                    ),
                )
            },
            service.held,
            path_in_use=details.path_in_use,
            now=lambda: refreshed,
        )

        added = [
            discovery.add(
                "audiobook",
                MetadataIdentifier("audible", ident),
                root_folder_key="/media",
                profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
            )
            for ident in (
                "com:B00USOMIT1",
                "de:B00DEOMIT1",
                "com:B00USNARR1",
                "com:B00USABRD1",
                "uk:B00USABRD1",
            )
        ]
        assert all(entry.created for entry in added)
        assert len({entry.target for entry in added}) == 5
        stored_details = [details.get(entry.target) for entry in added]
        assert all(entry is not None for entry in stored_details)
        paths = [entry.path for entry in stored_details if entry is not None]
        assert paths == [
            "/media/Frank Herbert/Dune",
            "/media/Frank Herbert/Dune [B00DEOMIT1]",
            "/media/Frank Herbert/Dune {Scott Brick}",
            "/media/Frank Herbert/Dune {Scott Brick} [B00USABRD1]",
            "/media/Frank Herbert/Dune {Scott Brick} [B00USABRD1] [uk-B00USABRD1]",
        ]
        assert details.path_in_use("/media/Frank Herbert/Dune") is True
        assert details.path_in_use("/media/Frank Herbert/Missing") is False

        # Held lookup matches exact (region, asin) and never conflates regions.
        held = service.held(
            "audiobook",
            (
                MetadataIdentifier("audible", "com:B00USOMIT1"),
                MetadataIdentifier("audible", "de:B00USOMIT1"),
                MetadataIdentifier("audible", "de:B00DEOMIT1"),
            ),
        )
        assert held == {
            MetadataIdentifier("audible", "com:B00USOMIT1"): added[0].target,
            MetadataIdentifier("audible", "de:B00DEOMIT1"): added[1].target,
        }

        # Explicit secondary edition survives refresh_audiobook while default edition updates.
        target = added[2].target
        original = library.audiobook_record(target)
        assert [edition.item.key for edition in original.editions] == ["default"]
        secondary = AudiobookEdition(
            MediaItem(target, "graphic-audio"),
            language="english",
            abridged=False,
            runtime_minutes=900,
            release_date=date(2024, 5, 1),
            audible_asin="B00GA12345",
            audible_region="com",
            narrators=("Full Cast",),
        )
        library.replace_audiobook(replace(original, editions=(*original.editions, secondary)))

        updated_meta = _audiobook_result(
            "com",
            "B00USNARR1",
            title="Dune (Enhanced Edition)",
            narrators=("Scott Brick", "Orlagh Cassidy"),
            runtime_minutes=1280,
            series="Dune Chronicles",
            series_position="1",
        )
        outcome = service.refresh_audiobook(
            target,
            lambda _kind, _ids, _prov, _check, _native: ("audible-com", updated_meta),
            refreshed,
        )
        assert outcome.title == "Dune (Enhanced Edition)"
        refreshed_record = library.audiobook_record(target)
        assert refreshed_record.title == "Dune (Enhanced Edition)"
        assert refreshed_record.series == "Dune Chronicles"
        assert refreshed_record.series_position == "1"
        assert refreshed_record.editions[0].narrators == ("Scott Brick", "Orlagh Cassidy")
        assert refreshed_record.editions[0].runtime_minutes == 1280
        assert refreshed_record.editions[1] == secondary

        # Mismatched ASIN or region refresh is refused without mutating stored record.
        for bad in (
            _audiobook_result("de", "B00USNARR1", title="Wrong Region"),
            _audiobook_result("com", "B00OTHER99", title="Wrong Asin"),
        ):
            with pytest.raises(RefreshRefusedError, match="audible"):
                service.refresh_audiobook(
                    target,
                    lambda _kind, _ids, _prov, _check, _native, answer=bad: (
                        "audible-com",
                        answer,
                    ),
                    refreshed,
                )
        assert library.audiobook_record(target) == refreshed_record
    finally:
        engine.dispose()


@pytest.mark.parametrize(("added", "kept"), [(1262, 1262), (0, None)])
def test_an_audiobook_runtime_of_zero_is_no_runtime(
    tmp_path: Path, added: int, kept: int | None
) -> None:
    engine = _engine(tmp_path)
    try:
        QualityProfileStore(engine).add(DEFAULT_AUDIOBOOK_PROFILE)
        library = LibraryStore(engine=engine)
        service = LibraryWriteService(engine, WriteCoordinator())
        refreshed = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        target = service.add_audiobook(
            _audiobook_result("com", "B00USNARR1", runtime_minutes=added),
            owner="audiobook",
            provider_instance_key="audible-com",
            refreshed=refreshed,
            root_folder_key="/media",
            profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
            path="/media/Frank Herbert/Dune",
        ).target
        assert library.audiobook_record(target).editions[0].runtime_minutes == kept

        answer = _audiobook_result("com", "B00USNARR1", runtime_minutes=0)
        service.refresh_audiobook(
            target,
            lambda _kind, _ids, _prov, _check, _native: ("audible-com", answer),
            refreshed,
        )

        assert library.audiobook_record(target).editions[0].runtime_minutes == kept
    finally:
        engine.dispose()


def test_removing_nested_audiobook_folder_leaves_sibling_and_parent_targets_untouched(
    tmp_path: Path,
) -> None:
    root = tmp_path / "media"
    root.mkdir()
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    RootFolderStore(engine).add(RootFolder(None, str(root)))
    QualityProfileStore(engine).add(DEFAULT_AUDIOBOOK_PROFILE)
    library_store = LibraryStore(engine=engine)
    details = TargetDetailStore(engine)
    files = ItemFileStore(engine)
    service = LibraryWriteService(engine, WriteCoordinator())
    refreshed = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)

    parent_dir = root / "Frank Herbert" / "Dune"
    nested_dir = parent_dir / "01 - Dune"
    sibling_dir = root / "Frank Herbert" / "Dune Messiah"
    for directory in (parent_dir, nested_dir, sibling_dir):
        directory.mkdir(parents=True)
    parent_file = parent_dir / "Dune.m4b"
    nested_file = nested_dir / "01 - Dune.mp3"
    sibling_file = sibling_dir / "Dune Messiah.m4b"
    for path in (parent_file, nested_file, sibling_file):
        path.write_bytes(b"audio")

    parent = service.add_audiobook(
        _audiobook_result("com", "B00PARENT1", title="Dune"),
        owner="audiobook",
        provider_instance_key="audible-com",
        refreshed=refreshed,
        root_folder_key=str(root),
        profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
        path=str(parent_dir),
    )
    nested = service.add_audiobook(
        _audiobook_result(
            "com",
            "B00NESTED1",
            title="Dune",
            series="Dune",
            series_position="1",
        ),
        owner="audiobook",
        provider_instance_key="audible-com",
        refreshed=refreshed,
        root_folder_key=str(root),
        profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
        path=str(nested_dir),
    )
    sibling = service.add_audiobook(
        _audiobook_result("com", "B00SIBLNG1", title="Dune Messiah"),
        owner="audiobook",
        provider_instance_key="audible-com",
        refreshed=refreshed,
        root_folder_key=str(root),
        profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
        path=str(sibling_dir),
    )
    for rec, path in ((parent, parent_file), (nested, nested_file), (sibling, sibling_file)):
        files.record(ItemFile(None, rec.target, "default", str(path), "m4b-high", Revision()))

    writes = WriteCoordinator()
    removal = TargetRemovalService(
        QualityProfileService(
            QualityCatalog.default().registry(AUDIOBOOK_DOMAIN),
            QualityProfileStore(engine),
            writes,
        ),
        ItemFileService(files, writes),
        LibraryDetailService(details, ItemMonitoringStore(engine), writes),
        RootFolderService(RootFolderStore(engine), writes),
        writes,
        {"audiobook": library_store.remove_audiobook},
    )

    outcome_nested = removal.remove_owned(nested.target, delete_files=True)
    assert outcome_nested.removed is True
    assert not nested_file.exists()
    assert parent_file.exists()
    assert sibling_file.exists()
    assert {record.target for record in library_store.audiobook_records("audiobook")} == {
        parent.target,
        sibling.target,
    }
    assert details.get(parent.target) is not None
    assert details.get(sibling.target) is not None

    outcome_parent = removal.remove_owned(parent.target, delete_files=True)
    assert outcome_parent.removed is True
    assert not parent_file.exists()
    assert sibling_file.exists()
    assert {record.target for record in library_store.audiobook_records("audiobook")} == {
        sibling.target
    }
    assert files.list(sibling.target) != ()
    engine.dispose()


def test_an_authors_name_with_a_comma_stays_one_author(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        QualityProfileStore(engine).add(DEFAULT_AUDIOBOOK_PROFILE)
        library = LibraryStore(engine=engine)
        service = LibraryWriteService(engine, WriteCoordinator())
        refreshed = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        king = "Martin Luther King, Jr."
        added = service.add_audiobook(
            _audiobook_result("com", "B00KING001", author=king),
            owner="audiobook",
            provider_instance_key="audible-com",
            refreshed=refreshed,
            root_folder_key="/media",
            profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
            path="/media/King",
        )
        stored = library.audiobook_record(added.target)
        assert (stored.authors, stored.author) == ((king,), king)

        for authors in (king, "Coretta Scott King"):
            answer = _audiobook_result("com", "B00KING001", author=authors, title=authors)
            service.refresh_audiobook(
                added.target,
                lambda _kind, _ids, _prov, _check, _native, result=answer: ("audible-com", result),
                refreshed,
            )
            stored = library.audiobook_record(added.target)
            assert stored.authors == (authors,)
    finally:
        engine.dispose()


def _discovery(
    engine: Engine,
    service: LibraryWriteService,
    writes: WriteCoordinator,
    answer: MetadataResult,
    kind: KindBinding,
) -> DiscoveryService:
    identifier = answer.identifiers[0]
    providers = _StubProviders({(identifier.namespace, identifier.value): answer})
    return DiscoveryService(
        cast("Any", providers),
        RootFolderService(RootFolderStore(engine), writes),
        {answer.kind: kind},
        service.held,
        path_in_use=TargetDetailStore(engine).path_in_use,
    )


def test_place_uses_no_network(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    offline = False

    class _Scene:
        def fetch_mappings(self, tvdb_id: int | None) -> tuple[XemMapping, ...]:
            assert not offline, "place asked TheXEM"
            assert tvdb_id == 123
            return (
                XemMapping(
                    tvdb=XemLocator(1, 1, 1),
                    scene=XemLocator(2, 1, 10),
                ),
            )

    writes = WriteCoordinator()
    service = LibraryWriteService(engine, writes, scene_numbers=_Scene())
    discovery = _discovery(
        engine,
        service,
        writes,
        _series(),
        KindBinding("tv", service.add_series, prepare=service.prepare_series),
    )

    title = discovery.resolve("series", _series().identifiers[0])
    offline = True
    placed = writes.run(
        lambda: discovery.place(title, root_folder_key="/media", profile_key=DEFAULT_PROFILE.key)
    )

    assert placed.created
    assert title.metadata == _series()
    assert LibraryStore(engine=engine).tv_record(placed.target).scene_numbers
    again = discovery.place(title, root_folder_key="/media", profile_key=DEFAULT_PROFILE.key)
    assert (again.target, again.created) == (placed.target, False)
    engine.dispose()


def test_a_taken_folder_is_refused_only_when_asked(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    writes = WriteCoordinator()
    service = LibraryWriteService(engine, writes)

    def place(tmdb: str, *, only_free_folder: bool, path: str | None = None) -> str:
        answer = replace(_movie(), identifiers=(MetadataIdentifier("tmdb", tmdb),))
        discovery = _discovery(
            engine,
            service,
            writes,
            answer,
            KindBinding(
                "movie",
                service.add_movie,
                disambiguated_folders=lambda _metadata: ("Alternate",),
            ),
        )
        placed = discovery.place(
            discovery.resolve("movie", answer.identifiers[0]),
            root_folder_key="/media",
            profile_key=DEFAULT_PROFILE.key,
            path=path,
            only_free_folder=only_free_folder,
        )
        details = TargetDetailStore(engine).get(placed.target)
        assert details is not None and details.path is not None
        return details.path

    assert place("1", only_free_folder=True) == "/media/Blade Runner (1982)"
    assert place("2", only_free_folder=True) == "/media/Alternate"
    with pytest.raises(FolderTaken, match="/media/Alternate"):
        place("3", only_free_folder=True)
    with pytest.raises(FolderTaken, match="/media/Blade Runner"):
        place("4", only_free_folder=True, path="/media/Blade Runner (1982)")
    assert len(LibraryStore(engine=engine).movie_records("movie")) == 2
    # An ordinary add files it there all the same.
    assert place("3", only_free_folder=False) == "/media/Alternate"
    engine.dispose()


def test_place_does_not_ask_again_after_an_outage(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    asked: list[int | None] = []

    class _Scene:
        def fetch_mappings(self, tvdb_id: int | None) -> None:
            asked.append(tvdb_id)

    writes = WriteCoordinator()
    service = LibraryWriteService(engine, writes, scene_numbers=_Scene())
    discovery = _discovery(
        engine,
        service,
        writes,
        _series(),
        KindBinding("tv", service.add_series, prepare=service.prepare_series),
    )

    title = discovery.resolve("series", _series().identifiers[0])
    placed = discovery.place(title, root_folder_key="/media", profile_key=DEFAULT_PROFILE.key)

    assert asked == [123]
    assert LibraryStore(engine=engine).tv_record(placed.target).scene_numbers == ()
    engine.dispose()
