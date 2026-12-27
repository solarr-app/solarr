"""Host-owned durable background jobs for pollable application commands."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from threading import Condition, Event, Lock
from time import monotonic
from typing import Protocol, Self

from solarr.host import WriteCoordinator
from solarr.log_text import strip_urls

logger = logging.getLogger(__name__)

# What an operation raises to refuse: bad input, a missing record, a provider
# or filesystem that would not cooperate, a deadline. Anything else, and the
# subclasses below that only a programming error raises, is a host bug, and
# the log says so.
_REFUSALS = (ValueError, LookupError, OSError, TimeoutError, RuntimeError)
_BUGS = (KeyError, IndexError, UnicodeError, RecursionError, NotImplementedError)


# A write refused for what it says, not for the state of the storage: trying
# it again cannot help.
_UNWRITABLE = (LookupError, TypeError, ValueError)
_RETRY_FIRST = 0.1
_RETRY_CEILING = 30.0


def _unexpected(error: Exception) -> bool:
    return not isinstance(error, _REFUSALS) or isinstance(error, _BUGS)


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_JOB_STATES = frozenset((JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED))


def _empty_document() -> dict[str, object]:
    return {}


@dataclass(frozen=True, slots=True)
class Job:
    id: int | str | None
    kind: str
    request: Mapping[str, object] = field(repr=False)
    state: JobState
    created: datetime
    started: datetime | None = None
    ended: datetime | None = None
    message: str = ""
    result: Mapping[str, object] = field(default_factory=_empty_document, repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.id, str) and not self.id:
            raise ValueError("job id must be non-empty")
        if not self.kind.strip():
            raise ValueError("job kind must be non-blank")
        for value, label in (
            (self.created, "created"),
            (self.started, "started"),
            (self.ended, "ended"),
        ):
            if value is not None and value.utcoffset() != timedelta(0):
                raise ValueError(f"job {label} time must be UTC")
        if self.started is not None and self.started < self.created:
            raise ValueError("job cannot start before it was created")
        if self.ended is not None:
            lower_bound = self.started or self.created
            if self.ended < lower_bound:
                raise ValueError("job cannot end before it started")


class JobPersistence(Protocol):
    def add(self, job: Job) -> Job: ...

    def update(self, job: Job) -> Job: ...

    def get(self, job_id: int | str) -> Job: ...

    def list(self) -> tuple[Job, ...]: ...

    def compare_and_set(self, job: Job, expected: JobState) -> Job | None: ...


JobOperation = Callable[[], Mapping[str, object]]


class JobService:
    """Runs bounded host operations on one worker and persists every state.

    Construction marks non-terminal records left by an earlier process as
    interrupted. It deliberately never replays their callables: durable job
    documents describe work but cannot prove that external side effects did
    not already happen before the process stopped.
    """

    def __init__(self, store: JobPersistence, writes: WriteCoordinator) -> None:
        self._store = store
        self._writes = writes
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="solarr-job")
        self._search_executor = ThreadPoolExecutor(
            max_workers=4, thread_name_prefix="solarr-search"
        )
        self._lifecycle = Lock()
        self._generic_closed = False
        self._search_closed = False
        # Counts jobs this service finished, so a poller wakes when one ends
        # rather than at its next interval (an RSS pass waits on a
        # judgement job per wanted item set).
        self._ended = Condition()
        self._endings = 0
        self._closing = Event()
        self._interrupt_stale()

    def submit(
        self,
        kind: str,
        request: Mapping[str, object],
        operation: JobOperation,
    ) -> Job:
        created = datetime.now(UTC)
        queued = Job(None, kind, dict(request), JobState.QUEUED, created)
        with self._lifecycle:
            if self._generic_closed:
                raise RuntimeError("job service is shut down")
            stored = self._writes.run(lambda: self._store.add(queued))
            assert stored.id is not None
            self._executor.submit(self._run, stored.id, operation)
            return stored

    def schedule_stored(
        self, job_id: int | str, operation: JobOperation, *, lane: str = "generic"
    ) -> None:
        """Schedule a job whose row was committed atomically with domain state."""

        with self._lifecycle:
            closed = self._search_closed if lane == "search" else self._generic_closed
            if closed:
                raise RuntimeError("job service is shut down")
            executor = self._search_executor if lane == "search" else self._executor
            # A search logs its own outcome, and a sweep runs one per item:
            # its start and finish lines would crowd the log (ADR-0049).
            executor.submit(self._run, job_id, operation, lane != "search")

    def get(self, job_id: int | str) -> Job:
        return self._store.get(job_id)

    def list(self) -> tuple[Job, ...]:
        return self._store.list()

    def poll(
        self,
        job_id: int | str,
        *,
        timeout: float = 0.0,
        interval: float = 0.01,
    ) -> Job:
        if timeout < 0:
            raise ValueError("poll timeout cannot be negative")
        if interval <= 0:
            raise ValueError("poll interval must be positive")
        deadline = monotonic() + timeout
        while True:
            # Read before the job, so one that ends in between still wakes us.
            with self._ended:
                seen = self._endings
            job = self.get(job_id)
            if job.state in TERMINAL_JOB_STATES or monotonic() >= deadline:
                return job
            # A job this service runs wakes the wait as it ends; one ended
            # elsewhere (cancelled, another process) is seen at the interval.
            with self._ended:
                self._ended.wait_for(
                    lambda seen=seen: self._endings != seen,
                    timeout=min(interval, max(0.0, deadline - monotonic())),
                )

    def persist[T](self, subject: str, write: Callable[[], T]) -> T:
        """Run a write that records progress, again and again until it lands.

        Work that ended but could not say so would read as unfinished until a
        restart. The calling worker waits out a locked or full
        database, since the next job could not record anything either. It
        gives up, raising the last failure, once the service shuts down: the
        next start ends whatever was left.
        """

        delay = _RETRY_FIRST
        while True:
            try:
                return write()
            except _UNWRITABLE:
                raise
            except Exception:
                if delay == _RETRY_FIRST:
                    logger.exception("%s could not record its progress; retrying", subject)
                if self._closing.wait(delay):
                    raise
                delay = min(delay * 2, _RETRY_CEILING)

    @property
    def closing(self) -> bool:
        """Whether shutdown began: work in flight should start nothing further."""

        return self._closing.is_set()

    def shutdown(self, *, wait: bool = True) -> None:
        self._closing.set()
        with self._lifecycle:
            self._generic_closed = True
        self._executor.shutdown(wait=wait)
        with self._lifecycle:
            self._search_closed = True
        self._search_executor.shutdown(wait=wait)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.shutdown()

    def _run(self, job_id: int | str, operation: JobOperation, narrate: bool = True) -> None:
        try:
            self._start_and_finish(job_id, operation, narrate)
        except Exception:
            # The executor would drop it unseen. A start still failing at
            # shutdown leaves the job queued, a terminal write running, until
            # the next start interrupts it; either way, say so.
            logger.exception("job %s could not record its progress", job_id)
        finally:
            with self._ended:
                self._endings += 1
                self._ended.notify_all()

    def _start_and_finish(self, job_id: int | str, operation: JobOperation, narrate: bool) -> None:
        queued = self.persist(f"job {job_id}", lambda: self._store.get(job_id))
        started_at = max(datetime.now(UTC), queued.created)
        running = Job(
            queued.id,
            queued.kind,
            queued.request,
            JobState.RUNNING,
            queued.created,
            started_at,
        )
        if (
            self.persist(
                f"job {job_id}",
                lambda: self._writes.run(
                    lambda: self._store.compare_and_set(running, JobState.QUEUED)
                ),
            )
            is None
        ):
            return
        self._finish(running, operation, narrate)

    def _finish(self, running: Job, operation: JobOperation, narrate: bool) -> None:
        started_at = running.started
        assert started_at is not None
        level = logging.INFO if narrate else logging.DEBUG
        logger.log(level, "job %s (%s) started", running.id, running.kind)
        began = monotonic()
        crash: Exception | None = None
        try:
            result = dict(operation())
            completed = Job(
                running.id,
                running.kind,
                running.request,
                JobState.COMPLETED,
                running.created,
                running.started,
                # Never before the start, even if the wall clock stepped back:
                # an invalid Job here would fail its own terminal write.
                max(datetime.now(UTC), started_at),
                result=result,
            )
            stored = self._end(completed)
        except Exception as error:  # noqa: BLE001 -- jobs contain application failures
            message = str(error) or type(error).__name__
            if _unexpected(error):
                crash = error
                # A bare ``'foo'`` from a KeyError says nothing on its own.
                message = (
                    f"{type(error).__name__}: {strip_urls(str(error))}" if str(error) else message
                )
            failed = Job(
                running.id,
                running.kind,
                running.request,
                JobState.FAILED,
                running.created,
                running.started,
                max(datetime.now(UTC), started_at),
                message,
            )
            stored = self._end(failed)
        # Logged as stored: a job cancelled while it ran ended cancelled,
        # whatever its operation went on to return or raise.
        if stored.state is JobState.COMPLETED:
            logger.log(
                level, "job %s (%s) finished in %.1fs", stored.id, stored.kind, monotonic() - began
            )
        elif stored.state is JobState.CANCELLED:
            logger.info("job %s (%s) cancelled", stored.id, stored.kind)
        elif stored.state is JobState.FAILED:
            # The refusal names things by title for people; the log
            # keeps the target's key so an operator can still tell which one.
            target = stored.request.get("target")
            subject = f" for {target}" if isinstance(target, str) and target else ""
            if crash is not None:
                # An error, with the exception attached: the diagnostic log
                # keeps its type and message, stderr keeps the traceback.
                logger.error(
                    "job %s (%s)%s failed unexpectedly",
                    stored.id,
                    stored.kind,
                    subject,
                    exc_info=crash,
                )
            else:
                logger.warning(
                    "job %s (%s)%s failed: %s",
                    stored.id,
                    stored.kind,
                    subject,
                    strip_urls(stored.message),
                )

    def _end(self, terminal: Job) -> Job:
        return self.persist(
            f"job {terminal.id}",
            lambda: self._writes.run(lambda: self._update_if_running(terminal)),
        )

    def _update_if_running(self, terminal: Job) -> Job:
        stored = self._store.compare_and_set(terminal, JobState.RUNNING)
        return stored if stored is not None else self._store.get(terminal.id or "")

    def _interrupt_stale(self) -> None:
        now = datetime.now(UTC)

        def interrupt() -> list[Job]:
            interrupted_jobs: list[Job] = []
            for job in self._store.list():
                if job.state in TERMINAL_JOB_STATES:
                    continue
                interrupted = Job(
                    job.id,
                    job.kind,
                    job.request,
                    JobState.FAILED,
                    job.created,
                    job.started,
                    # A clock behind the last run's must not make this job
                    # invalid, which would stop the host here.
                    max(now, job.started or job.created),
                    "interrupted by host restart",
                    job.result,
                )
                interrupted_jobs.append(self._store.update(interrupted))
            return interrupted_jobs

        for job in self._writes.run(interrupt):
            logger.warning("job %s (%s) interrupted by host restart", job.id, job.kind)
