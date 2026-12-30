"""Periodic reconciliation of durable acquisitions with download clients."""

from __future__ import annotations

import logging
from collections.abc import Callable
from threading import Event, Lock, Thread
from typing import Protocol

from solarr.acquisition.completed_downloads import CompletedDownloads
from solarr.acquisition.stalled_downloads import StalledDownloads
from solarr.log_text import counted, strip_urls
from solarr.queue import AcquisitionRecord, AcquisitionState

logger = logging.getLogger(__name__)

DEFAULT_DOWNLOAD_POLL_INTERVAL = 60.0


class LiveAcquisitions(Protocol):
    def live(self) -> tuple[AcquisitionRecord, ...]: ...


class CompletedImports(Protocol):
    def import_completed(self, acquisition_id: str) -> AcquisitionRecord: ...


class ClientReachability:
    """Logs a download client stopping and resuming answering status polls.

    Polls are collected per client between two ``settle`` calls, one per
    monitor pass. A client is failing when every poll of it in that window
    failed, so one transfer the client no longer knows does not make a client
    that answers for the others flap; a client with no poll in the window
    keeps its state. Only transitions are logged: the monitor polls every
    minute, and an outage repeated each pass would push everything else out
    of the diagnostic log within a day (ADR-0049).
    """

    def __init__(self, name: Callable[[str], str] = str) -> None:
        self._name = name
        self._lock = Lock()
        self._window: dict[str, tuple[bool, Exception | None]] = {}
        self._failing: set[str] = set()

    def observe(self, client: str, error: Exception | None) -> None:
        with self._lock:
            answered, last = self._window.get(client, (False, None))
            self._window[client] = (answered or error is None, last if error is None else error)

    def settle(self) -> None:
        with self._lock:
            window = self._window
            self._window = {}
            started = [
                (client, error)
                for client, (answered, error) in window.items()
                if not answered and client not in self._failing
            ]
            recovered = [
                client
                for client, (answered, _) in window.items()
                if answered and client in self._failing
            ]
            self._failing.update(client for client, _ in started)
            self._failing.difference_update(recovered)
        for client, error in started:
            name = self._display(client)
            # The boundary's message already opens with the client's name.
            reason = (
                "no answer in time"
                if isinstance(error, TimeoutError)
                else strip_urls(str(error)).removeprefix(
                    f"download client {name!r} status failed: "
                )
            )
            # "Failing", not "stopped answering": a client that never started
            # fails its checks the same way.
            logger.warning("download client %r status checks are failing: %s", name, reason)
        for client in recovered:
            logger.info("download client %r status checks recovered", self._display(client))

    def _display(self, client: str) -> str:
        try:
            return self._name(client)
        except Exception:  # noqa: BLE001 -- naming is narration, never a failure
            return client


class AcquisitionMonitor:
    """Reconcile grabbed transfers immediately and at a fixed interval.

    One worker owns every cycle, so a slow client delays the next cycle rather
    than allowing overlapping imports. The durable queue is the work list:
    restart recovery needs no second scheduler database or replay protocol.
    """

    def __init__(
        self,
        acquisitions: LiveAcquisitions,
        imports: CompletedImports,
        *,
        interval: float = DEFAULT_DOWNLOAD_POLL_INTERVAL,
        reachability: ClientReachability | None = None,
        stalls: StalledDownloads | None = None,
        completed: CompletedDownloads | None = None,
        finish_retiring: Callable[[], None] | None = None,
    ) -> None:
        if interval <= 0:
            raise ValueError("download poll interval must be positive")
        self._acquisitions = acquisitions
        self._imports = imports
        self._reachability = reachability
        self._stalls = stalls
        self._completed = completed
        # Imports whose records are written but not yet retired (ADR-0091):
        # no attempt on their acquisition will take them up again.
        self._finish_retiring = finish_retiring
        self._interval = interval
        self._stopped = Event()
        self._lifecycle = Lock()
        self._thread: Thread | None = None

    def start(self) -> None:
        with self._lifecycle:
            if self._thread is not None:
                raise RuntimeError("acquisition monitor is already started")
            thread = Thread(target=self._run, name="solarr-acquisition-monitor", daemon=True)
            self._thread = thread
            thread.start()

    def shutdown(self) -> None:
        with self._lifecycle:
            thread = self._thread
            if thread is None:
                return
            self._stopped.set()
        thread.join()

    def reconcile(self) -> None:
        """Process one durable snapshot, isolating each acquisition's failure.

        A pass that settled a transfer logs its counts; one that only found
        transfers still downloading stays quiet, because it repeats every
        minute and would bury everything else in the diagnostic log.
        """

        checked = imported = failed = 0
        grabbed: dict[str, str] = {}
        if self._finish_retiring is not None:
            try:
                self._finish_retiring()
            except Exception:
                logger.exception("could not finish unfinished imports")
        for record in self._acquisitions.live():
            if self._stopped.is_set():
                break
            if record.state is not AcquisitionState.GRABBED:
                continue
            try:
                settled = self._imports.import_completed(record.id)
            except LookupError:
                # A person may clear an entry after this cycle took its snapshot.
                continue
            except InterruptedError:
                # Shutting down mid-read: the transfer stays grabbed for the next start.
                continue
            except Exception:
                logger.exception("unexpected acquisition reconciliation failure for %s", record.id)
                continue
            checked += 1
            if settled.state is AcquisitionState.IMPORTED:
                imported += 1
            elif settled.state is AcquisitionState.FAILED:
                failed += 1
                logger.warning(
                    "download failed for %s: %s", settled.query, strip_urls(settled.message)
                )
            elif settled.state is AcquisitionState.GRABBED:
                grabbed[settled.id] = settled.query
        if self._stalls is not None and not self._stopped.is_set():
            try:
                self._stalls.settle(grabbed)
            except Exception:
                logger.exception("could not handle stalled downloads")
        if self._completed is not None and not self._stopped.is_set():
            try:
                self._completed.settle()
            except Exception:
                logger.exception("could not remove finished downloads")
        if self._reachability is not None:
            try:
                self._reachability.settle()
            except Exception:
                # Narration: a fault here must not stop reconciling downloads.
                logger.exception("could not settle download client reachability")
        if imported or failed:
            logger.info(
                "download check: %s checked, %d imported, %d failed, %d still downloading",
                counted(checked, "transfer"),
                imported,
                failed,
                checked - imported - failed,
            )

    def _run(self) -> None:
        while not self._stopped.is_set():
            self.reconcile()
            if self._stopped.wait(self._interval):
                return
