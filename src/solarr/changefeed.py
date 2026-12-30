"""The host's change feed: what a reader's cached answer stopped being true for.

A browser holding a queue page has no way to learn that the queue moved, so
without a push it either polls or shows a dead screen. This is the push, and it
is deliberately the smallest one that works: a scope name, and the opaque target
it happened to when there is one. No payload, no diff, no row.

That is the whole design decision. A feed that carried the new row would be a
second source of truth for it — one the client would have to merge into a page it
paged, filtered and sorted through a read model it does not own — and the two
would disagree the first time either side changed. Carrying only "this is stale"
keeps one truth: the client refetches the read it already knows how to ask for.

The scopes are the *client's* cache vocabulary rather than the host's table
names, for the same reason: naming a table would make the browser translate, and
a translation table is exactly the thing that rots when a read model grows a
join. Nothing here reads a media kind — a target is an opaque owner and key, as
it is everywhere else in core.

Publication is safe from any thread (services write under the coordinator, not
on the event loop) and never blocks: each subscriber holds a bounded buffer that
drops its oldest entries when a slow reader falls behind. A browser on a bad
connection therefore costs the host a few forgotten notifications rather than a
stalled write, and the reader recovers on its next event because every scope
invalidation is a full refetch rather than an increment.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from enum import StrEnum
from threading import Lock

from solarr.events import (
    AcquisitionGrabbed,
    AcquisitionRemoved,
    AcquisitionUpdated,
    DomainEvent,
    EventBus,
    EventSubscription,
    ImportCompleted,
    ItemFileChanged,
    MediaKindSwitched,
    RequestsSwitched,
    SearchOperationChanged,
    TargetAdded,
    TargetMonitoringChanged,
    TargetRefreshed,
    TargetRemoved,
)
from solarr.media import LibraryTarget

__all__ = [
    "ChangeEvent",
    "ChangeFeed",
    "ChangeScope",
    "ChangeSubscription",
    "publish_changes",
]

#: How many notifications one subscriber may fall behind by before its oldest
#: are dropped. Generous enough that an ordinary burst — an import fanning out
#: to five scopes — is never truncated, small enough that a browser that stopped
#: reading cannot grow the host's memory.
DEFAULT_CAPACITY = 256


class ChangeScope(StrEnum):
    """One family of client-cached reads, named as the client keys it.

    These are the query-key roots the web client already uses, so a subscriber
    invalidates what it is told rather than interpreting what it was sent.
    """

    QUEUE = "queue"
    HISTORY = "history"
    OVERVIEW = "overview"
    LIBRARY = "library"
    CALENDAR = "calendar"
    TARGET = "target"
    #: The recent-activity read moved past the reader's cursor. A
    #: nudge like every other scope: the events themselves are fetched from
    #: that read, so they have one source and one path (ADR-0037 amendment).
    ACTIVITY = "activity"
    #: An optional kind was switched: the kinds, and the lists they narrow.
    MEDIA_KINDS = "media-kinds"
    #: Requests were switched on or off: the session and request reads follow.
    REQUESTS = "requests"


@dataclass(frozen=True, slots=True)
class ChangeEvent:
    """One scope of one reader's cache, declared stale.

    ``seq`` is per-feed and monotonic, which is what lets a reader tell a
    reconnection's replay-free gap from a quiet host: it is a diagnostic, not a
    cursor, because there is no history to resume from.

    ``owner`` and ``key`` are set together or not at all. They carry the target
    a target-scoped change happened to, opaque exactly as core holds it.
    """

    seq: int
    scope: ChangeScope
    owner: str | None = None
    key: str | None = None


class ChangeSubscription:
    """One reader's bounded view of the feed, drained from the event loop.

    Buffered rather than awaited per event: the publisher is a synchronous write
    path that must not learn how many browsers are attached, let alone wait for
    the slowest of them.
    """

    def __init__(self, loop: asyncio.AbstractEventLoop, capacity: int) -> None:
        self._loop = loop
        self._pending: deque[ChangeEvent] = deque(maxlen=capacity)
        self._lock = Lock()
        self._signal = asyncio.Event()
        self._dropped = 0
        self._closed = False

    @property
    def closed(self) -> bool:
        """Whether the feed has ended this reader's stream."""

        with self._lock:
            return self._closed

    def close(self) -> None:
        """End this reader's stream, from any thread: its next wait returns now."""

        with self._lock:
            self._closed = True
        with suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self._signal.set)

    @property
    def dropped(self) -> int:
        """How many notifications this reader was too slow to be told about."""

        with self._lock:
            return self._dropped

    def offer(self, event: ChangeEvent) -> None:
        """Buffer one event. Called by the feed, from whichever thread published.

        Drop-oldest rather than block or grow: the newest facts are the ones a
        reader is about to refetch anyway, and an unbounded buffer behind a
        browser that stopped reading is a leak with a user-controlled size.
        """

        with self._lock:
            if len(self._pending) == self._pending.maxlen:
                self._dropped += 1
            self._pending.append(event)
        # The loop this subscription belongs to may be gone; the reader it fed
        # is gone with it, and its buffer is about to be discarded.
        with suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self._signal.set)

    def drain(self) -> tuple[ChangeEvent, ...]:
        """Take everything buffered so far, oldest first."""

        drained, _ = self._drain_state()
        return drained

    def _drain_state(self) -> tuple[tuple[ChangeEvent, ...], bool]:
        with self._lock:
            drained = tuple(self._pending)
            self._pending.clear()
            return drained, self._closed

    async def next(self, timeout: float) -> tuple[ChangeEvent, ...]:  # noqa: ASYNC109 -- keepalive wait
        """Everything buffered, waiting up to ``timeout`` seconds for the first.

        An empty tuple means the wait expired with nothing to say, which is the
        transport's cue to send a keepalive rather than an event.
        """

        # Clear before inspecting state so a wakeup arriving right after the
        # drain/closed check cannot be wiped before waiting.
        self._signal.clear()
        drained, closed = self._drain_state()
        if drained or closed:
            return drained
        try:
            await asyncio.wait_for(self._signal.wait(), timeout)
        except TimeoutError:
            return self.drain()
        return self.drain()


class ChangeFeed:
    """Fanout of cache-invalidation notices to every attached reader."""

    def __init__(self, capacity: int = DEFAULT_CAPACITY) -> None:
        if capacity < 1:
            raise ValueError("change feed capacity must be positive")
        self._capacity = capacity
        self._lock = Lock()
        self._sequence = 0
        self._subscribers: list[ChangeSubscription] = []
        self._closed = False

    @property
    def subscribers(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def publish(
        self, scopes: Iterable[ChangeScope], target: LibraryTarget | None = None
    ) -> tuple[ChangeEvent, ...]:
        """Declare one write's scopes stale, in the order given.

        ``target`` is attached only to :attr:`ChangeScope.TARGET`: a queue that
        moved is stale for every reader, and narrowing it to the target that
        moved would leave a reader looking at the whole queue holding a page the
        host knows is wrong.
        """

        published: list[ChangeEvent] = []
        with self._lock:
            for scope in scopes:
                self._sequence += 1
                published.append(
                    ChangeEvent(
                        self._sequence,
                        scope,
                        None if scope is not ChangeScope.TARGET or target is None else target.owner,
                        None if scope is not ChangeScope.TARGET or target is None else target.key,
                    )
                )
            subscribers = tuple(self._subscribers)
        for subscriber in subscribers:
            for event in published:
                subscriber.offer(event)
        return tuple(published)

    def close(self) -> None:
        """End every reader's stream, and any opened from now on.

        Called as the host shuts down. An open stream otherwise holds its
        connection until the process is killed: the server waits for every
        connection to close, so the application's own shutdown never ran, and
        a stream torn down from outside could log FastAPI's keepalive task
        failing. A stream that ends from inside closes as any finished
        response does; a browser reconnects to whichever host answers next.
        """

        with self._lock:
            self._closed = True
            subscribers = tuple(self._subscribers)
        for subscriber in subscribers:
            subscriber.close()

    @contextmanager
    def subscribe(self) -> Generator[ChangeSubscription]:
        """Attach one reader for the duration of its stream."""

        subscription = ChangeSubscription(asyncio.get_running_loop(), self._capacity)
        with self._lock:
            self._subscribers.append(subscription)
            if self._closed:
                subscription.close()
        try:
            yield subscription
        finally:
            with self._lock:
                self._subscribers = [
                    existing for existing in self._subscribers if existing is not subscription
                ]


# The one place that says which reads a domain fact invalidates. It lives beside
# the feed rather than in each service so that adding a scope is one edit here,
# and so no service has to know what a browser caches.
_TARGET_SHAPE = (
    ChangeScope.LIBRARY,
    ChangeScope.OVERVIEW,
    ChangeScope.CALENDAR,
    ChangeScope.TARGET,
)
_ACQUISITION_SHAPE = (
    ChangeScope.QUEUE,
    ChangeScope.HISTORY,
    ChangeScope.OVERVIEW,
    ChangeScope.TARGET,
    ChangeScope.ACTIVITY,
)


def publish_changes(events: EventBus, feed: ChangeFeed) -> tuple[EventSubscription, ...]:
    """Translate host domain events into cache-invalidation notices.

    The feed is a subscriber of the existing bus rather than a second
    publication the services perform: a write already announces what it did, and
    making every write announce it twice is how the two drift apart.
    """

    def switched(_event: MediaKindSwitched) -> None:
        # Which reads leave out an off kind is the client's to know.
        feed.publish((ChangeScope.MEDIA_KINDS,))

    def requests_switched(_event: RequestsSwitched) -> None:
        feed.publish((ChangeScope.REQUESTS,))

    def announce[EventT: DomainEvent](
        event_type: type[EventT],
        scopes: tuple[ChangeScope, ...],
        target_of: Callable[[EventT], LibraryTarget],
    ) -> EventSubscription:
        def handler(event: EventT) -> None:
            feed.publish(scopes, target_of(event))

        return events.subscribe(event_type, handler)

    return (
        events.subscribe(MediaKindSwitched, switched),
        events.subscribe(RequestsSwitched, requests_switched),
        announce(TargetAdded, _TARGET_SHAPE, lambda event: event.record.target),
        announce(TargetRemoved, _TARGET_SHAPE, lambda event: event.target),
        announce(TargetMonitoringChanged, _TARGET_SHAPE, lambda event: event.target),
        announce(TargetRefreshed, _TARGET_SHAPE, lambda event: event.target),
        announce(
            ItemFileChanged,
            (ChangeScope.LIBRARY, ChangeScope.TARGET),
            lambda event: event.target,
        ),
        announce(AcquisitionGrabbed, _ACQUISITION_SHAPE, lambda event: event.record.target),
        announce(AcquisitionUpdated, _ACQUISITION_SHAPE, lambda event: event.record.target),
        announce(AcquisitionRemoved, _ACQUISITION_SHAPE, lambda event: event.record.target),
        announce(SearchOperationChanged, (ChangeScope.ACTIVITY,), lambda event: event.target),
        # An import is the one fact that changes both halves at once: the queue
        # entry finished, and what is on disk for the target is now different.
        announce(
            ImportCompleted,
            (*_ACQUISITION_SHAPE, ChangeScope.LIBRARY),
            lambda event: event.record.target,
        ),
    )
