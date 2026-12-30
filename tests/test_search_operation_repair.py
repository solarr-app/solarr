"""A search operation and its job can never strand a reservation
or write a job the host cannot load back.

See docs/state-machines.md (Search operation) for the machine these guard.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from threading import Event
from time import monotonic, sleep
from typing import cast

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from solarr.acquisition.search_operations import SearchOperationCoordinator
from solarr.acquisition.service import AcquisitionService
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState, AutomaticResult
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.jobs import JobStore
from solarr.storage.search_operations import SearchOperationStore
from solarr.system.jobs import JobService, JobState

from .conftest import allow_writes, refuse_writes


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "library.db"
    migrate(path)
    return path


@pytest.fixture
def engine(database: Path) -> Iterator[Engine]:
    value = create_library_engine(database)
    try:
        yield value
    finally:
        value.dispose()


class _Grabs:
    """An acquisition service whose one search grabs once it is let go."""

    def __init__(self, error: Exception | None = None, *, stored: bool = True) -> None:
        self.error = error
        self.stored = stored
        self.entered = Event()
        self.release = Event()
        self.calls = 0

    def coordinate_automatic(self, _submit: object) -> None:
        pass

    def normalize_items(self, _target: LibraryTarget, items: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(sorted(set(items)))

    def run_automatic(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str,
        *,
        authorize_dispatch: Callable[[], None],
        operation_guard: Callable[[], float],
        retry_time: Callable[[], float],
        late_dispatch: Callable[[AcquisitionRecord, PurePosixPath | None], None],
        quiet: bool = False,
        candidates: object = None,
    ) -> AutomaticResult:
        del category, retry_time, late_dispatch, quiet, candidates
        self.calls += 1
        self.entered.set()
        assert self.release.wait(30)
        operation_guard()
        authorize_dispatch()
        if self.error is not None:
            raise self.error
        return AutomaticResult(
            AcquisitionRecord(
                str(self.calls) if self.stored else "",
                target,
                item_keys,
                AcquisitionState.GRABBED,
                "q",
                "started",
            )
        )


def _strand_a_dispatched_operation(
    database: Path, engine: Engine
) -> tuple[SearchOperationStore, str]:
    """Run one real search whose finishing write the database refuses.

    The host stops while the write still fails, so the retry gives up: the job
    ends failed through JobService, while the row itself was never written
    terminal.
    """

    store = SearchOperationStore(engine)
    jobs = JobService(JobStore(engine), WriteCoordinator())
    grabs = _Grabs()
    coordinator = SearchOperationCoordinator(store, jobs, cast(AcquisitionService, grabs))
    target = LibraryTarget("tv", "show")
    try:
        operation = coordinator.submit(target, ("e1",))
        assert grabs.entered.wait(30)
        # finish() deletes the reservations in its transaction; refusing that
        # delete rolls the whole finish back, as any write failure there would.
        refuse_writes(database, "search_reservations", "disk full", events=("DELETE",))
        grabs.release.set()
        jobs.shutdown()
        assert jobs.get(operation.job_id).state is JobState.FAILED
    finally:
        grabs.release.set()
        jobs.shutdown()
        coordinator.shutdown()
    allow_writes(database, "search_reservations")
    stranded = store.get(operation.id)
    # The precondition this file is about: a terminal job over a live phase.
    assert stranded.phase == "dispatching"
    return store, operation.id


def test_a_new_search_is_not_joined_to_an_operation_whose_job_already_ended(
    database: Path, engine: Engine
) -> None:
    store, stranded = _strand_a_dispatched_operation(database, engine)
    target = LibraryTarget("tv", "show")

    retry, created = store.reserve(
        target, ("e1",), "", deadline=datetime.now(UTC) + timedelta(minutes=5)
    )

    assert created, "the retry joined an operation whose job had already failed"
    assert retry.id != stranded
    old = store.get(stranded)
    # A dispatch had begun, so whether a download started is unknown.
    assert old.phase == "uncertain"
    assert old.state is JobState.FAILED


def test_the_deadline_releases_an_operation_whose_job_already_ended(
    database: Path, engine: Engine
) -> None:
    store, stranded = _strand_a_dispatched_operation(database, engine)
    deadline = store.get(stranded).deadline

    assert store.expire(deadline + timedelta(seconds=1)) == (stranded,)

    assert store.get(stranded).phase == "uncertain"
    _retry, created = store.reserve(
        LibraryTarget("tv", "show"), ("e1",), "", deadline=datetime.now(UTC) + timedelta(minutes=5)
    )
    assert created


def test_an_active_operation_is_still_joined(engine: Engine) -> None:
    """Positive control: only an operation whose job ended is reclaimed."""

    store = SearchOperationStore(engine)
    target = LibraryTarget("tv", "show")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    first, _ = store.reserve(target, ("e1",), "", deadline=deadline)

    joined, created = store.reserve(target, ("e1",), "", deadline=deadline)

    assert not created
    assert joined.id == first.id
    assert store.get(first.id).phase == "queued"


def test_expiry_racing_a_worker_start_never_ends_a_job_before_it_started(engine: Engine) -> None:
    """The watchdog takes its clock before waiting for the write; a worker can
    start the job in between. The stored job must still load."""

    store = SearchOperationStore(engine)
    jobs = JobStore(engine)
    target = LibraryTarget("tv", "show")
    watchdog_now = datetime.now(UTC)
    past = watchdog_now - timedelta(minutes=1)
    operation, _ = store.reserve(target, ("e1",), "", deadline=past)
    queued = jobs.get(operation.job_id)
    started = watchdog_now + timedelta(seconds=2)
    assert jobs.compare_and_set(
        replace(queued, state=JobState.RUNNING, started=started), JobState.QUEUED
    )

    assert store.expire(watchdog_now) == (operation.id,)

    # The stored row itself, not the clamped value a load would give.
    with Session(engine) as session:
        state, stored_started, stored_ended = session.execute(
            text("SELECT state, started, ended FROM jobs WHERE id = :id"),
            {"id": operation.job_id},
        ).one()
    assert state == JobState.FAILED.value
    assert stored_ended >= stored_started


def test_a_stored_job_that_ended_before_it_started_does_not_stop_the_host(
    engine: Engine,
) -> None:
    """A row written by an earlier version, or under a clock step, still loads."""

    now = datetime.now(UTC).replace(tzinfo=None)
    with Session(engine) as session, session.begin():
        session.execute(
            text(
                "INSERT INTO jobs (kind, request_json, state, created, started, ended,"
                " message, result_json) VALUES ('x', '{}', 'failed', :c, :s, :e, '', '{}')"
            ),
            {
                "c": str(now),
                "s": str(now + timedelta(seconds=5)),
                "e": str(now + timedelta(seconds=1)),
            },
        )

    service = JobService(JobStore(engine), WriteCoordinator())
    try:
        (job,) = service.list()
    finally:
        service.shutdown()
    assert job.started is not None and job.ended is not None
    assert job.ended >= job.started


def test_a_restart_behind_a_stored_start_time_still_interrupts_the_job(engine: Engine) -> None:
    """A clock behind the last run's (an RTC-less box before NTP, a restored
    VM) must not stop the host when it ends the jobs that run left behind."""

    ahead = (datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None)
    with Session(engine) as session, session.begin():
        session.execute(
            text(
                "INSERT INTO jobs (kind, request_json, state, created, started, ended,"
                " message, result_json) VALUES ('x', '{}', 'running', :c, :s, NULL, '', '{}')"
            ),
            {"c": str(ahead), "s": str(ahead + timedelta(seconds=5))},
        )

    service = JobService(JobStore(engine), WriteCoordinator())
    try:
        (job,) = service.list()
    finally:
        service.shutdown()
    assert job.state is JobState.FAILED
    assert job.started is not None and job.ended is not None
    assert job.ended >= job.started


@pytest.mark.parametrize(
    ("refused", "left"),
    [("NEW.state != 'running'", JobState.RUNNING), ("NEW.state = 'running'", JobState.QUEUED)],
    ids=["end", "start"],
)
def test_a_job_whose_progress_cannot_be_written_says_so(
    database: Path,
    engine: Engine,
    caplog: pytest.LogCaptureFixture,
    refused: str,
    left: JobState,
) -> None:
    """Stopped while the write still fails, the job stays where it was until the
    next start interrupts it, and the log says so."""

    refuse_writes(database, "jobs", "disk full", when=refused, events=("UPDATE",))
    service = JobService(JobStore(engine), WriteCoordinator())
    try:
        job = service.submit("probe", {}, lambda: {"ok": True})
        assert job.id is not None
        deadline = datetime.now(UTC) + timedelta(seconds=5)
        while datetime.now(UTC) < deadline and "could not record" not in caplog.text:
            service.poll(job.id, timeout=0.05)
    finally:
        service.shutdown()

    assert service.get(job.id).state is left
    assert f"job {job.id} could not record its progress" in caplog.text


def _wait_for(reached: Callable[[], bool]) -> None:
    deadline = monotonic() + 30
    while not reached():
        assert monotonic() < deadline, "timed out"
        sleep(0.01)


@pytest.mark.parametrize(
    ("error", "outcome"),
    [(None, "started"), (RuntimeError("client refused it"), "failed")],
    ids=["finish", "fail"],
)
def test_a_search_outcome_the_database_refuses_is_recorded_once_it_can_be(
    database: Path,
    engine: Engine,
    caplog: pytest.LogCaptureFixture,
    error: Exception | None,
    outcome: str,
) -> None:
    """The row read ``pending`` until a restart recovered it."""

    store = SearchOperationStore(engine)
    grabs = _Grabs(error, stored=False)
    with (
        JobService(JobStore(engine), WriteCoordinator()) as jobs,
        SearchOperationCoordinator(store, jobs, cast(AcquisitionService, grabs)) as coordinator,
    ):
        operation = coordinator.submit(LibraryTarget("tv", "show"), ("e1",))
        assert grabs.entered.wait(30)
        refuse_writes(database, "search_reservations", "disk full", events=("DELETE",))
        grabs.release.set()
        _wait_for(lambda: "could not record its progress; retrying" in caplog.text)
        # Still running to a reader, not ended without an outcome.
        held = store.get(operation.id)
        assert (held.state, held.outcome) == (JobState.RUNNING, "pending")

        allow_writes(database, "search_reservations")
        jobs.poll(operation.job_id, timeout=10)
        ended = store.get(operation.id)

    assert ended.outcome == outcome
    assert ended.state is (JobState.COMPLETED if error is None else JobState.FAILED)
    assert ended.message == ("started" if error is None else "client refused it")


def test_the_watchdog_outlives_a_write_the_database_refuses(
    database: Path, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    """One failed expiry ended the thread, and with it every deadline."""

    store = SearchOperationStore(engine)
    target = LibraryTarget("tv", "show")
    refuse_writes(database, "search_reservations", "disk full", events=("DELETE",))
    overdue, _ = store.reserve(target, ("e1",), "", deadline=datetime.now(UTC))
    with (
        JobService(JobStore(engine), WriteCoordinator()) as jobs,
        SearchOperationCoordinator(
            store, jobs, cast(AcquisitionService, _Grabs()), watch_retry=0.02
        ),
    ):
        _wait_for(lambda: "search deadlines could not be checked" in caplog.text)
        allow_writes(database, "search_reservations")
        _wait_for(lambda: store.get(overdue.id).outcome != "pending")

    assert store.get(overdue.id).outcome == "timeout"


@pytest.mark.parametrize(
    "refused", ["NEW.state != 'running'", "NEW.state = 'running'"], ids=["end", "start"]
)
def test_a_job_records_its_progress_once_the_database_accepts_it(
    database: Path, engine: Engine, caplog: pytest.LogCaptureFixture, refused: str
) -> None:
    refuse_writes(database, "jobs", "disk full", when=refused, events=("UPDATE",))
    ran: list[bool] = []

    def operation() -> dict[str, object]:
        ran.append(True)
        return {"ok": True}

    with JobService(JobStore(engine), WriteCoordinator()) as service:
        job = service.submit("probe", {}, operation)
        assert job.id is not None
        _wait_for(lambda: "could not record its progress; retrying" in caplog.text)
        allow_writes(database, "jobs")
        ended = service.poll(job.id, timeout=10)

    assert (ended.state, ended.result) == (JobState.COMPLETED, {"ok": True})
    assert ran == [True]
