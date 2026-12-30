"""Held whole-library reads are read again only for the targets a write changed.

Migration 0051 stamps a target in ``target_revisions`` whenever a catalog row
or a target-keyed host fact about it changes (ADR-0079). A held read then reads
only the stamped targets, and what it answers must equal a whole read, in the
same order, whatever wrote the change.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event

from solarr.files.records import ItemFile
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
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import (
    ItemMonitoring,
    ItemMonitoringStore,
    TargetDetails,
    TargetDetailStore,
)
from solarr.storage.files import ItemFileStore
from solarr.storage.generation import PATCH_LIMIT
from solarr.transaction import write_scope
from solarr_parser import Revision

#: Every table a held read is built from, and an UPDATE that touches one of
#: its rows about ``movie/b`` or ``tv/b`` without changing what it means.
WATCHED = {
    "library_targets": "UPDATE library_targets SET owner = owner WHERE target_key = 'b'",
    "media_items": (
        "UPDATE media_items SET item_key = item_key "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "movie_targets": (
        "UPDATE movie_targets SET title = title "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "movie_title_aliases": (
        "UPDATE movie_title_aliases SET title = title "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "movie_editions": (
        "UPDATE movie_editions SET is_default = is_default WHERE item_id IN "
        "(SELECT i.id FROM media_items i JOIN library_targets t ON t.id = i.target_id "
        "WHERE t.target_key = 'b')"
    ),
    "movie_edition_aliases": (
        "UPDATE movie_edition_aliases SET title = title WHERE item_id IN "
        "(SELECT i.id FROM media_items i JOIN library_targets t ON t.id = i.target_id "
        "WHERE t.target_key = 'b')"
    ),
    "tv_targets": (
        "UPDATE tv_targets SET title = title "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "tv_title_aliases": (
        "UPDATE tv_title_aliases SET title = title "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "tv_removed_aliases": (
        "UPDATE tv_removed_aliases SET title = title "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "tv_episodes": (
        "UPDATE tv_episodes SET season = season WHERE item_id IN "
        "(SELECT i.id FROM media_items i JOIN library_targets t ON t.id = i.target_id "
        "WHERE t.target_key = 'b')"
    ),
    "tv_absolute_locators": (
        "UPDATE tv_absolute_locators SET number = number WHERE item_id IN "
        "(SELECT i.id FROM media_items i JOIN library_targets t ON t.id = i.target_id "
        "WHERE t.target_key = 'b')"
    ),
    "audiobook_targets": (
        "UPDATE audiobook_targets SET title = title "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "audiobook_authors": (
        "UPDATE audiobook_authors SET name = name "
        "WHERE target_id IN (SELECT id FROM library_targets WHERE target_key = 'b')"
    ),
    "audiobook_editions": (
        "UPDATE audiobook_editions SET is_default = is_default WHERE item_id IN "
        "(SELECT i.id FROM media_items i JOIN library_targets t ON t.id = i.target_id "
        "WHERE t.target_key = 'b')"
    ),
    "audiobook_edition_narrators": (
        "UPDATE audiobook_edition_narrators SET name = name WHERE item_id IN "
        "(SELECT i.id FROM media_items i JOIN library_targets t ON t.id = i.target_id "
        "WHERE t.target_key = 'b')"
    ),
    "item_files": "UPDATE item_files SET path = path WHERE target_key = 'b'",
    "item_file_parts": (
        "UPDATE item_file_parts SET path = path "
        "WHERE item_file_id IN (SELECT id FROM item_files WHERE target_key = 'b')"
    ),
    "target_details": "UPDATE target_details SET path = path WHERE target_key = 'b'",
    "item_monitoring": "UPDATE item_monitoring SET monitored = monitored WHERE target_key = 'b'",
    "target_metadata": "UPDATE target_metadata SET provider_instance_key = provider_instance_key WHERE target_key = 'b'",
}


def _movie(key: str, title: str = "") -> MovieRecord:
    target = LibraryTarget("movie", key)
    return MovieRecord(
        target,
        title or f"Movie {key}",
        (f"Movie {key} Alias",),
        2000,
        (
            MovieEdition(MediaItem(target, "main"), is_default=True),
            MovieEdition(MediaItem(target, "cut"), (f"Cut {key}",)),
        ),
    )


def _series(key: str, title: str = "") -> TvRecord:
    target = LibraryTarget("tv", key)
    return TvRecord(
        target,
        title or f"Series {key}",
        (TitleAlias(f"Series {key} Alias"),),
        tuple(
            EpisodeRecord(MediaItem(target, f"s01e0{number}"), 1, number, (number,))
            for number in (1, 2)
        ),
        removed_aliases=(TitleAlias(f"Series {key} Removed"),),
    )


def _audiobook(key: str, title: str = "") -> AudiobookRecord:
    target = LibraryTarget("audiobook", key)
    return AudiobookRecord(
        target,
        title or f"Book {key}",
        (),
        2000,
        (
            AudiobookEdition(
                MediaItem(target, "default"),
                is_default=True,
                language="english",
                abridged=False,
                runtime_minutes=600,
                audible_asin=f"B00{key.upper():0<7}"[:10],
                audible_region="com",
                narrators=(f"Narrator {key}",),
            ),
            AudiobookEdition(
                MediaItem(target, "alt"),
                language="english",
                abridged=True,
                runtime_minutes=300,
                audible_asin=f"B01{key.upper():0<7}"[:10],
                audible_region="com",
                narrators=(f"Alt Narrator {key}",),
            ),
        ),
        author=f"Author {key}",
        narrator=f"Narrator {key}",
        series=f"Series {key}",
        series_position="1",
        asin=f"B00{key.upper():0<7}"[:10],
        abridged=False,
    )


class _Host:
    """The stores a list read holds, over one database, counting statements."""

    def __init__(self, database: Path) -> None:
        self.database = database
        self.engine: Engine = create_library_engine(database)
        self.library = LibraryStore(engine=self.engine)
        self.details = TargetDetailStore(self.engine)
        self.flags = ItemMonitoringStore(self.engine)
        self.files = ItemFileStore(self.engine)
        self.statements: list[str] = []
        event.listen(self.engine, "before_cursor_execute", self._seen)

    def _seen(self, *arguments: Any) -> None:
        self.statements.append(str(arguments[2]))

    def held(self) -> tuple[object, ...]:
        """Everything the held reads answer, as a fresh store would compare it."""

        return (
            self.library.movie_records("movie"),
            self.library.tv_records("tv"),
            self.library.audiobook_records("audiobook"),
            tuple(self.details.by_target().items()),
            tuple((target, tuple(flags.items())) for target, flags in self.flags.flags().items()),
            self.files.list(),
            tuple((target, tuple(files.items())) for target, files in self.files.present().items()),
        )

    def write(self, sql: str) -> None:
        with sqlite3.connect(self.database) as connection:
            assert connection.execute(sql).rowcount > 0


def _fresh(database: Path) -> tuple[object, ...]:
    host = _Host(database)
    try:
        return host.held()
    finally:
        host.engine.dispose()


@pytest.fixture
def host(tmp_path: Path) -> Iterator[_Host]:
    from datetime import UTC, datetime

    from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
    from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataResult

    database = tmp_path / "library.db"
    migrate(database)
    host = _Host(database)
    metadata = TargetMetadataStore(host.engine)
    refreshed = datetime.now(UTC)
    for key in ("a", "b", "c"):
        host.library.add_movie(_movie(key))
        host.library.add_tv(_series(key))
        host.library.add_audiobook(_audiobook(key))
        for owner, item, kind in (
            ("movie", "main", MetadataKind.MOVIE),
            ("tv", "s01e01", MetadataKind.SERIES),
            ("audiobook", "default", MetadataKind.AUDIOBOOK),
        ):
            target = LibraryTarget(owner, key)
            host.details.record(TargetDetails(target, f"/{owner}/{key}", monitored=True))
            host.flags.record(ItemMonitoring(target, item, False))
            host.files.record(
                ItemFile(
                    None, target, item, f"/{owner}/{key}/{item}.mkv", "bluray-1080p", Revision()
                )
            )
            metadata.record(
                StoredTargetMetadata(
                    target,
                    MetadataResult(
                        kind=kind, title=key, identifiers=(MetadataIdentifier("tmdb", key),)
                    ),
                    "prov",
                    refreshed,
                )
            )
    yield host
    host.engine.dispose()


def test_every_watched_table_keeps_its_stamping_triggers(host: _Host) -> None:
    # A batch-mode migration that rebuilds one of these tables drops them.
    with sqlite3.connect(host.database) as connection:
        found = {
            (table, sql.split(" ON ")[0].split()[-1])
            for table, sql in connection.execute(
                "SELECT tbl_name, sql FROM sqlite_master WHERE type = 'trigger' "
                "AND name LIKE 'target_revision_%'"
            )
            if "INSERT INTO target_revisions" in sql
        }
    assert found == {
        (table, event) for table in WATCHED for event in ("INSERT", "UPDATE", "DELETE")
    }


@pytest.mark.parametrize("table", WATCHED)
def test_a_write_to_any_watched_table_stamps_its_own_target_alone(host: _Host, table: str) -> None:
    with sqlite3.connect(host.database) as connection:
        before = {
            (owner, key): revision
            for owner, key, revision in connection.execute("SELECT * FROM target_revisions")
        }
    host.write(WATCHED[table])
    with sqlite3.connect(host.database) as connection:
        after = {
            (owner, key): revision
            for owner, key, revision in connection.execute("SELECT * FROM target_revisions")
        }

    moved = {target for target, revision in after.items() if before.get(target) != revision}
    assert moved and {key for _, key in moved} == {"b"}


def test_after_a_write_only_the_changed_targets_are_read_and_the_answer_is_whole(
    host: _Host,
) -> None:
    host.held()
    host.write(
        "UPDATE target_details SET path = '/moved' WHERE owner = 'movie' AND target_key = 'b'"
    )
    host.write("UPDATE item_files SET format_score = 7 WHERE owner = 'tv' AND target_key = 'c'")
    host.write(
        "UPDATE tv_episodes SET title = 'Renamed' WHERE item_id = (SELECT i.id FROM media_items i JOIN library_targets t ON t.id = i.target_id WHERE t.owner = 'tv' AND t.target_key = 'a' LIMIT 1)"
    )
    host.statements.clear()

    answer = host.held()

    assert answer == _fresh(host.database)
    assert host.details.by_target()[LibraryTarget("movie", "b")].path == "/moved"
    # Each table was read again for the stamped targets only, never whole.
    reads = [sql for sql in host.statements if "target_revisions" not in sql]
    assert reads and all(" IN (" in sql for sql in reads if "FROM target_details" in sql)
    assert all(" IN (" in sql for sql in reads if "FROM item_files" in sql)
    assert all(" IN (" in sql for sql in reads if "FROM item_monitoring" in sql)
    assert all(" IN (" in sql for sql in reads if sql.startswith("SELECT library_targets.id"))


def test_targets_added_and_removed_keep_the_order_a_whole_read_gives(host: _Host) -> None:
    host.held()
    host.library.remove_movie(LibraryTarget("movie", "a"))
    host.library.add_movie(_movie("a", "Movie a, again"))
    host.library.replace_tv(_series("b", "Series b, renamed"))
    host.files.record(
        ItemFile(
            None, LibraryTarget("movie", "c"), "cut", "/movie/c/cut.mkv", "bluray-1080p", Revision()
        )
    )
    host.flags.record(ItemMonitoring(LibraryTarget("tv", "a"), "s01e02", False))

    answer = host.held()

    assert answer == _fresh(host.database)
    assert [record.target.key for record in host.library.movie_records("movie")] == ["b", "c", "a"]
    # Replaced, a series is a new row, so it moves to the end as a whole
    # read puts it.
    assert [(record.target.key, record.title) for record in host.library.tv_records("tv")][-1] == (
        "b",
        "Series b, renamed",
    )


def test_more_changed_targets_than_the_patch_limit_are_read_whole(host: _Host) -> None:
    host.held()
    with sqlite3.connect(host.database) as connection:
        connection.executemany(
            "INSERT INTO target_details (owner, target_key, monitored, monitor_new_items) "
            "VALUES ('movie', ?, 1, 1)",
            [(f"extra-{index:05d}",) for index in range(PATCH_LIMIT + 1)],
        )
    host.statements.clear()

    answer = host.held()

    assert answer == _fresh(host.database)
    detail_reads = [sql for sql in host.statements if "FROM target_details" in sql]
    assert detail_reads and not any(" IN (" in sql for sql in detail_reads)


class _RolledBack(Exception):
    pass


def test_a_read_inside_a_write_that_rolls_back_is_not_kept(host: _Host) -> None:
    host.held()
    target = LibraryTarget("movie", "b")
    with pytest.raises(_RolledBack), write_scope():
        host.details.record(TargetDetails(target, "/inside", monitored=True))
        assert host.details.by_target()[target].path == "/inside"
        raise _RolledBack
    # The same write committed reaches the counts the rolled-back one did.
    host.details.record(TargetDetails(target, "/committed", monitored=True))

    assert host.details.by_target()[target].path == "/committed"
    assert host.held() == _fresh(host.database)


def _grown(tmp_path: Path, titles: int) -> _Host:
    database = tmp_path / f"library-{titles}.db"
    migrate(database)
    host = _Host(database)
    for index in range(titles):
        key = f"k{index:03d}"
        host.library.add_movie(_movie(key))
        host.library.add_tv(_series(key))
        host.library.add_audiobook(_audiobook(key))
        for owner, item in (("movie", "main"), ("tv", "s01e01"), ("audiobook", "default")):
            target = LibraryTarget(owner, key)
            host.details.record(TargetDetails(target, f"/{owner}/{key}", monitored=True))
            host.flags.record(ItemMonitoring(target, item, False))
            host.files.record(
                ItemFile(
                    None, target, item, f"/{owner}/{key}/{item}.mkv", "bluray-1080p", Revision()
                )
            )
    return host


def _cost(host: _Host) -> int:
    host.statements.clear()
    host.held()
    return len(host.statements)


def _touch(host: _Host, changed: int) -> None:
    keys = ", ".join(f"'k{index:03d}'" for index in range(changed))
    for table in ("target_details", "item_monitoring"):
        host.write(f"UPDATE {table} SET monitored = 1 WHERE target_key IN ({keys})")
    host.write(f"UPDATE item_files SET format_score = 7 WHERE target_key IN ({keys})")
    host.write(
        "UPDATE movie_targets SET title = title || '!' WHERE target_id IN "
        f"(SELECT id FROM library_targets WHERE target_key IN ({keys}))"
    )
    host.write(
        "UPDATE tv_episodes SET season = season WHERE item_id IN (SELECT i.id FROM media_items i "
        f"JOIN library_targets t ON t.id = i.target_id WHERE t.target_key IN ({keys}))"
    )
    host.write(
        "UPDATE audiobook_targets SET title = title || '!' WHERE target_id IN "
        f"(SELECT id FROM library_targets WHERE target_key IN ({keys}))"
    )


def test_whole_and_patched_reads_cost_the_same_whatever_their_size(tmp_path: Path) -> None:
    # A read per target would show here as a count that grows with the library
    # or with the targets a write changed.
    small, large = _grown(tmp_path, 3), _grown(tmp_path, 30)
    try:
        whole = (_cost(small), _cost(large))
        _touch(small, 3)
        _touch(large, 30)
        patched = (_cost(small), _cost(large))

        assert whole[0] == whole[1]
        assert patched[0] == patched[1]
        assert patched[1] > 0
        assert large.held() == _fresh(large.database)
    finally:
        small.engine.dispose()
        large.engine.dispose()


def test_a_change_to_the_other_owner_keeps_the_records_held(host: _Host) -> None:
    movies = host.library.movie_records("movie")
    host.write(
        "UPDATE tv_targets SET title = 'Elsewhere' WHERE target_id = "
        "(SELECT id FROM library_targets WHERE owner = 'tv' AND target_key = 'a')"
    )

    assert host.library.tv_records("tv")[0].title == "Elsewhere"
    assert host.library.movie_records("movie") is movies


def test_a_restored_copy_behind_the_held_revision_is_read_whole(host: _Host) -> None:
    # A database whose stamps are older than what was read from it cannot say
    # what changed; trusting it would answer the held value as current.
    host.held()
    host.write("UPDATE catalog_generation SET generation = 0 WHERE id = 6")
    host.write("UPDATE target_details SET path = '/restored' WHERE target_key = 'b'")
    host.write(
        "UPDATE movie_targets SET title = 'Restored' WHERE target_id = "
        "(SELECT id FROM library_targets WHERE owner = 'movie' AND target_key = 'c')"
    )

    assert host.held() == _fresh(host.database)
    assert host.details.by_target()[LibraryTarget("movie", "b")].path == "/restored"
    assert host.library.movie_records("movie")[2].title == "Restored"


@pytest.mark.parametrize(
    "sql",
    [
        # An item moved to another title, renamed so its key is free there.
        (
            "UPDATE media_items SET target_id = (SELECT id FROM library_targets WHERE owner = 'tv' "
            "AND target_key = 'c'), item_key = 's09e09' WHERE id = (SELECT i.id FROM media_items i "
            "JOIN library_targets t ON t.id = i.target_id WHERE t.owner = 'tv' "
            "AND t.target_key = 'a' AND i.item_key = 's01e02')"
        ),
        (
            "UPDATE library_targets SET target_key = 'renamed' WHERE owner = 'movie' "
            "AND target_key = 'b'"
        ),
        (
            "UPDATE item_files SET target_key = 'c', item_key = 'cut' WHERE owner = 'movie' "
            "AND target_key = 'a'"
        ),
        "UPDATE target_details SET target_key = 'gone' WHERE owner = 'tv' AND target_key = 'b'",
        (
            "UPDATE item_monitoring SET owner = 'tv', item_key = 's01e02' WHERE owner = 'movie' "
            "AND target_key = 'a'"
        ),
        (
            "UPDATE audiobook_authors SET target_id = (SELECT id FROM library_targets "
            "WHERE owner = 'audiobook' AND target_key = 'c'), position = 5 "
            "WHERE target_id = (SELECT id FROM library_targets "
            "WHERE owner = 'audiobook' AND target_key = 'a')"
        ),
        (
            "UPDATE audiobook_edition_narrators SET item_id = (SELECT i.id FROM media_items i "
            "JOIN library_targets t ON t.id = i.target_id WHERE t.owner = 'audiobook' "
            "AND t.target_key = 'c' AND i.item_key = 'default'), position = 5 "
            "WHERE item_id = (SELECT i.id FROM media_items i "
            "JOIN library_targets t ON t.id = i.target_id WHERE t.owner = 'audiobook' "
            "AND t.target_key = 'a' AND i.item_key = 'default')"
        ),
    ],
)
def test_a_row_moved_to_another_target_patches_both(host: _Host, sql: str) -> None:
    host.held()
    host.write(sql)

    assert host.held() == _fresh(host.database)
