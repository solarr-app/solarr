"""In-process publication of host-owned domain events.

Subscribers are expected to enqueue work and return immediately. Publication is
synchronous so event order is explicit, while subscriber failures are isolated
from both the publisher and the remaining subscribers.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from typing import Any, Protocol, cast

from solarr.media import AudiobookRecord, LibraryTarget, MovieRecord, TvRecord
from solarr.queue import AcquisitionRecord
from solarr.transaction import after_commit

__all__ = [
    "AcquisitionGrabbed",
    "AcquisitionRemoved",
    "AcquisitionUpdated",
    "DomainEvent",
    "EventBus",
    "EventSubscription",
    "ImportCompleted",
    "ItemFileChanged",
    "MediaKindSwitched",
    "RequestsSwitched",
    "SearchOperationChanged",
    "TargetAdded",
    "TargetMonitoringChanged",
    "TargetRefreshed",
    "TargetRemoved",
]

logger = logging.getLogger(__name__)


class DomainEvent(Protocol):
    """Marker protocol for native host events."""


@dataclass(frozen=True, slots=True)
class TargetAdded:
    record: MovieRecord | TvRecord | AudiobookRecord


@dataclass(frozen=True, slots=True)
class AcquisitionGrabbed:
    record: AcquisitionRecord


@dataclass(frozen=True, slots=True)
class ImportCompleted:
    record: AcquisitionRecord
    is_upgrade: bool = False
    source_path: str = ""


@dataclass(frozen=True, slots=True)
class AcquisitionUpdated:
    """One acquisition's durable state or diagnosis changed in place.

    Distinct from :class:`AcquisitionGrabbed`, which is the entry appearing:
    a poll that only moved the message is still a fact a reader watching the
    queue is entitled to see.
    """

    record: AcquisitionRecord


@dataclass(frozen=True, slots=True)
class AcquisitionRemoved:
    """One queue entry was cleared. History keeps what happened to it."""

    record: AcquisitionRecord


@dataclass(frozen=True, slots=True)
class MediaKindSwitched:
    """An optional media kind was switched on or off, and the switch is saved."""

    owner: str


@dataclass(frozen=True, slots=True)
class RequestsSwitched:
    """Requests were switched on or off, and the switch is saved."""


@dataclass(frozen=True, slots=True)
class TargetRemoved:
    """A library target and every host-owned fact keyed on it are gone.

    ``title`` is the name it had, read before removal: nothing can look it up
    afterwards. Empty when the remover could not name it.
    """

    target: LibraryTarget
    title: str = ""


@dataclass(frozen=True, slots=True)
class TargetRefreshed:
    """A target's catalog and metadata were read again from its provider (ADR-0056)."""

    target: LibraryTarget


@dataclass(frozen=True, slots=True)
class TargetMonitoringChanged:
    """What the host watches for one target, or for its items, was edited."""

    target: LibraryTarget


@dataclass(frozen=True, slots=True)
class ItemFileChanged:
    """What is present on disk for one item was recorded or forgotten.

    One event for both directions: a reader refetches either way, and "a file
    appeared" and "a file was forgotten" are the same instruction to a cache.
    """

    target: LibraryTarget
    item_key: str


@dataclass(frozen=True, slots=True)
class SearchOperationChanged:
    """A search for one target started or finished.

    Which searches are running is part of what a reader is shown, and a search
    that grabbed nothing leaves no acquisition to announce it.
    """

    target: LibraryTarget


type EventHandler[EventT: DomainEvent] = Callable[[EventT], None]


@dataclass(frozen=True, slots=True)
class EventSubscription:
    """Opaque handle used to remove one exact subscription."""

    token: int


@dataclass(frozen=True, slots=True)
class _Subscriber:
    token: int
    event_type: type[Any]
    handler: Callable[[Any], None]


class EventBus:
    """Thread-safe synchronous event fanout in subscription order."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._next_token = 1
        self._subscribers: list[_Subscriber] = []

    def subscribe[EventT: DomainEvent](
        self, event_type: type[EventT], handler: EventHandler[EventT]
    ) -> EventSubscription:
        with self._lock:
            token = self._next_token
            self._next_token += 1
            self._subscribers.append(
                _Subscriber(token, event_type, cast(Callable[[Any], None], handler))
            )
        return EventSubscription(token)

    def unsubscribe(self, subscription: EventSubscription) -> None:
        with self._lock:
            self._subscribers = [
                subscriber
                for subscriber in self._subscribers
                if subscriber.token != subscription.token
            ]

    def publish(self, event: DomainEvent) -> None:
        """Deliver ``event``; inside a host write, once that write commits.

        A subscriber on another thread reads the committed state, so an event
        for a change still in an open transaction would let it read
        the state before the change; one for a write rolled back is dropped.
        """

        if not after_commit(lambda: self._deliver(event)):
            self._deliver(event)

    def _deliver(self, event: DomainEvent) -> None:
        with self._lock:
            subscribers = tuple(
                subscriber
                for subscriber in self._subscribers
                if isinstance(event, subscriber.event_type)
            )
        for subscriber in subscribers:
            try:
                subscriber.handler(event)
            except Exception:
                # The diagnostic log keeps message text only, so what failed is
                # named in it rather than in ``extra``.
                logger.exception(
                    "%s subscriber %s failed",
                    type(event).__name__,
                    getattr(subscriber.handler, "__qualname__", subscriber.token),
                )
