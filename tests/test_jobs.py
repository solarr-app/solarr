from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from multiprocessing import active_children
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep

import pytest

from solarr.host import WriteCoordinator
from solarr.plugins.adapter_deadlines import call_with_timeout
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.jobs import JobStore
from solarr.system.jobs import Job, JobService, JobState


def _store(tmp_path: Path) -> JobStore:
    database = tmp_path / "library.db"
    migrate(database)
    return JobStore(create_library_engine(database))


def test_a_poll_returns_as_the_job_ends_not_at_its_next_interval(tmp_path: Path) -> None:
    """An RSS pass waits on a judgement job per wanted item set; a poll that
    slept out its interval charged each one up to that interval."""

    store = _store(tmp_path)
    entered = Event()
    release = Event()

    def operation() -> dict[str, object]:
        entered.set()
        assert release.wait(10)
        return {}

    service = JobService(store, WriteCoordinator())
    try:
        submitted = service.submit("library.refresh", {}, operation)
        assert entered.wait(30)
        returned: list[float] = []

        def poll() -> None:
            service.poll(submitted.id or "", timeout=30, interval=10)
            returned.append(monotonic())

        poller = Thread(target=poll)
        poller.start()
        # The poller has read the running job and is waiting out its interval.
        sleep(0.2)
        released = monotonic()
        release.set()
        poller.join(15)

        assert returned and returned[0] - released < 2
        assert service.get(submitted.id or "").state is JobState.COMPLETED
    finally:
        release.set()
        service.shutdown()


def test_job_store_round_trips_json_and_integer_or_string_ids(tmp_path: Path) -> None:
    store = _store(tmp_path)
    created = datetime.now(UTC)
    stored = store.add(
        Job(
            None,
            "library.refresh",
            {"target": {"owner": "movie", "key": "arrival"}, "items": [1, True]},
            JobState.QUEUED,
            created,
        )
    )

    assert isinstance(stored.id, int)
    assert store.get(str(stored.id)) == stored
    assert store.list() == (stored,)
    assert stored.created.tzinfo is UTC
    with pytest.raises(FrozenInstanceError):
        stored.state = JobState.RUNNING  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal


def test_service_commits_queued_then_records_running_and_completed(tmp_path: Path) -> None:
    store = _store(tmp_path)
    entered = Event()
    release = Event()

    def operation() -> dict[str, object]:
        entered.set()
        assert release.wait(30)
        return {"updated": 3, "nested": {"ok": True}}

    service = JobService(store, WriteCoordinator())
    try:
        submitted = service.submit("library.refresh", {"target": "movie/arrival"}, operation)
        assert submitted.state is JobState.QUEUED
        assert submitted.started is None
        assert submitted.ended is None
        assert entered.wait(30)

        running = service.get(str(submitted.id))
        assert running.state is JobState.RUNNING
        assert running.started is not None
        assert running.ended is None

        release.set()
        completed = service.poll(submitted.id or "", timeout=2)
        assert completed.state is JobState.COMPLETED
        assert completed.ended is not None
        assert completed.result == {"updated": 3, "nested": {"ok": True}}
        assert completed.message == ""
    finally:
        release.set()
        service.shutdown()


def test_single_worker_keeps_later_work_queued(tmp_path: Path) -> None:
    first_entered = Event()
    release_first = Event()
    second_entered = Event()
    service = JobService(_store(tmp_path), WriteCoordinator())

    def first() -> dict[str, object]:
        first_entered.set()
        assert release_first.wait(30)
        return {}

    def second() -> dict[str, object]:
        second_entered.set()
        return {}

    try:
        first_job = service.submit("first", {}, first)
        assert first_entered.wait(30)
        second_job = service.submit("second", {}, second)

        assert service.get(second_job.id or "").state is JobState.QUEUED
        assert not second_entered.is_set()
        release_first.set()
        assert service.poll(first_job.id or "", timeout=2).state is JobState.COMPLETED
        assert service.poll(second_job.id or "", timeout=2).state is JobState.COMPLETED
        assert second_entered.is_set()
    finally:
        release_first.set()
        service.shutdown()


def test_search_lane_runs_concurrently_without_changing_generic_serial_order(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    service = JobService(store, WriteCoordinator())
    generic_entered = Event()
    release_generic = Event()
    search_entered = Event()

    def generic() -> dict[str, object]:
        generic_entered.set()
        assert release_generic.wait(30)
        return {}

    try:
        first = service.submit("generic", {}, generic)
        assert generic_entered.wait(30)
        stored = store.add(Job(None, "search", {}, JobState.QUEUED, datetime.now(UTC)))
        service.schedule_stored(stored.id or "", lambda: search_entered.set() or {}, lane="search")
        assert search_entered.wait(30)
        assert service.poll(stored.id or "", timeout=2).state is JobState.COMPLETED
        assert service.get(first.id or "").state is JobState.RUNNING
    finally:
        release_generic.set()
        service.shutdown()


def test_four_timed_out_adapter_calls_release_all_search_workers(tmp_path: Path) -> None:
    store = _store(tmp_path)
    service = JobService(store, WriteCoordinator())
    jobs: list[Job] = []

    def stalled(index: int) -> dict[str, object]:
        call_with_timeout(_StalledAdapter(index), "wait", (), 0.05)
        return {}

    try:
        for index in range(4):
            stored = store.add(Job(None, f"search-{index}", {}, JobState.QUEUED, datetime.now(UTC)))
            jobs.append(stored)
            service.schedule_stored(
                stored.id or "", lambda index=index: stalled(index), lane="search"
            )
        recovered = store.add(Job(None, "recovered", {}, JobState.QUEUED, datetime.now(UTC)))
        service.schedule_stored(recovered.id or "", lambda: {"recovered": True}, lane="search")

        assert service.poll(recovered.id or "", timeout=1).state is JobState.COMPLETED
        assert all(service.poll(job.id or "", timeout=1).state is JobState.FAILED for job in jobs)
        assert not [child for child in active_children() if child.name == "solarr-adapter-call"]
    finally:
        started = monotonic()
        service.shutdown()
        assert monotonic() - started < 2


class _StalledAdapter:
    def __init__(self, identity: int) -> None:
        self.identity = identity

    def wait(self) -> None:
        sleep(60)


def test_failure_is_contained_and_the_worker_runs_the_next_job(tmp_path: Path) -> None:
    service = JobService(_store(tmp_path), WriteCoordinator())

    def fail() -> dict[str, object]:
        raise RuntimeError("provider unavailable")

    try:
        failed = service.submit("metadata.refresh", {}, fail)
        following = service.submit("library.refresh", {}, lambda: {"ok": True})

        failed_result = service.poll(failed.id or "", timeout=2)
        following_result = service.poll(following.id or "", timeout=2)
        assert failed_result.state is JobState.FAILED
        assert failed_result.message == "provider unavailable"
        assert failed_result.ended is not None
        assert following_result.state is JobState.COMPLETED
    finally:
        service.shutdown()


def test_startup_marks_queued_and_running_jobs_interrupted_without_replay(tmp_path: Path) -> None:
    store = _store(tmp_path)
    created = datetime.now(UTC)
    queued = store.add(Job(None, "queued", {"external": True}, JobState.QUEUED, created))
    running = store.add(Job(None, "running", {}, JobState.RUNNING, created, started=created))

    service = JobService(store, WriteCoordinator())
    try:
        for stale in (queued, running):
            interrupted = service.get(stale.id or "")
            assert interrupted.state is JobState.FAILED
            assert interrupted.message == "interrupted by host restart"
            assert interrupted.ended is not None
        assert service.get(queued.id or "").started is None
        assert service.get(running.id or "").started == created
    finally:
        service.shutdown()


def test_shutdown_waits_for_work_and_rejects_new_submissions(tmp_path: Path) -> None:
    service = JobService(_store(tmp_path), WriteCoordinator())
    job = service.submit("finish", {}, lambda: {"done": True})

    service.shutdown()

    assert service.get(job.id or "").state is JobState.COMPLETED
    with pytest.raises(RuntimeError, match="shut down"):
        service.submit("late", {}, dict)


def test_shutdown_keeps_search_admission_open_while_generic_jobs_drain(tmp_path: Path) -> None:
    store = _store(tmp_path)
    service = JobService(store, WriteCoordinator())
    generic_entered = Event()
    release_generic = Event()
    search_ran = Event()
    stored = store.add(Job(None, "search", {}, JobState.QUEUED, datetime.now(UTC)))

    def generic() -> dict[str, object]:
        generic_entered.set()
        assert release_generic.wait(30)
        service.schedule_stored(stored.id or "", lambda: search_ran.set() or {}, lane="search")
        return {}

    service.submit("generic", {}, generic)
    assert generic_entered.wait(30)
    shutdown = Thread(target=service.shutdown)
    shutdown.start()
    release_generic.set()
    shutdown.join(30)

    assert not shutdown.is_alive()
    assert search_ran.is_set()
    assert service.get(stored.id or "").state is JobState.COMPLETED
