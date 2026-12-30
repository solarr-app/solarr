"""Reading each target's catalog and metadata again from its provider (ADR-0056).

Core knows targets, their owner and the metadata providers; what a refresh
changes in a catalog, and how a new item is monitored, belongs to the owner's
refresher. A scheduled pass skips titles unlikely to have changed, as upstream's
``ShouldRefreshSeries`` and ``ShouldRefreshMovie`` do, restated over
item and release dates so it stays media-blind.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Protocol, cast

from solarr.library.missing_files import ScanOutcome
from solarr.library.writes import (
    CatalogFetch,
    NativeCheck,
    RefreshOutcome,
    RefreshRefusedError,
    RefreshUnavailableError,
    ResultCheck,
)
from solarr.log_text import counted, strip_urls
from solarr.media import LibraryTarget
from solarr.media.presentation import ItemPresentation, TargetPresentation
from solarr.plugins.registry import ActivationError
from solarr.storage.metadata import StoredTargetMetadata
from solarr.system.scheduler import ScheduledTask, StopSignal
from solarr_plugin_api import (
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataResult,
    MetadataUpdates,
)

__all__ = [
    "CATALOG_REFRESH_INTERVAL",
    "CATALOG_REFRESH_TASK",
    "CatalogRefreshService",
    "RefreshRefusedError",
    "RefreshUnavailableError",
    "Refresher",
]

logger = logging.getLogger(__name__)

CATALOG_REFRESH_TASK = "catalog.refresh"
#: The pass runs hourly under a time budget; the fresh window keeps each
#: title near upstream's 12-hour cadence (ADR-0056 Decision 6).
CATALOG_REFRESH_INTERVAL = timedelta(hours=1)
#: How long one pass may refresh before the rest wait for the next hour, so a
#: first pass over a large imported library does not hold the scheduler (and
#: the search sweep) for hours.
PASS_BUDGET = timedelta(minutes=10)

#: A title refreshed this recently is not due.
_FRESH = timedelta(hours=11)
#: Upstream refreshes any series after 30 days and any movie after 180. TMDB's
#: terms forbid keeping its data beyond 6 months, so a movie is due after 150,
#: which leaves a month for refreshes that fail (ADR-0083).
_STALE_DATED = timedelta(days=30)
_STALE_UNDATED = timedelta(days=150)
_RECENT = timedelta(days=30)
#: How many refused titles the pass's one warning names.
_REFUSED_NAMED = 10
#: Only targets refreshed within this window use a provider's incremental
#: ``/updates`` feed; older targets refresh directly so one dormant title never
#: widens the feed window.
_MAX_UPDATES_WINDOW = timedelta(days=7)
#: Overlap subtracted from the oldest target's refresh time to absorb clock skew.
_UPDATES_OVERLAP = timedelta(minutes=5)


Refresher = Callable[[LibraryTarget, CatalogFetch, datetime], RefreshOutcome]


class MetadataLookups(Protocol):
    def capable_keys(self, required: frozenset[str]) -> tuple[str, ...]: ...

    def lookup(self, key: str, request: MetadataLookup) -> MetadataResult | None: ...


class StoredMetadata(Protocol):
    def get(self, target: LibraryTarget) -> StoredTargetMetadata | None: ...

    def refreshed_all(self) -> dict[LibraryTarget, datetime]: ...


class CatalogRefreshService:
    def __init__(
        self,
        refreshers: Mapping[str, Refresher],
        presentations: Callable[[], Sequence[TargetPresentation]],
        metadata: MetadataLookups,
        stored: StoredMetadata,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        budget: timedelta = PASS_BUDGET,
        timer: Callable[[], float] = monotonic,
        rescan: Callable[[LibraryTarget], ScanOutcome] | None = None,
        mark_checked: Callable[[Sequence[LibraryTarget], datetime], None] | None = None,
        require_enabled: Callable[[str], None] = lambda _owner: None,
    ) -> None:
        self._refreshers = refreshers
        self._require_enabled = require_enabled
        # Looks for each refreshed title's files on disk, as upstream rescans
        # after a refresh.
        self._rescan = rescan
        self._mark_checked = mark_checked
        self._presentations = presentations
        self._metadata = metadata
        self._stored = stored
        self._clock = clock
        self._budget = budget
        self._timer = timer
        # When a scheduled refresh last failed per title. A failure leaves the
        # stored refresh time alone, so without this a title whose provider
        # keeps timing out would sort first and spend every pass's budget.
        # Held in memory: a restart retries every failed title once.
        self._failed: dict[LibraryTarget, datetime] = {}

    def task(self) -> ScheduledTask:
        return ScheduledTask(
            CATALOG_REFRESH_TASK,
            lambda: CATALOG_REFRESH_INTERVAL,
            lambda: True,
            self.run_scheduled,
        )

    def refreshable(self, target: LibraryTarget) -> bool:
        return target.owner in self._refreshers

    def refresh(self, target: LibraryTarget) -> RefreshOutcome:
        """Refresh one target now, whatever its age; logs one line."""

        self._require_enabled(target.owner)
        refresher = self._refreshers.get(target.owner)
        if refresher is None:
            raise LookupError(f"targets of {target.owner!r} cannot be refreshed")
        outcome = refresher(target, self._fetch, self._clock())
        self._scan(target, outcome.title)
        if outcome.added or outcome.retained:
            logger.info(
                "refreshed %s: %s, %d no longer listed by the provider",
                outcome.title,
                counted(outcome.added, "new item"),
                outcome.retained,
            )
        else:
            logger.debug("refreshed %s: no new items", outcome.title)
        return outcome

    def refresh_many(
        self,
        targets: Sequence[LibraryTarget] | None = None,
        stop: StopSignal | None = None,
        *,
        scheduled: bool = False,
    ) -> dict[str, object]:
        """Refresh the given targets, or every refreshable one, isolating failures.

        ``scheduled`` applies the skip rule and the pass budget; a manual
        refresh refreshes every title it names, as upstream's manual command
        does.
        """

        now = self._clock()
        presentations = {
            presentation.target: presentation
            for presentation in self._presentations()
            if self.refreshable(presentation.target)
        }
        chosen = list(presentations) if targets is None else list(targets)
        refreshed_at = self._stored.refreshed_all() if scheduled else {}
        if scheduled:
            # Least recently refreshed first, so a pass cut by its budget
            # resumes where it stopped instead of refreshing the same titles.
            never = datetime.min.replace(tzinfo=UTC)
            chosen.sort(
                key=lambda target: max(
                    refreshed_at.get(target, never), self._failed.get(target, never)
                )
            )
        started = self._timer()
        refreshed: list[RefreshOutcome] = []
        failed: list[str] = []
        refused: list[str] = []
        skipped = deferred = forgotten = 0
        unscanned: list[str] = []
        stopped = False

        def scan(target: LibraryTarget, name: str) -> int:
            outcome = self._scan(target, name)
            if outcome is None:
                return 0
            if outcome.skipped is not None:
                unscanned.append(f"{name} ({outcome.skipped})")
            return len(outcome.forgotten)

        due_targets: list[LibraryTarget] = []
        for target in chosen:
            if stop is not None and stop.is_set():
                stopped = True
                break
            presentation = presentations.get(target)
            name = presentation.title if presentation is not None else target.key
            if scheduled and presentation is not None:
                failed_at = self._failed.get(target)
                recently_failed = failed_at is not None and now - failed_at < _FRESH
                if recently_failed or not self._due(presentation, refreshed_at.get(target), now):
                    skipped += 1
                    # Upstream rescans a title its refresh skips, too.
                    forgotten += scan(target, name)
                    continue
            due_targets.append(target)

        unchanged_eligible = (
            self._unchanged_by_updates(due_targets, now)
            if scheduled and not stopped and due_targets
            else frozenset()
        )
        unchanged_marked: list[LibraryTarget] = []

        for target in due_targets:
            if stop is not None and stop.is_set():
                stopped = True
                break
            presentation = presentations.get(target)
            name = presentation.title if presentation is not None else target.key
            if target in unchanged_eligible:
                skipped += 1
                unchanged_marked.append(target)
                self._failed.pop(target, None)
                forgotten += scan(target, name)
                continue
            if scheduled and self._timer() - started >= self._budget.total_seconds():
                deferred += 1
                continue
            try:
                refreshed.append(self._refresh_quietly(target))
            except RefreshRefusedError as error:
                # Expected for as long as the providers disagree with the
                # catalog: one line per pass below, not one per title.
                logger.debug("did not refresh %s: %s", name, strip_urls(str(error)))
                refused.append(name)
                if scheduled:
                    self._failed[target] = now
            except Exception as error:  # noqa: BLE001 -- one title never ends the pass
                logger.warning("could not refresh %s: %s", name, strip_urls(str(error)))
                failed.append(f"{target.owner}/{target.key}")
                if scheduled:
                    self._failed[target] = now
            else:
                self._failed.pop(target, None)
            forgotten += scan(target, name)

        if unchanged_marked and self._mark_checked is not None:
            self._mark_checked(unchanged_marked, now)
        if unscanned:
            # An unmounted drive leaves every title under it unscanned: one
            # line per pass, as for refused titles.
            logger.warning(
                "%s not looked at for deleted files: %s%s",
                counted(len(unscanned), "title"),
                "; ".join(unscanned[:_REFUSED_NAMED]),
                f" and {len(unscanned) - _REFUSED_NAMED} more"
                if len(unscanned) > _REFUSED_NAMED
                else "",
            )
        if refused:
            shown = ", ".join(refused[:_REFUSED_NAMED])
            more = len(refused) - _REFUSED_NAMED
            logger.warning(
                "%s not refreshed: no provider's listing agrees with the held catalog (%s%s)",
                counted(len(refused), "title"),
                shown,
                f" and {more} more" if more > 0 else "",
            )
        added = sum(outcome.added for outcome in refreshed)
        summary = (
            f"refreshed {counted(len(refreshed), 'title')}, {counted(added, 'new item')}"
            f", {len(failed)} failed, {skipped} not due"
        )
        if refused:
            summary += f", {len(refused)} refused"
        if forgotten:
            summary += f", {counted(forgotten, 'file')} no longer on disk"
        if deferred:
            summary += f", {deferred} left for the next pass"
        if stopped:
            summary += "; stopped by shutdown"
        logger.info("catalog refresh %s", summary)
        return {
            "summary": summary,
            "refreshed": len(refreshed),
            "added": added,
            "failed": failed,
            "refused": refused,
            "skipped": skipped,
            "forgotten": forgotten,
        }

    def run_scheduled(self, stop: StopSignal) -> str:
        summary = self.refresh_many(None, stop, scheduled=True)["summary"]
        assert isinstance(summary, str)
        return summary

    def _unchanged_by_updates(
        self, due_targets: Sequence[LibraryTarget], now: datetime
    ) -> frozenset[LibraryTarget]:
        """Due targets confirmed unchanged by a provider's incremental updates feed."""

        if self._mark_checked is None:
            return frozenset()
        ask_updates = getattr(self._metadata, "updated_since", None)
        if not callable(ask_updates):
            return frozenset()
        updates_providers = frozenset(self._metadata.capable_keys(frozenset({"updates"})))
        if not updates_providers:
            return frozenset()
        candidates_by_provider: dict[str, list[tuple[LibraryTarget, StoredTargetMetadata]]] = {}
        oldest_by_provider: dict[str, datetime] = {}
        for target in due_targets:
            stored = self._stored.get(target)
            if stored is None or stored.provider_instance_key not in updates_providers:
                continue
            if now - stored.refreshed > _MAX_UPDATES_WINDOW or not stored.result.identifiers:
                continue
            key = stored.provider_instance_key
            candidates_by_provider.setdefault(key, []).append((target, stored))
            prior = oldest_by_provider.get(key)
            if prior is None or stored.refreshed < prior:
                oldest_by_provider[key] = stored.refreshed
        unchanged: set[LibraryTarget] = set()
        for key, items in candidates_by_provider.items():
            since = oldest_by_provider[key] - _UPDATES_OVERLAP
            try:
                updates = cast(MetadataUpdates, ask_updates(key, since))
            except ActivationError as error:
                logger.warning("could not read incremental updates from %s: %s", key, error)
                continue
            if updates.identifiers is None:
                continue
            changed = frozenset(updates.identifiers)
            for target, stored in items:
                if not any(ident in changed for ident in stored.result.identifiers):
                    unchanged.add(target)
        return frozenset(unchanged)

    def _refresh_quietly(self, target: LibraryTarget) -> RefreshOutcome:
        refresher = self._refreshers[target.owner]
        return refresher(target, self._fetch, self._clock())

    def _scan(self, target: LibraryTarget, name: str) -> ScanOutcome | None:
        if self._rescan is None:
            return None
        try:
            return self._rescan(target)
        except Exception as error:  # noqa: BLE001 -- a scan never fails its refresh
            logger.warning("could not look for %s's files on disk: %s", name, error)
            return None

    def _due(
        self, presentation: TargetPresentation, refreshed: datetime | None, now: datetime
    ) -> bool:
        """Whether a scheduled pass refreshes this title (ADR-0056 Decision 6).

        A target whose module dates its items follows upstream's
        ``ShouldRefreshSeries``: due after 30 days, never within the fresh
        window, otherwise while an item is dated in the last 30 days or later,
        or an item is undated beside dated ones in its group (upstream's "TBA").
        A target that dates no item (a movie) follows upstream's
        ``ShouldRefreshMovie`` over its stored release dates: due after 150
        days (upstream's 180 shortened by ADR-0083), otherwise while no release date is known or one is upcoming or
        in the last 30 days.
        """

        if refreshed is None:
            return True
        age = now - refreshed
        dated = any(item.dated is not None for item in presentation.items)
        if age > (_STALE_DATED if dated else _STALE_UNDATED):
            return True
        if age < _FRESH:
            return False
        recent = now.date() - _RECENT
        if dated:
            return _announced(presentation.items) or any(
                item.dated is not None and item.dated >= recent for item in presentation.items
            )
        stored = self._stored.get(presentation.target)
        if stored is None:
            return True
        releases = [
            value
            for value in (
                stored.result.theatrical_release,
                stored.result.physical_release,
                stored.result.digital_release,
            )
            if value is not None
        ]
        return not releases or any(value >= recent for value in releases)

    def _fetch(
        self,
        kind: MetadataKind,
        identifiers: Sequence[MetadataIdentifier],
        preferred: str | None,
        check: ResultCheck,
        native: NativeCheck,
    ) -> tuple[str, MetadataResult]:
        """Look the title up by each identifier in turn, preferred instance first.

        A provider that fails, or whose answer the refresher refuses (a listing
        that disagrees with the catalog's numbering), is passed over
        for the next. An accepted answer that is not native (a foreign
        numbering that agrees) is kept while the remaining providers are asked
        for a native one, so a TVDB provider is preferred for an imported
        series whenever one is enabled. Each instance is asked once per
        refresh once it has answered. The refresh fails only when no answer
        was accepted.
        """

        asked = False
        failures: list[str] = []
        refusals: dict[str, str] = {}
        fallback: tuple[str, MetadataResult] | None = None
        for identifier in identifiers:
            keys = self._metadata.capable_keys(
                frozenset({"lookup", kind.value, identifier.namespace})
            )
            ordered = sorted(keys, key=lambda key: key != preferred)
            for key in ordered:
                if key in refusals or (fallback is not None and fallback[0] == key):
                    continue
                asked = True
                try:
                    result = self._metadata.lookup(key, MetadataLookup(kind, identifier))
                except ActivationError as error:
                    failures.append(str(error))
                    continue
                if result is None:
                    continue
                refusal = check(result)
                if refusal is not None:
                    refusals[key] = f"metadata provider {key} {refusal}"
                    continue
                if native(result):
                    return key, result
                if fallback is None:
                    fallback = (key, result)
        if fallback is not None:
            return fallback
        if not asked:
            raise RefreshUnavailableError(
                f"no enabled metadata provider can look up this {kind.value} by "
                + ", ".join(identifier.namespace for identifier in identifiers)
            )
        if failures:
            raise RefreshUnavailableError("; ".join((*refusals.values(), *failures)))
        if refusals:
            raise RefreshRefusedError("; ".join(refusals.values()))
        raise RefreshUnavailableError(f"no metadata provider lists this {kind.value} any more")


def _announced(items: Sequence[ItemPresentation]) -> bool:
    """An undated item in a group whose other items are dated: announced, not aired."""

    groups: dict[str | None, list[ItemPresentation]] = {}
    for item in items:
        groups.setdefault(None if item.group is None else item.group.key, []).append(item)
    return any(
        any(item.dated is None for item in members)
        and any(item.dated is not None for item in members)
        for members in groups.values()
    )
