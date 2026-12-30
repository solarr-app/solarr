"""A host write is one transaction across the stores it uses."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from solarr.events import EventBus, TargetRefreshed
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.schema import NativeTagRow
from solarr.storage.tags import TagStore
from solarr.transaction import (
    LostTransactionError,
    commit_pending,
    holds_uncommitted,
    scope_connection,
    store_session,
)


class Injected(RuntimeError):
    """The fault a test injects after a store write."""


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    database = tmp_path / "library.db"
    migrate(database)
    return create_library_engine(database)


def _committed_labels(engine: Engine) -> list[str]:
    """What another connection sees: the committed state only."""

    with Session(engine) as session:
        return sorted(session.scalars(select(NativeTagRow.label)))


def test_a_fault_after_the_first_store_write_leaves_no_row_changed(engine: Engine) -> None:
    tags, writes = TagStore(engine), WriteCoordinator()
    tags.add("kept")

    def composite() -> None:
        tags.add("first")
        tags.rename(tags.list()[0].id, "renamed")
        raise Injected

    with pytest.raises(Injected):
        writes.run(composite)

    assert _committed_labels(engine) == ["kept"]


def test_a_nested_run_joins_the_outer_transaction(engine: Engine) -> None:
    tags, writes = TagStore(engine), WriteCoordinator()

    def outer() -> None:
        writes.run(lambda: tags.add("inner"))
        # Read back inside the write: the operation sees its own writes.
        assert [tag.label for tag in tags.list()] == ["inner"]
        assert _committed_labels(engine) == []
        raise Injected

    with pytest.raises(Injected):
        writes.run(outer)

    assert _committed_labels(engine) == []


def test_a_store_call_that_fails_undoes_only_its_own_statements(engine: Engine) -> None:
    tags, writes = TagStore(engine), WriteCoordinator()

    def composite() -> None:
        tags.add("first")
        with suppress(FileExistsError):
            tags.add("first")  # the unique label refuses it
        tags.add("second")

    writes.run(composite)

    assert _committed_labels(engine) == ["first", "second"]


def test_commit_pending_makes_earlier_writes_durable_before_a_file_effect(engine: Engine) -> None:
    tags, writes = TagStore(engine), WriteCoordinator()

    def composite() -> None:
        tags.add("journal")
        commit_pending()
        assert _committed_labels(engine) == ["journal"]
        tags.add("after")
        raise Injected

    with pytest.raises(Injected):
        writes.run(composite)

    assert _committed_labels(engine) == ["journal"]


@dataclass
class _Seen:
    labels: list[list[str]]


def test_events_are_delivered_after_commit_and_dropped_on_rollback(engine: Engine) -> None:
    tags, writes, events = TagStore(engine), WriteCoordinator(), EventBus()
    seen = _Seen([])
    events.subscribe(TargetRefreshed, lambda _event: seen.labels.append(_committed_labels(engine)))
    target = LibraryTarget("movie", "m")

    def announce(label: str, *, fail: bool) -> None:
        tags.add(label)
        events.publish(TargetRefreshed(target))
        assert seen.labels == []
        if fail:
            raise Injected

    with pytest.raises(Injected):
        writes.run(lambda: announce("dropped", fail=True))
    writes.run(lambda: announce("delivered", fail=False))
    events.publish(TargetRefreshed(target))

    assert seen.labels == [["delivered"], ["delivered"]]


def test_a_transaction_sqlite_ended_under_the_write_stores_nothing_after_it(
    engine: Engine,
) -> None:
    """Review finding: SQLAlchemy's flag outlives a transaction SQLite rolled
    back (``SQLITE_FULL``, a failed ``BEGIN``), and each later SAVEPOINT would
    then commit on its own release."""

    tags, writes = TagStore(engine), WriteCoordinator()

    def composite() -> None:
        tags.add("lost")
        connection = scope_connection(engine)
        assert connection is not None
        driver = connection.connection.driver_connection
        assert driver is not None
        driver.rollback()  # as SQLite does on SQLITE_FULL
        with pytest.raises(LostTransactionError):
            tags.add("after")

    with pytest.raises(LostTransactionError):
        writes.run(composite)

    assert _committed_labels(engine) == []


def test_a_subscriber_delivered_at_a_checkpoint_leaves_the_write_lock_released(
    engine: Engine,
) -> None:
    tags, writes, events = TagStore(engine), WriteCoordinator(), EventBus()
    seen = _Seen([])
    events.subscribe(
        TargetRefreshed, lambda _event: seen.labels.append([t.label for t in tags.list()])
    )

    def composite() -> None:
        tags.add("placed")
        events.publish(TargetRefreshed(LibraryTarget("movie", "m")))
        commit_pending()
        # The file effect a checkpoint precedes runs with no transaction open.
        assert not holds_uncommitted(engine)
        assert seen.labels == [["placed"]]

    writes.run(composite)


def _outside_insert(database: Path, label: str) -> None:
    """A writer outside the coordinator that gives up at once on a held lock."""

    connection = sqlite3.connect(database, timeout=0.1)
    try:
        with connection:
            connection.execute(
                "INSERT INTO native_tags (label, label_key) VALUES (?, ?)", (label, label)
            )
    finally:
        connection.close()


def test_a_run_takes_the_write_lock_at_its_first_write_not_its_first_read(
    engine: Engine, tmp_path: Path
) -> None:
    """A read-mostly run does not hold outside writers behind it."""

    tags, writes = TagStore(engine), WriteCoordinator()
    database = tmp_path / "library.db"
    seen: list[list[str]] = []

    def composite() -> None:
        seen.append([tag.label for tag in tags.list()])
        assert not holds_uncommitted(engine)
        # From another thread, so outside this run's scope: it must not wait.
        with ThreadPoolExecutor(1) as pool:
            pool.submit(_outside_insert, database, "outside").result()
        # Reads before the first write see what was committed since.
        seen.append([tag.label for tag in tags.list()])
        # The first write follows a commit it did not read under, without
        # SQLITE_BUSY_SNAPSHOT, and takes the lock from there on.
        tags.add("inside")
        assert holds_uncommitted(engine)
        with (
            pytest.raises(sqlite3.OperationalError, match="locked"),
            ThreadPoolExecutor(1) as pool,
        ):
            pool.submit(_outside_insert, database, "held").result()

    writes.run(composite)

    assert seen == [[], ["outside"]]
    assert _committed_labels(engine) == ["inside", "outside"]


def test_a_failed_first_write_leaves_the_run_able_to_write(engine: Engine) -> None:
    tags, writes = TagStore(engine), WriteCoordinator()
    tags.add("taken")

    def composite() -> None:
        with suppress(FileExistsError):
            tags.add("taken")  # refused before any write of this run
        tags.add("first")
        with suppress(FileExistsError):
            tags.add("first")  # refused after one: only its own statements undone
        tags.add("second")

    writes.run(composite)

    assert _committed_labels(engine) == ["first", "second", "taken"]


def _insert(session: Session, label: str) -> None:
    session.add(NativeTagRow(label=label, label_key=label))
    session.flush()


def test_a_first_write_that_looked_at_its_lock_then_failed_leaves_the_run_able_to_write(
    engine: Engine,
) -> None:
    """Review finding: a mark taken during the failed call outlived its rollback."""

    writes = WriteCoordinator()

    def composite() -> None:
        with suppress(Injected), store_session(engine) as session, session.begin():
            _insert(session, "undone")
            assert holds_uncommitted(engine)
            raise Injected
        assert not holds_uncommitted(engine)
        with store_session(engine) as session, session.begin():
            _insert(session, "kept")

    writes.run(composite)

    assert _committed_labels(engine) == ["kept"]


def test_a_first_write_closed_without_commit_is_undone(engine: Engine) -> None:
    """Review finding: as a SAVEPOINT session's would be, and outside a scope."""

    writes = WriteCoordinator()

    def composite() -> None:
        with store_session(engine) as session:
            _insert(session, "never committed")
        with store_session(engine) as session, session.begin():
            _insert(session, "committed")

    writes.run(composite)

    assert _committed_labels(engine) == ["committed"]


def test_a_loss_inside_the_first_writing_call_is_still_reported(engine: Engine) -> None:
    """Review finding: the write is marked at its statement, not at the next call."""

    writes = WriteCoordinator()

    def composite() -> None:
        with store_session(engine) as session, session.begin():
            _insert(session, "lost")
            driver = session.connection().connection.driver_connection
            assert driver is not None
            driver.rollback()  # as SQLite does on SQLITE_FULL, swallowed by the call
        with pytest.raises(LostTransactionError):
            store_session(engine)

    with pytest.raises(LostTransactionError):
        writes.run(composite)

    assert _committed_labels(engine) == []


@pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")
def test_a_store_call_nested_before_the_first_write_keeps_the_outer_call_atomic(
    engine: Engine,
) -> None:
    """Review follow-up: a nested call's close ended the outer call's transaction,
    so the outer call's failure no longer undid its own writes."""

    tags, writes = TagStore(engine), WriteCoordinator()

    def composite() -> None:
        with suppress(Injected), store_session(engine) as session, session.begin():
            assert session.scalars(select(NativeTagRow)).all() == []
            assert tags.list() == ()  # a nested store call before any write
            _insert(session, "undone")
            raise Injected
        with store_session(engine) as session, session.begin():
            _insert(session, "kept")

    writes.run(composite)

    assert _committed_labels(engine) == ["kept"]
