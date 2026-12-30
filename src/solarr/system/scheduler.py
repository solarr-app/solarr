"""Periodic host tasks on one durable schedule (ADR-0055).

One worker runs every due task in turn, so a task never overlaps itself or
another one; each task bounds its own pass. When a task last started is
stored, so a restart continues the schedule instead of running everything at
once.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event, Lock, Thread

from solarr.storage.scheduled_tasks import ScheduledTaskStore, TaskRun

__all__ = ["DEFAULT_TICK", "ScheduledTask", "StopSignal", "TaskScheduler"]

logger = logging.getLogger(__name__)

#: How often the worker looks for a due task; intervals are hours long.
DEFAULT_TICK = 30.0


class StopSignal:
    """Lets a running pass stop between its steps when the host shuts down."""

    def __init__(self, event: Event) -> None:
        self._event = event

    def is_set(self) -> bool:
        return self._event.is_set()


@dataclass(frozen=True, slots=True)
class ScheduledTask:
    """One periodic task. ``run`` returns the one-line summary of its pass."""

    key: str
    interval: Callable[[], timedelta]
    enabled: Callable[[], bool]
    run: Callable[[StopSignal], str]


class TaskScheduler:
    def __init__(
        self,
        store: ScheduledTaskStore,
        tasks: Sequence[ScheduledTask],
        *,
        tick: float = DEFAULT_TICK,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if tick <= 0:
            raise ValueError("scheduler tick must be positive")
        self._store = store
        self._tasks = tuple(tasks)
        self._tick = tick
        self._clock = clock
        self._stopped = Event()
        self._lifecycle = Lock()
        self._thread: Thread | None = None

    def last_run(self, key: str) -> TaskRun | None:
        return self._store.get(key)

    @property
    def running(self) -> bool:
        """Whether this host runs its tasks on their own."""

        return self._thread is not None and not self._stopped.is_set()

    def next_due(self, task: ScheduledTask) -> datetime | None:
        """When the task next runs; None while it is turned off."""

        if not task.enabled():
            return None
        last = self._store.get(task.key)
        return self._clock() if last is None else last.started + task.interval()

    def start(self) -> None:
        with self._lifecycle:
            if self._thread is not None:
                raise RuntimeError("task scheduler is already started")
            for task in self._tasks:
                last = self._store.get(task.key)
                if last is not None and last.finished is None:
                    # The process ended mid-pass; say so rather than leave
                    # the pass looking as if it were still running.
                    self._store.finished(task.key, self._clock(), "interrupted by host restart")
            thread = Thread(target=self._loop, name="solarr-scheduler", daemon=True)
            self._thread = thread
            thread.start()

    def stop(self) -> None:
        """Ask a running pass to stop at its next step, without waiting.

        The host calls this before it closes the job service, which waits for
        a search the pass already started; ``shutdown`` then joins.
        """

        self._stopped.set()

    def shutdown(self) -> None:
        with self._lifecycle:
            thread = self._thread
            if thread is None:
                return
            self._stopped.set()
        thread.join()

    def run_due(self) -> None:
        """Run every task that is due now, one after another."""

        for task in self._tasks:
            if self._stopped.is_set():
                return
            try:
                due = self.next_due(task)
            except Exception:
                logger.exception("could not read the schedule of task %s", task.key)
                continue
            if due is None or due > self._clock():
                continue
            self._run(task)

    def _run(self, task: ScheduledTask) -> None:
        self._store.started(task.key, self._clock())
        try:
            summary = task.run(StopSignal(self._stopped))
        except Exception:
            # Counted as run: a persistent fault repeats once per interval,
            # not on every tick.
            logger.exception("scheduled task %s failed", task.key)
            summary = "failed; see the log"
        self._store.finished(task.key, self._clock(), summary)

    def _loop(self) -> None:
        while not self._stopped.is_set():
            try:
                self.run_due()
            except Exception:
                logger.exception("unexpected scheduler failure")
            if self._stopped.wait(self._tick):
                return
