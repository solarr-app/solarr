"""What became of a request, and how much of a title is there (issue #106).

Statuses, dates and holdings are worked out on each read from what the host
already holds: nothing is stored and no source is asked. A person's list is
polled, so the facts every row shares are read once per call and each title
once, however many of its parts were requested.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy.exc import SQLAlchemyError

from solarr.acquisition.availability import AvailabilityGate
from solarr.acquisition.search_operations import SearchOperation
from solarr.acquisition.upgrades import ItemFileService
from solarr.files.item_state import live_items, unreleased_items, whole_files
from solarr.files.records import ItemFile
from solarr.imports.unit import unresolved_items
from solarr.library.media_types import MediaTypeRegistry
from solarr.library.readmodel import release_dates
from solarr.library.service import LibraryDetailService, TargetDetails
from solarr.media import Availability, LibraryTarget, RequestableModule, requestable_module
from solarr.media.presentation import ItemPresentation, presented_items
from solarr.queue import AcquisitionRecord
from solarr.storage.import_journal import ImportJournalStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.requests import RequestStore, TitleRequest
from solarr_plugin_api import MetadataResult

__all__ = [
    "Holding",
    "OperatorTargetState",
    "OperatorTargetStatus",
    "RequestCalendarEntry",
    "RequestState",
    "RequestStatus",
    "RequestStatusService",
]

logger = logging.getLogger(__name__)

RequestStatus = Literal[
    "removed",
    "available",
    "on_hold",
    "downloading",
    "searching",
    "partly_available",
    "not_out_yet",
    "not_found_yet",
]


@dataclass(frozen=True, slots=True)
class RequestState:
    status: RequestStatus
    #: Available, and listed items are still to come.
    so_far: bool
    #: Items with a whole file.
    files: int
    #: All listed items of the part.
    items: int
    #: With ``not_out_yet``, when known.
    expected: date | None
    #: Transfer progress (0..1) while ``downloading``, when observed.
    progress: float | None = None


OperatorTargetStatus = Literal[
    "removing",
    "downloading",
    "searching",
    "partly_available",
    "available",
    "monitored",
    "unmonitored",
]


@dataclass(frozen=True, slots=True)
class OperatorTargetState:
    """One held title's operator-facing status derived from a single snapshot."""

    status: OperatorTargetStatus
    #: Available, and listed items are still to come.
    so_far: bool
    #: Items with a whole file.
    files: int
    #: All listed items of the title.
    items: int


@dataclass(frozen=True, slots=True)
class Holding:
    """How much of a title, or of one part of it, is there to watch or hear."""

    status: Literal["available", "partly_available"]
    #: Available, and listed items are still to come.
    so_far: bool
    #: Items with a whole file.
    files: int
    #: All listed items that can be requested.
    items: int


@dataclass(frozen=True, slots=True)
class RequestCalendarEntry:
    request: TitleRequest
    on: date
    #: The item in its module's words, for a divided title.
    label: str | None
    available: bool


_REMOVED = RequestState("removed", False, 0, 0, None)
#: What a title that cannot be read shows; the reason is in the log.
_UNREADABLE = RequestState("not_found_yet", False, 0, 0, None)


@dataclass(frozen=True, slots=True)
class _Title:
    """One held title, as this call reads it."""

    module: RequestableModule
    presented: tuple[ItemPresentation, ...]
    #: Items not out yet by their own dates.
    unreleased: frozenset[str]
    #: The verdict holding it back from its minimum availability, if any.
    held: Availability | None


@dataclass(frozen=True, slots=True)
class _Count:
    """What of some items is there, and what should be and is not."""

    files: int
    released: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def available(self) -> bool:
        """The one rule for requests and holdings."""

        return bool(self.files) and not self.missing


def _count(title: _Title, items: tuple[str, ...], whole: frozenset[str]) -> _Count:
    released = () if title.held else tuple(k for k in items if k not in title.unreleased)
    return _Count(
        sum(1 for key in items if key in whole),
        released,
        tuple(key for key in released if key not in whole),
    )


class _Unreadable(Exception):
    """The title failed to load earlier in this call."""


@dataclass(frozen=True, slots=True)
class _Reading:
    """The facts one call shares, all read before the first title is.

    A read that fails then fails the call, and is not blamed on a title.
    """

    today: date
    gate: AvailabilityGate
    details: Mapping[LibraryTarget, TargetDetails]
    monitored_items: Mapping[LibraryTarget, Mapping[str, bool]]
    files: Mapping[LibraryTarget, Mapping[str, ItemFile]]
    summaries: Mapping[LibraryTarget, MetadataResult]
    #: Items a finished download of which is waiting to be imported.
    stuck: Collection[tuple[LibraryTarget, str]]
    downloading: Collection[tuple[LibraryTarget, str]]
    searching: Collection[tuple[LibraryTarget, str]]
    #: Live grabbed acquisitions and their last observed progress (0..1), when known.
    live_progress: tuple[tuple[LibraryTarget, frozenset[str], float], ...] = ()
    #: None: the title cannot be read.
    titles: dict[LibraryTarget, _Title | None] = field(
        default_factory=dict[LibraryTarget, "_Title | None"]
    )

    def whole(self, target: LibraryTarget) -> frozenset[str]:
        return whole_files(self.files.get(target, {}).values())


class RequestStatusService:
    def __init__(
        self,
        store: RequestStore,
        media_types: MediaTypeRegistry,
        details: LibraryDetailService,
        files: ItemFileService,
        metadata: TargetMetadataStore,
        journal: ImportJournalStore,
        live: Callable[[], Sequence[AcquisitionRecord]],
        searches: Callable[[], Sequence[SearchOperation]],
        *,
        download_progress: Callable[[str], float | None] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store = store
        self._media_types = media_types
        self._details = details
        self._files = files
        self._metadata = metadata
        self._journal = journal
        self._live = live
        self._searches = searches
        self._download_progress = download_progress
        self._clock = clock
        #: Titles already reported as unreadable, so that what is polled says it once.
        self._reported: set[LibraryTarget] = set()

    def of(self, requests: Sequence[TitleRequest]) -> Mapping[int, RequestState]:
        """The state of each request, by its id.

        Requests of a media type that is off are left out.
        """

        if not (shown := self._shown(requests)):
            return {}
        reading = self._reading()
        return {request.id: self._state(request, reading) for request in shown}

    def calendar(self, user_id: int, start: date, end: date) -> tuple[RequestCalendarEntry, ...]:
        """The dates of what one person requested inside an inclusive window,
        earliest first."""

        if end < start:
            raise ValueError("the calendar window ends before it starts")
        if not (shown := self._shown(self._store.of_user(user_id))):
            return ()
        reading = self._reading()
        entries = [
            entry
            for request in shown
            for entry in self._dated(request, reading)
            if start <= entry.on <= end
        ]
        # Stable: one title's items on one day keep their module's order.
        entries.sort(key=lambda entry: (entry.on, entry.request.title.casefold(), entry.request.id))
        return tuple(entries)

    def holdings(
        self, asked: Mapping[LibraryTarget, Collection[str | None]]
    ) -> Mapping[tuple[LibraryTarget, str | None], Holding]:
        """How much of each title and part is there; part None is the whole title.

        Left out: what has no whole file, and a title that cannot be read or is
        not held.
        """

        if not asked:
            return {}
        reading = self._reading()
        answer: dict[tuple[LibraryTarget, str | None], Holding] = {}
        for target, parts in asked.items():
            try:
                for part in parts:
                    if (holding := self._holding(target, part, reading)) is not None:
                        answer[target, part] = holding
            except _Unreadable:
                continue
            except SQLAlchemyError:
                raise
            except Exception:  # noqa: BLE001 -- one title must not fail the others
                self._report(target, reading)
        return answer

    def operator_states(
        self,
        targets: Collection[LibraryTarget],
        *,
        removing: Collection[LibraryTarget] = (),
    ) -> Mapping[LibraryTarget, OperatorTargetState]:
        """Operator-facing status of each held target from one shared snapshot.

        Handles missing ``TargetDetails`` and 0-file targets independently of
        :meth:`holdings`. Precedence: ``removing > downloading > searching >
        partly_available > available (preserving so_far) > monitored > unmonitored``.
        """

        if not targets:
            return {}
        reading = self._reading()
        removing_set = set(removing)
        downloading_targets = {target for target, _ in reading.downloading}
        searching_targets = {target for target, _ in reading.searching}
        answer: dict[LibraryTarget, OperatorTargetState] = {}
        for target in dict.fromkeys(targets):
            if target in removing_set:
                answer[target] = OperatorTargetState("removing", False, 0, 0)
                continue
            try:
                found = self._all_items(target, None, reading)
                if found is None:
                    continue
                title, items = found
                answer[target] = self._operator_state(
                    target, title, items, reading, downloading_targets, searching_targets
                )
            except _Unreadable:
                continue
            except SQLAlchemyError:
                raise
            except Exception:  # noqa: BLE001 -- one title must not fail the others
                self._report(target, reading)
        return answer

    # -- reading -------------------------------------------------------------

    def _reading(self) -> _Reading:
        now = self._clock()
        summaries = self._metadata.summaries()
        live = self._live()
        partly_imported = (record for record in live if record.import_failures)
        live_progress: list[tuple[LibraryTarget, frozenset[str], float]] = []
        if self._download_progress is not None:
            for record in live:
                progress = self._download_progress(record.id)
                if progress is not None:
                    clamped = max(0.0, min(1.0, float(progress)))
                    live_progress.append((record.target, frozenset(record.item_keys), clamped))
        return _Reading(
            today=now.astimezone(UTC).date(),
            gate=AvailabilityGate(summaries.get, clock=lambda: now),
            details=self._details.all_details(),
            monitored_items=self._details.all_monitored_items(),
            files=self._files.present(),
            summaries=summaries,
            stuck=unresolved_items(self._journal) | live_items(partly_imported),
            downloading=live_items(live),
            searching={(one.target, key) for one in self._searches() for key in one.item_keys},
            live_progress=tuple(live_progress),
        )

    def _shown(self, requests: Sequence[TitleRequest]) -> tuple[TitleRequest, ...]:
        on = {
            descriptor.metadata_kind.value
            for descriptor in self._media_types.descriptors
            if self._media_types.enabled(descriptor.owner)
        }
        return tuple(request for request in requests if request.kind in on)

    def _part(
        self, target: LibraryTarget, part: str | None, reading: _Reading
    ) -> tuple[_Title, tuple[str, ...]] | None:
        """The title and the items of the part; None for a title no longer held.

        Raises for a title that cannot be read.
        """

        if target in reading.titles:
            title = reading.titles[target]
            if title is None:
                raise _Unreadable
            module = title.module
        else:
            module = requestable_module(
                self._media_types.module_for(target.owner, target.key), target.owner
            )
        try:
            items = module.requested_items(target, part)
        except LookupError:
            return None
        if target not in reading.titles:
            reading.titles[target] = _Title(
                module,
                presented_items(module, target),
                unreleased_items(module, target, reading.today),
                reading.gate.held(module, target),
            )
        title = reading.titles[target]
        assert title is not None
        return title, items

    def _report(self, target: LibraryTarget, reading: _Reading) -> None:
        """Called while handling what made the title unreadable."""

        reading.titles[target] = None
        self.report(target)

    def report(self, target: LibraryTarget) -> None:
        """Log, once per title, the exception being handled that made it unreadable."""

        if target not in self._reported:
            self._reported.add(target)
            logger.exception("%s/%s cannot be read", target.owner, target.key)

    def _all_items(
        self, target: LibraryTarget, part: str | None, reading: _Reading
    ) -> tuple[_Title, tuple[str, ...]] | None:
        if (found := self._part(target, part, reading)) is None:
            return None
        title, items = found
        if part is None:
            # A divided title has no items of its own: they are its parts'.
            groups = dict.fromkeys(
                entry.group.key for entry in title.presented if entry.group is not None
            )
            of_groups = (
                key for group in groups for key in title.module.requested_items(target, group)
            )
            items = tuple(dict.fromkeys((*items, *of_groups)))
        return title, items

    def _holding(
        self, target: LibraryTarget, part: str | None, reading: _Reading
    ) -> Holding | None:
        if (found := self._all_items(target, part, reading)) is None:
            return None
        title, items = found
        count = _count(title, items, reading.whole(target))
        if not count.files:
            return None
        if not count.available:
            return Holding("partly_available", False, count.files, len(items))
        return Holding("available", count.files < len(items), count.files, len(items))

    def _operator_state(
        self,
        target: LibraryTarget,
        title: _Title,
        items: tuple[str, ...],
        reading: _Reading,
        downloading_targets: set[LibraryTarget],
        searching_targets: set[LibraryTarget],
    ) -> OperatorTargetState:
        count = _count(title, items, reading.whole(target))
        total = len(items)
        if target in downloading_targets:
            return OperatorTargetState("downloading", False, count.files, total)
        if target in searching_targets:
            return OperatorTargetState("searching", False, count.files, total)
        if count.files and not count.available:
            return OperatorTargetState("partly_available", False, count.files, total)
        if count.available:
            return OperatorTargetState("available", count.files < total, count.files, total)
        details = reading.details.get(target)
        flags = reading.monitored_items.get(target, {})
        target_monitored = details is None or details.monitored
        is_monitored = (
            target_monitored and any(flags.get(key, True) for key in items)
            if items
            else target_monitored
        )
        return OperatorTargetState("monitored" if is_monitored else "unmonitored", False, 0, total)

    # -- the status ----------------------------------------------------------

    def _state(self, request: TitleRequest, reading: _Reading) -> RequestState:
        target = request.target
        if target is None:
            return _REMOVED
        try:
            found = self._part(target, request.part, reading)
            if found is None:
                return _REMOVED
            return self._worked_out(target, request.part, *found, reading)
        except _Unreadable:
            return _UNREADABLE
        except SQLAlchemyError:
            raise
        except Exception:  # noqa: BLE001 -- one title must not fail the whole list
            self._report(target, reading)
            return _UNREADABLE

    def _worked_out(
        self,
        target: LibraryTarget,
        part: str | None,
        title: _Title,
        items: tuple[str, ...],
        reading: _Reading,
    ) -> RequestState:
        """The first status of the design's table that applies."""

        whole = reading.whole(target)
        count = _count(title, items, whole)
        files, released, missing = count.files, count.released, count.missing

        def state(
            status: RequestStatus,
            expected: date | None = None,
            progress: float | None = None,
        ) -> RequestState:
            so_far = status == "available" and files < len(items)
            return RequestState(status, so_far, files, len(items), expected, progress)

        if count.available:
            return state("available")
        # What is on its way counts before the release too: it may be grabbed by hand.
        keys = {(target, key) for key in items if key not in whole}
        if not keys.isdisjoint(reading.stuck) or (
            missing and not self._monitored(target, missing, reading)
        ):
            return state("on_hold")
        if not keys.isdisjoint(reading.downloading):
            wanted_keys = {key for _, key in keys}
            observed = [
                pct
                for rec_target, rec_keys, pct in reading.live_progress
                if rec_target == target and not rec_keys.isdisjoint(wanted_keys)
            ]
            progress = None if not observed else sum(observed) / len(observed)
            return state("downloading", progress=progress)
        if not keys.isdisjoint(reading.searching):
            return state("searching")
        if len(missing) < len(released):
            return state("partly_available")
        if not released:
            return state("not_out_yet", self._expected(target, part, title, items, reading))
        return state("not_found_yet")

    def _expected(
        self,
        target: LibraryTarget,
        part: str | None,
        title: _Title,
        items: tuple[str, ...],
        reading: _Reading,
    ) -> date | None:
        """When what is not out yet comes out, where a date still ahead says so.

        A date of today is ahead: it may not be out yet.
        """

        opens = None if title.held is None else title.held.available_from
        if opens is not None and opens >= reading.today:
            return opens
        dates = self._dates(target, part, title, items, reading)
        return min((day for day, _ in dates if day >= reading.today), default=None)

    def _monitored(self, target: LibraryTarget, keys: tuple[str, ...], reading: _Reading) -> bool:
        """Whether any of these is monitored, which also takes the title to be."""

        details = reading.details.get(target)
        flags = reading.monitored_items.get(target, {})
        return (details is None or details.monitored) and any(flags.get(k, True) for k in keys)

    # -- dates ---------------------------------------------------------------

    def _dates(
        self,
        target: LibraryTarget,
        part: str | None,
        title: _Title,
        items: tuple[str, ...],
        reading: _Reading,
    ) -> list[tuple[date, ItemPresentation | None]]:
        """The dates the items are placed on, and for a title that is not divided
        those its metadata places it on, which name no item."""

        wanted = set(items)
        dates: list[tuple[date, ItemPresentation | None]] = [
            (entry.dated, entry)
            for entry in title.presented
            if entry.dated is not None and entry.item.key in wanted
        ]
        summary = reading.summaries.get(target) if part is None and items else None
        if summary is not None:
            named = [day for _, day in release_dates(summary)]
            # An audiobook states the one date its contract names no release for.
            if not named and summary.release_date is not None:
                named = [summary.release_date]
            dates.extend((day, None) for day in named)
        return dates

    def _dated(self, request: TitleRequest, reading: _Reading) -> Iterable[RequestCalendarEntry]:
        """One request's calendar entries, whatever the window."""

        target = request.target
        if target is None:
            return ()
        try:
            found = self._part(target, request.part, reading)
            if found is None:
                return ()
            title, items = found
            whole = reading.whole(target)
            entries: dict[tuple[date, str | None], RequestCalendarEntry] = {}
            for day, entry in self._dates(target, request.part, title, items, reading):
                label = None if entry is None or request.part is None else entry.label
                available = (
                    not whole.isdisjoint(items) if entry is None else entry.item.key in whole
                )
                # Two releases on one day are one line.
                entries[day, label] = RequestCalendarEntry(request, day, label, available)
            return entries.values()
        except _Unreadable:
            return ()
        except SQLAlchemyError:
            raise
        except Exception:  # noqa: BLE001 -- one title must not empty the calendar
            self._report(target, reading)
            return ()
