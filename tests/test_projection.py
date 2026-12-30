"""The durable surface-scoped compatibility id projection (ADR-0025)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TvRecord,
)
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.files import ItemFileStore
from solarr.storage.projection import (
    CompatResource,
    CompatResourceStore,
    native_item_key,
    native_target_key,
)
from solarr.storage.schema import CompatResourceRow
from solarr_parser import Revision

from .conftest import downgrade_to


def _engine(tmp_path: Path) -> Engine:
    database = tmp_path / "library.db"
    migrate(database)
    return create_library_engine(database)


def _series(key: str, *episodes: str) -> TvRecord:
    target = LibraryTarget("tv", key)
    return TvRecord(
        target,
        key.replace("-", " ").title(),
        (),
        tuple(
            EpisodeRecord(MediaItem(target, episode), 1, position)
            for position, episode in enumerate(episodes, start=1)
        ),
    )


def _movie(key: str) -> MovieRecord:
    target = LibraryTarget("movie", key)
    return MovieRecord(
        target,
        key.replace("-", " ").title(),
        (),
        1982,
        (MovieEdition(MediaItem(target, "default"), is_default=True),),
    )


def _item_file(target: LibraryTarget, item_key: str) -> ItemFile:
    return ItemFile(
        None,
        target,
        item_key,
        f"/library/{target.key}/{item_key}.mkv",
        "hdtv-720p",
        Revision(1, 0, False),
        None,
        0,
        "Release.Title-GROUP",
    )


def _row(**columns: object) -> CompatResourceRow:
    return CompatResourceRow(retired=False, **columns)


def _keys(database: Path, surface: str, resource: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(database) as connection:
        return connection.execute(
            "SELECT remote_id, native_key, retired FROM compat_resource_ids"
            " WHERE surface = ? AND resource = ? ORDER BY remote_id",
            (surface, resource),
        ).fetchall()


def _projected(database: Path) -> list[tuple[object, ...]]:
    with sqlite3.connect(database) as connection:
        return connection.execute(
            "SELECT surface, resource, native_key FROM compat_resource_ids"
            " ORDER BY surface, resource, native_key"
        ).fetchall()


def test_one_remote_id_belongs_to_one_resource_of_one_surface(tmp_path: Path) -> None:
    engine = _engine(tmp_path)

    with Session(engine) as session, session.begin():
        session.add(_row(surface="sonarr", resource="series", remote_id=1, native_key="tv/one"))
    with pytest.raises(IntegrityError), Session(engine) as session, session.begin():
        session.add(_row(surface="sonarr", resource="series", remote_id=1, native_key="tv/two"))


def test_one_native_key_has_one_remote_id_per_resource(tmp_path: Path) -> None:
    engine = _engine(tmp_path)

    with Session(engine) as session, session.begin():
        session.add(_row(surface="sonarr", resource="series", remote_id=1, native_key="tv/one"))
    with pytest.raises(IntegrityError), Session(engine) as session, session.begin():
        session.add(_row(surface="sonarr", resource="series", remote_id=2, native_key="tv/one"))


def test_each_surface_and_resource_pair_numbers_independently(tmp_path: Path) -> None:
    store = CompatResourceStore(_engine(tmp_path))

    series = store.allocate("sonarr", "series", "tv/show-name")
    movie = store.allocate("radarr", "movie", "movie/blade-runner")
    episode = store.allocate("sonarr", "episode", "tv/show-name/s01e01")

    assert (series, movie, episode) == (1, 1, 1)
    assert store.native_key("sonarr", "series", 1) == "tv/show-name"
    assert store.native_key("radarr", "movie", 1) == "movie/blade-runner"


def test_allocating_a_projected_key_again_returns_the_same_id(tmp_path: Path) -> None:
    store = CompatResourceStore(_engine(tmp_path))

    first = store.allocate("sonarr", "series", "tv/show-name")
    store.allocate("sonarr", "series", "tv/other-show")

    assert store.allocate("sonarr", "series", "tv/show-name") == first
    assert store.entries("sonarr", "series") == (
        CompatResource("sonarr", "series", 1, "tv/show-name"),
        CompatResource("sonarr", "series", 2, "tv/other-show"),
    )


def test_a_retired_integer_is_reserved_forever(tmp_path: Path) -> None:
    store = CompatResourceStore(_engine(tmp_path))
    store.allocate("sonarr", "series", "tv/first")
    highest = store.allocate("sonarr", "series", "tv/second")

    store.retire("sonarr", "series", "tv/second")
    next_id = store.allocate("sonarr", "series", "tv/third")

    assert next_id > highest
    assert store.native_key("sonarr", "series", highest) is None
    assert store.entries("sonarr", "series") == (
        CompatResource("sonarr", "series", 1, "tv/first"),
        CompatResource("sonarr", "series", 3, "tv/third"),
    )


def test_a_recreated_key_is_projected_again_under_a_new_id(tmp_path: Path) -> None:
    store = CompatResourceStore(_engine(tmp_path))
    original = store.allocate("sonarr", "series", "tv/show-name")

    store.retire("sonarr", "series", "tv/show-name")
    recreated = store.allocate("sonarr", "series", "tv/show-name")

    assert recreated != original
    assert store.remote_id("sonarr", "series", "tv/show-name") == recreated
    assert store.native_key("sonarr", "series", original) is None


def test_an_unknown_and_a_retired_id_answer_the_same_way(tmp_path: Path) -> None:
    store = CompatResourceStore(_engine(tmp_path))
    retired = store.allocate("sonarr", "series", "tv/show-name")
    store.retire("sonarr", "series", "tv/show-name")

    assert store.native_key("sonarr", "series", retired) is None
    assert store.native_key("sonarr", "series", 999) is None
    assert store.remote_id("sonarr", "series", "tv/never-existed") is None


def test_many_keys_answer_the_ids_one_key_would(tmp_path: Path) -> None:
    """A series' episodes are answered in one read, past one batch of keys."""

    store = CompatResourceStore(_engine(tmp_path))
    keys = [f"tv/show/s01e{number:04d}" for number in range(1, 1201)]
    for key in keys:
        store.allocate("sonarr", "episode", key)
    store.retire("sonarr", "episode", keys[0])
    store.allocate("sonarr", "series", keys[1])

    answered = store.remote_ids("sonarr", "episode", [*keys, keys[5], "tv/show/unknown"])

    assert answered == {
        key: remote_id
        for key in keys
        if (remote_id := store.remote_id("sonarr", "episode", key)) is not None
    }
    assert len(answered) == len(keys) - 1


def test_only_the_upstream_vocabularies_are_allocatable(tmp_path: Path) -> None:
    store = CompatResourceStore(_engine(tmp_path))

    with pytest.raises(ValueError, match="surface"):
        store.allocate("lidarr", "series", "tv/show-name")
    with pytest.raises(ValueError, match="resource"):
        store.allocate("sonarr", "episodefile", "tv/show-name/s01e01")


def test_the_write_path_projects_a_series_its_episodes_and_their_files(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    library = LibraryStore(engine=engine)
    files = ItemFileStore(engine)
    store = CompatResourceStore(engine)
    target = LibraryTarget("tv", "show-name")

    library.add_tv(_series("show-name", "s01e01", "s01e02"))
    files.record(_item_file(target, "s01e02"))

    assert store.entries("sonarr", "series") == (
        CompatResource("sonarr", "series", 1, "tv/show-name"),
    )
    assert store.entries("sonarr", "episode") == (
        CompatResource("sonarr", "episode", 1, "tv/show-name/s01e01"),
        CompatResource("sonarr", "episode", 2, "tv/show-name/s01e02"),
    )
    assert store.entries("sonarr", "episodeFile") == (
        CompatResource("sonarr", "episodeFile", 1, "tv/show-name/s01e02"),
    )


def test_the_write_path_projects_a_movie_onto_its_target(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    library = LibraryStore(engine=engine)
    files = ItemFileStore(engine)
    store = CompatResourceStore(engine)
    target = LibraryTarget("movie", "blade-runner")

    library.add_movie(_movie("blade-runner"))
    files.record(_item_file(target, "default"))

    # The edition item has no id of its own: upstream has no concept for one
    # (ADR-0025 Decision 3), so only the target and the file are projected.
    assert store.entries("radarr", "movie") == (
        CompatResource("radarr", "movie", 1, "movie/blade-runner"),
    )
    assert store.entries("radarr", "movieFile") == (
        CompatResource("radarr", "movieFile", 1, "movie/blade-runner/default"),
    )
    assert store.entries("sonarr", "series") == ()


def test_a_reimport_keeps_its_ids_and_a_removal_retires_them(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    library = LibraryStore(engine=engine)
    store = CompatResourceStore(engine)
    library.add_tv(_series("show-name", "s01e01", "s01e02"))

    library.replace_tv(_series("show-name", "s01e01"))
    reimported = store.entries("sonarr", "episode")
    library.remove_tv(LibraryTarget("tv", "show-name"))

    # Re-import is not deletion (ADR-0025 Decision 5): the episode the second
    # import still carries keeps its integer, the one it dropped is retired.
    assert reimported == (CompatResource("sonarr", "episode", 1, "tv/show-name/s01e01"),)
    assert store.entries("sonarr", "series") == ()
    assert store.entries("sonarr", "episode") == ()
    assert store.remote_id("sonarr", "series", "tv/show-name") is None


@pytest.mark.usefixtures("real_migrations")
def test_an_empty_database_migrates_onto_an_empty_projection(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    migrate(database)

    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM compat_resource_ids").fetchone() == (0,)


def test_an_existing_library_backfills_in_native_key_order(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    library = LibraryStore(engine=engine)
    files = ItemFileStore(engine)
    # Written in an order the backfill must not reproduce.
    library.add_tv(_series("zeta-show", "s01e02", "s01e01"))
    library.add_tv(_series("alpha-show", "s01e01"))
    library.add_movie(_movie("zeta-movie"))
    library.add_movie(_movie("alpha-movie"))
    files.record(_item_file(LibraryTarget("tv", "zeta-show"), "s01e01"))
    files.record(_item_file(LibraryTarget("movie", "alpha-movie"), "default"))
    engine.dispose()

    # A 0009-era library is a library with the projection dropped, so the
    # backfill has to re-derive every id rather than preserve the ones the
    # write path handed out above.
    downgrade_to(database, "0009_import_mappings")
    migrate(database)

    assert _keys(database, "sonarr", "series") == [
        (1, "tv/alpha-show", 0),
        (2, "tv/zeta-show", 0),
    ]
    assert _keys(database, "sonarr", "episode") == [
        (1, "tv/alpha-show/s01e01", 0),
        (2, "tv/zeta-show/s01e01", 0),
        (3, "tv/zeta-show/s01e02", 0),
    ]
    assert _keys(database, "sonarr", "episodeFile") == [(1, "tv/zeta-show/s01e01", 0)]
    assert _keys(database, "radarr", "movie") == [
        (1, "movie/alpha-movie", 0),
        (2, "movie/zeta-movie", 0),
    ]
    assert _keys(database, "radarr", "movieFile") == [(1, "movie/alpha-movie/default", 0)]
    projected = {key for _, _, key in _projected(database)}
    assert projected == {
        native_target_key("tv", "alpha-show"),
        native_target_key("tv", "zeta-show"),
        native_item_key(native_target_key("tv", "alpha-show"), "s01e01"),
        native_item_key(native_target_key("tv", "zeta-show"), "s01e01"),
        native_item_key(native_target_key("tv", "zeta-show"), "s01e02"),
        native_target_key("movie", "alpha-movie"),
        native_target_key("movie", "zeta-movie"),
        native_item_key(native_target_key("movie", "alpha-movie"), "default"),
    }


def test_a_native_read_allocates_nothing(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        client.post(
            "/api/v1/series",
            headers=headers,
            json={
                "key": "show-name",
                "title": "Show Name",
                "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
            },
        )
        before = _projected(database)
        for path in ("/api/v1/series", "/api/v1/series/show-name", "/api/v1/movies"):
            assert client.get(path, headers=headers).status_code == 200
        after = _projected(database)

    # A read that allocated would mutate on GET, race two concurrent readers,
    # and fail outright on a read-only lease (ADR-0025 Decision 4).
    assert before == [
        ("sonarr", "episode", "tv/show-name/s01e01"),
        ("sonarr", "series", "tv/show-name"),
    ]
    assert after == before
