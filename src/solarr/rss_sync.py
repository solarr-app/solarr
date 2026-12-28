"""RSS sync: grab what wanted items need from each indexer's recent releases (ADR-0057).

Every few minutes each RSS-capable indexer is read once. Each release is
resolved against the whole library; a release whose preferred reading covers
only wanted items is submitted, grouped with the others for the same items,
as a search operation that judges those releases instead of searching. The
operation applies the automatic search's own gates and reserves its scope, so
RSS never races a manual or sweep search of the same items.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Protocol

from solarr.acquisition_contract import AcquirableModule
from solarr.acquisition_judging import INDEXER_SLOTS, IndexerSlots
from solarr.availability import AvailabilityGate
from solarr.decision import feed_since, revision_bar, revision_key
from solarr.diagnostics import SettingValues
from solarr.log_text import counted, strip_urls
from solarr.media import (
    Availability,
    ClaimCoordinator,
    ClaimScopedModule,
    LibraryTarget,
    ReleaseReader,
    ReleaseReading,
)
from solarr.plugin_channel import PluginStarting, PluginUnavailable
from solarr.quality import VIDEO_DOMAIN
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.scheduler import ScheduledTask, StopSignal, TaskScheduler
from solarr.search_operations import SearchBusyError, SearchOutcome, SearchTerminalError
from solarr.season_packs import PackUpgradeMode, PackUpgradeRule
from solarr.upgrades import UpgradeCandidate
from solarr_plugin_api import FeedRequest, Release

__all__ = [
    "RSS_SYNC_TASK",
    "RssSync",
    "RssSyncConfiguration",
    "RssSyncSettings",
    "rss_sync_payload",
]

logger = logging.getLogger(__name__)

RSS_SYNC_TASK = "rss.sync"

ENABLED_SETTING = "rss_sync.enabled"
INTERVAL_SETTING = "rss_sync.interval_minutes"

DEFAULT_INTERVAL_MINUTES = 15
INTERVAL_MINUTES_RANGE = (10, 120)

#: How long one indexer's feed may take to answer, unless its own timeout is longer.
FEED_DEADLINE = 30.0

_FEED = frozenset({"rss"})


class FeedSources(Protocol):
    def capable_selection(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None
    ) -> tuple[tuple[str, ...], bool]: ...

    def recent_with_timeout(
        self, key: str, request: FeedRequest, timeout: float
    ) -> tuple[Release, ...]: ...

    def answer_limit(self, key: str, usual: float) -> float: ...

    def searches(self, key: str, kind: str) -> bool: ...

    def display_name(self, key: str) -> str: ...

    def blocked(self, keys: Sequence[str]) -> Mapping[str, datetime]: ...

    def record_success(self, key: str) -> None: ...

    def record_failure(self, key: str) -> None: ...


class UnmetItems(Protocol):
    def monitored_upgradable(self) -> tuple[UpgradeCandidate, ...]: ...


class FeedAcquisitions(Protocol):
    def start(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> AcquisitionRecord: ...

    def live(self) -> tuple[AcquisitionRecord, ...]: ...


@dataclass(frozen=True, slots=True)
class RssSyncConfiguration:
    enabled: bool
    interval_minutes: int


class RssSyncSettings:
    """RSS sync's saved settings; an unsaved or unreadable value is its default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def current(self) -> RssSyncConfiguration:
        saved = self._settings.get(INTERVAL_SETTING)
        try:
            interval = int(saved) if saved is not None else DEFAULT_INTERVAL_MINUTES
        except ValueError:
            interval = DEFAULT_INTERVAL_MINUTES
        low, high = INTERVAL_MINUTES_RANGE
        return RssSyncConfiguration(
            self._settings.get(ENABLED_SETTING) != "false",
            interval if low <= interval <= high else DEFAULT_INTERVAL_MINUTES,
        )

    def update(self, configuration: RssSyncConfiguration) -> RssSyncConfiguration:
        low, high = INTERVAL_MINUTES_RANGE
        if not low <= configuration.interval_minutes <= high:
            raise ValueError(f"RSS sync interval must be between {low} and {high} minutes")
        self._settings.set(ENABLED_SETTING, "true" if configuration.enabled else "false")
        self._settings.set(INTERVAL_SETTING, str(configuration.interval_minutes))
        logger.info(
            "RSS sync %s: every %d min",
            "on" if configuration.enabled else "off",
            configuration.interval_minutes,
        )
        return configuration


class RssSync:
    def __init__(
        self,
        modules: Callable[[], Sequence[AcquirableModule]],
        indexers: FeedSources,
        upgrades: UnmetItems,
        acquisitions: FeedAcquisitions,
        tag_ids_for: Callable[[LibraryTarget], tuple[int, ...]],
        settings: RssSyncSettings,
        *,
        availability: AvailabilityGate | None = None,
        indexer_slots: IndexerSlots = INDEXER_SLOTS,
        pack_rule: Callable[[], PackUpgradeRule] = PackUpgradeRule,
        acquisition_enabled: Callable[[str], bool] = lambda _owner: True,
    ) -> None:
        self._modules = modules
        self._pack_rule = pack_rule
        self._availability = availability
        self._indexers = indexers
        self._upgrades = upgrades
        self._acquisitions = acquisitions
        self._tag_ids_for = tag_ids_for
        self._settings = settings
        self._indexer_slots = indexer_slots
        self._acquisition_enabled = acquisition_enabled

    def task(self) -> ScheduledTask:
        return ScheduledTask(
            RSS_SYNC_TASK,
            lambda: timedelta(minutes=self._settings.current().interval_minutes),
            lambda: self._settings.current().enabled,
            self.run,
        )

    def run(self, stop: StopSignal | None = None) -> str:
        """Read every feed, submit what wanted items need, and log the pass in one line."""

        sources = self._indexers.capable_selection(_FEED, target_tag_ids=None)[0]
        if not sources:
            summary = "no enabled indexer to read"
            logger.info("RSS sync: %s", summary)
            return summary
        # Feeds backed off after failures are not read (ADR-0059).
        blocked = self._indexers.blocked(sources)
        # One snapshot of the library per pass, for the feed request and the claims.
        modules = {module.owner: module for module in self._modules()}
        request, others = self._requests(tuple(modules.values()))
        releases, answered, halted = self._read(
            [key for key in sources if key not in blocked], request, others, stop
        )
        groups: dict[tuple[LibraryTarget, tuple[str, ...]], list[tuple[Release, str]]] = {}
        held: dict[LibraryTarget, Availability] = {}
        if not halted:
            groups, held = self._groups(modules, releases)
        judged = grabbed = busy = failed = 0
        live = self._live()
        for (target, item_keys), candidates in sorted(
            groups.items(),
            # A larger set first, so a pack every item wants is judged before
            # the single items it covers.
            key=lambda group: (group[0][0].owner, group[0][0].key, -len(group[0][1]), group[0][1]),
        ):
            if stop is not None and stop.is_set():
                halted = "stopped by shutdown"
                break
            if any((target, key) in live for key in item_keys):
                # An earlier group of this pass grabbed some of these items.
                continue
            try:
                record = self._acquisitions.start(
                    target, item_keys, quiet=True, candidates=candidates
                )
            except SearchBusyError:
                busy += 1
                continue
            except SearchTerminalError as error:
                if error.operation.started is None:
                    busy += 1
                    continue
                if error.operation.outcome is SearchOutcome.NO_RESULT:
                    # Every release was refused; nothing was recorded for it.
                    judged += 1
                    continue
                logger.warning(
                    "RSS sync judgement of %s failed: %s",
                    ", ".join(item_keys),
                    strip_urls(str(error)),
                )
                failed += 1
                continue
            except Exception as error:  # noqa: BLE001 -- one group never ends the pass
                logger.warning(
                    "RSS sync judgement of %s failed: %s",
                    ", ".join(item_keys),
                    strip_urls(str(error)),
                )
                failed += 1
                continue
            judged += 1
            if record.state is AcquisitionState.GRABBED:
                grabbed += 1
                live.update((record.target, key) for key in record.item_keys)
        summary = (
            f"read {counted(len(releases), 'release')} from {answered} of "
            f"{counted(len(sources), 'indexer')}"
            + (f" ({len(blocked)} backed off after failures)" if blocked else "")
            + f"; {judged} of {counted(len(groups), 'match', 'matches')} judged, {grabbed} grabbed"
        )
        if busy:
            summary += f", {busy} skipped as busy"
        if failed:
            summary += f", {failed} failed"
        waiting = sum(1 for verdict in held.values() if verdict.dated)
        if waiting:
            summary += f", {counted(waiting, 'title')} not yet available"
        if len(held) > waiting:
            summary += f", {counted(len(held) - waiting, 'title')} with no release date known"
        if halted:
            summary += f"; {halted}"
        logger.info("RSS sync %s", summary)
        return summary

    def _requests(
        self, modules: Sequence[AcquirableModule]
    ) -> tuple[FeedRequest, list[tuple[frozenset[str], FeedRequest]]]:
        """The video feed request, and one per other quality domain with a title.

        Each other request comes with the search kinds it serves. A request of
        its own has its own page, so one domain never displaces another.
        """

        domains: dict[str, list[AcquirableModule]] = {VIDEO_DOMAIN: []}
        for module in modules:
            if self._acquisition_enabled(module.owner):
                domains.setdefault(module.reader.domain, []).append(module)

        def request(found: Sequence[AcquirableModule]) -> FeedRequest:
            return FeedRequest(
                tuple(sorted({category for one in found for category in one.feed_categories}))
            )

        video = request(domains.pop(VIDEO_DOMAIN))
        others: list[tuple[frozenset[str], FeedRequest]] = []
        for found in domains.values():
            kinds = frozenset(kind for module in found for kind in _search_kinds(module))
            if kinds:
                others.append((kinds, request(found)))
        return video, others

    def _read(
        self,
        sources: Sequence[str],
        request: FeedRequest,
        others: Sequence[tuple[frozenset[str], FeedRequest]],
        stop: StopSignal | None,
    ) -> tuple[list[tuple[Release, str]], int, str]:
        """Each source's recent releases, once each; a failing source is skipped."""

        stopped = Event()

        def read(key: str) -> tuple[Release, ...] | None:
            if stop is not None and stop.is_set():
                stopped.set()
                return None
            try:
                limit = self._indexers.answer_limit(key, FEED_DEADLINE)
                recent = self._indexers.recent_with_timeout(key, request, limit)
            except PluginStarting:
                return None
            except PluginUnavailable as error:
                # Host-caused, so no back-off.
                logger.warning(
                    "indexer %r was unavailable for the RSS feed read: %s",
                    self._indexers.display_name(key),
                    error,
                )
                return None
            except TimeoutError:
                logger.warning(
                    "indexer %r did not answer the RSS feed read in time",
                    self._indexers.display_name(key),
                )
            except Exception as error:  # noqa: BLE001 -- one indexer never ends the pass
                logger.warning("%s (RSS feed read)", strip_urls(str(error)))
            else:
                self._indexers.record_success(key)
                return recent + read_others(key, limit)
            self._indexers.record_failure(key)
            return None

        def read_others(key: str, limit: float) -> tuple[Release, ...]:
            """The other domains' feeds; a failure here is logged and backs nothing off."""

            found: tuple[Release, ...] = ()
            for kinds, other in others:
                if stop is not None and stop.is_set():
                    stopped.set()
                    break
                if not any(self._indexers.searches(key, kind) for kind in kinds):
                    continue
                try:
                    found += self._indexers.recent_with_timeout(key, other, limit)
                except PluginStarting:
                    continue
                except Exception as error:  # noqa: BLE001 -- one indexer never ends the pass
                    logger.warning(
                        "indexer %r RSS feed read of categories %s failed: %s",
                        self._indexers.display_name(key),
                        ",".join(map(str, other.categories)),
                        strip_urls(str(error)),
                    )
            return found

        releases: list[tuple[Release, str]] = []
        seen: set[tuple[str, str]] = set()
        answered = 0
        # Every feed at once, kept in source order (as in search).
        for key, recent in zip(sources, self._indexer_slots.fan_out(sources, read), strict=True):
            if recent is None:
                continue
            answered += 1
            for release in recent:
                identity = (release.protocol, release.download_url)
                if identity not in seen:
                    seen.add(identity)
                    releases.append((release, key))
        return releases, answered, "stopped by shutdown" if stopped.is_set() else ""

    def _groups(
        self, modules: Mapping[str, AcquirableModule], releases: Sequence[tuple[Release, str]]
    ) -> tuple[
        dict[tuple[LibraryTarget, tuple[str, ...]], list[tuple[Release, str]]],
        dict[LibraryTarget, Availability],
    ]:
        """Releases whose preferred reading covers only wanted, idle items, by item set.

        A target its module holds back as not yet available is left out, as
        upstream's RSS sync refuses a movie before its minimum availability
        (ADR-0060); those targets and their verdicts are returned beside the
        groups.
        """

        coordinator = ClaimCoordinator(tuple(modules.values()))
        wanted = {
            (candidate.target, candidate.item_key): candidate
            for candidate in self._upgrades.monitored_upgradable()
        }
        oldest = feed_since(datetime.now(UTC))
        partial_packs = self._pack_rule().mode is not PackUpgradeMode.ALL
        live = self._live()
        admitted: dict[LibraryTarget, frozenset[str]] = {}
        verdicts: dict[LibraryTarget, Availability | None] = {}
        selections: dict[frozenset[int], frozenset[str]] = {}
        groups: dict[tuple[LibraryTarget, tuple[str, ...]], list[tuple[Release, str]]] = {}
        for release, source in releases:
            try:
                claims = coordinator.resolve(release.title, categories=release.categories)
                enabled_claims = frozenset(
                    claim for claim in claims if self._acquisition_enabled(claim.target.owner)
                )
                targets = {claim.target for claim in enabled_claims}
                if len(targets) != 1:
                    # Nothing in the library, or more than one target: not ours to guess.
                    continue
                (target,) = targets
                preferred = modules[target.owner].select(target, enabled_claims)
            except Exception as error:  # noqa: BLE001 -- one title never ends the pass
                logger.warning(
                    "RSS release %r was not resolved: %s", release.title, strip_urls(str(error))
                )
                continue
            if not preferred:
                continue
            item_keys = tuple(sorted(item.key for item in preferred[0].items))
            if any((target, key) not in wanted or (target, key) in live for key in item_keys):
                continue
            module = modules[target.owner]
            enough = (
                any
                if partial_packs
                and isinstance(module, ClaimScopedModule)
                and module.claim_pack(preferred[0]) is not None
                else all
            )
            if not enough(
                _may_revise(wanted[target, key], preferred[0].reading, oldest, module.reader)
                for key in item_keys
            ):
                # Only a proper or repack may replace one of these files, and
                # this release cannot be one: it never reaches a judgement. A
                # pack that may keep some files is judged when it could
                # improve any (ADR-0085).
                continue
            if target not in verdicts:
                verdicts[target] = (
                    None
                    if self._availability is None
                    else self._availability.held(modules[target.owner], target)
                )
            if verdicts[target] is not None:
                continue
            if target not in admitted:
                # The feeds a target admits depend only on its tags, so they
                # are selected once per tag set rather than once per target.
                tag_ids = frozenset(self._tag_ids_for(target))
                if tag_ids not in selections:
                    selections[tag_ids] = frozenset(
                        self._indexers.capable_selection(_FEED, target_tag_ids=tag_ids)[0]
                    )
                admitted[target] = selections[tag_ids]
            if source not in admitted[target]:
                continue
            groups.setdefault((target, item_keys), []).append((release, source))
        return groups, {
            target: verdict for target, verdict in verdicts.items() if verdict is not None
        }

    def _live(self) -> set[tuple[LibraryTarget, str]]:
        return {
            (record.target, item_key)
            for record in self._acquisitions.live()
            for item_key in record.item_keys
        }


def _search_kinds(module: AcquirableModule) -> frozenset[str]:
    """The kinds ``module`` searches by, read off its first title; none without one."""

    targets = module.targets()
    if not targets:
        return frozenset()
    return frozenset(query.kind for query in module.search_queries(module.expand(targets[0])[:1]))


def _may_revise(
    candidate: UpgradeCandidate, reading: ReleaseReading, oldest: datetime, reader: ReleaseReader
) -> bool:
    """Whether a release could be a proper or repack the gate takes for this item.

    Only a revision-only candidate is checked, and only by what needs no
    profile: a higher revision (the gate still compares the quality), the
    repack's release group and the file's age (``revision_bar``).
    """

    present = candidate.present
    if not candidate.revision_only or present is None:
        return True
    return (
        revision_key(reading.revision) > revision_key(present.revision)
        and revision_bar(reading, present, oldest, reader=reader) is None
    )


def rss_sync_payload(
    settings: RssSyncSettings, scheduler: TaskScheduler, sync: RssSync
) -> dict[str, object]:
    configuration = settings.current()
    last = scheduler.last_run(RSS_SYNC_TASK)
    due = scheduler.next_due(sync.task())
    return {
        "enabled": configuration.enabled,
        "interval_minutes": configuration.interval_minutes,
        "running": scheduler.running,
        "last_started": None if last is None else last.started.isoformat(),
        "last_finished": (
            None if last is None or last.finished is None else last.finished.isoformat()
        ),
        "last_summary": "" if last is None else last.summary,
        "next_due": None if due is None else due.isoformat(),
    }
