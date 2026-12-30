from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread, current_thread
from typing import cast, get_args

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from solarr.acquisition.search_operations import (
    SearchBusyError,
    SearchOperation,
    SearchOperationCoordinator,
    SearchOperationPersistence,
    SearchOutcome,
    SearchPhase,
)
from solarr.acquisition.service import AcquisitionService
from solarr.api.acquisitions.models import SearchOperationResponse
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.jobs import JobStore
from solarr.storage.search_operations import SearchOperationStore
from solarr.system.jobs import JobService, JobState

from .conftest import refuse_writes


def _store(tmp_path: Path) -> SearchOperationStore:
    database = tmp_path / "library.db"
    migrate(database)
    return SearchOperationStore(create_library_engine(database))


def test_exact_scope_joins_and_partial_overlap_reserves_nothing(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("tv", "show")
    deadline = datetime.now(UTC) + timedelta(minutes=5)

    first, created = store.reserve(target, ("a", "b"), "tv", deadline=deadline)
    joined, joined_created = store.reserve(target, ("a", "b"), "tv", deadline=deadline)

    assert created is True
    assert joined_created is False
    assert joined.id == first.id
    with pytest.raises(SearchBusyError) as busy:
        store.reserve(target, ("b", "c"), "tv", deadline=deadline)
    assert busy.value.operation_ids == (first.id,)

    # The rejected request did not retain its disjoint item.
    disjoint, disjoint_created = store.reserve(target, ("c",), "tv", deadline=deadline)
    assert disjoint_created is True
    assert disjoint.id != first.id


def test_cancel_releases_only_its_reservations_and_is_idempotent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("tv", "show")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(target, ("a", "b"), "", deadline=deadline)

    cancelled, finishing = store.cancel(operation.id)
    repeated, repeated_finishing = store.cancel(operation.id)

    assert cancelled.state is JobState.CANCELLED
    assert cancelled.outcome == "cancelled"
    assert finishing is False
    assert repeated.state is JobState.CANCELLED
    assert repeated_finishing is False
    retry, created = store.reserve(target, ("a", "b"), "", deadline=deadline)
    assert created is True
    assert retry.id != operation.id


def test_dispatch_and_cancel_have_one_durable_winner(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("movie", "arrival")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(target, ("default",), "", deadline=deadline)

    from sqlalchemy import text
    from sqlalchemy.orm import Session

    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": operation.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(operation.id, operation.generation, deadline)
    assert store.begin_dispatch(operation.id, operation.generation)

    first, first_finishing = store.cancel(operation.id)
    repeated, repeated_finishing = store.cancel(operation.id)

    assert first.phase == repeated.phase == "finishing"
    assert first_finishing is repeated_finishing is True
    joined, created = store.reserve(target, ("default",), "", deadline=deadline)
    assert created is False
    assert joined.id == operation.id


def test_dispatch_winner_cannot_be_overwritten_by_a_stale_cancel_read(tmp_path: Path) -> None:
    store = _store(tmp_path)
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(
        LibraryTarget("movie", "arrival"), ("default",), "", deadline=deadline
    )
    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": operation.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(operation.id, operation.generation, deadline)

    cancel_read = Event()
    resume_cancel = Event()
    result: list[object] = []

    def pause_cancel(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _many: object,
    ) -> None:
        # Paused after cancel's read, before its guarded UPDATE.
        if current_thread().name == "cancel-race" and " JOIN jobs " in statement:
            cancel_read.set()
            assert resume_cancel.wait(30)

    event.listen(store._engine, "after_cursor_execute", pause_cancel)

    def cancel() -> None:
        result.append(store.cancel(operation.id))

    worker = Thread(target=cancel, name="cancel-race")
    worker.start()
    assert cancel_read.wait(30)
    assert store.begin_dispatch(operation.id, operation.generation)
    resume_cancel.set()
    worker.join(30)

    assert not worker.is_alive()
    assert len(result) == 1
    persisted = store.get(operation.id)
    assert persisted.state is JobState.RUNNING
    assert persisted.phase == "finishing"
    assert persisted.cancel_requested is True


@pytest.mark.parametrize("read", ["get", "list_target"])
def test_polled_reads_never_mix_the_operation_with_a_later_job_commit(
    tmp_path: Path, read: str
) -> None:
    """A finish committed mid-read must not yield a completed job over a searching row.

    Reads carry no transaction, so each statement sees the latest commit. The
    finish is committed right after the read's first statement; a read that
    fetched the job row separately reported ``completed`` with phase
    ``searching`` and no acquisition, which pollers took as terminal. The
    mid-read commit relies on WAL (enabled by the engine), which lets a writer
    commit while the reader's statement is open.
    """

    store = _store(tmp_path)
    target = LibraryTarget("movie", "arrival")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(target, ("default",), "", deadline=deadline)
    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": operation.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(operation.id, operation.generation, deadline)

    armed = [True]
    finished: list[bool] = []

    def finish_after_first_read(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _many: object,
    ) -> None:
        if armed[0] and statement.startswith("SELECT"):
            armed[0] = False
            finished.append(
                store.finish(
                    operation.id, operation.generation, "17", SearchOutcome.NO_RESULT, False
                )
            )

    engine = store._engine
    event.listen(engine, "after_cursor_execute", finish_after_first_read)
    try:
        if read == "get":
            observed = store.get(operation.id)
        else:
            (observed,) = store.list_target(target)
    finally:
        event.remove(engine, "after_cursor_execute", finish_after_first_read)

    assert finished == [True]
    assert (observed.state, observed.phase, observed.outcome, observed.acquisition_id) == (
        JobState.RUNNING,
        "searching",
        "pending",
        None,
    )
    settled = store.get(operation.id)
    assert (settled.state, settled.phase, settled.acquisition_id) == (
        JobState.COMPLETED,
        "finished",
        "17",
    )


def test_cancel_never_reports_a_later_finish_over_the_row_it_read(tmp_path: Path) -> None:
    """A finish committed during cancel's read must not yield a mixed value.

    cancel read the row and then its job in a second statement, outside any
    transaction. A finish landing between them made it return a completed job
    over a searching row with no acquisition. It now reads both in one
    statement; its guarded UPDATE then loses to the finish and it reports the
    finished operation.
    """

    store = _store(tmp_path)
    target = LibraryTarget("movie", "arrival")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(target, ("default",), "", deadline=deadline)
    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": operation.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(operation.id, operation.generation, deadline)

    armed = [True]

    def finish_after_first_read(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _many: object,
    ) -> None:
        if armed[0] and statement.startswith("SELECT"):
            armed[0] = False
            assert store.finish(
                operation.id, operation.generation, "17", SearchOutcome.NO_RESULT, False
            )

    engine = store._engine
    event.listen(engine, "after_cursor_execute", finish_after_first_read)
    try:
        observed, finishing = store.cancel(operation.id)
    finally:
        event.remove(engine, "after_cursor_execute", finish_after_first_read)

    assert armed == [False]
    assert finishing is False
    assert (observed.state, observed.phase, observed.acquisition_id) == (
        JobState.COMPLETED,
        "finished",
        "17",
    )
    assert observed == store.get(operation.id)


def test_target_listing_keeps_every_active_operation_and_limits_history(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("tv", "show")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    oldest_active, _ = store.reserve(target, ("a",), "", deadline=deadline)
    old_done, _ = store.reserve(target, ("b",), "", deadline=deadline)
    newest_done, _ = store.reserve(target, ("c",), "", deadline=deadline)
    newest_active, _ = store.reserve(target, ("d",), "", deadline=deadline)
    store.reserve(LibraryTarget("tv", "other"), ("a",), "", deadline=deadline)
    store.cancel(old_done.id)
    store.cancel(newest_done.id)

    listed = store.list_target(target, limit=1)
    everything = store.list_target(target, limit=10)

    assert [operation.id for operation in listed] == [
        newest_active.id,
        oldest_active.id,
        newest_done.id,
    ]
    assert [operation.id for operation in everything] == [
        newest_active.id,
        oldest_active.id,
        newest_done.id,
        old_done.id,
    ]
    assert store.list_target(LibraryTarget("tv", "none")) == ()


def test_terminal_result_job_and_guard_commit_together(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("movie", "arrival")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(target, ("default",), "", deadline=deadline)
    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": operation.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(operation.id, operation.generation, deadline)

    assert store.finish(
        operation.id,
        operation.generation,
        "17",
        SearchOutcome.NO_RESULT,
        False,
        "no indexer returned candidates",
    )

    finished = store.get(operation.id)
    assert finished.state is JobState.COMPLETED
    assert finished.outcome == "no_result"
    assert finished.acquisition_id == "17"
    assert finished.message == "no indexer returned candidates"
    retry, created = store.reserve(target, ("default",), "", deadline=deadline)
    assert created is True
    assert retry.id != operation.id


def test_operation_reference_cannot_be_rebound_by_acquisition_id_reuse(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    operations = SearchOperationStore(engine)
    acquisitions = AcquisitionStore(engine)
    target = LibraryTarget("movie", "arrival")
    first = acquisitions.add(
        AcquisitionRecord(
            "",
            target,
            ("default",),
            AcquisitionState.FAILED,
            "Arrival",
            "no result",
        ),
        None,
    )
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = operations.reserve(target, ("default",), "", deadline=deadline)
    with Session(engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": operation.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert operations.begin_running(operation.id, operation.generation, deadline)
    assert operations.finish(
        operation.id, operation.generation, first.id, SearchOutcome.NO_RESULT, False
    )
    acquisitions.remove(first.id)

    replacement = acquisitions.add(
        AcquisitionRecord(
            "",
            target,
            ("default",),
            AcquisitionState.FAILED,
            "Arrival",
            "later attempt",
        ),
        None,
    )

    assert replacement.id != first.id
    assert operations.get(operation.id).acquisition_id == first.id
    with pytest.raises(LookupError):
        acquisitions.get(first.id)


def test_known_dispatch_failure_after_cancel_is_not_claimed_as_started(tmp_path: Path) -> None:
    store = _store(tmp_path)
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(
        LibraryTarget("movie", "arrival"), ("default",), "", deadline=deadline
    )
    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": operation.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(operation.id, operation.generation, deadline)
    assert store.begin_dispatch(operation.id, operation.generation)
    _, finishing = store.cancel(operation.id)
    assert finishing is True

    store.fail(operation.id, operation.generation, "client rejected request")

    failed = store.get(operation.id)
    assert failed.state is JobState.FAILED
    assert failed.outcome == "failed"
    assert failed.phase == "failed"


def test_operation_failure_releases_the_guard(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("movie", "arrival")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = store.reserve(target, ("default",), "", deadline=deadline)

    store.fail(operation.id, operation.generation, "provider exploded")

    failed = store.get(operation.id)
    assert failed.state is JobState.FAILED
    assert failed.message == "provider exploded"
    retry, created = store.reserve(target, ("default",), "", deadline=deadline)
    assert created is True
    assert retry.id != operation.id


def test_restart_distinguishes_pre_dispatch_from_uncertain_dispatch(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("movie", "arrival")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    queued, _ = store.reserve(target, ("default",), "", deadline=deadline)
    dispatched, _ = store.reserve(
        LibraryTarget("movie", "blade-runner"), ("default",), "", deadline=deadline
    )

    # Emulate the durable phase reached by a running worker before the client call.
    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": dispatched.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(dispatched.id, dispatched.generation, deadline)
    assert store.begin_dispatch(dispatched.id, dispatched.generation)

    store.recover()

    assert store.get(queued.id).outcome == "interrupted"
    uncertain = store.get(dispatched.id)
    assert uncertain.outcome == "uncertain"
    assert "status unknown" in uncertain.message


def test_restart_frees_searches_whose_jobs_already_ended(tmp_path: Path) -> None:
    # The job service ends every unfinished job when it is built; a
    # recovery run after it, or a search whose job ended while its phase did
    # not, must still end the search and free its items.
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = SearchOperationStore(engine)
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    queued, _ = store.reserve(
        LibraryTarget("movie", "arrival"), ("default",), "", deadline=deadline
    )
    dispatched, _ = store.reserve(
        LibraryTarget("movie", "blade-runner"), ("default",), "", deadline=deadline
    )
    with Session(engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now WHERE id=:id"),
            {"id": dispatched.job_id, "now": datetime.now(UTC).replace(tzinfo=None)},
        )
    assert store.begin_running(dispatched.id, dispatched.generation, deadline)
    assert store.begin_dispatch(dispatched.id, dispatched.generation)

    JobService(JobStore(engine), WriteCoordinator()).shutdown()
    assert store.get(queued.id).state is JobState.FAILED
    store.recover()

    assert (store.get(queued.id).phase, store.get(queued.id).outcome) == (
        SearchPhase.INTERRUPTED,
        SearchOutcome.INTERRUPTED,
    )
    assert (store.get(dispatched.id).phase, store.get(dispatched.id).outcome) == (
        SearchPhase.UNCERTAIN,
        SearchOutcome.UNCERTAIN,
    )
    # A job ends once: the job service's ending stands.
    assert store.get(dispatched.id).message == "interrupted by host restart"
    for operation in (queued, dispatched):
        retry, created = store.reserve(operation.target, ("default",), "", deadline=deadline)
        assert created is True
        assert retry.id != operation.id


def test_only_a_dispatched_search_ends_uncertain(tmp_path: Path) -> None:
    # "uncertain" means the client may have started the download, so a
    # search that never reached dispatch fails plainly whatever its caller says.
    store = _store(tmp_path)
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    searching, _ = store.reserve(
        LibraryTarget("movie", "arrival"), ("default",), "", deadline=deadline
    )
    dispatched, _ = store.reserve(
        LibraryTarget("movie", "blade-runner"), ("default",), "", deadline=deadline
    )
    # Private engine and raw SQL stand in for the job service starting both
    # jobs, the one step this store does not own (as the tests above do).
    with Session(store._engine) as session, session.begin():
        session.execute(
            text("UPDATE jobs SET state='running', started=:now"),
            {"now": datetime.now(UTC).replace(tzinfo=None)},
        )
    for operation in (searching, dispatched):
        assert store.begin_running(operation.id, operation.generation, deadline)
    assert store.begin_dispatch(dispatched.id, dispatched.generation)

    for operation in (searching, dispatched):
        store.fail(operation.id, operation.generation, "status unknown", uncertain=True)

    assert (store.get(searching.id).phase, store.get(searching.id).outcome) == (
        SearchPhase.FAILED,
        SearchOutcome.FAILED,
    )
    assert (store.get(dispatched.id).phase, store.get(dispatched.id).outcome) == (
        SearchPhase.UNCERTAIN,
        SearchOutcome.UNCERTAIN,
    )


def test_the_wire_states_every_search_phase_and_outcome() -> None:
    # The wire models import nothing from the domain, so the literals restate
    # the enums; a value added to one and not the other fails here.
    fields = SearchOperationResponse.model_fields

    assert set(get_args(fields["phase"].annotation)) == {phase.value for phase in SearchPhase}
    assert set(get_args(fields["outcome"].annotation)) == {
        outcome.value for outcome in SearchOutcome
    }


def test_shutdown_fences_late_adapter_callbacks_before_storage_closes() -> None:
    class Store:
        def __init__(self) -> None:
            self.late: list[tuple[str, str]] = []

        def next_deadline(self) -> datetime | None:
            return None

        def expire(self, _now: datetime) -> tuple[str, ...]:
            return ()

        def record_late(self, operation_id: str, acquisition_id: str) -> None:
            self.late.append((operation_id, acquisition_id))

    class Acquisitions:
        def __init__(self) -> None:
            self.committed = 0

        def coordinate_automatic(self, _submit: object) -> None:
            pass

        def commit_late(self, record: AcquisitionRecord, _layout: object) -> AcquisitionRecord:
            self.committed += 1
            return record

    store = Store()
    acquisitions = Acquisitions()
    coordinator = SearchOperationCoordinator(
        cast(SearchOperationPersistence, store),
        cast(JobService, object()),
        cast(AcquisitionService, acquisitions),
    )
    record = AcquisitionRecord(
        "17",
        LibraryTarget("movie", "arrival"),
        ("default",),
        AcquisitionState.GRABBED,
        "Arrival",
        "late",
    )
    coordinator.revoke_late_callbacks()

    coordinator._commit_late("operation", record, None)
    coordinator.shutdown()

    assert acquisitions.committed == 0
    assert store.late == []


def test_a_lost_reservation_race_joins_the_winner(tmp_path: Path) -> None:
    store = _store(tmp_path)
    target = LibraryTarget("movie", "arrival")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    caller = current_thread()
    won: list[tuple[SearchOperation, bool]] = []
    competed: list[bool] = []

    def compete(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _many: object,
    ) -> None:
        # After the caller found nothing reserved, another reservation commits.
        if current_thread() is caller and "FROM search_reservations" in statement and not competed:
            competed.append(True)
            worker = Thread(
                target=lambda: won.append(
                    store.reserve(target, ("default",), "", deadline=deadline)
                )
            )
            worker.start()
            # No deadline: WAL lets the worker commit past the caller's read, and a
            # loaded machine must not turn a slow worker into a different outcome.
            worker.join()

    event.listen(store._engine, "after_cursor_execute", compete)
    joined, created = store.reserve(target, ("default",), "", deadline=deadline)

    [(winner, winner_created)] = won
    assert winner_created is True
    assert (joined.id, created) == (winner.id, False)


def test_a_refused_reservation_that_is_not_a_race_reaches_the_caller(tmp_path: Path) -> None:
    store = _store(tmp_path)
    refuse_writes(tmp_path / "library.db", "search_operations", "database write failed")
    attempts: list[str] = []

    def count(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _many: object,
    ) -> None:
        if statement.startswith("INSERT INTO search_operations"):
            attempts.append(statement)

    event.listen(store._engine, "before_cursor_execute", count)
    try:
        store.reserve(
            LibraryTarget("movie", "arrival"),
            ("default",),
            "",
            deadline=datetime.now(UTC) + timedelta(minutes=5),
        )
    except Exception as error:  # noqa: BLE001 -- an unbounded retry's chain must not reach pytest
        failure: Exception = error
    else:
        pytest.fail("a refused reservation was reported as reserved")
    # A retry with no bound ends in a RecursionError thousands of causes deep, which
    # pytest would spend minutes rendering; its name alone is the evidence.
    assert isinstance(failure, IntegrityError), type(failure).__name__
    assert "database write failed" in str(failure.orig)
    assert len(attempts) == 3
