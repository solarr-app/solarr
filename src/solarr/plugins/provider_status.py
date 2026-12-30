"""Escalating failure back-off for plugin instances (ADR-0059).

A port of upstream's ``ProviderStatusServiceBase``: each failure raises an
instance's escalation level and disables it for that level's period, each
success lowers the level by one and lifts the disable, and failures in the
first fifteen minutes after startup neither escalate nor disable for longer
than five minutes. Statuses live in memory, written through to the database,
so the per-call success check costs no query and a restart keeps the back-off.

An instance stands in one of four states, derived from its status and never
stored (:func:`backoff_state`). The fourth is upstream's too, though
upstream never names it: a disable that lapsed without a success leaves the
instance asked again, while a further failure is still the same outage.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from threading import Lock

from solarr.storage.provider_status import ProviderStatus, ProviderStatusStore

__all__ = [
    "ESCALATION_BACKOFF",
    "BackoffState",
    "ProviderStatusService",
    "backoff_state",
    "status_payload",
]

logger = logging.getLogger(__name__)

#: Upstream's ``EscalationBackOff.Periods``, in seconds, indexed by level.
ESCALATION_BACKOFF = (0, 60, 300, 900, 1800, 3600, 10800, 21600, 43200, 86400)

#: Upstream's ``MinimumTimeSinceStartup``.
STARTUP_GRACE = timedelta(minutes=15)


class BackoffState(StrEnum):
    """Where one instance stands in its back-off."""

    #: No failure stands against it.
    HEALTHY = "healthy"
    #: Failures stand, but it is asked: inside a grace window, or a success
    #: lowered its level and lifted the disable.
    FAILING = "failing"
    #: Skipped until ``disabled_until``.
    DISABLED = "disabled"
    #: The disable lapsed without a success. Asked again, as
    #: :meth:`ProviderStatusService.blocked` leaves it out; a further failure
    #: escalates from its level and logs as the same outage, not a new one.
    EXPIRED = "expired"


def backoff_state(status: ProviderStatus, now: datetime) -> BackoffState:
    """The state ``status`` puts its instance in at ``now``.

    A disable ends at ``disabled_until`` itself: from that instant the
    instance is expired, and asked again.
    """

    if status.escalation_level == 0:
        return BackoffState.HEALTHY
    if status.disabled_until is None:
        return BackoffState.FAILING
    if status.disabled_until > now:
        return BackoffState.DISABLED
    return BackoffState.EXPIRED


def _period(level: int) -> timedelta:
    return timedelta(seconds=ESCALATION_BACKOFF[level])


class ProviderStatusService:
    """One plugin kind's back-off, named in log lines by ``kind_label``."""

    def __init__(
        self,
        store: ProviderStatusStore,
        *,
        kind_label: str,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        started: datetime | None = None,
        maximum_level: int = len(ESCALATION_BACKOFF) - 1,
        minimum_since_initial_failure: timedelta = timedelta(0),
    ) -> None:
        self._store = store
        self._kind_label = kind_label
        self._now = now
        self._started = started if started is not None else now()
        self._maximum_level = maximum_level
        self._minimum_since_initial_failure = minimum_since_initial_failure
        self._lock = Lock()
        self._write_lock = Lock()
        self._statuses = store.all()
        # Keys removed since start: an outcome still arriving for one (a search
        # in flight at removal) is not recorded, so a re-added instance with
        # the same key does not inherit a back-off.
        self._forgotten: set[str] = set()

    def now(self) -> datetime:
        return self._now()

    def get(self, key: str) -> ProviderStatus:
        with self._lock:
            return self._statuses.get(key, ProviderStatus(key))

    def all(self) -> tuple[ProviderStatus, ...]:
        with self._lock:
            return tuple(self._statuses.values())

    def blocked(self, keys: Iterable[str]) -> dict[str, datetime]:
        """Each of ``keys`` disabled now, with when it may be asked again."""

        now = self._now()
        with self._lock:
            statuses = [self._statuses.get(key) for key in keys]
        return {
            status.key: status.disabled_until
            for status in statuses
            if status is not None
            and status.disabled_until is not None
            and backoff_state(status, now) is BackoffState.DISABLED
        }

    def record_success(self, key: str, name: Callable[[], str]) -> None:
        """Lower ``key``'s level by one; ``name`` is read only when that changes anything."""

        with self._lock:
            status = self._statuses.get(key)
            if status is None or status.escalation_level == 0 or key in self._forgotten:
                return
            recovered = status.disabled_until is not None
            self._statuses[key] = replace(
                status, escalation_level=status.escalation_level - 1, disabled_until=None
            )
        self._persist(key)
        if recovered:
            logger.info(
                "%s %r answers again after failures since %s",
                self._kind_label,
                name(),
                _when(status.initial_failure),
            )

    def _persist(self, key: str) -> None:
        """Write ``key``'s current status, best effort.

        The back-off must never fail the search or feed read that reported
        the outcome: a locked database is logged and the next change of the
        status writes it again. Writes are serialized apart from the cache
        lock, and each writes the newest status, so a slow write never holds
        up a search and an older status never lands after a newer one.
        """

        with self._write_lock:
            with self._lock:
                status = self._statuses.get(key)
            if status is None:
                return
            try:
                self._store.save(status)
            except Exception as error:  # noqa: BLE001 -- a lost write only shortens the memory
                logger.warning(
                    "%s back-off for %r was not saved: %s: %s",
                    self._kind_label,
                    key,
                    type(error).__name__,
                    error,
                )

    def record_failure(self, key: str, name: Callable[[], str]) -> None:
        now = self._now()
        with self._lock:
            if key in self._forgotten:
                return
            status = self._statuses.get(key, ProviderStatus(key))
            # Disabled or lapsed: the same outage, so only its first failure
            # reaches the log as one.
            failing = backoff_state(status, now) in {BackoffState.DISABLED, BackoffState.EXPIRED}
            level = status.escalation_level
            initial = status.initial_failure
            escalate = True
            if level == 0 or initial is None:
                initial = now
                level = 1
                escalate = False
            in_startup_grace = self._started + STARTUP_GRACE > now
            in_grace = initial + self._minimum_since_initial_failure > now
            if escalate and not in_grace and not in_startup_grace:
                level = min(self._maximum_level, level + 1)
            disabled_until = status.disabled_until
            if not in_grace:
                disabled_until = now + _period(min(self._maximum_level, level))
            if in_startup_grace and disabled_until is not None:
                disabled_until = min(disabled_until, now + _period(2))
            self._statuses[key] = ProviderStatus(key, level, initial, now, disabled_until)
        self._persist(key)
        if disabled_until is None:
            return
        if not failing:
            # One line per outage: further failures only move the date.
            logger.warning(
                "%s %r is failing and is skipped until %s",
                self._kind_label,
                name(),
                _when(disabled_until),
            )
        else:
            logger.debug(
                "%s %r failed again (level %d) and is skipped until %s",
                self._kind_label,
                name(),
                level,
                _when(disabled_until),
            )

    def forget(self, key: str) -> None:
        """Drop a removed instance's status, as upstream does on ``ProviderDeletedEvent``."""

        with self._write_lock:
            with self._lock:
                known = self._statuses.pop(key, None) is not None
                self._forgotten.add(key)
            if known:
                self._store.forget(key)

    def remember(self, key: str) -> None:
        """Record outcomes for ``key`` again: an instance was added under it."""

        with self._lock:
            self._forgotten.discard(key)


def _when(value: datetime | None) -> str:
    return "an unknown time" if value is None else value.isoformat(timespec="seconds")


def status_payload(status: ProviderStatus, name: str, disabled: bool) -> Mapping[str, object]:
    def iso(value: datetime | None) -> str | None:
        return None if value is None else value.isoformat()

    return {
        "key": status.key,
        "name": name,
        "disabled": disabled,
        "escalation_level": status.escalation_level,
        "initial_failure": iso(status.initial_failure),
        "most_recent_failure": iso(status.most_recent_failure),
        "disabled_until": iso(status.disabled_until),
    }
