"""What the host did, as INFO lines in the diagnostic log (ADR-0049).

One subscriber on the domain event bus turns grabs, imports and library edits
into log records; the ring buffer redacts them at capture like any other
record. Nothing here reads a media kind: a target is named by whatever title
and item labels the library reports for it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from time import monotonic

from solarr.events import (
    AcquisitionGrabbed,
    EventBus,
    EventSubscription,
    ImportCompleted,
    TargetAdded,
    TargetMonitoringChanged,
    TargetRemoved,
)
from solarr.media import LibraryTarget, TargetPresentation, describe_items, item_summary
from solarr.storage.activity import ActivityCursor, ActivityKind, ActivityRow, ActivityStore

logger = logging.getLogger(__name__)

type TargetNames = Callable[[LibraryTarget], TargetPresentation | None]
type ProviderName = Callable[[str], str]

# One edit of a series' episodes announces each episode; within this window
# after a target's line, its repeats are that one line.
MONITORING_BURST = 2.0


class ActivityLog:
    """Logs each domain event a person would call activity.

    ``names`` returns a target as its module presents it, or None once the
    target is gone; an unnamed target is written as ``owner/key``.
    ``indexer_name`` and ``client_name`` turn a configured instance's key into
    the name a person gave it.
    """

    def __init__(
        self,
        events: EventBus,
        names: TargetNames,
        *,
        clock: Callable[[], float] = monotonic,
        indexer_name: ProviderName = str,
        client_name: ProviderName = str,
    ) -> None:
        self._events = events
        self._names = names
        self._indexer_name = indexer_name
        self._client_name = client_name
        self._clock = clock
        self._subscriptions: list[EventSubscription] = []
        self._burst_lock = Lock()
        # When each recently logged target's line was written; a fixed window
        # per target, so interleaved edits of two targets still collapse.
        self._monitoring_logged: dict[LibraryTarget, float] = {}

    def attach(self) -> None:
        subscribe = self._events.subscribe
        self._subscriptions = [
            subscribe(TargetAdded, self._added),
            subscribe(TargetRemoved, self._removed),
            subscribe(TargetMonitoringChanged, self._monitoring),
            subscribe(AcquisitionGrabbed, self._grabbed),
            subscribe(ImportCompleted, self._imported),
        ]

    def detach(self) -> None:
        for subscription in self._subscriptions:
            self._events.unsubscribe(subscription)
        self._subscriptions = []

    def _subject(self, target: LibraryTarget, item_keys: tuple[str, ...] = ()) -> str:
        try:
            named = self._names(target)
        except Exception:  # noqa: BLE001 -- naming is narration, never a failure
            named = None
        if named is None:
            return f"{target.owner}/{target.key}"
        if _whole(named, item_keys):
            return named.title
        return f"{named.title} {describe_items(named.items, item_keys, names=False)}"

    def _added(self, event: TargetAdded) -> None:
        logger.info("added %s to the library", event.record.title)

    def _removed(self, event: TargetRemoved) -> None:
        name = event.title or f"{event.target.owner}/{event.target.key}"
        logger.info("removed %s from the library", name)

    def _monitoring(self, event: TargetMonitoringChanged) -> None:
        now = self._clock()
        with self._burst_lock:
            logged = self._monitoring_logged
            for target, at in tuple(logged.items()):
                if now - at >= MONITORING_BURST:
                    del logged[target]
            if event.target in logged:
                return
            logged[event.target] = now
        logger.info("monitoring changed for %s", self._subject(event.target))

    def _grabbed(self, event: AcquisitionGrabbed) -> None:
        record = event.record
        logger.info(
            "grabbed %s for %s (indexer %s, client %s)",
            "a release" if record.release is None else record.release.title,
            self._subject(record.target, record.item_keys),
            _provider(self._indexer_name, record.indexer),
            _provider(self._client_name, record.download_client),
        )

    def _imported(self, event: ImportCompleted) -> None:
        record = event.record
        logger.info(
            "imported %s%s for %s",
            "an upgrade " if event.is_upgrade else "",
            "a release" if record.release is None else record.release.title,
            self._subject(record.target, record.item_keys),
        )


def _provider(name: ProviderName, key: str | None) -> str | None:
    if key is None:
        return None
    try:
        return name(key)
    except Exception:  # noqa: BLE001 -- naming is narration, never a failure
        return key


# -- recent activity read ---------------------------------------


@dataclass(frozen=True, slots=True)
class ActivityEntry:
    """One recent event as a reader sees it: named by title, never by id.

    ``title`` is the target's title, or the release's once the target is gone;
    ``target`` is None then, since there is no page left to link to. A
    download removed from the queue since has no name at all: ``title`` is
    empty and ``acquisition_id`` None, and the client words it as such.
    """

    id: str
    kind: ActivityKind
    at: datetime
    target: LibraryTarget | None
    title: str
    items: tuple[str, ...]
    item_summary: str
    acquisition_id: str | None
    message: str


@dataclass(frozen=True, slots=True)
class ActivityAnswer:
    events: tuple[ActivityEntry, ...]
    cursor: ActivityCursor
    more: bool


class RecentActivity:
    """The recent-activity read: what happened since a cursor.

    Rows come from the records the host already keeps (``ActivityStore``);
    this names them the way the activity log does, through ``names``.
    """

    def __init__(
        self,
        store: ActivityStore,
        names: TargetNames,
        *,
        hidden: Callable[[], Collection[str]] = frozenset,
    ) -> None:
        self._store = store
        self._names = names
        #: The owners whose events are not answered.
        self._hidden = hidden

    def read(self, since: ActivityCursor | None, limit: int) -> ActivityAnswer:
        rows, cursor, more = self._store.read(since, limit, excluding=self._hidden())
        named: dict[LibraryTarget, TargetPresentation | None] = {}
        events: list[ActivityEntry] = []
        for row in rows:
            entry = self._entry(row, named)
            if entry is not None:
                events.append(entry)
        return ActivityAnswer(tuple(events), cursor, more)

    def _named(
        self,
        target: LibraryTarget,
        cache: dict[LibraryTarget, TargetPresentation | None],
    ) -> TargetPresentation | None:
        if target not in cache:
            try:
                cache[target] = self._names(target)
            except Exception:  # noqa: BLE001 -- naming is narration, never a failure
                cache[target] = None
        return cache[target]

    def _entry(
        self,
        row: ActivityRow,
        cache: dict[LibraryTarget, TargetPresentation | None],
    ) -> ActivityEntry | None:
        if row.target is None:
            # The download was removed from the queue since; nothing names it,
            # and the reader says so rather than show an id.
            return ActivityEntry(row.id, row.kind, row.at, None, "", (), "", None, row.message)
        known = self._named(row.target, cache)
        if known is None:
            # A title removed since: the release still says what it was. A
            # search names nothing else, so it is not news any more.
            if row.release_title is None:
                return None
            return ActivityEntry(
                row.id,
                row.kind,
                row.at,
                None,
                row.release_title,
                (),
                "",
                row.acquisition_id,
                row.message,
            )
        return ActivityEntry(
            row.id,
            row.kind,
            row.at,
            row.target,
            known.title,
            _labels(known, row.item_keys),
            "" if _whole(known, row.item_keys) else item_summary(known, row.item_keys),
            row.acquisition_id,
            row.message,
        )


def _whole(named: TargetPresentation, item_keys: tuple[str, ...]) -> bool:
    """A movie's one edition or a whole-series pack, which is just the title."""

    return not item_keys or set(item_keys) >= {item.item.key for item in named.items}


def _labels(named: TargetPresentation, item_keys: tuple[str, ...]) -> tuple[str, ...]:
    if _whole(named, item_keys):
        return ()
    labels = {item.item.key: item.label for item in named.items}
    return tuple(labels[key] for key in item_keys if key in labels)
