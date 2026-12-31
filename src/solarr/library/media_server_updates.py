"""Tell media servers which title folders changed, so new files show up there.

A season pack imports file by file and a rename touches a whole series, so
changes are gathered until the library is quiet for a moment and each server is
asked once. An update is a convenience: it never delays or fails the change it
reports, and one still waiting when Solarr stops for good is left to the
server's own scan.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Condition, Thread
from time import monotonic
from typing import Protocol

from solarr.events import EventBus, EventSubscription, ImportCompleted, ItemFileChanged
from solarr.media import LibraryTarget

__all__ = ["MediaServerUpdates"]

logger = logging.getLogger(__name__)


class UpdatingServers(Protocol):
    def update_keys(self, kind: str) -> tuple[str, ...]: ...

    def update_library(self, key: str, paths: tuple[str, ...]) -> tuple[str, ...]: ...


@dataclass(slots=True)
class _Update:
    """What one server is still to be told."""

    due: float
    paths: set[str] = field(default_factory=set[str])
    attempts: int = 0


class MediaServerUpdates:
    """One worker that gathers changed titles and delivers them per server.

    ``folder_of`` names a title's external kind and folder, or None when there
    is nothing to report for it.
    """

    def __init__(
        self,
        servers: UpdatingServers,
        folder_of: Callable[[LibraryTarget], tuple[str, str] | None],
        *,
        quiet: float = 10.0,
        longest: float = 60.0,
        retry: float = 60.0,
        attempts: int = 10,
    ) -> None:
        self._servers = servers
        self._folder_of = folder_of
        self._quiet = quiet
        self._longest = longest
        self._retry = retry
        self._attempts = attempts
        self._changed = Condition()
        self._targets: set[LibraryTarget] = set()
        self._first = 0.0
        self._last = 0.0
        self._stopped = False
        self._thread: Thread | None = None
        #: The worker's own, by server.
        self._updates: dict[str, _Update] = {}
        self._events: EventBus | None = None
        self._subscriptions: tuple[EventSubscription, ...] = ()

    def subscribe(self, events: EventBus) -> None:
        def imported(event: ImportCompleted) -> None:
            self.submit(event.record.target)

        def changed(event: ItemFileChanged) -> None:
            self.submit(event.target)

        self._events = events
        self._subscriptions = (
            events.subscribe(ImportCompleted, imported),
            events.subscribe(ItemFileChanged, changed),
        )

    def submit(self, target: LibraryTarget) -> None:
        with self._changed:
            if self._stopped:
                return
            self._last = monotonic()
            if not self._targets:
                self._first = self._last
            self._targets.add(target)
            if self._thread is None:
                self._thread = Thread(
                    target=self._work, name="solarr-media-server-updates", daemon=True
                )
                self._thread.start()
            self._changed.notify()

    def shutdown(self) -> None:
        """Stop, after asking each server once more for what it was not told yet."""

        if self._events is not None:
            for subscription in self._subscriptions:
                self._events.unsubscribe(subscription)
            self._subscriptions = ()
        with self._changed:
            self._stopped = True
            self._changed.notify()
        if self._thread is not None:
            self._thread.join()

    def _work(self) -> None:
        while True:
            with self._changed:
                while not self._stopped and (wait := self._wait()) != 0.0:
                    self._changed.wait(wait)
                stopped = self._stopped
                targets: set[LibraryTarget] = set()
                if stopped or self._gathered() <= monotonic():
                    targets, self._targets = self._targets, targets
            try:
                self._gather(targets)
                self._deliver(last=stopped)
            except Exception:
                logger.exception("media servers could not be told about changed files")
            if stopped:
                return

    def _gathered(self) -> float:
        """When the changes at hand are sent: once it is quiet, or it has been long enough."""

        if not self._targets:
            return float("inf")
        return min(self._last + self._quiet, self._first + self._longest)

    def _wait(self) -> float | None:
        """Seconds until there is work: None for no work in sight."""

        due = min([self._gathered(), *(update.due for update in self._updates.values())])
        return None if due == float("inf") else max(0.0, due - monotonic())

    def _gather(self, targets: set[LibraryTarget]) -> None:
        now = monotonic()
        keys: dict[str, tuple[str, ...]] = {}
        for target in targets:
            try:
                found = self._folder_of(target)
                if found is None:
                    continue
                kind, path = found
                if kind not in keys:
                    keys[kind] = self._servers.update_keys(kind)
            except Exception:
                logger.exception("the folder of a changed title could not be read")
                continue
            for key in keys[kind]:
                # A server that is busy keeps its wait and gets both at once.
                update = self._updates.setdefault(key, _Update(now))
                update.paths.add(path)
                # Given up on only once nothing new has come for a while.
                update.attempts = 0

    def _deliver(self, *, last: bool) -> None:
        now = monotonic()
        for key, update in list(self._updates.items()):
            if update.due > now and not last:
                continue
            update.attempts += 1
            try:
                left = self._servers.update_library(key, tuple(sorted(update.paths)))
                # Only what was asked: a plugin does not add to it.
                update.paths.intersection_update(left)
                problem = f"media server {key!r} stayed busy"
            except Exception as error:  # noqa: BLE001 -- one server never keeps the others waiting
                problem = str(error)
                if update.attempts == 1:
                    logger.warning("%s; trying again", problem)
            if update.paths and not last and update.attempts < self._attempts:
                update.due = monotonic() + self._retry
                continue
            del self._updates[key]
            if update.paths:
                logger.warning(
                    "%s; its library was not updated for %d changed title(s)",
                    problem,
                    len(update.paths),
                )
