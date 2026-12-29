"""What became of a request: its status and its dates (issue #106).

Both are worked out on each read, for the requested items only, from what the
host already holds: nothing is stored and no source is asked. A person's list
is polled, so the facts every row shares are read once per call and each title
once, however many of its parts were requested.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cached_property
from typing import Literal

from sqlalchemy.exc import SQLAlchemyError

from solarr.availability import AvailabilityGate
from solarr.files import ItemFile
from solarr.item_state import live_items, unreleased_items, whole_files
from solarr.library import LibraryDetailService, TargetDetails
from solarr.media import LibraryTarget, RequestableModule
from solarr.media.presentation import ItemPresentation, presented_items
from solarr.media_types import MediaTypeRegistry
from solarr.queue import AcquisitionRecord
from solarr.readmodel import release_dates
from solarr.search_operations import SearchOperation
from solarr.storage.import_journal import ImportJournalStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.requests import RequestStore, TitleRequest
from solarr.unit_import import unresolved_items
from solarr.upgrades import ItemFileService
from solarr_plugin_api import MetadataResult

__all__ = ["RequestCalendarEntry", "RequestState", "RequestStatus", "RequestStatusService"]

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
    #: Whether its minimum availability is not reached.
    held: bool


class _Unreadable(Exception):
    """The title failed to load earlier in this call."""


class _Reading:
    """The facts one call shares, each read when first needed and only once."""

    def __init__(
        self,
        details: LibraryDetailService,
        files: ItemFileService,
        metadata: TargetMetadataStore,
        journal: ImportJournalStore,
        live: Callable[[], Sequence[AcquisitionRecord]],
        searches: Callable[[], Sequence[SearchOperation]],
        now: datetime,
    ) -> None:
        self._details = details
        self._files = files
        self._metadata = metadata
        self._journal = journal
        self._live = live
        self._searches = searches
        self.now = now
        self.today = now.astimezone(UTC).date()
        #: None: the title cannot be read.
        self.titles: dict[LibraryTarget, _Title | None] = {}

    @cached_property
    def details(self) -> Mapping[LibraryTarget, TargetDetails]:
        return self._details.all_details()

    @cached_property
    def monitored_items(self) -> Mapping[LibraryTarget, Mapping[str, bool]]:
        return self._details.all_monitored_items()

    @cached_property
    def files(self) -> Mapping[LibraryTarget, Mapping[str, ItemFile]]:
        return self._files.present()

    @cached_property
    def summaries(self) -> Mapping[LibraryTarget, MetadataResult]:
        return self._metadata.summaries()

    @cached_property
    def gate(self) -> AvailabilityGate:
        return AvailabilityGate(self.summaries.get, clock=lambda: self.now)

    @cached_property
    def stuck(self) -> Collection[tuple[LibraryTarget, str]]:
        """Items a finished download of which is waiting to be imported."""

        partly_imported = (record for record in self.live if record.import_failures)
        return unresolved_items(self._journal) | live_items(partly_imported)

    @cached_property
    def live(self) -> Sequence[AcquisitionRecord]:
        return self._live()

    @cached_property
    def downloading(self) -> Collection[tuple[LibraryTarget, str]]:
        return live_items(self.live)

    @cached_property
    def searching(self) -> Collection[tuple[LibraryTarget, str]]:
        return {(one.target, key) for one in self._searches() for key in one.item_keys}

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
        self._clock = clock
        #: Titles already reported as unreadable, so a polled list says it once.
        self._reported: set[LibraryTarget] = set()

    def of(self, requests: Sequence[TitleRequest]) -> Mapping[int, RequestState]:
        """The state of each request, by its id.

        Requests of a media type that is off are left out.
        """

        reading = self._reading()
        return {request.id: self._state(request, reading) for request in self._shown(requests)}

    def calendar(self, user_id: int, start: date, end: date) -> tuple[RequestCalendarEntry, ...]:
        """The dates of what one person requested inside an inclusive window,
        earliest first."""

        if end < start:
            raise ValueError("the calendar window ends before it starts")
        reading = self._reading()
        entries = [
            entry
            for request in self._shown(self._store.of_user(user_id))
            for entry in self._dated(request, reading)
            if start <= entry.on <= end
        ]
        # Stable: one title's items on one day keep their module's order.
        entries.sort(key=lambda entry: (entry.on, entry.request.title.casefold(), entry.request.id))
        return tuple(entries)

    # -- reading -------------------------------------------------------------

    def _reading(self) -> _Reading:
        return _Reading(
            self._details,
            self._files,
            self._metadata,
            self._journal,
            self._live,
            self._searches,
            self._clock(),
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
            module = self._media_types.module_for(target.owner, target.key)
            if not isinstance(module, RequestableModule):
                raise TypeError(f"titles of {target.owner!r} cannot be requested")
        try:
            items = module.requested_items(target, part)
        except LookupError:
            return None
        if target not in reading.titles:
            reading.titles[target] = _Title(
                module,
                presented_items(module, target),
                unreleased_items(module, target, reading.today),
                reading.gate.held(module, target) is not None,
            )
        title = reading.titles[target]
        assert title is not None
        return title, items

    def _report(self, target: LibraryTarget, reading: _Reading) -> None:
        """Called while handling what made the title unreadable."""

        reading.titles[target] = None
        if target not in self._reported:
            self._reported.add(target)
            logger.exception("requested %s/%s cannot be read", target.owner, target.key)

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
        files = sum(1 for key in items if key in whole)
        released = () if title.held else tuple(k for k in items if k not in title.unreleased)
        missing = tuple(key for key in released if key not in whole)

        def state(status: RequestStatus, expected: date | None = None) -> RequestState:
            so_far = status == "available" and files < len(items)
            return RequestState(status, so_far, files, len(items), expected)

        if files and not missing:
            return state("available")
        if missing:
            keys = {(target, key) for key in missing}
            if not keys.isdisjoint(reading.stuck) or not self._monitored(target, missing, reading):
                return state("on_hold")
            if not keys.isdisjoint(reading.downloading):
                return state("downloading")
            if not keys.isdisjoint(reading.searching):
                return state("searching")
        if len(missing) < len(released):
            return state("partly_available")
        if not released:
            coming = (
                day
                for day, _ in self._dates(target, part, title, items, reading)
                if day > reading.today
            )
            return state("not_out_yet", min(coming, default=None))
        return state("not_found_yet")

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
