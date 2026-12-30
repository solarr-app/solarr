"""Independent concurrency and deadline proofs for durable search recovery."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from threading import Barrier, Event
from typing import cast, override

import pytest
from sqlalchemy import Engine

from solarr.acquisition.search_operations import (
    SearchOperationCoordinator,
    SearchOutcome,
    SearchTerminalError,
)
from solarr.acquisition.service import AcquisitionService
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState, AutomaticResult
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.jobs import JobStore
from solarr.storage.search_operations import SearchOperationStore
from solarr.system.jobs import JobService, JobState


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    database = tmp_path / "recovery.db"
    migrate(database)
    value = create_library_engine(database)
    try:
        yield value
    finally:
        value.dispose()


def test_simultaneous_identical_reservations_create_exactly_one_operation(engine: Engine) -> None:
    store = SearchOperationStore(engine)
    barrier = Barrier(12)
    deadline = datetime.now(UTC) + timedelta(minutes=5)

    def reserve(_index: int) -> tuple[str, bool]:
        barrier.wait(timeout=3)
        operation, created = store.reserve(
            LibraryTarget("tv", "show"), ("a", "b"), "", deadline=deadline
        )
        return operation.id, created

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = tuple(pool.map(reserve, range(12)))

    assert len({identifier for identifier, _created in results}) == 1
    assert sum(created for _identifier, created in results) == 1


@pytest.mark.parametrize("phase", ("queued", "searching", "dispatching", "finishing"))
def test_expiry_fences_old_work_without_releasing_a_new_retry(engine: Engine, phase: str) -> None:
    store = SearchOperationStore(engine)
    jobs = JobStore(engine)
    target = LibraryTarget("tv", "show")
    deadline = datetime.now(UTC) + timedelta(seconds=1)
    operation, _ = store.reserve(target, ("a",), "", deadline=deadline)
    if phase != "queued":
        job = jobs.get(operation.job_id)
        assert (
            jobs.compare_and_set(
                replace(job, state=JobState.RUNNING, started=datetime.now(UTC)), JobState.QUEUED
            )
            is not None
        )
        assert store.begin_running(operation.id, operation.generation, deadline)
    if phase in {"dispatching", "finishing"}:
        assert store.begin_dispatch(operation.id, operation.generation)
    if phase == "finishing":
        _cancelled, finishing = store.cancel(operation.id)
        assert finishing

    assert store.expire(deadline + timedelta(seconds=1)) == (operation.id,)
    expired = store.get(operation.id)
    assert expired.state is JobState.FAILED
    assert expired.outcome == "timeout"
    assert expired.phase == ("uncertain" if phase in {"dispatching", "finishing"} else "timed_out")
    retry, created = store.reserve(target, ("a",), "", deadline=deadline + timedelta(minutes=5))
    assert created
    assert not store.begin_dispatch(operation.id, operation.generation)
    store.fail(operation.id, operation.generation, "stale failure")
    if phase in {"dispatching", "finishing"}:
        assert not store.finish(
            operation.id, operation.generation, "17", SearchOutcome.STARTED, False
        )
        assert store.get(operation.id).late_acquisition_id == "17"
    cancelled_again, finishing = store.cancel(operation.id)
    assert cancelled_again.state is JobState.FAILED
    assert cancelled_again.outcome == "timeout"
    assert not finishing
    joined, created = store.reserve(target, ("a",), "", deadline=deadline + timedelta(minutes=5))
    assert not created
    assert joined.id == retry.id
    assert store.expire(deadline + timedelta(seconds=2)) == ()


class _ControlledAcquisitions:
    def __init__(self) -> None:
        self.entered: dict[str, Event] = {key: Event() for key in ("a", "b")}
        self.release: Event = Event()
        self.dispatched: list[str] = []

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
        item = item_keys[0]
        self.entered[item].set()
        assert self.release.wait(30)
        operation_guard()
        authorize_dispatch()
        self.dispatched.append(item)
        return AutomaticResult(
            AcquisitionRecord(
                "1" if item == "a" else "2",
                target,
                item_keys,
                AcquisitionState.GRABBED,
                item,
                "started",
            )
        )


def test_disjoint_series_items_run_while_cancelled_work_cannot_dispatch(engine: Engine) -> None:
    store = SearchOperationStore(engine)
    jobs = JobService(JobStore(engine), WriteCoordinator())
    acquisitions = _ControlledAcquisitions()
    coordinator = SearchOperationCoordinator(store, jobs, cast(AcquisitionService, acquisitions))
    target = LibraryTarget("tv", "show")
    try:
        first = coordinator.submit(target, ("a",))
        assert acquisitions.entered["a"].wait(2)
        joined = coordinator.submit(target, ("a",))
        assert joined.id == first.id
        second = coordinator.submit(target, ("b",))
        assert acquisitions.entered["b"].wait(2)
        cancelled, finishing = coordinator.cancel(first.id)
        assert cancelled.state is JobState.CANCELLED
        assert not finishing
        acquisitions.release.set()
        assert jobs.poll(second.job_id, timeout=2).state is JobState.COMPLETED
    finally:
        acquisitions.release.set()
        jobs.shutdown()
        coordinator.shutdown()

    assert acquisitions.dispatched == ["b"]
    assert store.get(first.id).state is JobState.CANCELLED
    assert store.get(second.id).outcome == "started"


@pytest.mark.parametrize("outcome", ["cancelled", "timeout"])
def test_a_waiting_caller_learns_a_search_ended_without_an_acquisition(
    engine: Engine, outcome: str
) -> None:
    """Routes turn this typed error into their 409 and 504 answers."""

    store = SearchOperationStore(engine)
    jobs = JobService(JobStore(engine), WriteCoordinator())
    acquisitions = _ControlledAcquisitions()
    coordinator = SearchOperationCoordinator(store, jobs, cast(AcquisitionService, acquisitions))
    target = LibraryTarget("tv", "show")
    try:
        with ThreadPoolExecutor(1) as pool:
            waiting = pool.submit(coordinator.submit_and_wait, target, ("a",))
            assert acquisitions.entered["a"].wait(2)
            operation = coordinator.list_active()[0]
            if outcome == "cancelled":
                coordinator.cancel(operation.id)
            else:
                assert store.expire(operation.deadline + timedelta(seconds=1)) == (operation.id,)
            acquisitions.release.set()
            with pytest.raises(SearchTerminalError) as ended:
                waiting.result(timeout=5)
    finally:
        acquisitions.release.set()
        jobs.shutdown()
        coordinator.shutdown()

    assert ended.value.operation.id == operation.id
    assert ended.value.operation.outcome == outcome
    assert acquisitions.dispatched == []


def test_watchdog_sleeps_idle_then_expires_blocked_search(engine: Engine) -> None:
    expired = Event()

    class ObservedStore(SearchOperationStore):
        @override
        def expire(self, now: datetime) -> tuple[str, ...]:
            ended = super().expire(now)
            expired.set()
            return ended

    store = ObservedStore(engine)
    jobs = JobService(JobStore(engine), WriteCoordinator())
    acquisitions = _ControlledAcquisitions()
    coordinator = SearchOperationCoordinator(
        store, jobs, cast(AcquisitionService, acquisitions), deadline=timedelta(milliseconds=350)
    )
    try:
        assert not expired.wait(0.3)
        operation = coordinator.submit(LibraryTarget("tv", "show"), ("a",))
        assert acquisitions.entered["a"].wait(2)
        assert jobs.poll(operation.job_id, timeout=2).state is JobState.FAILED
        ended = store.get(operation.id)
        assert ended.phase == "timed_out"
        assert datetime.now(UTC) >= ended.deadline
        assert store.next_deadline() is None
    finally:
        acquisitions.release.set()
        jobs.shutdown()
        coordinator.shutdown()
