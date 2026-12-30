"""Whole-library host facts are reused until their table changes."""

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import Engine

from solarr.files.records import ItemFile
from solarr.media import LibraryTarget
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.details import (
    ItemMonitoring,
    ItemMonitoringStore,
    TargetDetails,
    TargetDetailStore,
)
from solarr.storage.files import ItemFileStore
from solarr_parser import Revision

SERIES = LibraryTarget("tv", "one-piece")
MOVIE = LibraryTarget("movie", "blade-runner")


def _engine(tmp_path: Path) -> tuple[Engine, Path]:
    database = tmp_path / "library.db"
    migrate(database)
    return create_library_engine(database), database


def _file(target: LibraryTarget, item_key: str, path: str) -> ItemFile:
    return ItemFile(None, target, item_key, path, "hdtv-720p", Revision())


def test_unchanged_files_are_read_once(tmp_path: Path) -> None:
    engine, _ = _engine(tmp_path)
    store = ItemFileStore(engine)
    store.record(_file(SERIES, "s01e01", "/tv/One Piece/1.mkv"))
    store.record(_file(MOVIE, "movie", "/movies/Blade Runner.mkv"))

    assert store.present() is store.present()
    assert store.list() is store.list()
    assert set(store.present("tv")) == {SERIES}
    assert [item.target for item in store.list(owner="movie")] == [MOVIE]


def test_file_writes_are_seen(tmp_path: Path) -> None:
    engine, database = _engine(tmp_path)
    store = ItemFileStore(engine)
    store.record(_file(SERIES, "s01e01", "/tv/One Piece/1.mkv"))
    assert set(store.present()[SERIES]) == {"s01e01"}

    store.record(_file(SERIES, "s01e02", "/tv/One Piece/2.mkv"))
    assert set(store.present()[SERIES]) == {"s01e01", "s01e02"}

    store.forget(SERIES, "s01e01")
    assert set(store.present()[SERIES]) == {"s01e02"}

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE item_files SET release_title = 'Elsewhere'")
    assert store.present()[SERIES]["s01e02"].release_title == "Elsewhere"
    assert [item.release_title for item in store.list()] == ["Elsewhere"]

    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM item_files")
    assert store.present() == {}


def test_a_write_to_a_part_alone_is_seen(tmp_path: Path) -> None:
    engine, database = _engine(tmp_path)
    store = ItemFileStore(engine)
    store.record(_file(SERIES, "s01e01", "/tv/One Piece/1.mkv"))
    assert store.present()[SERIES]["s01e01"].incomplete is False

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE item_file_parts SET missing = 1")

    assert store.present()[SERIES]["s01e01"].incomplete is True


def test_detail_writes_are_seen(tmp_path: Path) -> None:
    engine, database = _engine(tmp_path)
    store = TargetDetailStore(engine)
    store.record(TargetDetails(SERIES, "/tv/One Piece"))
    store.record(TargetDetails(MOVIE, "/movies/Blade Runner"))
    assert store.by_target() is store.by_target()
    assert set(store.by_target("movie")) == {MOVIE}

    store.record(TargetDetails(SERIES, "/tv/One Piece", monitored=False))
    assert store.by_target()[SERIES].monitored is False

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE target_details SET path = '/moved' WHERE owner = 'movie'")
    assert store.by_target()[MOVIE].path == "/moved"
    assert [details.path for details in store.list("movie")] == ["/moved"]

    store.forget(MOVIE)
    assert set(store.by_target()) == {SERIES}


def test_flag_writes_are_seen(tmp_path: Path) -> None:
    engine, database = _engine(tmp_path)
    store = ItemMonitoringStore(engine)
    store.record(ItemMonitoring(SERIES, "s01e01", True))
    store.record(ItemMonitoring(MOVIE, "movie", True))
    assert store.flags() is store.flags()
    assert store.flags("tv") == {SERIES: {"s01e01": True}}

    store.record(ItemMonitoring(SERIES, "s01e01", False))
    assert store.flags()[SERIES] == {"s01e01": False}

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE item_monitoring SET monitored = 1")
    assert store.flags()[SERIES] == {"s01e01": True}

    store.forget_target(SERIES)
    assert set(store.flags()) == {MOVIE}


def test_host_fact_tables_keep_their_generation_triggers(tmp_path: Path) -> None:
    # A batch-mode migration rebuilding one of these tables drops its triggers.
    database = tmp_path / "library.db"
    migrate(database)

    with sqlite3.connect(database) as connection:
        triggers = connection.execute(
            "SELECT tbl_name, sql FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall()

    counters = {
        "item_files": 3,
        "item_file_parts": 3,
        "target_details": 4,
        "item_monitoring": 5,
    }
    found = {
        (table, event)
        for table, sql in triggers
        if table in counters
        and "catalog_generation" in sql
        and f"WHERE id = {counters[table]}" in sql
        for event in ("INSERT", "UPDATE", "DELETE")
        if f"AFTER {event} ON {table}" in sql
    }
    assert found == {
        (table, event) for table in counters for event in ("INSERT", "UPDATE", "DELETE")
    }


def test_held_facts_cannot_be_changed_by_a_caller(tmp_path: Path) -> None:
    # One caller's change would reach every later request.
    engine, _ = _engine(tmp_path)
    files = ItemFileStore(engine)
    files.record(_file(SERIES, "s01e01", "/tv/One Piece/1.mkv"))
    details = TargetDetailStore(engine)
    details.record(TargetDetails(SERIES, "/tv/One Piece"))
    flags = ItemMonitoringStore(engine)
    flags.record(ItemMonitoring(SERIES, "s01e01", True))

    with pytest.raises(TypeError):
        files.present()[SERIES]["s01e01"] = files.present()[SERIES]["s01e01"]  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal
    with pytest.raises(TypeError):
        details.by_target()[MOVIE] = details.by_target()[SERIES]  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal
    with pytest.raises(TypeError):
        flags.flags()[SERIES]["s01e01"] = False  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal
