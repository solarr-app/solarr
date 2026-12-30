"""A whole-library module, and its records, are reused until the catalog changes."""

import sqlite3
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import event

from solarr.media import (
    AudiobookEdition,
    AudiobookRecord,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TitleAlias,
    TvRecord,
)
from solarr.media.movie import MOVIE_FOLDER, MinimumAvailability
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.transaction import write_scope

from .conftest import calls_of

MOVIE = LibraryTarget("movie", "heat")
SERIES = LibraryTarget("tv", "show")
AUDIOBOOK = LibraryTarget("audiobook", "dune")
# Every table a module is built from, stated here rather than imported from
# the migration, so a table that loses its triggers is named by this list.
CATALOG = (
    "library_targets",
    "media_items",
    "movie_targets",
    "movie_title_aliases",
    "movie_editions",
    "movie_edition_aliases",
    "tv_targets",
    "tv_title_aliases",
    "tv_removed_aliases",
    "tv_episodes",
    "tv_absolute_locators",
    "audiobook_targets",
    "audiobook_authors",
    "audiobook_editions",
    "audiobook_edition_narrators",
)


def _movie(title: str = "Heat") -> MovieRecord:
    # An alias and a named edition, so every movie catalog table holds a row.
    return MovieRecord(
        MOVIE,
        title,
        ("Heat Alias",),
        1995,
        (
            MovieEdition(MediaItem(MOVIE, "main"), is_default=True),
            MovieEdition(MediaItem(MOVIE, "directors-cut"), ("Director's Cut",)),
        ),
    )


def _series(title: str = "Show", episodes: int = 1) -> TvRecord:
    # An alias and a removed one, so every series catalog table holds a row.
    return TvRecord(
        SERIES,
        title,
        (TitleAlias("Show Alias"),),
        tuple(
            EpisodeRecord(
                MediaItem(SERIES, f"s01e{number:02d}"), 1, number, absolute_numbers=(number,)
            )
            for number in range(1, episodes + 1)
        ),
        removed_aliases=(TitleAlias("Show Removed"),),
    )


def _audiobook(title: str = "Dune") -> AudiobookRecord:
    return AudiobookRecord(
        AUDIOBOOK,
        title,
        (),
        1965,
        (
            AudiobookEdition(
                MediaItem(AUDIOBOOK, "default"),
                is_default=True,
                language="english",
                abridged=False,
                runtime_minutes=1262,
                release_date=date(2007, 1, 2),
                audible_asin="B002V1OF70",
                audible_region="com",
                narrators=("Scott Brick",),
            ),
        ),
        author="Frank Herbert",
        narrator="Scott Brick",
        series="Dune Chronicles",
        series_position="1",
        asin="B002V1OF70",
        abridged=False,
        release_date=date(2007, 1, 2),
    )


def _store(tmp_path: Path) -> tuple[LibraryStore, Path]:
    database = tmp_path / "library.db"
    migrate(database)
    store = LibraryStore(database)
    store.add_movie(_movie())
    store.add_tv(_series())
    store.add_audiobook(_audiobook())
    return store, database


def _titles(store: LibraryStore) -> tuple[str, ...]:
    return tuple(
        presentation.title
        for module in (
            store.movie_module("movie"),
            store.tv_module("tv"),
            store.audiobook_module("audiobook"),
        )
        for presentation in module.presentations()
    )


def test_an_unchanged_catalog_reuses_the_module_it_built(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)

    assert store.movie_module("movie") is store.movie_module("movie")
    assert store.tv_module("tv") is store.tv_module("tv")
    assert store.audiobook_module("audiobook") is store.audiobook_module("audiobook")


def test_every_store_write_is_seen_by_the_next_module(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)
    assert _titles(store) == ("Heat", "Show", "Dune")

    store.replace_movie(_movie("Heat Redux"))
    store.replace_tv(_series("Show Renamed", episodes=2))
    store.replace_audiobook(_audiobook("Dune Revised"))
    assert _titles(store) == ("Heat Redux", "Show Renamed", "Dune Revised")
    assert len(store.tv_module("tv").expand(SERIES)) == 2

    store.set_minimum_availability(MOVIE, MinimumAvailability.ANNOUNCED.value)
    availability = store.movie_module("movie").availability(MOVIE, None, date(2026, 1, 1))
    assert availability.minimum == MinimumAvailability.ANNOUNCED.value

    store.remove_movie(MOVIE)
    store.remove_tv(SERIES)
    store.remove_audiobook(AUDIOBOOK)
    assert _titles(store) == ()


def test_a_write_from_another_connection_is_seen(tmp_path: Path) -> None:
    # The CLI writes the same database from its own process; nothing in this
    # store hears about it, so only the database can say the module is stale.
    store, database = _store(tmp_path)
    held = store.tv_module("tv")

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE tv_episodes SET air_date = '2024-01-01'")

    module = store.tv_module("tv")
    assert module is not held
    (presentation,) = module.presentations()
    assert presentation.items[0].dated == date(2024, 1, 1)


def test_an_owners_records_are_reused_until_the_catalog_changes(tmp_path: Path) -> None:
    # A compatibility list reads every record on each call.
    store, database = _store(tmp_path)
    movies, series = store.movie_records("movie"), store.tv_records("tv")
    assert store.movie_records("movie") is movies
    assert store.tv_records("tv") is series

    store.replace_movie(_movie("Heat Redux"))
    assert [record.title for record in store.movie_records("movie")] == ["Heat Redux"]
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE tv_targets SET title = 'Show Elsewhere'")
    assert [record.title for record in store.tv_records("tv")] == ["Show Elsewhere"]


def test_a_module_and_the_records_read_share_one_read(tmp_path: Path) -> None:
    # Whichever is asked first, the other reuses its read of the catalog.
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = LibraryStore(engine=engine)
    store.add_movie(_movie())
    reads: list[str] = []

    def seen(*arguments: object) -> None:
        statement = str(arguments[2])
        if statement.startswith("SELECT library_targets.id, library_targets.target_key, movie"):
            reads.append(statement)

    event.listen(engine, "before_cursor_execute", seen)
    records = store.movie_records("movie")
    module = store.movie_module("movie")

    assert [presentation.title for presentation in module.presentations()] == ["Heat"]
    assert store.movie_records("movie") is records
    assert len(reads) == 1
    # A catalog write is read once more, again for both.
    store.replace_movie(_movie("Heat Redux"))
    assert store.movie_records("movie")[0].title == "Heat Redux"
    assert store.movie_module("movie").presentations()[0].title == "Heat Redux"
    assert len(reads) == 2


def test_a_catalog_write_to_one_owner_keeps_the_others_module(tmp_path: Path) -> None:
    # Adding a movie rebuilt the series module as well, half of the Library
    # read after a catalog write at ten thousand titles.
    store, _ = _store(tmp_path)
    movies, series = store.movie_module("movie"), store.tv_module("tv")

    store.replace_movie(_movie("Heat Redux"))

    assert store.tv_module("tv") is series
    assert store.movie_module("movie") is not movies
    assert store.movie_module("movie").presentations()[0].title == "Heat Redux"


class _RolledBack(Exception):
    pass


def test_records_read_inside_a_write_that_rolls_back_are_not_kept(tmp_path: Path) -> None:
    # A rolled-back write can leave the counter where the write moved it.
    store, _ = _store(tmp_path)
    store.movie_records("movie")
    with pytest.raises(_RolledBack), write_scope():
        store.replace_movie(_movie("Inside"))
        assert store.movie_records("movie")[0].title == "Inside"
        assert store.movie_module("movie").presentations()[0].title == "Inside"
        raise _RolledBack

    # The same write committed moves the counter to the count the rolled-back
    # one reached; what was read inside must not answer for it.
    store.replace_movie(_movie("Heat Redux"))
    assert store.movie_records("movie")[0].title == "Heat Redux"
    assert store.movie_module("movie").presentations()[0].title == "Heat Redux"


def test_other_naming_builds_another_module(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)
    held = store.movie_module("movie")

    renamed = store.movie_module("movie", {MOVIE_FOLDER: "{Movie Title}"})

    assert renamed is not held
    assert store.movie_module("movie", {MOVIE_FOLDER: "{Movie Title}"}) is renamed


@pytest.mark.parametrize("table", CATALOG)
def test_a_write_to_any_one_catalog_table_is_seen(tmp_path: Path, table: str) -> None:
    # One table at a time: a store write touches several, so a table whose
    # trigger is missing would hide behind another table's.
    store, database = _store(tmp_path)
    held = (
        store.movie_module("movie"),
        store.tv_module("tv"),
        store.audiobook_module("audiobook"),
    )

    with sqlite3.connect(database) as connection:
        changed = connection.execute(f"UPDATE {table} SET rowid = rowid").rowcount
    assert changed > 0

    # Only the owners with rows in the table rebuild: a module is reused while
    # its owner's records are (ADR-0079).
    all_owners = ("movie", "tv", "audiobook")
    prefixes = tuple(f"{owner}_" for owner in all_owners)
    owners = {owner for owner in all_owners if not table.startswith(prefixes)}
    owners |= {owner for owner in all_owners if table.startswith(f"{owner}_")}
    assert (store.movie_module("movie") is not held[0]) == ("movie" in owners)
    assert (store.tv_module("tv") is not held[1]) == ("tv" in owners)
    assert (store.audiobook_module("audiobook") is not held[2]) == ("audiobook" in owners)
    fresh = LibraryStore(database)
    assert store.audiobook_records("audiobook") == fresh.audiobook_records("audiobook")


def test_every_catalog_table_keeps_its_generation_triggers(tmp_path: Path) -> None:
    # A batch-mode migration rebuilds a table by copy and rename, which drops
    # its triggers, and the schema comparison does not look at triggers.
    database = tmp_path / "library.db"
    migrate(database)

    with sqlite3.connect(database) as connection:
        triggers = connection.execute(
            "SELECT tbl_name, sql FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall()

    found = {
        (table, event)
        for table, sql in triggers
        if "catalog_generation" in sql and "WHERE id = 1" in sql
        for event in ("INSERT", "UPDATE", "DELETE")
        if f"AFTER {event} ON {table}" in sql
    }
    assert found == {
        (table, event) for table in CATALOG for event in ("INSERT", "UPDATE", "DELETE")
    }


def test_a_loaded_module_indexes_titles_only_when_a_release_is_matched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Normalizing every title was most of a library load, and list reads never
    # match a release. Matching still finds the title once asked.
    from solarr.media import DEFAULT_VIDEO_READER
    from solarr_parser import normalize_title

    store, _ = _store(tmp_path)
    normalized = calls_of(monkeypatch, normalize_title)
    movies, series = store.movie_module("movie"), store.tv_module("tv")
    assert movies.presentations() and series.presentations()
    titles = {("Heat",), ("Heat Alias",), ("Show",)}
    assert not titles & set(normalized)

    release = "Heat.1995.1080p.BluRay.x264-GRP"
    assert movies.possible_targets(release, DEFAULT_VIDEO_READER.parse_candidates(release)) == (
        MOVIE,
    )
    release = "Show.S01E01.1080p.WEB-DL.x264-GRP"
    assert series.possible_targets(release, DEFAULT_VIDEO_READER.parse_candidates(release)) == (
        SERIES,
    )
    assert {("Heat",), ("Show",)} <= set(normalized)


def test_a_new_record_with_an_ambiguous_title_is_still_refused(tmp_path: Path) -> None:
    # Deferral is for records the store already validated; a write still checks.
    store, _ = _store(tmp_path)

    twice = LibraryTarget("movie", "twice")
    with pytest.raises(ValueError, match="ambiguous title binding"):
        store.add_movie(
            MovieRecord(
                twice,
                "Twice",
                ("Twice",),
                2000,
                (MovieEdition(MediaItem(twice, "main"), is_default=True),),
            )
        )
