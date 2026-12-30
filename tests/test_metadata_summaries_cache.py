"""Decoded metadata is reused until stored metadata changes."""

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from solarr.media import LibraryTarget
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.transaction import write_scope

from .compat_metadata import captured_blade_runner

MOVIE = LibraryTarget("movie", "blade-runner")
OTHER = LibraryTarget("movie", "other")


def _store(tmp_path: Path) -> tuple[TargetMetadataStore, Path]:
    database = tmp_path / "library.db"
    migrate(database)
    store = TargetMetadataStore(create_library_engine(database))
    answer = captured_blade_runner()
    for target, title in ((MOVIE, "Blade Runner"), (OTHER, "Other")):
        store.record(
            StoredTargetMetadata(
                target, replace(answer, title=title), "metadata", datetime.now(UTC)
            )
        )
    return store, database


def test_unchanged_metadata_reuses_the_decoded_summaries(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)

    first = store.summaries()
    second = store.summaries()

    assert second == first
    assert second[MOVIE] is first[MOVIE]
    # Each caller gets its own mapping; changing one leaves the held copy whole.
    first.clear()
    assert set(store.summaries()) == {MOVIE, OTHER}


def test_recorded_and_forgotten_metadata_is_seen(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)
    assert store.summaries()[MOVIE].title == "Blade Runner"

    store.record(
        StoredTargetMetadata(
            MOVIE,
            replace(captured_blade_runner(), title="Blade Runner: The Final Cut"),
            "metadata",
            datetime.now(UTC),
        )
    )
    assert store.summaries()[MOVIE].title == "Blade Runner: The Final Cut"

    store.forget(OTHER)
    assert set(store.summaries()) == {MOVIE}


def test_a_metadata_write_from_another_connection_is_seen(tmp_path: Path) -> None:
    store, database = _store(tmp_path)
    assert set(store.summaries()) == {MOVIE, OTHER}

    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM target_metadata WHERE target_key = 'other'")

    assert set(store.summaries()) == {MOVIE}


def test_stored_metadata_keeps_its_generation_triggers(tmp_path: Path) -> None:
    # A batch-mode migration rebuilding target_metadata drops its triggers.
    database = tmp_path / "library.db"
    migrate(database)

    with sqlite3.connect(database) as connection:
        triggers = [
            sql
            for (sql,) in connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'trigger' "
                "AND tbl_name = 'target_metadata'"
            )
        ]

    found = {
        event
        for sql in triggers
        if "catalog_generation" in sql and "WHERE id = 2" in sql
        for event in ("INSERT", "UPDATE", "DELETE")
        if f"AFTER {event} ON target_metadata" in sql
    }
    assert found == {"INSERT", "UPDATE", "DELETE"}
    # And the per-row revision that says which document changed.
    for event in ("AFTER INSERT", "AFTER UPDATE OF result_json, owner, target_key"):
        assert any(
            f"{event} ON target_metadata" in sql and "SET revision = " in sql for sql in triggers
        ), event


def test_only_a_changed_document_is_decoded_again(tmp_path: Path) -> None:
    # A refresh pass writes one title at a time; each write must not cost a
    # decode of every stored document.
    store, _ = _store(tmp_path)
    first = store.summaries()

    store.record(
        StoredTargetMetadata(
            MOVIE,
            replace(captured_blade_runner(), title="Blade Runner: The Final Cut"),
            "metadata",
            datetime.now(UTC),
        )
    )
    second = store.summaries()

    assert second[MOVIE].title == "Blade Runner: The Final Cut"
    assert second[OTHER] is first[OTHER]


def test_a_document_rewritten_from_another_connection_is_seen(tmp_path: Path) -> None:
    # The row keeps its id, so only its revision says the document changed.
    store, database = _store(tmp_path)
    assert store.summaries()[OTHER].title == "Other"

    with sqlite3.connect(database) as connection:
        (raw,) = connection.execute(
            "SELECT result_json FROM target_metadata WHERE target_key = 'blade-runner'"
        ).fetchone()
        connection.execute(
            "UPDATE target_metadata SET result_json = ? WHERE target_key = 'other'", (raw,)
        )

    assert store.summaries()[OTHER].title == "Blade Runner"


def test_a_document_moved_to_another_target_from_another_connection_is_seen(
    tmp_path: Path,
) -> None:
    store, database = _store(tmp_path)
    assert set(store.summaries()) == {MOVIE, OTHER}

    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE target_metadata SET target_key = 'renamed' WHERE target_key = 'other'"
        )

    assert set(store.summaries()) == {MOVIE, LibraryTarget("movie", "renamed")}


def _record(store: TargetMetadataStore, target: LibraryTarget, title: str) -> None:
    store.record(
        StoredTargetMetadata(
            target, replace(captured_blade_runner(), title=title), "metadata", datetime.now(UTC)
        )
    )


def test_a_new_title_on_a_reused_row_id_is_seen(tmp_path: Path) -> None:
    # SQLite gives a new row the id of a deleted last row; the new row's
    # revision must still differ from the one held for the old row.
    store, _ = _store(tmp_path)
    assert set(store.summaries()) == {MOVIE, OTHER}

    store.forget(OTHER)
    added = LibraryTarget("movie", "added")
    _record(store, added, "Added")

    summaries = store.summaries()
    assert set(summaries) == {MOVIE, added}
    assert summaries[added].title == "Added"


def test_a_title_removed_and_added_again_is_seen(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)
    assert store.summaries()[OTHER].title == "Other"

    store.forget(OTHER)
    _record(store, OTHER, "Other, again")

    assert store.summaries()[OTHER].title == "Other, again"


# -- whole documents, as a compatibility list reads them ---------


def test_whole_documents_are_reused_and_only_a_changed_one_is_decoded_again(
    tmp_path: Path,
) -> None:
    store, _ = _store(tmp_path)
    first = store.for_owner("movie")
    assert store.for_owner("movie")[OTHER] is first[OTHER]

    _record(store, MOVIE, "Blade Runner: The Final Cut")
    second = store.for_owner("movie")

    assert second[MOVIE].result.title == "Blade Runner: The Final Cut"
    assert second[OTHER] is first[OTHER]
    # Whole documents, episodes and all, unlike the summaries.
    assert second[MOVIE] == store.get(MOVIE)
    # Each caller gets its own mapping.
    second.clear()
    assert set(store.for_owner("movie")) == {MOVIE, OTHER}


def test_whole_documents_answer_one_owner_and_see_rows_come_and_go(tmp_path: Path) -> None:
    store, database = _store(tmp_path)
    show = LibraryTarget("tv", "show")
    _record(store, show, "Show")
    assert set(store.for_owner("movie")) == {MOVIE, OTHER}
    assert set(store.for_owner("tv")) == {show}

    store.forget(OTHER)
    assert set(store.for_owner("movie")) == {MOVIE}
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE target_metadata SET target_key = 'moved' WHERE owner = 'tv'")
    assert set(store.for_owner("tv")) == {LibraryTarget("tv", "moved")}


def test_a_refresh_that_leaves_the_document_alone_is_seen(tmp_path: Path) -> None:
    # The revision moves with the document only; when it was read and by
    # which provider instance change without it.
    store, database = _store(tmp_path)
    before = store.for_owner("movie")[OTHER]

    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE target_metadata SET refreshed = '2031-01-02 03:04:05', "
            "provider_instance_key = 'other-provider' WHERE target_key = 'other'"
        )

    after = store.for_owner("movie")[OTHER]
    assert after.refreshed == datetime(2031, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert after.provider_instance_key == "other-provider"
    assert after.result is before.result
    assert after == store.get(OTHER)


def test_an_unreadable_document_fails_its_owners_list_only(tmp_path: Path) -> None:
    store, database = _store(tmp_path)
    show = LibraryTarget("tv", "show")
    _record(store, show, "Show")

    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE target_metadata SET result_json = '{\"title\": 1}' WHERE target_key = 'other'"
        )

    with pytest.raises((TypeError, ValueError)) as first:
        store.for_owner("movie")
    assert set(store.for_owner("tv")) == {show}
    # Held, the failure is answered again rather than read past, each time
    # as a new error: one held error would carry every reader's frames.
    with pytest.raises((TypeError, ValueError)) as second:
        store.for_owner("movie")
    assert second.value is not first.value
    assert type(second.value) is type(first.value)
    assert second.value.args == first.value.args


class _RolledBack(Exception):
    pass


def test_documents_read_inside_a_write_that_rolls_back_are_not_kept(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)
    store.for_owner("movie")
    with pytest.raises(_RolledBack), write_scope():
        _record(store, OTHER, "Inside")
        assert store.for_owner("movie")[OTHER].result.title == "Inside"
        raise _RolledBack

    # The same write committed reaches the count the rolled-back one did.
    _record(store, OTHER, "Committed")
    assert store.for_owner("movie")[OTHER].result.title == "Committed"


def test_summary_and_summaries_reject_non_list_episodes_but_allow_missing_episodes(
    tmp_path: Path,
) -> None:
    import json

    store, database = _store(tmp_path)
    with sqlite3.connect(database) as connection:
        raw = connection.execute(
            "SELECT result_json FROM target_metadata WHERE target_key = 'other'"
        ).fetchone()[0]
        doc = json.loads(raw)
        no_eps = dict(doc)
        no_eps.pop("episodes", None)
        connection.execute(
            "UPDATE target_metadata SET result_json = ? WHERE target_key = 'other'",
            (json.dumps(no_eps),),
        )
    assert store.summary(OTHER) is not None
    assert OTHER in store.summaries()

    with sqlite3.connect(database) as connection:
        bad_eps = dict(doc)
        bad_eps["episodes"] = "corrupt"
        connection.execute(
            "UPDATE target_metadata SET result_json = ? WHERE target_key = 'other'",
            (json.dumps(bad_eps),),
        )
    assert store.summary(OTHER) is None
    assert OTHER not in store.summaries()
