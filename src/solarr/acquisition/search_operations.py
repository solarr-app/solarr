"""Durable, target-scoped automatic search operations (ADR-0044)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import PurePosixPath
from threading import Event, Lock, Thread
from time import monotonic
from typing import TYPE_CHECKING, Protocol, Self

from solarr.events import EventBus, SearchOperationChanged
from solarr.media import LibraryTarget
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    DispatchStatusUnknown,
    SearchFailure,
)
from solarr.system.jobs import TERMINAL_JOB_STATES, JobService, JobState
from solarr_plugin_api import Release

if TYPE_CHECKING:
    from solarr.acquisition.service import AcquisitionService

logger = logging.getLogger(__name__)


class SearchPhase(StrEnum):
    """Where one search operation stands, beside its job's state (ADR-0044)."""

    QUEUED = "queued"
    SEARCHING = "searching"
    #: Durably authorized to call the download client: it may be acting.
    DISPATCHING = "dispatching"
    #: Cancelled while dispatching: it ends when the client call does.
    FINISHING = "finishing"
    FINISHED = "finished"
    CANCELLED = "cancelled"
    FAILED = "failed"
    #: Ended after dispatch without knowing whether the client started it.
    UNCERTAIN = "uncertain"
    TIMED_OUT = "timed_out"
    INTERRUPTED = "interrupted"


#: Every phase a phase may move to. A phase with no entry is final.
#: Each guarded store update takes its source phases from here
#: (``phases_into``), so a move this table lacks cannot happen.
PHASE_TRANSITIONS: Mapping[SearchPhase, frozenset[SearchPhase]] = {
    SearchPhase.QUEUED: frozenset(
        {
            SearchPhase.SEARCHING,
            SearchPhase.CANCELLED,
            SearchPhase.FAILED,
            SearchPhase.TIMED_OUT,
            SearchPhase.INTERRUPTED,
        }
    ),
    SearchPhase.SEARCHING: frozenset(
        {
            SearchPhase.DISPATCHING,
            SearchPhase.FINISHED,
            SearchPhase.CANCELLED,
            SearchPhase.FAILED,
            SearchPhase.TIMED_OUT,
            SearchPhase.INTERRUPTED,
        }
    ),
    # Past dispatch a search can no longer be cancelled outright, time out
    # cleanly or be interrupted: the client may have started the download.
    SearchPhase.DISPATCHING: frozenset(
        {
            SearchPhase.FINISHING,
            SearchPhase.FINISHED,
            SearchPhase.FAILED,
            SearchPhase.UNCERTAIN,
        }
    ),
    # Cancelling again while finishing changes nothing but is allowed.
    SearchPhase.FINISHING: frozenset(
        {
            SearchPhase.FINISHING,
            SearchPhase.FINISHED,
            SearchPhase.FAILED,
            SearchPhase.UNCERTAIN,
        }
    ),
}

#: The phases of a search that has not ended.
ACTIVE_PHASES = frozenset(PHASE_TRANSITIONS)


def phases_into(*targets: SearchPhase) -> frozenset[SearchPhase]:
    """Every phase from which a search may move to one of ``targets``."""

    return frozenset(
        source
        for source, allowed in PHASE_TRANSITIONS.items()
        if any(target in allowed for target in targets)
    )


#: Phases in which the download client may already be acting.
DISPATCHED_PHASES = phases_into(SearchPhase.UNCERTAIN)


class SearchOutcome(StrEnum):
    """How a search ended, for the person who started it (ADR-0044)."""

    #: Not ended yet.
    PENDING = "pending"
    STARTED = "started"
    REUSED = "reused"
    NO_RESULT = "no_result"
    FAILED = "failed"
    CANCELLED = "cancelled"
    #: Cancelled too late: the download had already been handed to the client.
    DOWNLOAD_ALREADY_STARTED = "download_already_started"
    UNCERTAIN = "uncertain"
    TIMEOUT = "timeout"
    INTERRUPTED = "interrupted"


class SearchBusyError(RuntimeError):
    def __init__(self, operation_ids: tuple[str, ...]) -> None:
        self.operation_ids = operation_ids
        super().__init__(f"search items are busy in operations: {', '.join(operation_ids)}")


class SearchTerminalError(RuntimeError):
    def __init__(self, operation: SearchOperation) -> None:
        self.operation = operation
        super().__init__(operation.message or operation.outcome.value)


@dataclass(frozen=True, slots=True)
class SearchOperation:
    id: str
    job_id: int
    target: LibraryTarget
    item_keys: tuple[str, ...]
    category: str
    state: JobState
    phase: SearchPhase
    generation: int
    created: datetime
    started: datetime | None
    ended: datetime | None
    deadline: datetime
    cancel_requested: bool
    message: str
    outcome: SearchOutcome
    acquisition_id: str | None = None
    reused: bool = False
    late_acquisition_id: str | None = None


class SearchOperationPersistence(Protocol):
    def reserve(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str,
        *,
        deadline: datetime,
    ) -> tuple[SearchOperation, bool]: ...

    def get(self, operation_id: str) -> SearchOperation: ...
    def list_target(
        self, target: LibraryTarget, *, limit: int = 20
    ) -> tuple[SearchOperation, ...]: ...
    def list_active(self) -> tuple[SearchOperation, ...]: ...
    def begin_dispatch(self, operation_id: str, generation: int) -> bool: ...
    def begin_running(self, operation_id: str, generation: int, deadline: datetime) -> bool: ...
    def finish(
        self,
        operation_id: str,
        generation: int,
        acquisition_id: str | None,
        outcome: SearchOutcome,
        reused: bool,
        message: str = "",
    ) -> bool: ...
    def fail(
        self, operation_id: str, generation: int, message: str, *, uncertain: bool = False
    ) -> None: ...
    def record_late(self, operation_id: str, acquisition_id: str) -> None: ...
    def cancel(self, operation_id: str) -> tuple[SearchOperation, bool]: ...
    def next_deadline(self) -> datetime | None: ...
    def expire(self, now: datetime) -> tuple[str, ...]: ...
    def recover(self) -> None: ...


class SearchOperationCoordinator:
    """Own automatic search identity, fences and recovery around acquisition."""

    def __init__(
        self,
        store: SearchOperationPersistence,
        jobs: JobService,
        acquisitions: AcquisitionService,
        *,
        deadline: timedelta = timedelta(minutes=5),
        events: EventBus | None = None,
        watch_retry: float = 5.0,
    ) -> None:
        self._store = store
        self._events = events
        self._jobs = jobs
        self._acquisitions = acquisitions
        self._deadline = deadline
        # How long the watchdog waits after a failed pass before reading again.
        self._watch_retry = watch_retry
        self._stopped = Event()
        self._wake = Event()
        self._late_lifecycle = Lock()
        self._accept_late = True
        # Operations judging supplied releases (RSS sync): nobody joins one,
        # because a joiner would get a verdict on releases it never asked about.
        self._submissions = Lock()
        self._supplied: set[str] = set()
        self._watchdog = Thread(target=self._watch, name="solarr-search-watchdog", daemon=True)
        self._watchdog.start()
        self._acquisitions.coordinate_automatic(self.submit_and_wait)

    def submit(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
        require_eligible: Callable[[], None] | None = None,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> SearchOperation:
        """Reserve and schedule a search, or join the one already holding its scope.

        ``quiet`` belongs to the caller that creates the operation: a caller
        joining an existing one inherits how its outcome is logged.

        ``require_eligible`` belongs to the operation's creator. It may raise
        before an automatic replacement searches or dispatches.

        ``candidates`` are judged instead of searching (ADR-0057). Such an
        operation is never joined, and never joins: either way the scope is
        busy. They live in memory only: a restart interrupts the operation
        like any other, and the next RSS pass reads the feed again.
        """

        normalized = self._acquisitions.normalize_items(target, item_keys)
        with self._submissions:
            operation, created = self._store.reserve(
                target,
                normalized,
                category,
                deadline=datetime.now(UTC) + self._deadline,
            )
            if not created and (candidates is not None or operation.id in self._supplied):
                raise SearchBusyError((operation.id,))
            if created and candidates is not None:
                self._supplied.add(operation.id)
        if created:
            self._wake.set()
            try:
                self._jobs.schedule_stored(
                    operation.job_id,
                    lambda: self._execute(
                        operation.id,
                        operation.generation,
                        operation.target,
                        quiet=quiet,
                        require_eligible=require_eligible,
                        candidates=candidates,
                    ),
                    lane="search",
                )
            except Exception:
                self._store.cancel(operation.id)
                with self._submissions:
                    self._supplied.discard(operation.id)
                raise
            self._announce(target)
        return self._store.get(operation.id)

    def submit_and_wait(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        timeout: float | None = None,
        quiet: bool = False,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> AcquisitionRecord:
        operation = self.submit(target, item_keys, category, quiet=quiet, candidates=candidates)
        caller_deadline = None if timeout is None else monotonic() + timeout
        while True:
            current = self._store.get(operation.id)
            if current.state in TERMINAL_JOB_STATES:
                break
            durable_wait = max(0.1, (current.deadline - datetime.now(UTC)).total_seconds() + 1)
            if caller_deadline is not None:
                remaining = caller_deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"search operation {operation.id!r} is still running")
                durable_wait = min(durable_wait, remaining)
            self._jobs.poll(operation.job_id, timeout=durable_wait)
        current = self._store.get(operation.id)
        if current.state is JobState.COMPLETED and current.acquisition_id is not None:
            return self._acquisitions.get(current.acquisition_id)
        raise SearchTerminalError(current)

    def get(self, operation_id: str) -> SearchOperation:
        return self._store.get(operation_id)

    def list_target(self, target: LibraryTarget, *, limit: int = 20) -> tuple[SearchOperation, ...]:
        return self._store.list_target(target, limit=limit)

    def list_active(self) -> tuple[SearchOperation, ...]:
        return self._store.list_active()

    def cancel(self, operation_id: str) -> tuple[SearchOperation, bool]:
        operation, finishing = self._store.cancel(operation_id)
        # A queued search cancelled never runs, so its run cannot say it ended.
        self._announce(operation.target)
        return operation, finishing

    def shutdown(self) -> None:
        self.revoke_late_callbacks()
        self._stopped.set()
        self._wake.set()
        self._watchdog.join(timeout=1)

    def revoke_late_callbacks(self) -> None:
        """Fence contract-violating adapter replies before resources close."""

        with self._late_lifecycle:
            self._accept_late = False

    def _execute(
        self,
        operation_id: str,
        generation: int,
        target: LibraryTarget,
        *,
        quiet: bool = False,
        require_eligible: Callable[[], None] | None = None,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> dict[str, object]:
        try:
            return self._run(
                operation_id,
                generation,
                quiet=quiet,
                require_eligible=require_eligible,
                candidates=candidates,
            )
        finally:
            with self._submissions:
                self._supplied.discard(operation_id)
            self._announce(target)

    def _announce(self, target: LibraryTarget) -> None:
        """Say that what is searching changed: a search that grabbed nothing
        leaves no acquisition event behind to say it."""

        if self._events is not None:
            self._events.publish(SearchOperationChanged(target))

    def _run(
        self,
        operation_id: str,
        generation: int,
        *,
        quiet: bool,
        require_eligible: Callable[[], None] | None,
        candidates: Sequence[tuple[Release, str]] | None,
    ) -> dict[str, object]:
        # Every progress write below is retried until it lands. Each is fenced by
        # the generation, so once the deadline ends the search it changes nothing.
        subject = f"search {operation_id}"
        if not self._jobs.persist(
            subject,
            lambda: self._store.begin_running(
                operation_id, generation, datetime.now(UTC) + self._deadline
            ),
        ):
            raise SearchTerminalError(self._store.get(operation_id))
        operation = self._store.get(operation_id)

        def seconds_left(current: SearchOperation) -> float | None:
            """Until the deadline; None once this run no longer owns the search."""

            if current.generation != generation or current.state in TERMINAL_JOB_STATES:
                return None
            return (current.deadline - datetime.now(UTC)).total_seconds()

        def operation_guard() -> float:
            current = self._store.get(operation_id)
            remaining = seconds_left(current)
            if remaining is None:
                raise SearchTerminalError(current)
            if remaining <= 0:
                self._expire()
                raise SearchTerminalError(self._store.get(operation_id))
            return remaining

        def retry_time() -> float:
            # Between releases no client is acting, so a cancellation or a
            # shutdown can still keep the next one from starting.
            current = self._store.get(operation_id)
            if self._jobs.closing or current.cancel_requested:
                return 0.0
            if require_eligible is not None:
                require_eligible()
            return seconds_left(current) or 0.0

        def authorize_dispatch() -> None:
            if require_eligible is not None:
                require_eligible()
            if not self._store.begin_dispatch(operation_id, generation):
                raise SearchTerminalError(self._store.get(operation_id))

        def late_dispatch(record: AcquisitionRecord, layout: PurePosixPath | None) -> None:
            self._commit_late(operation_id, record, layout)

        try:
            if require_eligible is not None:
                require_eligible()
            result = self._acquisitions.run_automatic(
                operation.target,
                operation.item_keys,
                operation.category,
                authorize_dispatch=authorize_dispatch,
                operation_guard=operation_guard,
                retry_time=retry_time,
                late_dispatch=late_dispatch,
                quiet=quiet,
                candidates=candidates,
            )
        except Exception as error:
            message = str(error) or type(error).__name__
            uncertain = isinstance(error, DispatchStatusUnknown)
            self._jobs.persist(
                subject,
                lambda: self._store.fail(operation_id, generation, message, uncertain=uncertain),
            )
            raise
        record, reused = result.record, result.reused
        outcome = (
            SearchOutcome.REUSED
            if reused
            else (
                SearchOutcome.STARTED
                if record.state is AcquisitionState.GRABBED
                else (
                    SearchOutcome.NO_RESULT
                    if record.release is None
                    and record.search_failure is not SearchFailure.INDEXERS_UNAVAILABLE
                    else SearchOutcome.FAILED
                )
            )
        )
        if not self._jobs.persist(
            subject,
            lambda: self._store.finish(
                operation_id,
                generation,
                # Supplied releases that were all refused leave no acquisition.
                record.id or None,
                outcome,
                reused,
                record.message,
            ),
        ):
            # A deadline can win while the external add is in flight. Retain
            # the canonical acquisition as late evidence without rewriting it.
            return {"acquisition": record.id, "late": True}
        return {
            "acquisition": record.id or None,
            "outcome": outcome.value,
            "reused": reused,
        }

    def _commit_late(
        self,
        operation_id: str,
        record: AcquisitionRecord,
        layout: PurePosixPath | None,
    ) -> None:
        with self._late_lifecycle:
            if not self._accept_late:
                return
            stored = self._acquisitions.commit_late(record, layout)
            self._store.record_late(operation_id, stored.id)

    def _watch(self) -> None:
        while True:
            # Clear before reading so a concurrent reservation either appears
            # in the snapshot or interrupts the wait. Running extends a deadline,
            # so an early wake simply rechecks the durable expiry predicate.
            self._wake.clear()
            if self._stopped.is_set():
                return
            try:
                deadline = self._store.next_deadline()
                delay = None if deadline is None else (deadline - datetime.now(UTC)).total_seconds()
                if not self._wake.wait(delay):
                    self._expire()
            except Exception:
                # This thread is all that ends a search past its deadline, so
                # a locked or full database must not end the thread.
                logger.exception("search deadlines could not be checked; retrying")
                self._stopped.wait(self._watch_retry)

    def _expire(self) -> None:
        """Time out searches past their deadline, and say they stopped running."""

        for operation_id in self._store.expire(datetime.now(UTC)):
            try:
                target = self._store.get(operation_id).target
            except LookupError:
                continue
            self._announce(target)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.shutdown()
