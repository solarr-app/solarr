from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime
from itertools import count, product
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event

import solarr.storage.database
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.media import (
    ClaimCoordinator,
    EpisodeRecord,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TitleAlias,
    TvRecord,
)
from solarr.queue import AcquisitionRecord, AcquisitionState, RejectedRelease
from solarr.storage.acquisitions import AcquisitionStore, AcquisitionTransitionError
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.files import ItemFileStore
from solarr.storage.schema import Base
from solarr.tracer import run
from solarr_parser import InterpretationShape, TitleContext
from solarr_plugin_api import Release


def _items(claims: frozenset[MediaClaim]) -> set[tuple[str, ...]]:
    return {tuple(item.key for item in claim.items) for claim in claims}


def test_empty_database_migrates_to_the_current_schema(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    database = tmp_path / "library.db"

    migrate(database)
    migrate(database)

    with sqlite3.connect(database) as connection:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()

    # Exactly one head, and the database reached it; get_current_head refuses two.
    migrations = Path(solarr.storage.database.__file__).with_name("migrations")
    assert revision == (ScriptDirectory(str(migrations)).get_current_head(),)

    # The migration and the runtime ORM are independent statements of the same
    # DDL; without this comparison a column added to one of them only surfaces
    # as a query-time OperationalError.
    engine = create_engine(f"sqlite+pysqlite:///{database}")
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def _migrate_to(database: Path, revision: str) -> None:
    """Bring a database up to one named revision rather than to head.

    What a released host actually left behind, which is the only way to see how
    a later migration treats rows it did not write.
    """

    from alembic import command

    config = Config()
    config.set_main_option(
        "script_location", str(Path(solarr.storage.database.__file__).with_name("migrations"))
    )
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    command.upgrade(config, revision)


def test_a_transition_written_before_the_column_reads_back_as_an_unknown_time(
    tmp_path: Path,
) -> None:
    """History predating ``recorded`` stays undated, rather than being invented.

    The row here is written by the schema that shipped before the column
    existed, so nothing about it says when it happened. The migration adds the
    column without a backfill and the store answers ``None``: an unknown time
    is a fact history can carry, and any stamp the migration could reach for —
    its own clock, or the row's position — would read as a measurement of a
    moment nobody observed.
    """

    database = tmp_path / "library.db"
    _migrate_to(database, "0016_target_metadata")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO acquisition_history (acquisition_id, state, message)"
            " VALUES (1, 'grabbed', 'transfer started')"
        )

    migrate(database)

    engine = create_library_engine(database)
    try:
        history = AcquisitionStore(engine).history()
    finally:
        engine.dispose()

    assert [(item.acquisition_id, item.state.value) for item in history] == [("1", "grabbed")]
    assert history[0].recorded is None


def test_an_item_file_is_dated_by_the_import_that_recorded_it(tmp_path: Path) -> None:
    """0032 dates a file by its acquisition's imported transition.

    A file with no acquisition, or whose acquisition has no recorded imported
    instant, stays undated rather than taking a guessed time.
    """

    database = tmp_path / "library.db"
    _migrate_to(database, "0031_series_origin_country")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO acquisition_history (acquisition_id, state, message, recorded)"
            " VALUES (?, ?, '', ?)",
            (
                (7, "grabbed", "2026-10-01 10:00:00.000000"),
                (7, "imported", "2026-10-02 11:30:00.000000"),
                (8, "imported", None),
            ),
        )
        connection.executemany(
            "INSERT INTO item_files (owner, target_key, item_key, path, quality_definition_id,"
            " revision_version, revision_real, revision_is_repack, size, format_score,"
            " release_title, acquisition_id) VALUES ('tv', 'show', ?, ?, 'webdl-1080p',"
            " 1, 0, 0, NULL, 0, '', ?)",
            (("s01e01", "/a.mkv", "7"), ("s01e02", "/b.mkv", "8"), ("s01e03", "/c.mkv", None)),
        )

    migrate(database)

    engine = create_library_engine(database)
    try:
        files = {item.item_key: item.added for item in ItemFileStore(engine).list()}
    finally:
        engine.dispose()

    assert files == {
        "s01e01": datetime(2026, 10, 2, 11, 30, tzinfo=UTC),
        "s01e02": None,
        "s01e03": None,
    }


def test_sqlite_records_rehydrate_behind_the_phase1a_seam(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = LibraryStore(database)

    movie = LibraryTarget("movie", "blade-runner")
    store.add_movie(
        MovieRecord(
            movie,
            "Blade Runner",
            ("Do Androids Dream of Electric Sheep",),
            1982,
            (
                MovieEdition(MediaItem(movie, "theatrical"), is_default=True),
                MovieEdition(MediaItem(movie, "directors-cut"), ("Director's Cut",)),
                MovieEdition(MediaItem(movie, "final-cut"), ("Final Cut",)),
            ),
            tmdb_id=78,
            imdb_id="tt0083658",
        )
    )
    series = LibraryTarget("tv", "show-name")
    store.add_tv(
        TvRecord(
            series,
            "Show Name",
            (TitleAlias("Show Name Season One", season=1),),
            (
                EpisodeRecord(
                    MediaItem(series, "s01e01"),
                    1,
                    1,
                    absolute_numbers=(1,),
                    special_absolute_numbers=(1.5,),
                    air_date=date(2024, 1, 1),
                ),
                EpisodeRecord(MediaItem(series, "s01e02"), 1, 2, absolute_numbers=(2,)),
            ),
            InterpretationShape.SEASON_EPISODE,
        )
    )

    movie_module = store.movie_module("movie")
    tv_module = store.tv_module("tv")
    coordinator = ClaimCoordinator((movie_module, tv_module))

    assert movie_module.parser_context(movie) == TitleContext(
        "Blade Runner",
        aliases=("Do Androids Dream of Electric Sheep",),
        preferred_shape=InterpretationShape.UNNUMBERED,
    )
    assert tuple(item.key for item in movie_module.expand(movie)) == (
        "theatrical",
        "directors-cut",
        "final-cut",
    )
    assert tv_module.parser_context(series) == TitleContext(
        "Show Name",
        aliases=("Show Name Season One",),
        preferred_shape=InterpretationShape.SEASON_EPISODE,
    )
    assert tuple(item.key for item in tv_module.expand(series)) == ("s01e01", "s01e02")
    assert _items(coordinator.resolve("Blade.Runner.1982.Directors.Cut.1080p.BluRay-GROUP")) == {
        ("directors-cut",)
    }
    assert _items(coordinator.resolve("Show.Name.S01E02.1080p.WEB-DL-GROUP")) == {("s01e02",)}

    with sqlite3.connect(database) as connection:
        locator_values = connection.execute(
            "SELECT number, is_special FROM tv_absolute_locators ORDER BY id"
        ).fetchall()

    assert locator_values == [("1", 0), ("1.5", 1), ("2", 0)]


def test_runnable_tracer_migrates_persists_reloads_and_prints_claims(tmp_path: Path) -> None:
    database = tmp_path / "tracer.db"

    lines = run(database)
    payloads = tuple(json.loads(line) for line in lines)

    assert database.is_file()
    assert payloads == (
        {
            "release": "Blade.Runner.1982.Directors.Cut.1080p.BluRay-GROUP",
            "claims": [{"target": "movie/blade-runner", "items": ["directors-cut"]}],
        },
        {
            "release": "Show.Name.S01E02.1080p.WEB-DL-GROUP",
            "claims": [{"target": "tv/show-name", "items": ["s01e02"]}],
        },
    )


def test_existing_database_upgrades_onto_the_compatibility_resource_table(tmp_path: Path) -> None:
    from alembic import command

    database = tmp_path / "library.db"
    config = Config()
    config.set_main_option(
        "script_location", str(Path(solarr.storage.database.__file__).with_name("migrations"))
    )
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database}")

    command.upgrade(config, "0003_plugin_instance_kind")
    with sqlite3.connect(database) as connection:
        before = connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'compat_indexer_resources'"
        ).fetchall()
    migrate(database)

    with sqlite3.connect(database) as connection:
        assert before == []
        assert connection.execute("SELECT COUNT(*) FROM compat_indexer_resources").fetchone() == (
            0,
        )


def test_listed_acquisitions_keep_each_records_lists_in_order(tmp_path: Path) -> None:
    """Lists are read for all records at once, so each must keep only its own rows.

    The store reads items, rejections, formats and files for every listed record
    in one statement each rather than four per record; interleaving records'
    rows must not leak one record's entries into another or reorder them.
    """

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        store = AcquisitionStore(engine)
        movie = LibraryTarget("movie", "blade-runner")
        series = LibraryTarget("tv", "show-name")
        records = [
            store.add(
                AcquisitionRecord(
                    "",
                    target,
                    items,
                    state,
                    f"query {index}",
                    f"message {index}",
                    matched_formats=tuple(f"format-{index}-{n}" for n in (2, 1)),
                    release=Release(
                        f"Release.{index}", f"https://indexer.invalid/{index}", protocol="torrent"
                    ),
                    rejections=tuple(
                        RejectedRelease(f"Rejected.{index}.{n}", "indexer", f"reason {n}")
                        for n in (3, 1, 2)
                    ),
                    files=tuple(f"/library/{index}/{n}.mkv" for n in (2, 1)),
                ),
                None,
            )
            for index, (target, items, state) in enumerate(
                (
                    (series, ("s01e02", "s01e01"), AcquisitionState.IMPORTED),
                    (movie, ("default",), AcquisitionState.FAILED),
                    (series, ("s01e03",), AcquisitionState.GRABBED),
                    (movie, (), AcquisitionState.FAILED),
                )
            )
        ]

        listed = store.list()
        for_series = store.list(series)
    finally:
        engine.dispose()

    assert listed == tuple(records)
    assert for_series == (records[0], records[2])


def test_every_insert_stores_and_returns_whether_a_person_grabbed(tmp_path: Path) -> None:
    """``add`` did not write ``manual`` and the returned record dropped it."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    movie = LibraryTarget("movie", "blade-runner")
    try:
        store = AcquisitionStore(engine)
        returned: list[AcquisitionRecord] = []
        for manual in (True, False):
            refused = AcquisitionRecord(
                "", movie, ("default",), AcquisitionState.FAILED, "q", "refused", manual=manual
            )
            grabbed = replace(
                refused,
                state=AcquisitionState.GRABBED,
                download_client="client",
                handle=f"handle-{manual}",
            )
            returned.append(store.add(refused, None))
            # A grab with a client handle inserts through resolve_or_add.
            bound, created = store.resolve_or_add(grabbed, None)
            assert created
            returned.append(bound)
        stored = [store.get(record.id)[0] for record in returned]
    finally:
        engine.dispose()

    assert [record.manual for record in returned] == [True, True, False, False]
    assert stored == returned


def test_the_store_refuses_to_move_a_settled_acquisition(tmp_path: Path) -> None:
    """One table of acquisition moves, enforced by ``update``."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    movie = LibraryTarget("movie", "blade-runner")
    allowed: set[tuple[AcquisitionState, AcquisitionState]] = set()
    try:
        store = AcquisitionStore(engine)
        for index, (stored, requested) in enumerate(product(AcquisitionState, repeat=2)):
            record = store.add(
                AcquisitionRecord(
                    "",
                    movie,
                    ("default",),
                    stored,
                    "q",
                    "stored",
                    download_client="client",
                    handle=f"handle-{index}",
                ),
                None,
            )
            try:
                store.update(replace(record, state=requested, message="moved"))
            except AcquisitionTransitionError as error:
                assert str(error) == f"this download is {stored}; it cannot become {requested}"
                assert store.get(record.id)[0] == record
            else:
                allowed.add((stored, requested))
    finally:
        engine.dispose()

    grabbed, imported, failed = (
        AcquisitionState.GRABBED,
        AcquisitionState.IMPORTED,
        AcquisitionState.FAILED,
    )
    assert allowed == {
        (grabbed, grabbed),
        (grabbed, imported),
        (grabbed, failed),
        (imported, imported),
        (failed, failed),
    }


def test_synced_torznab_indexers_take_prowlarrs_minimum_seeders(tmp_path: Path) -> None:
    """0037 carries ``minimumSeeders`` from the stored document into the config.

    Prowlarr never resends a value Solarr already echoes back, so a configuration
    built before the field was read would hold the adapter's default forever.
    """

    from .conftest import downgrade_to

    database = tmp_path / "library.db"
    _migrate_to(database, "0036_job_state_index")

    def document(minimum: object) -> str:
        return json.dumps(
            {
                "implementation": "Torznab",
                "fields": [{"name": "baseUrl", "value": "http://p"}]
                + ([] if minimum is None else [{"name": "minimumSeeders", "value": minimum}]),
            }
        )

    # key: (configuration, stored minimumSeeders)
    rows: dict[str, tuple[dict[str, str], object]] = {
        "synced": ({"url": "http://p"}, 5),
        "explicit": ({"url": "http://p", "minimum_seeders": "2"}, 5),
        "absent": ({"url": "http://p"}, None),
        "malformed": ({"url": "http://p"}, True),
    }
    with sqlite3.connect(database) as connection:
        for remote_id, (key, (configuration, minimum)) in enumerate(rows.items(), start=1):
            connection.execute(
                "INSERT INTO plugin_instances (instance_key, kind, name, plugin_id,"
                " config_schema_version, configuration_json, enabled)"
                " VALUES (?, 'indexer', ?, 'org.solarr.torznab', 1, ?, 1)",
                (key, key, json.dumps(configuration)),
            )
            connection.execute(
                "INSERT INTO compat_indexer_resources (surface, remote_id, instance_key,"
                " document_json) VALUES ('sonarr', ?, ?, ?)",
                (remote_id, key, document(minimum)),
            )

    def configurations() -> dict[str, dict[str, str]]:
        with sqlite3.connect(database) as connection:
            return {
                key: json.loads(value)
                for key, value in connection.execute(
                    "SELECT instance_key, configuration_json FROM plugin_instances"
                )
            }

    migrate(database)
    upgraded = configurations()
    downgrade_to(database, "0036_job_state_index")
    downgraded = configurations()

    assert {key: value.get("minimum_seeders") for key, value in upgraded.items()} == {
        "synced": "5",
        "explicit": "2",
        "absent": None,
        "malformed": None,
    }
    assert all("minimum_seeders" not in value for value in downgraded.values())


def test_root_folders_move_to_their_paths_and_keep_their_old_keys_as_names(
    tmp_path: Path,
) -> None:
    """0042 rekeys every root folder by its path and moves each reference with it.

    The seeded folders are the awkward cases: ``anime``'s new key is the old
    key of the folder after it, which only a staged rewrite survives; ``/x/``
    cannot drop its trailing ``/`` because ``/x`` is already another folder's
    path. Rows that merely share a key's spelling under another kind or
    resource must not move.
    """

    from .conftest import downgrade_to

    database = tmp_path / "library.db"
    _migrate_to(database, "0041_host_fact_generations")
    folders = (
        (1, "anime", "/media/anime"),
        (2, "/media/anime", " /media/tv/ "),
        (3, "c", "/x/"),
        (4, "d", "/x"),
    )
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO root_folders (id, folder_key, path) VALUES (?, ?, ?)", folders
        )
        connection.executemany(
            "INSERT INTO target_details (owner, target_key, path, monitored, root_folder_key)"
            " VALUES ('tv', ?, NULL, 1, ?)",
            (("show-a", "anime"), ("show-b", "/media/anime"), ("show-c", "c"), ("loose", None)),
        )
        connection.execute(
            "INSERT INTO file_organization_operations (id, owner, target_key, target_path,"
            " root_key, root_path, state, created, selected_entry_ids_json)"
            " VALUES ('op', 'tv', 'show-b', '/media/tv/b', '/media/anime', ' /media/tv/ ',"
            " 'previewed', '2026-10-17 00:00:00', '[]')"
        )
        connection.executemany(
            "INSERT INTO compat_resource_ids (surface, resource, remote_id, native_key, retired)"
            " VALUES (?, ?, ?, ?, 0)",
            (
                ("sonarr", "rootfolder", 1, "/media/anime"),
                ("sonarr", "rootfolder", 2, "anime"),
                ("radarr", "rootfolder", 1, "c"),
                ("sonarr", "series", 1, "anime"),
            ),
        )
        connection.executemany(
            "INSERT INTO import_mappings (source, source_kind, source_id, native_key)"
            " VALUES ('sonarr', ?, ?, ?)",
            (("root-folder", 1, "anime"), ("root-folder", 2, "/media/anime"), ("tag", 1, "c")),
        )

    def rows(statement: str) -> list[tuple[object, ...]]:
        with sqlite3.connect(database) as connection:
            return connection.execute(statement).fetchall()

    migrate(database)

    assert rows("SELECT id, folder_key, path, name FROM root_folders ORDER BY id") == [
        (1, "/media/anime", "/media/anime", "anime"),
        (2, "/media/tv", "/media/tv", "/media/anime"),
        (3, "/x/", "/x/", "c"),
        (4, "/x", "/x", "d"),
    ]
    assert rows("SELECT target_key, root_folder_key FROM target_details ORDER BY target_key") == [
        ("loose", None),
        ("show-a", "/media/anime"),
        ("show-b", "/media/tv"),
        ("show-c", "/x/"),
    ]
    assert rows("SELECT root_key, root_path FROM file_organization_operations") == [
        ("/media/tv", "/media/tv")
    ]
    # The integers a Sonarr or Radarr client holds name the same folders.
    assert rows(
        "SELECT surface, resource, remote_id, native_key FROM compat_resource_ids"
        " ORDER BY surface, resource, remote_id"
    ) == [
        ("radarr", "rootfolder", 1, "/x/"),
        ("sonarr", "rootfolder", 1, "/media/tv"),
        ("sonarr", "rootfolder", 2, "/media/anime"),
        ("sonarr", "series", 1, "anime"),
    ]
    assert rows("SELECT source_kind, source_id, native_key FROM import_mappings ORDER BY id") == [
        ("root-folder", 1, "/media/anime"),
        ("root-folder", 2, "/media/tv"),
        ("tag", 1, "c"),
    ]
    assert rows("PRAGMA foreign_key_check") == []

    downgrade_to(database, "0041_host_fact_generations")

    assert rows("SELECT id, folder_key, path FROM root_folders ORDER BY id") == [
        (1, "/media/anime", "/media/anime"),
        (2, "/media/tv", "/media/tv"),
        (3, "/x/", "/x/"),
        (4, "/x", "/x"),
    ]


def test_migration_0056_indexes_item_files_path(tmp_path: Path, real_migrations: None) -> None:
    """Deletion reference lookups must hit ix_item_files_path."""

    del real_migrations
    from .conftest import downgrade_to

    database = tmp_path / "library.db"
    _migrate_to(database, "0055_tv_scene_number_source")
    _migrate_to(database, "0056_item_files_path_index")

    with sqlite3.connect(database) as connection:
        plan = connection.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM item_files WHERE path = '/x'"
        ).fetchall()
    assert any("ix_item_files_path" in str(row) for row in plan), plan

    downgrade_to(database, "0055_tv_scene_number_source")
    with sqlite3.connect(database) as connection:
        indexes = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'item_files'"
        ).fetchall()
    assert ("ix_item_files_path",) not in indexes


def test_migration_0060_backfills_existing_profiles_to_video_domain(
    tmp_path: Path, real_migrations: None
) -> None:
    """0060 defaults existing quality profiles to 'video' without touching compat IDs."""

    del real_migrations
    from .conftest import downgrade_to

    database = tmp_path / "library.db"
    _migrate_to(database, "0059_plugin_configuration_history")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO quality_profiles (id, profile_key, name, language, min_format_score,"
            " cutoff, cutoff_format_score, upgrade_allowed, min_upgrade_format_score)"
            " VALUES (1, 'hd', 'HD-1080p', NULL, 0, 'webdl-1080p', 0, 1, 1)"
        )
        connection.executemany(
            "INSERT INTO compat_resource_ids (surface, resource, remote_id, native_key, retired)"
            " VALUES (?, 'qualityprofile', 1, 'hd', 0)",
            (("radarr",), ("sonarr",)),
        )
        connection.execute(
            "INSERT INTO custom_formats (id, format_key, name, enabled, include_when_renaming,"
            " media_kinds) VALUES (1, 'x265', 'x265', 1, 0, '')"
        )

    migrate(database)

    with sqlite3.connect(database) as connection:
        profiles = connection.execute(
            "SELECT profile_key, domain FROM quality_profiles ORDER BY id"
        ).fetchall()
        compat_rows = connection.execute(
            "SELECT surface, resource, remote_id, native_key, retired FROM compat_resource_ids"
            " ORDER BY surface"
        ).fetchall()
        formats = connection.execute(
            "SELECT format_key, media_kinds FROM custom_formats ORDER BY id"
        ).fetchall()

    assert profiles == [("hd", "video")]
    assert compat_rows == [
        ("radarr", "qualityprofile", 1, "hd", 0),
        ("sonarr", "qualityprofile", 1, "hd", 0),
    ]
    assert formats == [("x265", "movie,tv")]

    downgrade_to(database, "0059_plugin_configuration_history")
    with sqlite3.connect(database) as connection:
        columns = [
            row[1] for row in connection.execute("PRAGMA table_info(quality_profiles)").fetchall()
        ]
    assert "domain" not in columns


def _rows(database: Path, sql: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


def _seed_before_0061(database: Path) -> None:
    """A movie file and one video two episodes share, as a 0060 host holds them."""

    _migrate_to(database, "0060_quality_domains_and_format_scope")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO item_files (id, owner, target_key, item_key, path,"
            " quality_definition_id, revision_version, revision_real, revision_is_repack,"
            " size, format_score, release_title) VALUES (?, ?, ?, ?, ?, 'unknown', 1, 0, 0,"
            " ?, 0, '')",
            (
                (4, "movie", "film", "main", "/movies/Film.mkv", None),
                (7, "tv", "show", "s01e01", "/tv/Show/double.mkv", 10),
                (8, "tv", "show", "s01e02", "/tv/Show/double.mkv", 10),
            ),
        )
        connection.executemany(
            "INSERT INTO compat_resource_ids (surface, resource, remote_id, native_key, retired)"
            " VALUES (?, ?, ?, ?, 0)",
            (
                ("radarr", "movieFile", 3, "movie/film/main"),
                ("sonarr", "episodeFile", 5, "tv/show/s01e01"),
                ("sonarr", "episodeFile", 6, "tv/show/s01e02"),
            ),
        )


def test_migration_0061_backfills_single_and_shared_multi_episode_files_preserving_compat_ids(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    database = tmp_path / "library.db"
    _seed_before_0061(database)
    kept = (
        "SELECT * FROM item_files ORDER BY id",
        "SELECT * FROM compat_resource_ids ORDER BY surface, remote_id",
        # Nothing about an existing title changed, so no reader is told it did.
        "SELECT * FROM target_revisions ORDER BY owner, target_key",
        "SELECT * FROM catalog_generation WHERE id IN (3, 6) ORDER BY id",
    )
    before = [_rows(database, sql) for sql in kept]

    migrate(database)

    assert [_rows(database, sql) for sql in kept] == before
    assert _rows(
        database,
        "SELECT item_file_id, position, path, role, size, missing FROM item_file_parts"
        " ORDER BY item_file_id",
    ) == [
        (4, 0, "/movies/Film.mkv", "primary", None, 0),
        (7, 0, "/tv/Show/double.mkv", "primary", 10, 0),
        (8, 0, "/tv/Show/double.mkv", "primary", 10, 0),
    ]
    engine = create_library_engine(database)
    try:
        assert [file.id for file in ItemFileStore(engine).at_path("/tv/Show/double.mkv")] == [7, 8]
        # A size never known stays readable, as the part and the header agree.
        assert [(file.id, file.size) for file in ItemFileStore(engine).list()] == [
            (4, None),
            (7, 10),
            (8, 10),
        ]
    finally:
        engine.dispose()


def test_migration_0061_downgrade_refuses_multi_part_inventory(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    from .conftest import downgrade_to

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        store = ItemFileStore(engine)
        store.record(_book(ItemFilePart("/books/1.mp3"), ItemFilePart("/books/2.mp3", position=1)))
        with pytest.raises(RuntimeError, match="more than one part"):
            downgrade_to(database, "0060_quality_domains_and_format_scope")
        assert len(_rows(database, "SELECT id FROM item_file_parts")) == 2

        # The later revisions were undone before the refusal.
        migrate(database)
        store.record(_book(ItemFilePart("/books/book.m4b")))
    finally:
        engine.dispose()
    downgrade_to(database, "0060_quality_domains_and_format_scope")

    assert _rows(database, "SELECT path FROM item_files") == [("/books/book.m4b",)]
    assert (
        _rows(database, "SELECT name FROM sqlite_master WHERE name LIKE '%item_file_parts%'") == []
    )


def test_migration_0068_starts_the_wait_of_a_part_already_missing(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    from .conftest import downgrade_to

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        store = ItemFileStore(engine)
        store.record(
            _book(
                ItemFilePart("/books/1.mp3"), ItemFilePart("/books/2.mp3", position=1, missing=True)
            )
        )
        downgrade_to(database, "0067_media_kind_enabled")
        before = datetime.now(UTC)
        migrate(database)

        held = store.get(BOOK, "main")
    finally:
        engine.dispose()

    assert held is not None
    assert held.parts[0].missing_since is None
    assert held.incomplete_since is not None
    assert before <= held.incomplete_since <= datetime.now(UTC)


BOOK = LibraryTarget("movie", "book")


def _book(*parts: ItemFilePart, item_key: str = "main") -> ItemFile:
    path, size = header_of(parts)
    return ItemFile(None, BOOK, item_key, path, "unknown", size=size, parts=parts)


def test_item_file_store_round_trips_multi_part_item_and_resolves_targets_at_any_part(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        store = ItemFileStore(engine)
        parts = (
            ItemFilePart("/books/cover.pdf", "supplemental", 1, 0),
            ItemFilePart("/books/1.mp3", size=10, position=1),
            ItemFilePart("/books/2.mp3", size=20, position=2, missing=True),
        )

        recorded = store.record(_book(*reversed(parts)))

        assert (recorded.path, recorded.size, recorded.parts) == ("/books/1.mp3", 31, parts)
        assert recorded.all_paths == ("/books/cover.pdf", "/books/1.mp3", "/books/2.mp3")
        assert recorded.primary_parts == parts[1:]
        assert recorded.incomplete
        for read in (
            store.get(BOOK, "main"),
            *store.list(BOOK),
            *store.list(),
            store.present()[BOOK]["main"],
            *store.at_path("/books/2.mp3"),
        ):
            assert read == recorded
        assert store.targets_at("/books/2.mp3") == (BOOK,)

        # One unknown size makes the total unknown, not the sum of the others.
        unsized = ItemFilePart("/books/3.mp3", position=3)
        assert store.record(_book(*parts, unsized)).size is None

        replaced = store.record(_book(ItemFilePart("/books/book.m4b")))

        assert replaced.id == recorded.id
        assert (replaced.path, replaced.size) == ("/books/book.m4b", None)
        assert store.targets_at("/books/2.mp3") == ()
        assert store.at_path("/books/1.mp3") == ()
        assert _rows(database, "SELECT path FROM item_file_parts") == [("/books/book.m4b",)]

        store.forget(BOOK, "main")
        assert _rows(database, "SELECT id FROM item_file_parts") == []

        store.record(_book(*parts))
        store.forget_target(BOOK)
        assert _rows(database, "SELECT id FROM item_file_parts") == []
    finally:
        engine.dispose()


def test_a_file_recorded_without_parts_is_its_own_primary_part(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        plain = ItemFile(None, BOOK, "main", "/books/book.m4b", "unknown", size=5)
        assert plain.all_paths == ("/books/book.m4b",)
        assert plain.primary_parts == (ItemFilePart("/books/book.m4b", size=5),)

        recorded = ItemFileStore(engine).record(plain)

        assert recorded == replace(plain, id=recorded.id, parts=plain.primary_parts)
    finally:
        engine.dispose()


def test_a_header_needs_a_primary_part(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        store = ItemFileStore(engine)
        with pytest.raises(ValueError, match="primary part"):
            store.record(_book(ItemFilePart("/books/cover.pdf", "supplemental")))
        with pytest.raises(ValueError, match="primary part"):
            ItemFile(
                None,
                BOOK,
                "main",
                "/books/cover.pdf",
                "unknown",
                parts=(ItemFilePart("/books/cover.pdf", "supplemental"),),
            )
        assert store.list() == ()
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("path", "size"),
    [
        ("/books/2.mp3", 30),
        ("/books/cover.pdf", 30),
        ("/books/1.mp3", 10),
        ("/books/1.mp3", None),
    ],
)
def test_a_header_that_disagrees_with_its_parts_is_refused(path: str, size: int | None) -> None:
    parts = (
        ItemFilePart("/books/2.mp3", size=20, position=2),
        ItemFilePart("/books/1.mp3", size=10, position=1),
        ItemFilePart("/books/cover.pdf", "supplemental", 0, 0),
    )
    ItemFile(None, BOOK, "main", "/books/1.mp3", "unknown", size=30, parts=parts)

    with pytest.raises(ValueError, match="disagrees with its parts"):
        ItemFile(None, BOOK, "main", path, "unknown", size=size, parts=parts)


def test_recording_an_identical_file_again_changes_nothing(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)

    def stamps() -> list[list[tuple[object, ...]]]:
        return [
            _rows(database, "SELECT * FROM catalog_generation WHERE id IN (3, 6) ORDER BY id"),
            _rows(database, "SELECT * FROM target_revisions"),
            _rows(database, "SELECT * FROM item_file_parts"),
        ]

    try:
        store = ItemFileStore(engine)
        several = _book(
            ItemFilePart("/books/1.mp3", size=1),
            ItemFilePart("/books/2.mp3", position=1),
        )
        single = ItemFile(None, BOOK, "other", "/books/other.m4b", "unknown", size=5)
        for item_file in (several, single):
            recorded = store.record(item_file)
            before = stamps()

            store.record(item_file)
            store.record(recorded)

            assert stamps() == before
    finally:
        engine.dispose()


class _Interrupted(Exception):
    pass


@contextmanager
def _interrupted_at(step: int) -> Generator[list[str]]:
    """Fail the ``step``th statement after a migration's first DDL statement.

    Yields the statements seen from that one on, the failed one included.
    """

    seen: list[str] = []

    def stop(_connection: object, _cursor: object, statement: str, *_rest: object) -> None:
        words = statement.split(None, 1)
        if not seen and words[0].upper() not in ("CREATE", "DROP", "ALTER"):
            return
        seen.append(statement)
        if len(seen) > step:
            raise _Interrupted

    event.listen(Engine, "before_cursor_execute", stop)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", stop)


def _everything(database: Path) -> dict[str, object]:
    """The schema and every table's rows."""

    # One connection: each new one parses the whole schema again.
    with closing(sqlite3.connect(database)) as connection:

        def rows(sql: str) -> list[tuple[object, ...]]:
            return connection.execute(sql).fetchall()

        schema = rows("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
        tables = [str(name) for kind, name, _sql in schema if kind == "table"]
        return {
            "schema": schema,
            **{name: sorted(map(repr, rows(f"SELECT * FROM {name}"))) for name in tables},
        }


@pytest.fixture
def scripts_loaded_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have the test's many migrations share one reading of the revision files."""

    read = ScriptDirectory.from_config
    loaded: dict[str | None, ScriptDirectory] = {}

    def from_config(config: Config) -> ScriptDirectory:
        location = config.get_main_option("script_location")
        if location not in loaded:
            loaded[location] = read(config)
        return loaded[location]

    monkeypatch.setattr(ScriptDirectory, "from_config", from_config)


@pytest.mark.parametrize("start", ["0060_quality_domains_and_format_scope", "0061_item_file_parts"])
def test_a_migration_interrupted_at_any_step_after_its_first_ddl_can_be_run_again(
    tmp_path: Path, real_migrations: None, scripts_loaded_once: None, start: str
) -> None:
    del real_migrations, scripts_loaded_once
    seeded = tmp_path / "seeded.db"
    _seed_before_0061(seeded)
    _migrate_to(seeded, start)
    clean = tmp_path / "clean.db"
    shutil.copyfile(seeded, clean)
    migrate(clean)
    expected = _everything(clean)

    step = 0
    for step in count(1):
        database = tmp_path / f"{step}.db"
        shutil.copyfile(seeded, database)
        with _interrupted_at(step):
            try:
                migrate(database)
            except _Interrupted:
                interrupted = True
            else:
                interrupted = False
        if not interrupted:
            break
        migrate(database)
        assert _everything(database) == expected, f"interrupted at step {step}"
    assert step > 4


def test_a_file_is_read_with_its_parts_in_one_statement(tmp_path: Path) -> None:
    engine = create_library_engine(tmp_path / "library.db")
    migrate(tmp_path / "library.db")
    store = ItemFileStore(engine)
    target = LibraryTarget("movie", "book")
    parts = tuple(
        ItemFilePart(f"/books/{number:02}.mp3", size=number, position=number, missing=number == 2)
        for number in range(3)
    )
    path, size = header_of(parts)
    several = store.record(
        ItemFile(None, target, "default", path, "Unknown", size=size, parts=parts)
    )
    single = store.record(ItemFile(None, target, "other", "/books/other.mkv", "Unknown", size=4))
    statements: list[str] = []

    def record(_connection: object, _cursor: object, statement: str, *_rest: object) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        for read, expected in (
            (lambda: store.list(target), (several, single)),
            (lambda: (store.get(target, "default"),), (several,)),
            (lambda: store.at_path("/books/01.mp3"), (several,)),
        ):
            statements.clear()
            assert read() == expected
            assert len(statements) == 1, statements
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert several.parts == parts
    engine.dispose()


def test_migration_0063_upgrade_idempotent_and_refuses_lossy_downgrade(
    tmp_path: Path, real_migrations: None
) -> None:
    from alembic import command

    del real_migrations
    database = tmp_path / "library.db"
    _migrate_to(database, "0062_import_unit_journal")

    config = Config()
    config.set_main_option(
        "script_location", str(Path(solarr.storage.database.__file__).with_name("migrations"))
    )
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")

    # Simulate an interrupted prior run that left partial tables behind.
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE audiobook_targets (target_id INTEGER PRIMARY KEY, title VARCHAR NOT NULL)"
        )
        connection.execute(
            "CREATE TABLE audiobook_authors (id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL)"
        )

    command.upgrade(config, "0063_audiobook_catalog")

    tables = (
        "audiobook_targets",
        "audiobook_authors",
        "audiobook_editions",
        "audiobook_edition_narrators",
    )
    with sqlite3.connect(database) as connection:
        existing = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert set(tables) <= existing
        indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' "
                "AND tbl_name = 'audiobook_editions'"
            ).fetchall()
        }
        assert "ix_audiobook_editions_audible" in indexes
        triggers = {
            (table, name)
            for table, name in connection.execute(
                "SELECT tbl_name, name FROM sqlite_master WHERE type = 'trigger'"
            ).fetchall()
        }
        for table in tables:
            for event_name in ("insert", "update", "delete"):
                assert (table, f"catalog_generation_{table}_{event_name}") in triggers
                assert (table, f"target_revision_{table}_{event_name}") in triggers

    # Empty downgrade succeeds cleanly and drops all 4 tables and triggers.
    command.downgrade(config, "0062_import_unit_journal")
    with sqlite3.connect(database) as connection:
        remaining = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert not (set(tables) & remaining)

    # Re-upgrade and verify lossy downgrade is refused before any DDL runs.
    command.upgrade(config, "0063_audiobook_catalog")
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        target_id = connection.execute(
            "INSERT INTO library_targets (owner, target_key) VALUES ('audiobook', 'dune') "
            "RETURNING id"
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO audiobook_targets (target_id, title) VALUES (?, 'Dune')",
            (target_id,),
        )

    before = _everything(database)
    with pytest.raises(RuntimeError, match="audiobook"):
        command.downgrade(config, "0062_import_unit_journal")
    assert _everything(database) == before


def test_an_interrupted_0063_downgrade_can_be_run_again(
    tmp_path: Path, real_migrations: None, scripts_loaded_once: None
) -> None:
    del real_migrations, scripts_loaded_once
    from .conftest import downgrade_to

    seeded = tmp_path / "seeded.db"
    _migrate_to(seeded, "0063_audiobook_catalog")
    clean = tmp_path / "clean.db"
    shutil.copyfile(seeded, clean)
    downgrade_to(clean, "0062_import_unit_journal")
    expected = _everything(clean)

    step = 0
    for step in count(1):
        database = tmp_path / f"{step}.db"
        shutil.copyfile(seeded, database)
        with _interrupted_at(step):
            try:
                downgrade_to(database, "0062_import_unit_journal")
            except _Interrupted:
                interrupted = True
            else:
                interrupted = False
        if not interrupted:
            break
        downgrade_to(database, "0062_import_unit_journal")
        assert _everything(database) == expected, f"interrupted at step {step}"
    assert step > 4


def test_an_interrupted_0064_migration_can_be_run_again_in_both_directions(
    tmp_path: Path, real_migrations: None, scripts_loaded_once: None
) -> None:
    del real_migrations, scripts_loaded_once
    from .conftest import downgrade_to

    before = "0063_audiobook_catalog"
    seeded = tmp_path / "seeded.db"
    _migrate_to(seeded, before)
    upgraded = tmp_path / "upgraded.db"
    shutil.copyfile(seeded, upgraded)
    _migrate_to(upgraded, "0064_manual_import_journal")
    downgraded = tmp_path / "downgraded.db"
    shutil.copyfile(upgraded, downgraded)
    downgrade_to(downgraded, before)

    def upgrade(database: Path) -> None:
        _migrate_to(database, "0064_manual_import_journal")

    def downgrade(database: Path) -> None:
        downgrade_to(database, before)

    for start, move, expected in (
        (seeded, upgrade, _everything(upgraded)),
        (upgraded, downgrade, _everything(downgraded)),
    ):
        step = 0
        for step in count(1):
            database = tmp_path / f"{move.__name__}-{step}.db"
            shutil.copyfile(start, database)
            with _interrupted_at(step):
                try:
                    move(database)
                except _Interrupted:
                    interrupted = True
                else:
                    interrupted = False
            if not interrupted:
                break
            move(database)
            assert _everything(database) == expected, f"{move.__name__} at step {step}"
        assert step > 1
