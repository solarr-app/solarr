"""The periodic search for monitored, missing or below-cutoff items (ADR-0055).

Upstream leaves these to a manual "Search all"; Solarr searches them again on
its own, by the maintainer's decision. Each pass takes a bounded
number of due items, recently dated first, and each item that is searched
without a grab waits longer before the next try, so a large backlog cannot
exhaust an indexer's API limit.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from typing import Protocol, runtime_checkable

from solarr.availability import AvailabilityGate
from solarr.diagnostics import SettingValues
from solarr.log_text import counted, strip_urls
from solarr.media import Availability, LibraryTarget, MediaItem, MediaTypeModule
from solarr.media.presentation import PresentableModule, unreleased
from solarr.queue import AcquisitionRecord, AcquisitionState, SearchFailure
from solarr.scheduler import ScheduledTask, StopSignal, TaskScheduler
from solarr.search_operations import SearchBusyError, SearchOutcome, SearchTerminalError
from solarr.storage import SearchSweepStore, SweepBackoff
from solarr.upgrades import UpgradeCandidate
from solarr_plugin_api import IndexerQuery

__all__ = [
    "SEARCH_SWEEP_TASK",
    "SearchSweep",
    "SearchSweepSettings",
    "SweepCandidate",
    "SweepConfiguration",
    "backoff_after",
    "search_sweep_payload",
]

logger = logging.getLogger(__name__)

SEARCH_SWEEP_TASK = "search.sweep"

ENABLED_SETTING = "search_sweep.enabled"
INTERVAL_SETTING = "search_sweep.interval_hours"
BUDGET_SETTING = "search_sweep.budget"

DEFAULT_INTERVAL_HOURS = 6
DEFAULT_BUDGET = 25
INTERVAL_HOURS_RANGE = (1, 168)
BUDGET_RANGE = (1, 500)

#: Waits after the first, second and later searches that grabbed nothing.
_BACKOFF = (timedelta(days=1), timedelta(days=3), timedelta(days=7))


def backoff_after(attempts: int) -> timedelta:
    """How long an item waits after its ``attempts``-th search without a grab."""

    return _BACKOFF[min(max(attempts, 1), len(_BACKOFF)) - 1]


class UnmetItems(Protocol):
    def monitored_cutoff_unmet(self) -> tuple[UpgradeCandidate, ...]: ...


class SweepAcquisitions(Protocol):
    def start(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
    ) -> AcquisitionRecord: ...

    def live(self) -> tuple[AcquisitionRecord, ...]: ...


class SweepIndexers(Protocol):
    def capable_selection(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None
    ) -> tuple[tuple[str, ...], bool]: ...

    def searches(self, key: str, kind: str) -> bool: ...

    def display_name(self, key: str) -> str: ...


@runtime_checkable
class _Searching(Protocol):
    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]: ...


@dataclass(frozen=True, slots=True)
class SweepConfiguration:
    enabled: bool
    interval_hours: int
    budget: int


class SearchSweepSettings:
    """The sweep's saved settings; an unsaved or unreadable value is its default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def current(self) -> SweepConfiguration:
        return SweepConfiguration(
            self._settings.get(ENABLED_SETTING) != "false",
            _bounded(
                self._settings.get(INTERVAL_SETTING), DEFAULT_INTERVAL_HOURS, INTERVAL_HOURS_RANGE
            ),
            _bounded(self._settings.get(BUDGET_SETTING), DEFAULT_BUDGET, BUDGET_RANGE),
        )

    def update(self, configuration: SweepConfiguration) -> SweepConfiguration:
        for name, value, (low, high) in (
            ("interval", configuration.interval_hours, INTERVAL_HOURS_RANGE),
            ("budget", configuration.budget, BUDGET_RANGE),
        ):
            if not low <= value <= high:
                raise ValueError(f"search sweep {name} must be between {low} and {high}")
        self._settings.set(ENABLED_SETTING, "true" if configuration.enabled else "false")
        self._settings.set(INTERVAL_SETTING, str(configuration.interval_hours))
        self._settings.set(BUDGET_SETTING, str(configuration.budget))
        logger.info(
            "automatic search sweep %s: every %d h, up to %s per pass",
            "on" if configuration.enabled else "off",
            configuration.interval_hours,
            counted(configuration.budget, "item"),
        )
        return configuration


def _bounded(saved: str | None, default: int, bounds: tuple[int, int]) -> int:
    try:
        value = int(saved) if saved is not None else default
    except ValueError:
        return default
    return value if bounds[0] <= value <= bounds[1] else default


@dataclass(frozen=True, slots=True)
class SweepCandidate:
    """One aired, monitored item that still wants a file or a better one."""

    target: LibraryTarget
    item_key: str
    dated: date | None


class SearchSweep:
    def __init__(
        self,
        modules: Callable[[], Sequence[MediaTypeModule]],
        upgrades: UnmetItems,
        acquisitions: SweepAcquisitions,
        store: SearchSweepStore,
        settings: SearchSweepSettings,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        availability: AvailabilityGate | None = None,
        indexers: SweepIndexers | None = None,
    ) -> None:
        self._indexers = indexers
        self._modules = modules
        self._availability = availability
        self._upgrades = upgrades
        self._acquisitions = acquisitions
        self._store = store
        self._settings = settings
        self._clock = clock

    def task(self) -> ScheduledTask:
        return ScheduledTask(
            SEARCH_SWEEP_TASK,
            lambda: timedelta(hours=self._settings.current().interval_hours),
            lambda: self._settings.current().enabled,
            self.run,
        )

    def run(self, stop: StopSignal | None = None) -> str:
        """Search up to the budget of due items and log the pass in one line."""

        now = self._clock()
        budget = self._settings.current().budget
        candidates, unaired, in_flight, held, unserved = self._eligible(now.date())
        backoffs = self._reconcile(candidates, in_flight)
        due = sorted(
            (
                candidate
                for candidate in candidates
                if (backoff := backoffs.get((candidate.target, candidate.item_key))) is None
                or backoff.next_due <= now
            ),
            key=lambda candidate: _priority(candidate, backoffs),
        )
        searched = grabbed = empty = refused = unasked = busy = failed = covered = 0
        halted = ""
        # Items a grab of this pass covered: a multi-episode release or a pack
        # grabbed for one item must not be downloaded again for the next
        # (RSS sync keeps the same set).
        live: set[tuple[LibraryTarget, str]] = set()
        for candidate in due[:budget]:
            if stop is not None and stop.is_set():
                halted = "stopped by shutdown"
                break
            key = (candidate.target, candidate.item_key)
            if key in live:
                covered += 1
                continue
            try:
                record = self._acquisitions.start(
                    candidate.target, (candidate.item_key,), quiet=True
                )
            except SearchBusyError:
                # Someone else's search holds the item; it is not an attempt.
                busy += 1
                continue
            except SearchTerminalError as error:
                if error.operation.started is None:
                    # Cancelled or expired before it ran: nothing was asked.
                    busy += 1
                    continue
                # It reached the indexers and failed; a failure that repeats
                # must back off like an empty answer, or it would take the
                # front of every pass.
                logger.warning("sweep search of %s failed: %s", candidate.item_key, error)
                failed += 1
                self._back_off(candidate, backoffs)
                if error.operation.outcome is SearchOutcome.UNCERTAIN:
                    # The client took the request and never answered; the next
                    # items would each wait on it and spend their backoff. This
                    # one waits, so a release that causes it cannot hold the
                    # front of every pass.
                    halted = "a download client did not answer"
                    break
                continue
            except Exception as error:  # noqa: BLE001 -- one item never ends the pass
                logger.warning("sweep search of %s failed: %s", candidate.item_key, error)
                failed += 1
                self._back_off(candidate, backoffs)
                continue
            if record.search_failure is SearchFailure.INDEXERS_UNAVAILABLE:
                # No indexer could be asked: the rest of the pass would only
                # repeat it and spend every item's backoff on an outage.
                halted = "no indexer answered"
                break
            if record.search_failure is SearchFailure.RELEASE_NOT_FETCHED:
                # Only this release's link failed, which says nothing about the
                # client: the item waits its turn and the pass goes on. The
                # acquisition already logged the release and the reason.
                failed += 1
                self._back_off(candidate, backoffs)
                continue
            if record.state is not AcquisitionState.GRABBED and record.release is not None:
                # A release was accepted but no client took it: the item is
                # fetchable now, so it keeps its place; later items would
                # only repeat the refusal.
                halted = f"no download client took a release: {strip_urls(record.message)}"
                break
            searched += 1
            if record.state is AcquisitionState.GRABBED:
                grabbed += 1
                live.update((record.target, item_key) for item_key in record.item_keys)
                self._store.forget((key,))
                continue
            if record.search_failure is SearchFailure.NOTHING_ACCEPTED:
                refused += 1
            elif record.search_failure is SearchFailure.NO_ELIGIBLE_INDEXERS:
                unasked += 1
            else:
                empty += 1
            self._back_off(candidate, backoffs)
        remaining = len(due) - searched - busy - failed - covered
        summary = (
            f"searched {searched} of {counted(len(due), 'due item')}: {grabbed} grabbed, "
            f"{empty} with no releases returned, {refused} with releases found but none accepted"
            if due
            else "nothing was due a search"
        )
        if unasked:
            summary += f", {unasked} with no eligible indexer"
        if covered:
            summary += f", {covered} covered by an earlier grab"
        if failed:
            summary += f", {failed} failed"
        if busy:
            summary += f", {busy} skipped as busy"
        summary += f"; {max(remaining, 0)} still due, " if due else "; "
        summary += f"{len(in_flight)} downloading, {len(unaired)} not aired"
        waiting = sum(1 for verdict in held.values() if verdict.dated)
        if waiting:
            summary += f", {waiting} not yet available"
        if len(held) > waiting:
            summary += f", {len(held) - waiting} with no release date known"
        if unserved:
            summary += f", {unserved} with no indexer for their kind"
        if halted:
            summary += f"; {halted}"
        logger.info("missing and cutoff search sweep %s", summary)
        return summary

    def _back_off(
        self,
        candidate: SweepCandidate,
        backoffs: dict[tuple[LibraryTarget, str], SweepBackoff],
    ) -> None:
        previous = backoffs.get((candidate.target, candidate.item_key))
        attempts = 1 if previous is None else previous.attempts + 1
        searched_at = self._clock()
        self._store.save(
            SweepBackoff(
                candidate.target,
                candidate.item_key,
                attempts,
                searched_at,
                searched_at + backoff_after(attempts),
                candidate.dated,
            )
        )

    def _eligible(
        self, today: date
    ) -> tuple[
        list[SweepCandidate],
        set[tuple[LibraryTarget, str]],
        set[tuple[LibraryTarget, str]],
        dict[tuple[LibraryTarget, str], Availability],
        int,
    ]:
        """Split the monitored unmet items into searchable, unaired, in flight,
        held back with the verdict holding them (ADR-0060: upstream's automatic
        search skips a movie before its minimum availability) and the count
        of those no indexer searches for."""

        modules = {module.owner: module for module in self._modules()}
        dates = self._dates(tuple(modules.values()))
        verdicts: dict[LibraryTarget, Availability | None] = {}
        live = {
            (record.target, item_key)
            for record in self._acquisitions.live()
            for item_key in record.item_keys
        }
        candidates: list[SweepCandidate] = []
        unaired: set[tuple[LibraryTarget, str]] = set()
        in_flight: set[tuple[LibraryTarget, str]] = set()
        held: dict[tuple[LibraryTarget, str], Availability] = {}
        declined, report_declined = self._declined(modules)
        unserved = 0
        for unmet in self._upgrades.monitored_cutoff_unmet():
            if unmet.target.owner not in modules:
                continue
            if not unmet.upgradable:
                # Wanted lists it, as upstream does, but no grab may replace
                # the file its profile keeps.
                continue
            key = (unmet.target, unmet.item_key)
            dated, date_bound = dates.get(key, (None, False))
            if unreleased(dated, date_bound, today):
                # Dated today may not have aired yet (compat `_aired`); an
                # undated item in a dated target is not yet announced.
                unaired.add(key)
            elif key in live:
                in_flight.add(key)
            elif (verdict := self._held(unmet.target, modules, verdicts)) is not None:
                held[key] = verdict
            elif declined(unmet.target, unmet.item_key):
                unserved += 1
            else:
                candidates.append(SweepCandidate(unmet.target, unmet.item_key, dated))
        report_declined()
        return candidates, unaired, in_flight, held, unserved

    def _declined(
        self, modules: dict[str, MediaTypeModule]
    ) -> tuple[Callable[[LibraryTarget, str], bool], Callable[[], None]]:
        """Whether every enabled search indexer declines an item's kind, and
        a report of the kinds so declined.

        False without any: such a host searches as it always did.
        """

        indexers = self._indexers
        keys: tuple[str, ...] = ()
        if indexers is not None:
            keys = indexers.capable_selection(frozenset({"search"}), target_tag_ids=None)[0]

        @cache
        def kind_declined(kind: str) -> bool:
            assert indexers is not None
            return not any(indexers.searches(key, kind) for key in keys)

        left_out: set[str] = set()

        def report() -> None:
            if indexers is None:
                return
            for kind in sorted(left_out):
                logger.info(
                    "no indexer searches for %s titles; declined by %s",
                    kind,
                    ", ".join(map(indexers.display_name, keys)),
                )

        def declined(target: LibraryTarget, item_key: str) -> bool:
            module = modules[target.owner]
            if not keys or not isinstance(module, _Searching):
                return False
            try:
                queries = module.search_queries((MediaItem(target, item_key),))
            except Exception as error:  # noqa: BLE001 -- one item never ends the pass
                logger.warning("sweep could not tell what %s searches: %s", item_key, error)
                return False
            if not queries or not all(kind_declined(query.kind) for query in queries):
                return False
            left_out.update(query.kind for query in queries)
            return True

        return declined, report

    def _held(
        self,
        target: LibraryTarget,
        modules: dict[str, MediaTypeModule],
        known: dict[LibraryTarget, Availability | None],
    ) -> Availability | None:
        if self._availability is None:
            return None
        if target not in known:
            known[target] = self._availability.held(modules.get(target.owner), target)
        return known[target]

    def _dates(
        self, modules: Sequence[MediaTypeModule]
    ) -> dict[tuple[LibraryTarget, str], tuple[date | None, bool]]:
        """Each item's date, and whether its target dates its items at all."""

        dates: dict[tuple[LibraryTarget, str], tuple[date | None, bool]] = {}
        for module in modules:
            if not isinstance(module, PresentableModule):
                continue
            for presentation in module.presentations():
                date_bound = any(item.dated is not None for item in presentation.items)
                for item in presentation.items:
                    dates[(presentation.target, item.item.key)] = (item.dated, date_bound)
        return dates

    def _reconcile(
        self,
        candidates: Sequence[SweepCandidate],
        in_flight: set[tuple[LibraryTarget, str]],
    ) -> dict[tuple[LibraryTarget, str], SweepBackoff]:
        """Drop backoff for items that left the sweep or whose date changed.

        An item downloading keeps its backoff: the transfer may fail, and a
        grab the sweep made already cleared it.
        """

        current = {(candidate.target, candidate.item_key): candidate for candidate in candidates}
        backoffs = self._store.all()
        stale = [
            key
            for key, backoff in backoffs.items()
            if key not in in_flight
            and ((candidate := current.get(key)) is None or candidate.dated != backoff.dated)
        ]
        self._store.forget(stale)
        for key in stale:
            del backoffs[key]
        return backoffs


def _priority(
    candidate: SweepCandidate, backoffs: dict[tuple[LibraryTarget, str], SweepBackoff]
) -> tuple[bool, bool, int, str, str, str]:
    """Never searched first, then most recently dated, undated last."""

    return (
        (candidate.target, candidate.item_key) in backoffs,
        candidate.dated is None,
        0 if candidate.dated is None else -candidate.dated.toordinal(),
        candidate.target.owner,
        candidate.target.key,
        candidate.item_key,
    )


def search_sweep_payload(
    settings: SearchSweepSettings, scheduler: TaskScheduler, sweep: SearchSweep
) -> dict[str, object]:
    configuration = settings.current()
    last = scheduler.last_run(SEARCH_SWEEP_TASK)
    due = scheduler.next_due(sweep.task())
    return {
        "enabled": configuration.enabled,
        "interval_hours": configuration.interval_hours,
        "budget": configuration.budget,
        "running": scheduler.running,
        "last_started": None if last is None else last.started.isoformat(),
        "last_finished": (
            None if last is None or last.finished is None else last.finished.isoformat()
        ),
        "last_summary": "" if last is None else last.summary,
        "next_due": None if due is None else due.isoformat(),
    }
