"""Sonarr and Radarr imports: read-only source, explicit mapping, no destruction."""

from __future__ import annotations

import json
import sqlite3
import stat
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType

import pytest

from solarr.acquisition.upgrades import ItemFileService
from solarr.compat.importers import RADARR, SONARR, UpstreamImporter, report_payload
from solarr.compat.naming_config import adopt as adopt_naming
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.library.naming import NamingService
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.media import (
    MOVIE_NAMING,
    TV_NAMING,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
    MovieRecord,
    TvRecord,
)
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import QualityRegistry
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetails, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.imports import ImportMappingStore
from solarr.storage.naming import NamingSettingsStore
from solarr.storage.quality import QualityProfileStore
from solarr_parser import InterpretationShape

_QUALITY = json.dumps(
    {"quality": {"id": 3, "name": "WEBDL-1080p"}, "revision": {"version": 1, "real": 0}}
)


def _items(*names: str) -> str:
    """One upstream profile item per quality, allowed and in the order given."""

    return json.dumps(
        [
            {"id": index + 1, "quality": {"id": index + 1, "name": name}, "allowed": True}
            for index, name in enumerate(names)
        ]
    )


def _specification(implementation: str, value: object, **extra: object) -> Mapping[str, object]:
    fields: list[dict[str, object]] = [{"name": "value", "value": value}]
    fields.extend({"name": name, "value": item} for name, item in extra.items())
    return {"implementation": implementation, "fields": fields}


def _sonarr(
    path: Path,
    *,
    series: Sequence[tuple[int, str, str]] = ((1, "The Expanse", "the-expanse"),),
    episodes: Sequence[tuple[int, int, int, int]] = ((1, 1, 1, 1), (1, 1, 2, 0)),
    files: Sequence[tuple[int, int, str, str]] = ((1, 1, "S01E01.mkv", _QUALITY),),
    formats: Sequence[tuple[int, str, str]] = (),
    profiles: Sequence[tuple[int, str, int, str, int, int, int, str]] = (),
    profile_assignments: Mapping[int, int] = MappingProxyType({}),
) -> Path:
    database = path / "sonarr.db"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE Series (Id INTEGER PRIMARY KEY, Title TEXT, TitleSlug TEXT, Path TEXT,
                SeriesType INTEGER NOT NULL DEFAULT 0, Year INTEGER, TvdbId INTEGER,
                TmdbId INTEGER, ImdbId TEXT, Monitored INTEGER NOT NULL DEFAULT 1,
                Added TEXT, QualityProfileId INTEGER,
                MonitorNewItems INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE RootFolders (Id INTEGER PRIMARY KEY, Path TEXT);
            CREATE TABLE Episodes (Id INTEGER PRIMARY KEY, SeriesId INTEGER, SeasonNumber INTEGER,
                EpisodeNumber INTEGER, AbsoluteEpisodeNumber INTEGER, EpisodeFileId INTEGER,
                Monitored INTEGER NOT NULL DEFAULT 1, AirDate TEXT, AirDateUtc DATETIME);
            CREATE TABLE EpisodeFiles (Id INTEGER PRIMARY KEY, SeriesId INTEGER,
                RelativePath TEXT, Size INTEGER, Quality TEXT, SceneName TEXT);
            CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT);
            CREATE TABLE QualityProfiles (Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER,
                Items TEXT, MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT);
            """
        )
        connection.executemany(
            "INSERT INTO Series (Id, Title, TitleSlug, Path, TvdbId, TmdbId, ImdbId, "
            "Monitored, Added) VALUES (?, ?, ?, '/tv/show', 121361, 1399, 'tt0944947', "
            "1, '2024-03-01 09:15:00')",
            series,
        )
        # Upstream holds one series per TVDB id; the first keeps the shared one.
        connection.execute("UPDATE Series SET TvdbId = 121360 + Id")
        connection.execute("INSERT INTO RootFolders (Id, Path) VALUES (1, '/tv')")
        connection.executemany(
            "INSERT INTO Episodes (SeriesId, SeasonNumber, EpisodeNumber, EpisodeFileId) "
            "VALUES (?, ?, ?, ?)",
            episodes,
        )
        connection.executemany(
            "INSERT INTO EpisodeFiles (Id, SeriesId, RelativePath, Size, Quality, SceneName) "
            "VALUES (?, ?, ?, 700, ?, '')",
            files,
        )
        connection.executemany("INSERT INTO CustomFormats VALUES (?, ?, ?)", formats)
        connection.executemany(
            "INSERT INTO QualityProfiles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", profiles
        )
        connection.executemany(
            "UPDATE Series SET QualityProfileId = ? WHERE Id = ?",
            [(profile, series_id) for series_id, profile in profile_assignments.items()],
        )
    return database


def _radarr(
    path: Path,
    *,
    movies: Sequence[tuple[int, str, int, int, str]] = (
        (1, "Blade Runner", 1982, 78, "tt0083658"),
    ),
    files: Sequence[tuple[int, str, str]] = ((1, "Blade.Runner.1982.1080p.WEB-DL.mkv", _QUALITY),),
    formats: Sequence[tuple[int, str, str]] = (),
    profiles: Sequence[tuple[int, str, int, str, int, int, int, str]] = (),
    profile_assignments: Mapping[int, int] = MappingProxyType({}),
) -> Path:
    database = path / "radarr.db"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE Movies (Id INTEGER PRIMARY KEY, Title TEXT, Year INTEGER,
                TmdbId INTEGER, ImdbId TEXT, Path TEXT, Monitored INTEGER NOT NULL DEFAULT 1,
                Added TEXT, QualityProfileId INTEGER);
            CREATE TABLE RootFolders (Id INTEGER PRIMARY KEY, Path TEXT);
            CREATE TABLE MovieFiles (Id INTEGER PRIMARY KEY, MovieId INTEGER, RelativePath TEXT,
                Size INTEGER, Quality TEXT, SceneName TEXT);
            CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT);
            CREATE TABLE QualityProfiles (Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER,
                Items TEXT, MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT);
            """
        )
        connection.executemany(
            "INSERT INTO Movies (Id, Title, Year, TmdbId, ImdbId, Path, Monitored, Added) "
            "VALUES (?, ?, ?, ?, ?, '/movies/blade-runner', 0, '2023-11-04T22:00:00Z')",
            movies,
        )
        connection.execute("INSERT INTO RootFolders (Id, Path) VALUES (1, '/movies')")
        connection.executemany(
            "INSERT INTO MovieFiles (MovieId, RelativePath, Size, Quality, SceneName) "
            "VALUES (?, ?, 700, ?, '')",
            files,
        )
        connection.executemany("INSERT INTO CustomFormats VALUES (?, ?, ?)", formats)
        connection.executemany(
            "INSERT INTO QualityProfiles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", profiles
        )
        connection.executemany(
            "UPDATE Movies SET QualityProfileId = ? WHERE Id = ?",
            [(profile, movie_id) for movie_id, profile in profile_assignments.items()],
        )
    return database


class _Host:
    """One Solarr database with everything an import writes through."""

    def __init__(self, path: Path) -> None:
        database = path / "library.db"
        migrate(database)
        engine = create_library_engine(database)
        writes = WriteCoordinator()
        self.library = LibraryStore(engine=engine)
        self.target_details = TargetDetailStore(engine)
        self.formats = CustomFormatService(
            CustomFormatStore(engine), writes, lambda: ("movie", "tv")
        )
        self.profiles = QualityProfileService(
            QualityRegistry(), QualityProfileStore(engine), writes, self.formats
        )
        self.files = ItemFileService(ItemFileStore(engine), writes)
        self.mappings = ImportMappingStore(engine)
        self.folders = RootFolderService(RootFolderStore(engine), writes)
        self.details = LibraryDetailService(
            TargetDetailStore(engine), ItemMonitoringStore(engine), writes
        )
        self.naming = NamingService(
            {"movie": MOVIE_NAMING, "tv": TV_NAMING}, NamingSettingsStore(engine), writes
        )
        self.importer = UpstreamImporter(
            self.library,
            self.profiles,
            self.formats,
            self.files,
            self.mappings,
            self.folders,
            self.details,
            self.naming,
        )
        # The opt-in recovery of records whose import mappings were lost.
        self.recovering = UpstreamImporter(
            self.library,
            self.profiles,
            self.formats,
            self.files,
            self.mappings,
            self.folders,
            self.details,
            self.naming,
            recover_unmapped=True,
        )


@pytest.fixture
def host(tmp_path: Path) -> _Host:
    return _Host(tmp_path / "host")


def test_an_unknown_upstream_application_is_refused(host: _Host, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown upstream application: 'lidarr'"):
        host.importer.run("lidarr", _sonarr(tmp_path))


def test_a_missing_source_database_is_a_lookup_error(host: _Host, tmp_path: Path) -> None:
    with pytest.raises(LookupError, match="no such database"):
        host.importer.run(SONARR, tmp_path / "absent.db")


def test_a_source_that_is_not_an_arr_database_is_reported_as_unreadable(
    host: _Host, tmp_path: Path
) -> None:
    other = tmp_path / "empty.db"
    sqlite3.connect(other).close()

    with pytest.raises(ValueError, match="upstream database is not readable"):
        host.importer.run(SONARR, other)


def test_importing_series_and_their_episodes(host: _Host, tmp_path: Path) -> None:
    report = host.importer.run(SONARR, _sonarr(tmp_path))

    target = LibraryTarget("tv", "the-expanse")
    record = host.library.tv_record(target)
    assert record.title == "The Expanse"
    assert (record.tvdb_id, record.tmdb_id, record.imdb_id) == (121361, 1399, "tt0944947")
    assert [episode.item.key for episode in record.episodes] == ["s01e01", "s01e02"]
    assert host.folders.list() == (RootFolder(1, "/tv"),)
    details = host.details.get(target)
    assert details is not None
    assert (details.path, details.monitored, details.root_folder) == ("/tv/show", True, "/tv")
    assert details.added == datetime(2024, 3, 1, 9, 15, tzinfo=UTC)
    present = host.files.get(target, "s01e01")
    assert present is not None
    assert present.path == "/tv/show/S01E01.mkv"
    assert present.quality == "webdl-1080p"
    assert present.format_score == 0
    assert present.release_title == "S01E01"
    assert host.files.get(target, "s01e02") is None
    assert report.created == {"root-folder": 1, "series": 1, "item-file": 1}


def test_episodes_keep_upstreams_air_dates(host: _Host, tmp_path: Path) -> None:
    """An imported catalog is dated as upstream dates it, not after a refresh."""

    database = _sonarr(tmp_path)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE Episodes SET AirDate = '2015-12-14', AirDateUtc = '2015-12-15 03:00:00Z' "
            "WHERE EpisodeNumber = 1"
        )
    host.importer.run(SONARR, database)

    record = host.library.tv_record(LibraryTarget("tv", "the-expanse"))
    assert {episode.item.key: episode.air_date for episode in record.episodes} == {
        "s01e01": date(2015, 12, 14),
        "s01e02": None,
    }


def test_importing_per_episode_monitored_state(host: _Host, tmp_path: Path) -> None:
    database = _sonarr(tmp_path)
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE Episodes SET Monitored = 0 WHERE EpisodeNumber = 2")

    host.importer.run(SONARR, database)

    target = LibraryTarget("tv", "the-expanse")
    assert host.details.monitored_items(target) == {"s01e01": True, "s01e02": False}


def test_two_sources_naming_one_directory_share_its_root_folder_record(
    host: _Host, tmp_path: Path
) -> None:
    """A directory both applications hold is one collection, not two."""

    sonarr = _sonarr(tmp_path)
    radarr = _radarr(tmp_path)
    with sqlite3.connect(radarr) as connection:
        connection.execute("UPDATE RootFolders SET Path = '/tv' WHERE Id = 1")

    host.importer.run(SONARR, sonarr)
    second = host.importer.run(RADARR, radarr)

    assert host.folders.list() == (RootFolder(1, "/tv"),)
    # Reconciled onto the existing record rather than created a second time.
    assert second.created.get("root-folder") is None
    assert second.updated["root-folder"] == 1
    assert host.mappings.resolve(RADARR, "root-folder", 1) == "/tv"


def test_a_source_without_root_folders_says_so_rather_than_inventing_one(
    host: _Host, tmp_path: Path
) -> None:
    database = _sonarr(tmp_path)
    with sqlite3.connect(database) as connection:
        connection.execute("DROP TABLE RootFolders")

    report = host.importer.run(SONARR, database)

    assert host.folders.list() == ()
    assert [note.kind for note in report.notes] == ["root-folder"]
    details = host.details.get(LibraryTarget("tv", "the-expanse"))
    assert details is not None
    assert (details.path, details.root_folder) == ("/tv/show", None)


def test_a_source_missing_the_newer_columns_imports_what_it_does_have(
    host: _Host, tmp_path: Path
) -> None:
    """An older upstream schema is a field we cannot fill, not a failed import."""

    database = tmp_path / "old-sonarr.db"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE Series (Id INTEGER PRIMARY KEY, Title TEXT, TitleSlug TEXT, Path TEXT,
                SeriesType INTEGER NOT NULL DEFAULT 0, Year INTEGER, TvdbId INTEGER);
            CREATE TABLE Episodes (Id INTEGER PRIMARY KEY, SeriesId INTEGER, SeasonNumber INTEGER,
                EpisodeNumber INTEGER, AbsoluteEpisodeNumber INTEGER, EpisodeFileId INTEGER);
            CREATE TABLE EpisodeFiles (Id INTEGER PRIMARY KEY, SeriesId INTEGER,
                RelativePath TEXT, Size INTEGER, Quality TEXT, SceneName TEXT);
            CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT);
            CREATE TABLE QualityProfiles (Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER,
                Items TEXT, MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT);
            INSERT INTO Series (Id, Title, TitleSlug, Path, TvdbId)
                VALUES (1, 'The Expanse', 'the-expanse', '/tv/show', 121361);
            INSERT INTO Episodes (SeriesId, SeasonNumber, EpisodeNumber, EpisodeFileId)
                VALUES (1, 1, 1, 0);
            """
        )

    host.importer.run(SONARR, database)

    target = LibraryTarget("tv", "the-expanse")
    record = host.library.tv_record(target)
    details = host.details.get(target)

    assert (record.tvdb_id, record.tmdb_id, record.imdb_id) == (121361, None, None)
    assert details is not None
    assert (details.path, details.added) == ("/tv/show", None)
    # An absent Monitored column is not a claim that nothing is monitored.
    assert details.monitored is True
    assert host.details.monitored_items(target) == {"s01e01": True}


def test_importing_movies_with_their_identifiers(host: _Host, tmp_path: Path) -> None:
    report = host.importer.run(RADARR, _radarr(tmp_path))

    target = LibraryTarget("movie", "blade-runner")
    record = host.library.movie_record(target)
    assert (record.title, record.year, record.tmdb_id, record.imdb_id) == (
        "Blade Runner",
        1982,
        78,
        "tt0083658",
    )
    assert [edition.item.key for edition in record.editions] == ["default"]
    assert host.folders.list() == (RootFolder(1, "/movies"),)
    details = host.details.get(target)
    assert details is not None
    assert (details.path, details.monitored, details.root_folder) == (
        "/movies/blade-runner",
        False,
        "/movies",
    )
    assert details.added == datetime(2023, 11, 4, 22, 0, tzinfo=UTC)
    assert host.details.item_monitored(target, "default") is False
    assert report.created == {"root-folder": 1, "movie": 1, "item-file": 1}


def test_importing_movies_from_a_metadata_schema_database(host: _Host, tmp_path: Path) -> None:
    """Radarr v4+ (migration 207) keeps titles in MovieMetadata, not Movies."""

    database = tmp_path / "radarr.db"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE Movies (Id INTEGER PRIMARY KEY, Path TEXT, MovieMetadataId INTEGER);
            CREATE TABLE MovieMetadata (Id INTEGER PRIMARY KEY, Title TEXT, Year INTEGER,
                TmdbId INTEGER, ImdbId TEXT);
            CREATE TABLE MovieFiles (Id INTEGER PRIMARY KEY, MovieId INTEGER, RelativePath TEXT,
                Size INTEGER, Quality TEXT, SceneName TEXT);
            CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT);
            CREATE TABLE QualityProfiles (Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER,
                Items TEXT, MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT);
            """
        )
        connection.execute(
            "INSERT INTO MovieMetadata VALUES (7, 'Blade Runner', 1982, 78, 'tt0083658')"
        )
        connection.execute("INSERT INTO Movies VALUES (1, '/movies/blade-runner', 7)")
        connection.execute(
            "INSERT INTO MovieFiles (MovieId, RelativePath, Size, Quality, SceneName) "
            "VALUES (1, 'Blade.Runner.1982.1080p.WEB-DL.mkv', 700, ?, '')",
            (_QUALITY,),
        )

    report = host.importer.run(RADARR, database)

    record = host.library.movie_record(LibraryTarget("movie", "blade-runner"))
    assert (record.title, record.year, record.tmdb_id, record.imdb_id) == (
        "Blade Runner",
        1982,
        78,
        "tt0083658",
    )
    # This schema declares no root folders, so none are imported and the movie
    # sits under no recorded root rather than under an invented one.
    assert report.created == {"movie": 1, "item-file": 1}
    assert host.folders.list() == ()
    details = host.details.get(LibraryTarget("movie", "blade-runner"))
    assert details is not None
    assert (details.path, details.root_folder) == ("/movies/blade-runner", None)


def test_importing_specifications_in_the_live_database_shape(host: _Host, tmp_path: Path) -> None:
    """Live databases store ``type`` + flat ``body``, not the API's field list."""

    specifications = json.dumps(
        [
            {
                "type": "ReleaseTitleSpecification",
                "body": {
                    "order": 1,
                    "implementationName": "Release Title",
                    "value": "dual.audio",
                    "name": "Dual Audio",
                    "negate": False,
                    "required": True,
                },
            },
            {
                "type": "SourceSpecification",
                "body": {"order": 5, "value": 7, "name": "BluRay", "negate": False},
            },
        ]
    )

    report = host.importer.run(
        RADARR, _radarr(tmp_path, formats=[(1, "Dual Audio", specifications)])
    )

    stored = host.formats.get("dual-audio")
    assert [item.kind.value for item in stored.specifications] == ["release-title", "source"]
    assert stored.specifications[0].parameters() == {"pattern": "dual.audio"}
    assert stored.specifications[0].required
    assert stored.specifications[1].parameters() == {"source": "webdl"}
    assert [note.detail for note in report.notes] == []


def test_a_format_that_lost_a_specification_is_imported_switched_off(
    host: _Host, tmp_path: Path
) -> None:
    """ADR-0022 Decision 1, on the database importer.

    A format whose every specification translated is stored enabled; one that
    lost even a single specification is stored disabled, with the report saying
    why. The distinction matters because what is left of a partly translated
    format is a *weaker* test than the one its author wrote — it matches
    releases the original refused — so importing it enabled would silently
    score a library with something nobody asked for. The upstream document is
    retained either way, so growing expressiveness later can re-derive it.
    """

    whole = json.dumps(
        [
            {
                "type": "ReleaseTitleSpecification",
                "body": {"value": "dual.audio", "name": "Dual Audio", "negate": False},
            }
        ]
    )
    partial = json.dumps(
        [
            {
                "type": "ReleaseTitleSpecification",
                "body": {"value": "remux", "name": "Remux", "negate": False},
            },
            # No concept of an indexer flag here, and none is invented.
            {
                "type": "IndexerFlagSpecification",
                "body": {"value": 1, "name": "Freeleech", "negate": False},
            },
        ]
    )

    report = host.importer.run(
        RADARR,
        _radarr(
            tmp_path,
            formats=[(1, "Dual Audio", whole), (2, "Partly Mapped", partial)],
        ),
    )

    assert host.formats.get("dual-audio").enabled is True
    stored = host.formats.get("partly-mapped")
    # Stored, and stored complete as far as it goes — but not switched on.
    assert [item.kind.value for item in stored.specifications] == ["release-title"]
    assert stored.enabled is False
    assert [note.detail for note in report.notes] == [
        "IndexerFlagSpecification has no equivalent here"
    ]


def test_importing_qualities_in_the_live_database_shape(host: _Host, tmp_path: Path) -> None:
    """Live rows state a quality as its bare upstream id, not an id/name object."""

    items = json.dumps(
        [
            {"quality": 1, "items": [], "allowed": False},
            {
                "id": 1000,
                "name": "WEB 1080p",
                "items": [
                    {"quality": 3, "items": [], "allowed": True},
                    {"quality": 15, "items": [], "allowed": True},
                ],
                "allowed": True,
            },
            {"quality": 7, "items": [], "allowed": True},
        ]
    )
    quality = json.dumps({"quality": 3, "revision": {"version": 2, "real": 0, "isRepack": True}})
    database = _sonarr(
        tmp_path,
        files=((1, 1, "S01E01.mkv", quality),),
        profiles=[(1, "HD", 1000, items, 0, 0, 1, "[]")],
    )

    report = host.importer.run(SONARR, database)

    profile = host.profiles.get("hd")
    assert [group.definition_ids for group in profile.groups] == [
        ("webdl-1080p", "webrip-1080p"),
        ("bluray-1080p",),
    ]
    assert profile.cutoff == "webdl-1080p"
    assert report.created["quality-profile"] == 1
    assert not any(note.kind == "item-file" for note in report.notes)


def test_an_anime_series_keeps_its_numbering_preference_and_absolute_numbers(
    host: _Host, tmp_path: Path
) -> None:
    """Sonarr's SeriesType and AbsoluteEpisodeNumber survive the import."""

    database = _sonarr(tmp_path, files=())
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE Series SET SeriesType = 2 WHERE Id = 1")
        connection.execute("UPDATE Episodes SET AbsoluteEpisodeNumber = 27 WHERE EpisodeNumber = 1")

    host.importer.run(SONARR, database)

    record = host.library.tv_record(LibraryTarget("tv", "the-expanse"))
    assert record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE
    by_number = {episode.number: episode for episode in record.episodes}
    assert by_number[1].absolute_numbers == (27,)
    assert by_number[2].absolute_numbers == ()


def test_aliases_come_from_scene_mappings_years_and_alternative_titles(
    host: _Host, tmp_path: Path
) -> None:
    """Scene names, year spellings, and translated titles become bindings —
    minus duplicates and titles that normalize to bare digits."""

    sonarr = _sonarr(tmp_path, files=())
    with sqlite3.connect(sonarr) as connection:
        connection.execute("UPDATE Series SET Year = 2015, TvdbId = 280619 WHERE Id = 1")
        connection.executescript(
            """
            CREATE TABLE SceneMappings (Id INTEGER PRIMARY KEY, TvdbId INTEGER,
                SearchTerm TEXT, ParseTerm TEXT, SeasonNumber INTEGER,
                SceneSeasonNumber INTEGER);
            INSERT INTO SceneMappings (TvdbId, SearchTerm, SeasonNumber, SceneSeasonNumber)
            VALUES
                (280619, 'The Expanse', NULL, NULL),
                (280619, 'Expanse Beltalowda', 2, 3),
                (280619, 'Expanse Belter', -1, 2),
                (280619, 'The.Expanse', -1, -1),
                (280619, '9-1-1', NULL, NULL),
                (280619, 'Expanse Arc', 3, 2),
                (280619, 'Expanse Arc', 2, 1),
                (280619, 'Expanse.Arc', 2, 1),
                (280619, 'Expanse Arc', 5, 2),
                (280619, 'Expanse Arc', -1, -1),
                (999999, 'Some Other Show', NULL, NULL);
            """
        )
    report = host.importer.run(SONARR, sonarr)
    record = host.library.tv_record(LibraryTarget("tv", "the-expanse"))
    assert [(alias.title, alias.season, alias.scene_season) for alias in record.aliases] == [
        ("The Expanse 2015", None, None),
        # The TVDB season the mapping covers, and the one its releases use.
        ("Expanse Beltalowda", 2, 3),
        # A scene season that stands for no TVDB season is not kept.
        ("Expanse Belter", None, None),
        # One name for two seasons keeps both.
        ("Expanse Arc", 3, 2),
        ("Expanse Arc", 2, 1),
    ]
    assert [note.detail for note in report.notes if "alternative title" in note.detail] == [
        (
            "the-expanse: alternative title 'Expanse Arc' for season 5 was dropped: "
            "its release season 2 already means season 3"
        ),
        (
            "the-expanse: alternative title 'Expanse Arc' for the whole series was dropped: "
            "it names single seasons too"
        ),
    ]

    radarr = tmp_path / "radarr-metadata.db"
    with sqlite3.connect(radarr) as connection:
        connection.executescript(
            """
            CREATE TABLE Movies (Id INTEGER PRIMARY KEY, Path TEXT, MovieMetadataId INTEGER);
            CREATE TABLE MovieMetadata (Id INTEGER PRIMARY KEY, Title TEXT, Year INTEGER,
                TmdbId INTEGER, ImdbId TEXT);
            CREATE TABLE AlternativeTitles (Id INTEGER PRIMARY KEY, Title TEXT,
                MovieMetadataId INTEGER);
            CREATE TABLE MovieTranslations (Id INTEGER PRIMARY KEY, Title TEXT,
                MovieMetadataId INTEGER);
            CREATE TABLE MovieFiles (Id INTEGER PRIMARY KEY, MovieId INTEGER, RelativePath TEXT,
                Size INTEGER, Quality TEXT, SceneName TEXT);
            CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT);
            CREATE TABLE QualityProfiles (Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER,
                Items TEXT, MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT);
            INSERT INTO MovieMetadata VALUES (7, 'Puss in Boots: The Last Wish', 2022, 3, NULL);
            INSERT INTO Movies VALUES (1, '/movies/puss', 7);
            INSERT INTO AlternativeTitles (Title, MovieMetadataId) VALUES
                ('Puss in Boots 2', 7), ('장화 신은 고양이 2', 7);
            INSERT INTO MovieTranslations (Title, MovieMetadataId) VALUES
                ('El Gato con Botas 2', 7), ('Puss in Boots 2', 7);
            """
        )
    host.importer.run(RADARR, radarr)
    movie = host.library.movie_record(LibraryTarget("movie", "puss-in-boots-the-last-wish"))
    assert movie.aliases == ("Puss in Boots 2", "장화 신은 고양이 2", "El Gato con Botas 2")


def test_a_repeated_absolute_number_is_dropped_not_imported_as_ambiguity(
    host: _Host, tmp_path: Path
) -> None:
    """Family Guy's TVDB data gives two episodes the same absolute number."""

    database = _sonarr(tmp_path, files=())
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE Episodes SET AbsoluteEpisodeNumber = 201")

    report = host.importer.run(SONARR, database)

    record = host.library.tv_record(LibraryTarget("tv", "the-expanse"))
    by_number = {episode.number: episode for episode in record.episodes}
    assert by_number[1].absolute_numbers == (201,)
    assert by_number[2].absolute_numbers == ()
    assert [note.detail for note in report.notes if note.kind == "series"] == [
        "the-expanse/s01e02 repeats absolute number 201, which was dropped"
    ]


def test_importing_each_movie_s_minimum_availability(host: _Host, tmp_path: Path) -> None:
    """Radarr's `Movies.MinimumAvailability` is its `MovieStatusType` number.

    TBA gates as announced, the retired PreDB (4) as released; a value Radarr
    no longer names keeps what the movie already had, and a database without
    the column leaves Radarr's default.
    """

    stages = {1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: -1}
    database = _radarr(
        tmp_path,
        movies=[
            (movie_id, f"Film {movie_id}", 2000 + movie_id, 100 + movie_id, f"tt010000{movie_id}")
            for movie_id in stages
        ],
        files=(),
    )
    with sqlite3.connect(database) as connection:
        connection.execute("ALTER TABLE Movies ADD COLUMN MinimumAvailability INTEGER")
        connection.executemany(
            "UPDATE Movies SET MinimumAvailability = ? WHERE Id = ?",
            [(stage, movie_id) for movie_id, stage in stages.items()],
        )

    host.importer.run(RADARR, database)

    def stage(movie_id: int) -> MinimumAvailability | None:
        target = LibraryTarget("movie", f"film-{movie_id}")
        return host.library.movie_record(target).minimum_availability

    assert {movie_id: stage(movie_id) for movie_id in stages} == {
        1: MinimumAvailability.ANNOUNCED,
        2: MinimumAvailability.ANNOUNCED,
        3: MinimumAvailability.IN_CINEMAS,
        4: MinimumAvailability.RELEASED,
        5: MinimumAvailability.RELEASED,
        6: MinimumAvailability.RELEASED,
    }

    # A re-import restates Radarr's choice over one made here, except where
    # Radarr names none.
    for movie_id in (3, 6):
        host.library.set_minimum_availability(
            LibraryTarget("movie", f"film-{movie_id}"), "announced"
        )
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE Movies SET MinimumAvailability = 3 WHERE Id = 3")
    host.importer.run(RADARR, database)
    assert (stage(3), stage(6)) == (MinimumAvailability.RELEASED, MinimumAvailability.ANNOUNCED)

    legacy = tmp_path / "legacy"
    legacy.mkdir()
    other = _Host(legacy)
    other.importer.run(RADARR, _radarr(legacy, files=()))
    record = other.library.movie_record(LibraryTarget("movie", "blade-runner"))
    assert record.minimum_availability is MinimumAvailability.RELEASED


def test_radarr_remux_names_map_onto_this_hosts_remux_definitions(
    host: _Host, tmp_path: Path
) -> None:
    """Radarr says 'Remux-1080p' where Sonarr and this host say 'Bluray-1080p Remux'."""

    quality = json.dumps({"quality": 30, "revision": {"version": 1, "real": 0}})
    items = json.dumps([{"quality": 30, "items": [], "allowed": True}])
    database = _radarr(
        tmp_path,
        files=((1, "Blade.Runner.1982.Remux-1080p.mkv", quality),),
        profiles=[(1, "Remux", 30, items, 0, 0, 1, "[]")],
    )

    report = host.importer.run(RADARR, database)

    assert host.profiles.get("remux").groups[0].definition_ids == ("bluray-1080p-remux",)
    assert report.created["item-file"] == 1
    assert [note.detail for note in report.notes] == []


def test_both_applications_can_carry_the_same_format_and_profile_names(
    host: _Host, tmp_path: Path
) -> None:
    """TRaSH ships identically named formats to both applications."""

    specifications = json.dumps([_specification("ReleaseTitleSpecification", "dual")])
    profile = (1, "HD - 720p/1080p", 3, _items("WEBDL-1080p"), 0, 0, 1, "[]")
    host.importer.run(
        SONARR,
        _sonarr(tmp_path, formats=[(1, "Anime Dual Audio", specifications)], profiles=[profile]),
    )

    database = _radarr(
        tmp_path, formats=[(1, "Anime Dual Audio", specifications)], profiles=[profile], files=()
    )
    report = host.importer.run(RADARR, database)

    assert host.formats.get("anime-dual-audio").name == "Anime Dual Audio"
    assert host.formats.get("anime-dual-audio-radarr").name == "Anime Dual Audio"
    assert host.profiles.get("hd-720p-1080p-radarr").name == "HD - 720p/1080p"
    assert report.created["custom-format"] == 1

    # Re-importing keeps both rows on their own keys.
    assert host.importer.run(RADARR, database).created == {}


def test_movies_sharing_a_title_get_distinct_keys(host: _Host, tmp_path: Path) -> None:
    """A remake shares its title (The Karate Kid, 1984 and 2010) but not its key."""

    database = _radarr(
        tmp_path,
        movies=(
            (1, "The Karate Kid", 1984, 78, "tt0087538"),
            (2, "The Karate Kid", 2010, 79, "tt1155076"),
        ),
        files=(),
    )

    report = host.importer.run(RADARR, database)

    original = host.library.movie_record(LibraryTarget("movie", "the-karate-kid"))
    remake = host.library.movie_record(LibraryTarget("movie", "the-karate-kid-2010"))
    assert (original.year, remake.year) == (1984, 2010)
    assert report.created == {"root-folder": 1, "movie": 2}

    # Re-importing maps both rows back onto their existing keys.
    second = host.importer.run(RADARR, database)
    assert second.created == {}


def test_a_second_import_reconciles_the_same_rows(host: _Host, tmp_path: Path) -> None:
    database = _sonarr(tmp_path)
    host.importer.run(SONARR, database)

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE Series SET Title = 'The Expanse (2015)' WHERE Id = 1")
        connection.execute(
            "INSERT INTO Episodes (SeriesId, SeasonNumber, EpisodeNumber, EpisodeFileId) "
            "VALUES (1, 1, 3, 0)"
        )
    second = host.importer.run(SONARR, database)

    record = host.library.tv_record(LibraryTarget("tv", "the-expanse"))
    assert record.title == "The Expanse (2015)"
    assert [episode.item.key for episode in record.episodes] == ["s01e01", "s01e02", "s01e03"]
    assert second.created == {"item-file": 1}
    assert second.updated == {"root-folder": 1, "series": 1}


def test_an_item_missing_upstream_is_kept_and_reported(host: _Host, tmp_path: Path) -> None:
    database = _sonarr(tmp_path)
    host.importer.run(SONARR, database)

    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM Episodes WHERE EpisodeNumber = 2")
    report = host.importer.run(SONARR, database)

    record = host.library.tv_record(LibraryTarget("tv", "the-expanse"))
    assert [episode.item.key for episode in record.episodes] == ["s01e01", "s01e02"]
    assert [note.detail for note in report.notes] == [
        "the-expanse/s01e02 is no longer in the source and was kept"
    ]


def test_monitor_new_items_comes_from_the_source(host: _Host, tmp_path: Path) -> None:
    """Sonarr v4's ``NewItemMonitorTypes``: 0 is All, 1 is None."""

    database = _sonarr(tmp_path)
    target = LibraryTarget("tv", "the-expanse")
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE Series SET MonitorNewItems = 1")
    host.importer.run(SONARR, database)
    assert host.target_details.monitor_new_items(target) is False

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE Series SET MonitorNewItems = 0")
    host.importer.run(SONARR, database)
    assert host.target_details.monitor_new_items(target) is True


def test_a_refreshed_episode_the_source_now_holds_under_its_own_key_is_not_kept_twice(
    host: _Host, tmp_path: Path
) -> None:
    """A catalog refresh keys new episodes by provider id (ADR-0056)."""

    database = _sonarr(tmp_path)
    host.importer.run(SONARR, database)
    target = LibraryTarget("tv", "the-expanse")
    held = host.library.tv_record(target)
    host.library.replace_tv(
        replace(
            held,
            episodes=(
                *held.episodes,
                EpisodeRecord(MediaItem(target, "tvdb-555"), 1, 3),
                EpisodeRecord(MediaItem(target, "tvdb-556"), 2, 1, absolute_numbers=(7,)),
            ),
        )
    )
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO Episodes (SeriesId, SeasonNumber, EpisodeNumber, "
            "AbsoluteEpisodeNumber, EpisodeFileId) VALUES (1, 1, 3, NULL, 0), (1, 2, 2, 7, 0)"
        )
    report = host.importer.run(SONARR, database)

    episodes = {episode.item.key: episode for episode in host.library.tv_record(target).episodes}
    assert set(episodes) == {"s01e01", "s01e02", "s01e03", "s02e02", "tvdb-556"}
    assert episodes["s02e02"].absolute_numbers == (7,)
    assert episodes["tvdb-556"].absolute_numbers == ()
    assert "the-expanse/tvdb-555 is S1E3 in the source under another key, which replaces it" in [
        note.detail for note in report.notes
    ]


def test_the_source_database_is_neither_written_to_nor_touched(host: _Host, tmp_path: Path) -> None:
    database = _sonarr(tmp_path)
    before = database.read_bytes()
    database.chmod(stat.S_IRUSR)
    try:
        host.importer.run(SONARR, database)
    finally:
        database.chmod(stat.S_IRUSR | stat.S_IWUSR)

    assert database.read_bytes() == before
    # A read-only open leaves no journal behind either.
    assert not list(tmp_path.glob("sonarr.db-*"))


def test_importing_a_custom_format_and_its_specifications(host: _Host, tmp_path: Path) -> None:
    specifications = json.dumps(
        [
            _specification("ReleaseTitleSpecification", "x265"),
            _specification("SourceSpecification", 7),
            _specification("ResolutionSpecification", 1080),
            _specification("LanguageSpecification", 1),
            _specification("QualityModifierSpecification", 5),
            _specification("SizeSpecification", None, min=1.0, max=2.0),
        ]
    )
    host.importer.run(RADARR, _radarr(tmp_path, formats=[(1, "HEVC 1080p", specifications)]))

    stored = host.formats.get("hevc-1080p")
    assert stored.name == "HEVC 1080p"
    assert [item.kind.value for item in stored.specifications] == [
        "release-title",
        "source",
        "resolution",
        "language",
        "quality-modifier",
        "size",
    ]
    assert stored.specifications[1].parameters() == {"source": "webdl"}
    assert stored.specifications[5].parameters() == {
        "minimum": str(1024**3),
        "maximum": str(2 * 1024**3),
    }


def test_the_two_applications_source_numbering_is_translated_separately(
    host: _Host, tmp_path: Path
) -> None:
    specifications = json.dumps([_specification("SourceSpecification", 6)])
    host.importer.run(RADARR, _radarr(tmp_path, formats=[(1, "Radarr Six", specifications)]))
    host.importer.run(SONARR, _sonarr(tmp_path, formats=[(1, "Sonarr Six", specifications)]))

    # Radarr's sixth source is television; Sonarr's is Bluray.
    assert host.formats.get("radarr-six").specifications[0].parameters() == {"source": "tv"}
    assert host.formats.get("sonarr-six").specifications[0].parameters() == {"source": "bluray"}


def test_a_specification_with_no_counterpart_is_reported_not_guessed(
    host: _Host, tmp_path: Path
) -> None:
    specifications = json.dumps(
        [
            _specification("ReleaseTitleSpecification", "x265"),
            _specification("IndexerFlagSpecification", 1),
        ]
    )
    report = host.importer.run(RADARR, _radarr(tmp_path, formats=[(1, "Mixed", specifications)]))

    assert host.formats.get("mixed").specifications[0].parameters() == {"pattern": "x265"}
    assert [note.detail for note in report.notes] == [
        "IndexerFlagSpecification has no equivalent here"
    ]


def test_a_format_left_with_nothing_expressible_is_not_created(host: _Host, tmp_path: Path) -> None:
    specifications = json.dumps([_specification("IndexerFlagSpecification", 1)])
    report = host.importer.run(RADARR, _radarr(tmp_path, formats=[(1, "Flagged", specifications)]))

    assert host.formats.list() == ()
    assert "custom-format" not in report.created
    assert [note.detail for note in report.notes] == [
        "IndexerFlagSpecification has no equivalent here",
        "'Flagged' has no specification this host can express",
    ]


def test_a_specification_value_outside_this_host_range_is_reported(
    host: _Host, tmp_path: Path
) -> None:
    specifications = json.dumps([_specification("ResolutionSpecification", 4320)])
    report = host.importer.run(RADARR, _radarr(tmp_path, formats=[(1, "8K", specifications)]))

    assert next(note.detail for note in report.notes) == (
        "ResolutionSpecification carries a value this host cannot map"
    )


def test_importing_a_quality_profile_with_its_cutoff_and_scores(
    host: _Host, tmp_path: Path
) -> None:
    specifications = json.dumps([_specification("ReleaseTitleSpecification", "x265")])
    profile = (
        1,
        "HD",
        2,
        _items("HDTV-720p", "WEBDL-1080p", "Bluray-1080p"),
        -100,
        50,
        0,
        json.dumps([{"format": 1, "score": 300}]),
    )
    host.importer.run(
        RADARR,
        _radarr(tmp_path, formats=[(1, "HEVC", specifications)], profiles=[profile]),
    )

    stored = host.profiles.get("hd")
    assert [group.definition_ids for group in stored.groups] == [
        ("hdtv-720p",),
        ("webdl-1080p",),
        ("bluray-1080p",),
    ]
    assert stored.cutoff == "webdl-1080p"
    assert stored.cutoff_format_score == 50
    assert stored.min_format_score == -100
    assert not stored.upgrade_allowed
    assert stored.format_scores == {"hevc": 300}


def _profile(profile_id: int, name: str) -> tuple[int, str, int, str, int, int, int, str]:
    return (profile_id, name, 3, _items("WEBDL-1080p", "Bluray-1080p"), 0, 0, 1, "[]")


def test_imported_targets_are_bound_to_the_profile_upstream_had_them_on(
    host: _Host, tmp_path: Path
) -> None:
    """Dogfood session 2: every imported target judged releases by the host
    default because the importer never read ``QualityProfileId``."""

    host.importer.run(
        SONARR,
        _sonarr(
            tmp_path,
            series=[(1, "The Expanse", "the-expanse"), (2, "Dark", "dark")],
            episodes=[(1, 1, 1, 1), (2, 1, 1, 0)],
            profiles=[_profile(4, "HD-1080p"), _profile(7, "Anime")],
            profile_assignments={1: 4, 2: 7},
        ),
    )
    host.importer.run(
        RADARR,
        _radarr(tmp_path, profiles=[_profile(5, "Ultra-HD")], profile_assignments={1: 5}),
    )

    assert host.profiles.assignment(LibraryTarget("tv", "the-expanse")) == "hd-1080p"
    assert host.profiles.assignment(LibraryTarget("tv", "dark")) == "anime"
    assert host.profiles.assignment(LibraryTarget("movie", "blade-runner")) == "ultra-hd"


def test_a_target_on_an_unimported_profile_is_reported_and_left_on_the_default(
    host: _Host, tmp_path: Path
) -> None:
    report = host.importer.run(SONARR, _sonarr(tmp_path, profile_assignments={1: 9}))

    assert host.profiles.assignment(LibraryTarget("tv", "the-expanse")) is None
    assert "the-expanse names quality profile 9, which was not imported" in [
        note.detail for note in report.notes
    ]


def test_a_grouped_quality_keeps_its_members_and_can_be_the_cutoff(
    host: _Host, tmp_path: Path
) -> None:
    items = json.dumps(
        [
            {"id": 1, "quality": {"id": 1, "name": "HDTV-720p"}, "allowed": True},
            {
                "id": 1000,
                "name": "1080p",
                "allowed": True,
                "items": [
                    {"quality": {"id": 3, "name": "WEBDL-1080p"}},
                    {"quality": {"id": 7, "name": "Bluray-1080p"}},
                ],
            },
        ]
    )
    host.importer.run(
        RADARR,
        _radarr(tmp_path, profiles=[(1, "Grouped", 1000, items, 0, 0, 1, "[]")]),
    )

    stored = host.profiles.get("grouped")
    assert [group.definition_ids for group in stored.groups] == [
        ("hdtv-720p",),
        ("webdl-1080p", "bluray-1080p"),
    ]
    assert stored.cutoff == "webdl-1080p"


def test_a_quality_this_host_does_not_define_is_reported(host: _Host, tmp_path: Path) -> None:
    items = json.dumps(
        [
            {"id": 1, "quality": {"id": 1, "name": "WEBDL-1080p"}, "allowed": True},
            {"id": 2, "quality": {"id": 99, "name": "Hologram-4320p"}, "allowed": True},
        ]
    )
    report = host.importer.run(
        RADARR, _radarr(tmp_path, profiles=[(1, "Future", 1, items, 0, 0, 1, "[]")])
    )

    assert [group.definition_ids for group in host.profiles.get("future").groups] == [
        ("webdl-1080p",)
    ]
    assert [note.detail for note in report.notes] == [
        "quality 'Hologram-4320p' has no definition here"
    ]


def test_a_cutoff_naming_a_quality_that_was_dropped_is_reported(
    host: _Host, tmp_path: Path
) -> None:
    items = json.dumps(
        [
            {"id": 1, "quality": {"id": 1, "name": "WEBDL-1080p"}, "allowed": True},
            {"id": 2, "quality": {"id": 99, "name": "Hologram-4320p"}, "allowed": True},
        ]
    )
    report = host.importer.run(
        RADARR, _radarr(tmp_path, profiles=[(1, "Future", 2, items, 0, 0, 1, "[]")])
    )

    assert host.profiles.get("future").cutoff is None
    assert [note.detail for note in report.notes][-1] == (
        "cutoff 2 is not among the qualities this host kept"
    )


def test_a_disallowed_quality_is_not_ranked_at_all(host: _Host, tmp_path: Path) -> None:
    items = json.dumps(
        [
            {"id": 1, "quality": {"id": 1, "name": "SDTV"}, "allowed": False},
            {"id": 2, "quality": {"id": 3, "name": "WEBDL-1080p"}, "allowed": True},
        ]
    )
    host.importer.run(RADARR, _radarr(tmp_path, profiles=[(1, "Web", 3, items, 0, 0, 1, "[]")]))

    assert [group.definition_ids for group in host.profiles.get("web").groups] == [("webdl-1080p",)]


def test_a_profile_allowing_nothing_this_host_defines_is_not_created(
    host: _Host, tmp_path: Path
) -> None:
    items = json.dumps([{"id": 1, "quality": {"id": 99, "name": "Hologram"}, "allowed": True}])
    report = host.importer.run(
        RADARR, _radarr(tmp_path, profiles=[(1, "Future", 1, items, 0, 0, 1, "[]")])
    )

    assert host.profiles.list() == ()
    assert [note.detail for note in report.notes][-1] == (
        "'Future' allows no quality this host defines"
    )


def test_a_score_naming_a_format_that_was_not_imported_is_reported(
    host: _Host, tmp_path: Path
) -> None:
    profile = (1, "HD", 1, _items("WEBDL-1080p"), 0, 0, 1, json.dumps([{"format": 9, "score": 40}]))
    report = host.importer.run(RADARR, _radarr(tmp_path, profiles=[profile]))

    assert host.profiles.get("hd").format_scores == {}
    assert [note.detail for note in report.notes] == [
        "score 40 names custom format 9, which was not imported"
    ]


def test_a_zero_score_for_an_unimported_format_is_not_worth_a_note(
    host: _Host, tmp_path: Path
) -> None:
    profile = (1, "HD", 1, _items("WEBDL-1080p"), 0, 0, 1, json.dumps([{"format": 9, "score": 0}]))
    report = host.importer.run(RADARR, _radarr(tmp_path, profiles=[profile]))

    assert report.notes == []


def test_a_second_import_updates_the_profile_it_created(host: _Host, tmp_path: Path) -> None:
    database = _radarr(tmp_path, profiles=[(1, "HD", 1, _items("WEBDL-1080p"), 0, 0, 1, "[]")])
    host.importer.run(RADARR, database)

    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE QualityProfiles SET Name = 'HD Renamed', Items = ? WHERE Id = 1",
            (_items("WEBDL-1080p", "Bluray-1080p"),),
        )
    second = host.importer.run(RADARR, database)

    stored = host.profiles.get("hd")
    assert stored.name == "HD Renamed"
    assert len(stored.groups) == 2
    assert second.updated["quality-profile"] == 1
    assert len(host.profiles.list()) == 1


def test_a_file_whose_quality_this_host_lacks_is_reported_not_recorded(
    host: _Host, tmp_path: Path
) -> None:
    quality = json.dumps({"quality": {"id": 99, "name": "Hologram-4320p"}})
    report = host.importer.run(RADARR, _radarr(tmp_path, files=[(1, "Blade.Runner.mkv", quality)]))

    assert host.files.list() == ()
    assert [note.detail for note in report.notes] == [
        "the file at Blade.Runner.mkv has quality 'Hologram-4320p', which has no definition here"
    ]


def test_a_files_repack_revision_survives_the_import(host: _Host, tmp_path: Path) -> None:
    quality = json.dumps(
        {
            "quality": {"id": 3, "name": "WEBDL-1080p"},
            "revision": {"version": 2, "real": 1, "isRepack": True},
        }
    )
    host.importer.run(RADARR, _radarr(tmp_path, files=[(1, "Blade.Runner.mkv", quality)]))

    present = host.files.get(LibraryTarget("movie", "blade-runner"), "default")
    assert present is not None
    assert (present.revision.version, present.revision.real) == (2, 1)
    assert present.revision.is_repack


def test_upstream_s_date_added_dates_each_imported_file(host: _Host, tmp_path: Path) -> None:
    """A cut-over file keeps its real age for RSS sync's propers.

    A schema without ``DateAdded`` leaves the file undated rather than failing.
    """

    sonarr_root, radarr_root = tmp_path / "sonarr", tmp_path / "radarr"
    sonarr_root.mkdir()
    radarr_root.mkdir()
    sonarr, radarr = _sonarr(sonarr_root), _radarr(radarr_root)
    for database, table, value in (
        (sonarr, "EpisodeFiles", "2024-05-06 07:08:09Z"),
        (radarr, "MovieFiles", "2023-01-02T03:04:05"),
    ):
        with sqlite3.connect(database) as connection:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN DateAdded DATETIME")
            connection.execute(f"UPDATE {table} SET DateAdded = ?", (value,))

    host.importer.run(SONARR, sonarr)
    host.importer.run(RADARR, radarr)

    added = {item.target.owner: item.added for item in host.files.list()}
    assert added == {
        "tv": datetime(2024, 5, 6, 7, 8, 9, tzinfo=UTC),
        "movie": datetime(2023, 1, 2, 3, 4, 5, tzinfo=UTC),
    }


def test_a_file_without_upstream_s_date_added_is_undated(host: _Host, tmp_path: Path) -> None:
    host.importer.run(RADARR, _radarr(tmp_path))

    present = host.files.get(LibraryTarget("movie", "blade-runner"), "default")
    assert present is not None
    assert present.added is None


def test_a_scene_name_is_preferred_over_the_path_as_the_release_title(
    host: _Host, tmp_path: Path
) -> None:
    database = _radarr(tmp_path)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE MovieFiles SET SceneName = 'Blade.Runner.1982.1080p.WEB-DL.x265-GRP'"
        )
    host.importer.run(RADARR, database)

    present = host.files.get(LibraryTarget("movie", "blade-runner"), "default")
    assert present is not None
    assert present.release_title == "Blade.Runner.1982.1080p.WEB-DL.x265-GRP"


def test_a_row_without_a_title_is_reported_and_skipped(host: _Host, tmp_path: Path) -> None:
    report = host.importer.run(RADARR, _radarr(tmp_path, movies=[(1, "", 1982, 78, "")], files=()))

    assert host.profiles.list() == ()
    assert [note.detail for note in report.notes] == ["row has no id or title"]


def test_a_series_with_no_episodes_is_reported_and_skipped(host: _Host, tmp_path: Path) -> None:
    report = host.importer.run(SONARR, _sonarr(tmp_path, episodes=(), files=()))

    with pytest.raises(LookupError):
        host.library.tv_record(LibraryTarget("tv", "the-expanse"))
    assert [note.detail for note in report.notes] == ["'The Expanse' has no episode to import"]


def test_unreadable_embedded_json_is_one_rows_problem(host: _Host, tmp_path: Path) -> None:
    report = host.importer.run(
        RADARR,
        _radarr(
            tmp_path,
            files=[(1, "Blade.Runner.mkv", "{not json")],
            formats=[(1, "Broken", "{not json")],
        ),
    )

    assert host.formats.list() == ()
    assert host.files.list() == ()
    assert [note.kind for note in report.notes] == ["custom-format", "item-file"]
    assert report.created == {"root-folder": 1, "movie": 1}


def test_the_report_is_plain_data(host: _Host, tmp_path: Path) -> None:
    report = host.importer.run(SONARR, _sonarr(tmp_path))

    assert report_payload(report) == {
        "source": "sonarr",
        "created": {"item-file": 1, "root-folder": 1, "series": 1},
        "updated": {},
        "notes": [],
    }


#: TRaSH's anime episode format, the one that named a real library file
#: ``Black Clover (2017) - S02E01 - 171 - The Battle Begins [CR WEBDL-1080p]
#: [8bit][AVC][AAC 2.0][JA]-Erai-raws.mkv``.
#: A deployed Sonarr standard format, as adopted whole.
STANDARD_FORMAT = (
    "{Series TitleYear} - S{season:00}E{episode:00} - "
    "{Episode CleanTitle} [{Custom Formats }{Quality Full}]{-Release Group}"
)
ANIME_FORMAT = (
    "{Series TitleYear} - S{season:00}E{episode:00} - {absolute:000} - {Episode CleanTitle} "
    "[{Custom Formats }{Quality Full}]{[MediaInfo VideoDynamicRangeType]}"
    "[{MediaInfo VideoBitDepth}bit]{[MediaInfo VideoCodec]}"
    "[{Mediainfo AudioCodec} { Mediainfo AudioChannels}]{MediaInfo AudioLanguages}"
    "{-Release Group}"
)


def naming_config(database: Path, **columns: object) -> Path:
    """Give an upstream database its stored ``NamingConfig`` row."""

    names = ["Id", *columns]
    with sqlite3.connect(database) as connection:
        connection.execute(f"CREATE TABLE NamingConfig ({', '.join(names)})")
        connection.execute(
            f"INSERT INTO NamingConfig VALUES ({', '.join('?' for _ in names)})",
            (1, *columns.values()),
        )
    return database


def test_sonarr_naming_is_adopted_as_far_as_solarr_renders_it(host: _Host, tmp_path: Path) -> None:
    database = naming_config(
        _sonarr(tmp_path),
        RenameEpisodes=1,
        ReplaceIllegalCharacters=0,
        ColonReplacementFormat=4,
        MultiEpisodeStyle=5,
        StandardEpisodeFormat=STANDARD_FORMAT,
        DailyEpisodeFormat="{Series Title} - {Air-Date}",
        AnimeEpisodeFormat=ANIME_FORMAT,
        SeriesFolderFormat="{Series TitleYear} [tvdbid-{TvdbId}]",
        SeasonFolderFormat="Season {season}",
        SpecialsFolderFormat="Specials",
    )

    report = host.importer.run(SONARR, database)

    assert host.naming.values("tv") == {
        "series_folder": "{Series TitleYear} [tvdbid-{TvdbId}]",
        "season_folder": "Season {season}",
        "specials_folder": "Specials",
        "standard_episode": STANDARD_FORMAT,
        "daily_episode": "{Series Title} - {Air-Date}",
        "anime_episode": ANIME_FORMAT,
        "multi_episode_style": "prefixed_range",
        # The colon format is kept, and is inert upstream too while replacement is off.
        "replace_illegal_characters": "no",
        "colon_replacement": "smart",
    }
    # Nothing is given up: media info renders.
    assert [note.detail for note in report.notes if note.kind == "naming"] == []
    assert report.created["series"] == 1


def test_upstream_switches_solarr_cannot_honour_are_reported_not_refused(
    host: _Host, tmp_path: Path
) -> None:
    database = naming_config(
        _sonarr(tmp_path),
        RenameEpisodes=0,
        ReplaceIllegalCharacters=1,
        ColonReplacementFormat=5,
        CustomColonReplacementFormat=" -",
        MultiEpisodeStyle=9,
        StandardEpisodeFormat="{Episode Title} {Quality Full}",
        SeasonFolderFormat="S{season}",
    )
    host.naming.save(
        "tv",
        {"standard_episode": "{Series Title} S{season}E{episode}", "multi_episode_style": "scene"},
    )

    report = host.importer.run(SONARR, database)

    assert [note.detail for note in report.notes if note.kind == "naming"] == [
        "renameEpisodes is off upstream: Solarr always renames imported files",
        "colonReplacementFormat Custom (' -') is not supported: Solarr keeps delete",
        "multiEpisodeStyle 9 is not one Solarr knows",
        (
            "standardEpisodeFormat '{Episode Title} {Quality Full}' was not adopted (must "
            "contain the season and episode numbers); Solarr's is kept"
        ),
        "replaceIllegalCharacters: replaced Solarr's saved 'no' with 'yes'",
        "seasonFolderFormat: replaced Solarr's saved 'Season {season:00}' with 'S{season}'",
    ]
    # What could not be adopted keeps Solarr's saved value, what could is
    # stored, and the library still imports.
    values = host.naming.values("tv")
    assert values["standard_episode"] == "{Series Title} S{season}E{episode}"
    assert values["multi_episode_style"] == "scene"
    assert values["season_folder"] == "S{season}"
    assert values["replace_illegal_characters"] == "yes"
    assert values["colon_replacement"] == "delete"
    assert report.created["series"] == 1


#: TRaSH's Radarr formats: Radarr's ``{imdb-…}``/``{edition-…}`` tags, and a
#: ``{tmdb-…}`` wrapper Radarr has no tag for and writes literally.
TRASH_MOVIE_FILE = (
    "{Movie CleanTitle} {(Release Year)} {imdb-{ImdbId}} {edition-{Edition Tags}} "
    "{[Custom Formats]}{[Quality Full]}{[MediaInfo 3D]}{[MediaInfo VideoDynamicRangeType]}"
    "{[Mediainfo AudioCodec}{ Mediainfo AudioChannels]}{[Mediainfo VideoCodec]}"
    "{-Release Group}"
)
TRASH_MOVIE_FOLDER = "{Movie CleanTitle} ({Release Year}) {tmdb-{TmdbId}}"


def test_radarr_naming_is_adopted_as_far_as_solarr_renders_it(host: _Host, tmp_path: Path) -> None:
    database = naming_config(
        _radarr(tmp_path),
        RenameEpisodes=1,
        ReplaceIllegalCharacters=1,
        ColonReplacementFormat=0,
        StandardMovieFormat=TRASH_MOVIE_FILE,
        MovieFolderFormat=TRASH_MOVIE_FOLDER,
    )

    report = host.importer.run(RADARR, database)

    config = host.naming.config("movie")
    assert config.values == {
        "movie_folder": "{Movie CleanTitle} ({Release Year}) {{tmdb-{TmdbId}}}",
        "movie_file": TRASH_MOVIE_FILE,
        "replace_illegal_characters": "yes",
        "colon_replacement": "delete",
    }
    # The preview names its sample file (quality, format and group included).
    assert {example.key: example.path for example in config.examples} == {
        "movie_folder": "The Amélie Heist Part 2 (2010) {tmdb-12345}",
        "movie": "The Amélie Heist Part 2 (2010) {tmdb-12345}/"
        "The Amélie Heist Part 2 (2010) {imdb-tt0123456} "
        "[HDR][Bluray-1080p Proper][HDR10][DTS 5.1][x264]-EVOLVE.mkv",
        "movie_edition": "The Amélie Heist Part 2 (2010) {tmdb-12345}/"
        "The Amélie Heist Part 2 (2010) {imdb-tt0123456} {edition-Director's Cut} "
        "[HDR][Bluray-1080p Proper][HDR10][DTS 5.1][x264]-EVOLVE.mkv",
    }
    # Only the literal {tmdb-...} wrapper was respelled, which renders identically.
    assert [note.detail for note in report.notes if note.kind == "naming"] == []
    assert report.created["movie"] == 1


@pytest.mark.parametrize(
    ("surface", "setting", "upstream", "stored"),
    [
        # A substitute keeps the original's separator and case.
        (
            RADARR,
            "StandardMovieFormat",
            "{Movie.CleanTitleYear}",
            "{Movie.CleanTitle}{.Release.Year}",
        ),
        (RADARR, "StandardMovieFormat", "{movie titleyear}", "{movie title}{ (release year)}"),
        # The year is optional inside the substitute, as in Solarr's default.
        (RADARR, "StandardMovieFormat", "{Movie.TitleYear}", "{Movie.Title}{.(Release.Year)}"),
        # A removal leaves one separator between what remains, none at an
        # edge it touched, and the edges it did not touch alone.
        (
            SONARR,
            "StandardEpisodeFormat",
            "{Series.Title}.{Original.Title}.S{season:00}E{episode:00}.{Release.Hash}",
            "{Series.Title}.S{season:00}E{episode:00}",
        ),
        (
            SONARR,
            "StandardEpisodeFormat",
            "{Series Title}_-_{Original Title}_-_S{season:00}E{episode:00}",
            "{Series Title}_-_S{season:00}E{episode:00}",
        ),
        (
            SONARR,
            "SeasonFolderFormat",
            " Season {season:00} {Quality Full}",
            " Season {season:00}",
        ),
        # Of the runs around a removal, the one that separates more is kept.
        (
            SONARR,
            "StandardEpisodeFormat",
            "{Series Title} ({Original Title}) - S{season:00}E{episode:00}",
            "{Series Title} - S{season:00}E{episode:00}",
        ),
        (
            RADARR,
            "StandardMovieFormat",
            "{Movie Title} - {Original Title}-{Release Hash} ({Release Year})",
            "{Movie Title} - ({Release Year})",
        ),
        # A group keeps what it can still render.
        (
            SONARR,
            "StandardEpisodeFormat",
            "{Series Title} - S{season:00}E{episode:00} [{Original Title} {TvdbId}]",
            "{Series Title} - S{season:00}E{episode:00} [{TvdbId}]",
        ),
    ],
)
def test_a_reduced_format_keeps_upstreams_spelling(
    host: _Host, surface: str, setting: str, upstream: str, stored: str
) -> None:
    settings = {setting[:1].lower() + setting[1:]: upstream}

    adopt_naming(host.naming, surface, settings)

    owner = "tv" if surface == SONARR else "movie"
    key = {
        "StandardEpisodeFormat": "standard_episode",
        "SeasonFolderFormat": "season_folder",
        "StandardMovieFormat": "movie_file",
    }[setting]
    assert host.naming.values(owner)[key] == stored


def test_a_re_import_replaces_a_native_naming_edit_and_says_so(host: _Host, tmp_path: Path) -> None:
    database = naming_config(_sonarr(tmp_path), SeasonFolderFormat="S{season}")
    host.importer.run(SONARR, database)
    host.naming.save("tv", {"season_folder": "Season {season}"})

    report = host.importer.run(SONARR, database)

    assert host.naming.values("tv")["season_folder"] == "S{season}"
    assert [note.detail for note in report.notes if note.kind == "naming"] == [
        "seasonFolderFormat: replaced Solarr's saved 'Season {season}' with 'S{season}'"
    ]


def test_the_mapping_table_is_what_makes_a_re_import_idempotent(
    host: _Host, tmp_path: Path
) -> None:
    database = _radarr(tmp_path)
    host.importer.run(RADARR, database)
    second = host.importer.run(RADARR, database)

    # The mapping, not the title, is what the second run recognized.
    assert host.mappings.resolve(RADARR, "movie", 1) == "blade-runner"
    assert second.created == {"item-file": 1}
    assert second.updated == {"root-folder": 1, "movie": 1}
    assert len(host.library.movie_records("movie")) == 1


def test_a_sonarr_re_import_keeps_the_series_origin_country(host: _Host, tmp_path: Path) -> None:
    """The importer replaces the series without a country; the store
    keeps the provider's, so its country-qualified title still binds."""

    database = _sonarr(tmp_path)
    host.importer.run(SONARR, database)
    (record,) = host.library.tv_records("tv")
    host.library.replace_tv(replace(record, original_country="US"))

    host.importer.run(SONARR, database)

    assert host.library.tv_record(record.target).original_country == "US"


# ------------------------------------------------------- native reconciliation

_NATIVE_ITEM = "item:v1:native"


def _native_movie(host: _Host, key: str, tmdb_id: int | None = 78) -> LibraryTarget:
    """A movie this host already manages, added natively with provider item keys."""

    target = LibraryTarget("movie", key)
    host.library.add_movie(
        MovieRecord(
            target,
            "Blade Runner",
            (),
            1982,
            (MovieEdition(MediaItem(target, _NATIVE_ITEM), is_default=True),),
            tmdb_id,
            None,
        )
    )
    host.details.record(
        TargetDetails(target, f"/media/solarr/movies/{key}", monitored=True, root_folder=None)
    )
    host.details.monitor_item(target, _NATIVE_ITEM, monitored=True)
    host.files.record(
        ItemFile(None, target, _NATIVE_ITEM, f"/media/solarr/movies/{key}/br.mkv", "webdl-1080p")
    )
    return target


def _native_series(host: _Host, key: str, tvdb_id: int = 121361) -> LibraryTarget:
    target = LibraryTarget("tv", key)
    host.library.add_tv(
        TvRecord(
            target,
            "The Expanse",
            (),
            (
                EpisodeRecord(MediaItem(target, "item:v1:e1"), 1, 1),
                EpisodeRecord(MediaItem(target, "item:v1:e2"), 1, 2),
            ),
            tvdb_id=tvdb_id,
        )
    )
    host.details.record(TargetDetails(target, "/media/solarr/tv/the-expanse", monitored=False))
    return target


def test_a_natively_managed_movie_is_adopted_not_duplicated(host: _Host, tmp_path: Path) -> None:
    target = _native_movie(host, "blade-runner-native")

    report = host.importer.run(RADARR, _radarr(tmp_path))

    # One target for the work, under the native key, with its catalog intact.
    records = host.library.movie_records("movie")
    assert [record.target.key for record in records] == ["blade-runner-native"]
    assert [edition.item.key for edition in records[0].editions] == [_NATIVE_ITEM]
    assert host.mappings.resolve(RADARR, "adopted-movie", 1) == "blade-runner-native"
    assert host.mappings.resolve(RADARR, "movie", 1) is None
    assert report.updated == {"movie": 1}
    assert "movie" not in report.created
    # The host's own state wins: path, monitoring and its file are untouched,
    # and upstream's file is not recorded against a catalog it does not match.
    details = host.details.get(target)
    assert details is not None
    assert (details.path, details.monitored) == ("/media/solarr/movies/blade-runner-native", True)
    assert host.details.item_monitored(target, _NATIVE_ITEM) is True
    assert [item.path for item in host.files.list(target)] == [
        "/media/solarr/movies/blade-runner-native/br.mkv"
    ]
    assert [(note.kind, note.detail, note.source_id) for note in report.notes] == [
        (
            "adopted",
            (
                "adopted native movie/blade-runner-native for 'Blade Runner', keeping this "
                "host's catalog, path, monitoring, profile and files; source had 1 file at "
                "/movies/blade-runner/Blade.Runner.1982.1080p.WEB-DL.mkv "
                "(not recorded; nothing moved); source path /movies/blade-runner differs "
                "from /media/solarr/movies/blade-runner-native"
            ),
            1,
        )
    ]


def test_adopting_a_native_movie_is_idempotent(host: _Host, tmp_path: Path) -> None:
    _native_movie(host, "blade-runner-native")
    database = _radarr(tmp_path)

    host.importer.run(RADARR, database)
    second = host.importer.run(RADARR, database)

    records = host.library.movie_records("movie")
    assert [record.target.key for record in records] == ["blade-runner-native"]
    assert [edition.item.key for edition in records[0].editions] == [_NATIVE_ITEM]
    assert second.created == {}
    assert second.updated == {"root-folder": 1, "movie": 1}


def test_a_natively_managed_series_is_adopted_by_tvdb_id(host: _Host, tmp_path: Path) -> None:
    target = _native_series(host, "series-native")

    database = _sonarr(
        tmp_path,
        episodes=((1, 1, 1, 1), (1, 1, 2, 2)),
        files=((1, 1, "S01E01.mkv", _QUALITY), (2, 1, "S01E02.mkv", _QUALITY)),
    )
    report = host.importer.run(SONARR, database)
    second = host.importer.run(SONARR, database)

    records = host.library.tv_records("tv")
    assert [record.target.key for record in records] == ["series-native"]
    assert [episode.item.key for episode in records[0].episodes] == ["item:v1:e1", "item:v1:e2"]
    assert host.mappings.resolve(SONARR, "adopted-series", 1) == "series-native"
    assert host.mappings.resolve(SONARR, "series", 1) is None
    assert host.files.list(target) == ()
    details = host.details.get(target)
    assert details is not None
    assert (details.path, details.monitored) == ("/media/solarr/tv/the-expanse", False)
    assert report.updated == {"series": 1}
    assert [(note.kind, note.detail) for note in report.notes] == [
        (
            "adopted",
            (
                "adopted native tv/series-native for 'The Expanse', keeping this host's "
                "catalog, path, monitoring, profile and files; source had 2 episode files "
                "under /tv/show (not recorded; nothing moved); source path /tv/show "
                "differs from /media/solarr/tv/the-expanse"
            ),
        )
    ]
    assert second.created == {}
    assert second.updated == {"root-folder": 1, "series": 1}


def test_several_native_matches_are_reported_and_never_merged(host: _Host, tmp_path: Path) -> None:
    first = _native_movie(host, "blade-runner-a")
    second = _native_movie(host, "blade-runner-b")

    report = host.importer.run(RADARR, _radarr(tmp_path))

    records = host.library.movie_records("movie")
    assert [record.target.key for record in records] == ["blade-runner-a", "blade-runner-b"]
    for target in (first, second):
        assert [edition.item.key for edition in host.library.movie_record(target).editions] == [
            _NATIVE_ITEM
        ]
    assert host.mappings.resolve(RADARR, "movie", 1) is None
    assert host.mappings.resolve(RADARR, "adopted-movie", 1) is None
    assert "movie" not in report.created
    assert "movie" not in report.updated
    assert [(note.kind, note.detail, note.source_id) for note in report.notes] == [
        (
            "ambiguous",
            (
                "'Blade Runner' matches 2 targets here (blade-runner-a, blade-runner-b); "
                "it was skipped rather than merged into a guess"
            ),
            1,
        )
    ]


def test_a_native_movie_without_the_external_id_is_not_adopted(host: _Host, tmp_path: Path) -> None:
    _native_movie(host, "blade-runner", tmdb_id=None)
    database = _radarr(tmp_path, movies=((1, "Blade Runner", 1982, 0, "tt0083658"),))

    report = host.importer.run(RADARR, database)

    # No id to match on, so the importer behaves as before: a new target.
    keys = [record.target.key for record in host.library.movie_records("movie")]
    assert keys == ["blade-runner", "blade-runner-1982"]
    assert host.mappings.resolve(RADARR, "movie", 1) == "blade-runner-1982"
    assert report.created == {"root-folder": 1, "movie": 1, "item-file": 1}


# ------------------------------------------------- lost-mapping recovery


def _scored_profile(
    profile_id: int, name: str, format_id: int, score: int
) -> tuple[int, str, int, str, int, int, int, str]:
    scores = json.dumps([{"format": format_id, "score": score}])
    return (profile_id, name, 3, _items("WEBDL-1080p"), 0, 0, 1, scores)


def _shared_named_sources(tmp_path: Path) -> tuple[Path, Path]:
    """Both applications carrying 'Any' and one format; Radarr alone has 'HD'."""

    specifications = json.dumps([_specification("ReleaseTitleSpecification", "dual")])
    formats = [(1, "Anime Dual Audio", specifications)]
    sonarr_dir = tmp_path / "sonarr"
    radarr_dir = tmp_path / "radarr"
    sonarr_dir.mkdir()
    radarr_dir.mkdir()
    sonarr = _sonarr(sonarr_dir, formats=formats, profiles=[_scored_profile(1, "Any", 1, 10)])
    radarr = _radarr(
        radarr_dir,
        formats=formats,
        profiles=[_scored_profile(1, "Any", 1, 20), _profile(2, "HD")],
        files=(),
    )
    return sonarr, radarr


@pytest.mark.parametrize("order", [(SONARR, RADARR), (RADARR, SONARR)])
def test_a_lost_mapping_table_reuses_the_records_an_earlier_import_made(
    host: _Host, tmp_path: Path, order: tuple[str, str]
) -> None:
    sonarr, radarr = _shared_named_sources(tmp_path)
    databases = {SONARR: sonarr, RADARR: radarr}
    first = [host.importer.run(source, databases[source]) for source in (SONARR, RADARR)]
    assert not [note for report in first for note in report.notes if note.kind == "recovered"]
    profiles = sorted(item.key for item in host.profiles.list())
    formats = sorted(item.key for item in host.formats.list())
    assert profiles == ["any", "any-radarr", "hd"]
    assert formats == ["anime-dual-audio", "anime-dual-audio-radarr"]

    # The production host lost its import_mappings table.
    host.mappings.forget(SONARR)
    host.mappings.forget(RADARR)
    reports = {source: host.recovering.run(source, databases[source]) for source in order}

    def leftover(key: str) -> str:
        # Run first, Radarr still sees Sonarr's plain-slug record unclaimed.
        return f" (also unclaimed and left alone: {key})" if order[0] == RADARR else ""

    assert sorted(item.key for item in host.profiles.list()) == profiles
    assert sorted(item.key for item in host.formats.list()) == formats
    for report in reports.values():
        assert "quality-profile" not in report.created
        assert "custom-format" not in report.created
    assert host.mappings.resolve(SONARR, "quality-profile", 1) == "any"
    assert host.mappings.resolve(SONARR, "custom-format", 1) == "anime-dual-audio"
    # Radarr binds to its own source-specific keys, never Sonarr's plain ones,
    # and takes the plain slug only for a profile Sonarr never had.
    assert host.mappings.resolve(RADARR, "quality-profile", 1) == "any-radarr"
    assert host.mappings.resolve(RADARR, "quality-profile", 2) == "hd"
    assert host.mappings.resolve(RADARR, "custom-format", 1) == "anime-dual-audio-radarr"
    # Each application's copy judges the kind it manages.
    assert host.formats.get("anime-dual-audio").media_kinds == {"tv"}
    assert host.formats.get("anime-dual-audio-radarr").media_kinds == {"movie"}
    assert reports[RADARR].updated["quality-profile"] == 2
    assert reports[RADARR].updated["custom-format"] == 1
    # The library rows are recovered too, by external id (their own notes).
    # Scores resolve through the recovered format mapping.
    assert host.profiles.get("any-radarr").format_scores == {"anime-dual-audio-radarr": 20}
    assert host.profiles.get("any").format_scores == {"anime-dual-audio": 10}
    assert [
        (note.kind, note.detail, note.source_id)
        for note in reports[RADARR].notes
        if note.kind == "recovered"
    ] == [
        # Sonarr's copy judges series alone, so it was never a candidate for
        # Radarr's format, whichever ran first.
        (
            "recovered",
            "recovered existing custom format anime-dual-audio-radarr for 'Anime Dual Audio'",
            1,
        ),
        (
            "recovered",
            "recovered existing quality profile any-radarr for 'Any'" + leftover("any"),
            1,
        ),
        ("recovered", "recovered existing quality profile hd for 'HD'", 2),
    ]
    # Titles are linked by external id under their own kind, never "recovered".
    adopted = [note.detail for note in reports[RADARR].notes if note.kind == "adopted"]
    assert adopted
    assert all(detail.startswith("adopted native movie/") for detail in adopted)


def test_without_the_opt_in_a_lost_mapping_table_imports_copies_as_before(
    host: _Host, tmp_path: Path
) -> None:
    sonarr, radarr = _shared_named_sources(tmp_path)
    host.importer.run(SONARR, sonarr)
    host.importer.run(RADARR, radarr)
    host.mappings.forget(SONARR)
    host.mappings.forget(RADARR)

    report = host.importer.run(RADARR, radarr)

    assert sorted(item.key for item in host.profiles.list()) == [
        "any",
        "any-radarr",
        "any-radarr-1",
        "hd",
        "hd-radarr",
    ]
    assert report.created["quality-profile"] == 2
    assert report.created["custom-format"] == 1
    assert "recovered" not in {note.kind for note in report.notes}


def test_a_record_mapped_to_the_other_source_is_never_taken(host: _Host, tmp_path: Path) -> None:
    sonarr, radarr = _shared_named_sources(tmp_path)
    host.importer.run(SONARR, sonarr)
    host.importer.run(RADARR, radarr)

    # Radarr's mappings and its own copy of 'Any' are gone; Sonarr's 'any'
    # still carries Sonarr's mapping and must stay Sonarr's.
    host.mappings.forget(RADARR)
    host.profiles.remove("any-radarr")
    report = host.recovering.run(RADARR, radarr)

    assert host.mappings.resolve(RADARR, "quality-profile", 1) == "any-radarr"
    assert host.mappings.resolve(SONARR, "quality-profile", 1) == "any"
    assert host.profiles.get("any").format_scores == {"anime-dual-audio": 10}
    assert report.created["quality-profile"] == 1
    assert "recovered existing quality profile any for 'Any'" not in [
        note.detail for note in report.notes
    ]


def test_reimporting_a_format_every_kind_judges_gives_the_source_its_own_copy(
    host: _Host, tmp_path: Path
) -> None:
    """A format imported before formats had kinds judges every kind.
    Importing its source again gives that source's kind its own copy, scores
    and all; the other kind keeps the format as it was."""

    sonarr, _radarr = _shared_named_sources(tmp_path)
    host.importer.run(SONARR, sonarr)
    (imported,) = host.formats.list()
    # As migration 0060 leaves every earlier format.
    host.formats.replace(replace(imported, media_kinds=frozenset({"movie", "tv"})))
    scored = host.profiles.get("any")
    assert scored.format_scores == {imported.key: 10}

    host.importer.run(SONARR, sonarr)

    mapped = host.mappings.resolve(SONARR, "custom-format", 1)
    assert mapped is not None and mapped != imported.key
    assert host.formats.get(imported.key).media_kinds == {"movie"}
    assert host.formats.get(mapped).media_kinds == {"tv"}
    assert host.profiles.get("any").format_scores == {imported.key: 10, mapped: 10}


def test_reimporting_a_format_removed_from_its_kind_gives_the_kind_a_new_one(
    host: _Host, tmp_path: Path
) -> None:
    """A format Sonarr's client removed from series (a compat delete
    narrows a shared one) stays the other kinds'. Importing Sonarr again adds
    series a new format rather than failing or taking the old one back."""

    sonarr, _radarr = _shared_named_sources(tmp_path)
    host.importer.run(SONARR, sonarr)
    (imported,) = host.formats.list()
    host.formats.replace(replace(imported, media_kinds=frozenset({"movie"})))

    report = host.importer.run(SONARR, sonarr)

    mapped = host.mappings.resolve(SONARR, "custom-format", 1)
    assert mapped is not None and mapped != imported.key
    assert host.formats.get(imported.key).media_kinds == {"movie"}
    assert host.formats.get(mapped).media_kinds == {"tv"}
    assert report.created["custom-format"] == 1


def test_a_format_that_cannot_be_forked_is_noted_and_the_import_goes_on(
    host: _Host, tmp_path: Path
) -> None:
    """When another format of the name already judges the source's
    kind, the pre-kinds format is left as it was and named in the report;
    the rest of the import still runs."""

    sonarr, _radarr = _shared_named_sources(tmp_path)
    host.importer.run(SONARR, sonarr)
    (imported,) = host.formats.list()
    host.formats.replace(replace(imported, media_kinds=frozenset({"movie", "tv"})))
    host.formats.add(replace(imported, id=None, key="by-hand", media_kinds=frozenset({"tv"})))

    report = host.importer.run(SONARR, sonarr)

    assert host.formats.get(imported.key).media_kinds == frozenset({"movie", "tv"})
    assert [note.source_id for note in report.notes if "left as it was" in note.detail] == [1]
    assert host.profiles.get("any") is not None
