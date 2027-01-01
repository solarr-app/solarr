"""Searching indexers and judging releases (ADR-0022 Decision 3).

One search fans out over every eligible indexer through a host-wide slot
pool; each release is then judged against the target's quality profile, its
size limits, the blocklist and what is already queued or on disk.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from functools import cache, partial
from threading import BoundedSemaphore, Event
from time import monotonic
from typing import cast

from solarr.acquisition.blocklist import BlocklistEntry, matching_entry
from solarr.acquisition.contract import AcquirableModule
from solarr.acquisition.repairs import repair_due, replacement_checkable
from solarr.files.records import ItemFile
from solarr.media import (
    ClaimCoordinator,
    ClaimScopedModule,
    ImportVerifyingModule,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    ReleaseEnrichingModule,
    ReleaseReader,
    ReleaseReading,
    describe_items,
    presented_items,
)
from solarr.plugins.channel import PluginStarting, PluginUnavailable
from solarr.plugins.indexers import IndexerService, NfoSources
from solarr.plugins.registry import ActivationError
from solarr.policy.decision import (
    DecisionPolicy,
    PackScope,
    ReleaseAssessment,
    ReleaseGrade,
    feed_since,
    revision_key,
)
from solarr.policy.formats import ReleaseContext
from solarr.policy.release_order import age_rank, peer_rank, protocol_rank
from solarr.policy.season_packs import PackUpgradeRule
from solarr.quality.definitions import VIDEO_DOMAIN, QualityProfile
from solarr.quality.sizes import SizeLimit, check_size, size_rank
from solarr.queue import AcquisitionRecord, AcquisitionState, RejectionCategory, RemovedEntry
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.files import ItemFileStore
from solarr_parser import Revision
from solarr_plugin_api import MetadataResult, Release

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.acquisition")


# How many indexer calls the whole process makes at once. Upstream's
# ReleaseSearchService.Dispatch awaits every indexer together (Task.WhenAll);
# calls now use persistent instance workers, and up to four searches plus an
# RSS pass can run side by side. One host-wide slot pool caps their concurrent
# calls: eight keeps a 19-indexer search to three waves of at most 30 s, well
# inside the five-minute operation deadline. ADR-0067 weighs longer timeouts.
INDEXER_FAN_OUT = 8

#: How long one indexer may take over a search's queries, unless its own
#: timeout is longer.
SEARCH_LIMIT = 30.0
#: Bounds on the optional post-search NFO enrichment pass.
NFO_PASS_LIMIT = 15.0
NFO_REQUEST_TIMEOUT = 5.0
NFO_MIN_OPERATION_HEADROOM = 35.0
MAX_NFO_LOOKUPS = 10


class IndexerSlots:
    """A pool of indexer-call slots that every fan-out drawing on it shares.

    ``poll`` is how often a call waiting for a slot consults its ``waiting``
    guard. Search and RSS share the process-wide ``INDEXER_SLOTS`` unless
    given another pool.
    """

    def __init__(self, size: int = INDEXER_FAN_OUT, *, poll: float = 1.0) -> None:
        if size < 1:
            raise ValueError("an indexer slot pool needs at least one slot")
        self._size = size
        self._slots = BoundedSemaphore(size)
        self._poll = poll

    def fan_out[K, R](
        self,
        keys: Sequence[K],
        call: Callable[[K], R],
        *,
        waiting: Callable[[], object] | None = None,
    ) -> list[R]:
        """``call(key)`` for every key concurrently, answers in ``keys`` order.

        Each call runs only once it holds a slot, so an indexer's own budget,
        which ``call`` starts, is never spent queueing. ``waiting`` is
        consulted while a call waits for a slot: an operation guard there ends
        the wait at the operation's cancellation or deadline.

        ``call`` contains one indexer's own faults and budget. Anything it (or
        ``waiting``) raises instead aborts the fan-out and is re-raised here:
        calls not yet started never start, and calls already running finish
        within their own budgets with their answers dropped. The pool is
        private to the fan-out, never the job pool a search runs on, so a
        search cannot wait on its own workers.
        """

        if not keys:
            return []
        aborted = Event()

        def slotted(key: K) -> R | None:
            while not self._slots.acquire(timeout=self._poll):
                if aborted.is_set():
                    return None
                if waiting is not None:
                    waiting()
            try:
                if aborted.is_set():
                    return None
                return call(key)
            finally:
                self._slots.release()

        executor = ThreadPoolExecutor(
            max_workers=min(len(keys), self._size), thread_name_prefix="solarr-indexer"
        )
        try:
            futures = [executor.submit(slotted, key) for key in keys]
            wait(futures, return_when=FIRST_EXCEPTION)
            for future in futures:
                if future.done() and future.exception() is not None:
                    aborted.set()
                    future.result()
            return [cast(R, future.result()) for future in futures]
        finally:
            executor.shutdown(wait=False, cancel_futures=True)


INDEXER_SLOTS = IndexerSlots()


@dataclass(frozen=True, slots=True)
class Graded:
    """One release with the verdict this request's profile gave it."""

    release: Release
    indexer: str
    grade: ReleaseGrade | None
    reason: str
    claims_target: bool
    quality: str | None = None
    blocklist_id: str | None = None
    #: The items the release's preferred claim covers: what a grab acquires.
    items: tuple[MediaItem, ...] = ()
    #: The media module's preference between releases of equal grade.
    preference: tuple[int, ...] = ()
    #: Which gate refused it; None when graded.
    category: RejectionCategory | None = None
    #: How well its size suits its quality's preferred size.
    size_rank: int = 0
    #: Preferred release reading when a claim covered the target.
    reading: ReleaseReading | None = None


class IneligibleIndexers(Enum):
    """Why no indexer may be asked, in the words a person reads."""

    TAGS = "no eligible indexers for target tags"
    KIND = "no indexer searches for this kind of title; set its categories in Settings"


class NoEligibleIndexers(LookupError):
    def __init__(self, cause: IneligibleIndexers) -> None:
        super().__init__(cause.value)
        self.cause = cause


@dataclass(frozen=True, slots=True)
class Assessment:
    """One search, judged: everything a decision about it needs, gathered once."""

    module: AcquirableModule
    items: tuple[MediaItem, ...]
    policy: DecisionPolicy
    query: str
    searched: bool
    graded: tuple[Graded, ...]
    unavailable: tuple[str, ...] = ()
    provider_count: int = 0
    #: Unavailable indexers not asked because they are backed off (ADR-0059).
    backed_off: tuple[tuple[str, datetime], ...] = ()
    ineligible: IneligibleIndexers | None = None

    @property
    def eligible(self) -> bool:
        return self.ineligible is None


def _blocked_reason(entry: BlocklistEntry) -> str:
    return f"release is blocklisted since {entry.created.date().isoformat()}: {entry.reason}"


def _imports_of(
    records: Sequence[AcquisitionRecord],
    removed: Sequence[RemovedEntry],
    release: Release,
    keys: set[str],
) -> tuple[list[AcquisitionRecord], list[RemovedEntry]]:
    """The earlier acquisitions of some of these items that imported this release:
    the records, and the entries a person cleared from the queue.

    By name as well as by link: a link can carry a session's key, and another
    indexer offers the same release under its own. A cleared entry is matched
    by name alone.
    """

    title = release.title.casefold()
    return (
        [
            record
            for record in records
            if record.state is AcquisitionState.IMPORTED
            and record.release is not None
            and (
                record.release.title.casefold() == title
                or record.release.download_url == release.download_url
            )
            and not keys.isdisjoint(record.item_keys)
        ],
        [
            entry
            for entry in removed
            if entry.release_title is not None
            and entry.release_title.casefold() == title
            and not keys.isdisjoint(entry.item_keys)
        ],
    )


def _mislabelled(
    imports: tuple[Sequence[AcquisitionRecord], Sequence[RemovedEntry]],
    named: str,
    name_of: Callable[[str], str],
) -> str | None:
    """Why a release imported before is not taken again: what it brought is not
    what its name says, or was never recorded."""

    records, cleared = imports
    for quality in (*(r.quality for r in records), *(e.quality for e in cleared)):
        if quality is not None and quality != named:
            refusal = f"already imported, and it was {name_of(quality)}"
            return refusal if named == "unknown" else f"{refusal}, not {name_of(named)}"
    return "already imported once" if any(e.quality is None for e in cleared) else None


def _ordered(
    graded: Sequence[Graded], profile: QualityProfile, now: datetime
) -> tuple[Graded, ...]:
    """Accepted releases best-first, then this target's refused ones, then the rest.

    The accepted head follows upstream's ``DownloadDecisionComparer`` chain
    (ADR-0022 Decision 3): quality, revision, custom-format
    score, protocol, the media module's preference (episode count and number),
    torrent peers or usenet age, then the preferred size. Every key
    after the score only separates releases the profile already considers
    equivalent. Indexer priority and indexer flags have no Solarr setting, so
    they tie, as they do on a stock upstream install.

    Only the accepted head decides an automatic grab; the refused tail is
    ordered for a person choosing what to overrule: this target's
    releases by the profile's quality rank, best first, with qualities it
    disallows after every ranked one, then the releases that are not this
    target's at all, best seeded first, since no grab can take them.
    """

    def key(
        pair: tuple[ReleaseGrade, Graded],
    ) -> tuple[int, tuple[int, int], int, int, tuple[int, ...], tuple[int, int], int, int]:
        grade, entry = pair
        release = entry.release
        return (
            grade.group_rank,
            revision_key(grade.revision),
            grade.format_score,
            protocol_rank(release.protocol),
            entry.preference,
            # Each comparer applies only between two releases of its protocol;
            # the protocol key has already separated the others.
            peer_rank(release.seeders, release.peers) if release.protocol == "torrent" else (0, 0),
            age_rank(release.published, now) if release.protocol == "usenet" else 0,
            entry.size_rank,
        )

    accepted = sorted(
        ((entry.grade, entry) for entry in graded if entry.grade is not None),
        key=key,
        reverse=True,
    )

    def rank(entry: Graded) -> int:
        found = None if entry.quality is None else profile.rank(entry.quality)
        return -1 if found is None else found

    refused = sorted(
        (entry for entry in graded if entry.grade is None and entry.claims_target),
        key=lambda entry: (rank(entry), entry.release.seeders or 0, entry.release.size or 0),
        reverse=True,
    )
    foreign = sorted(
        (entry for entry in graded if entry.grade is None and not entry.claims_target),
        key=lambda entry: entry.release.seeders or 0,
        reverse=True,
    )
    return tuple(entry for _, entry in accepted) + tuple(refused) + tuple(foreign)


def _no_tags(target: LibraryTarget) -> tuple[int, ...]:
    del target
    return ()


def _no_blocklist(target: LibraryTarget) -> tuple[BlocklistEntry, ...]:
    del target
    return ()


class ReleaseJudge:
    """Search every indexer for a target's items and judge each release against its policy."""

    def __init__(
        self,
        *,
        module_for: Callable[[str], AcquirableModule | None],
        policy_for: Callable[[LibraryTarget], DecisionPolicy],
        indexers: IndexerService,
        store: AcquisitionStore,
        files: ItemFileStore,
        tag_ids_for: Callable[[LibraryTarget], tuple[int, ...]] = _no_tags,
        blocklist_for: Callable[[LibraryTarget], Sequence[BlocklistEntry]] = _no_blocklist,
        size_limits_for: Callable[[LibraryTarget], Mapping[str, SizeLimit]] | None = None,
        metadata_for: Callable[[LibraryTarget], MetadataResult | None] | None = None,
        monitored_for: Callable[[LibraryTarget], Mapping[str, bool]] | None = None,
        indexer_slots: IndexerSlots = INDEXER_SLOTS,
        clock: Callable[[], float] = monotonic,
        pack_rule: Callable[[], PackUpgradeRule] = PackUpgradeRule,
        acquisition_enabled: Callable[[str], bool] = lambda _owner: True,
        require_enabled: Callable[[str], None] = lambda _owner: None,
        max_nfo_lookups: int = MAX_NFO_LOOKUPS,
    ) -> None:
        """``monitored_for`` gives recorded item flags; an unrecorded item is
        monitored, and absent, every item is. ``pack_rule`` gives the saved
        season pack rule (ADR-0085)."""

        self._acquisition_enabled = acquisition_enabled
        self._require_enabled = require_enabled
        self._blocklist_for = blocklist_for
        self._clock = clock
        self._files = files
        self._indexer_slots = indexer_slots
        self._indexers = indexers
        self._max_nfo_lookups = max_nfo_lookups
        self._metadata_for = metadata_for
        self._module_for = module_for
        self._monitored_for = monitored_for
        self._pack_rule = pack_rule
        self._policy_for = policy_for
        self._size_limits_for = size_limits_for
        self._store = store
        self._tag_ids_for = tag_ids_for

    # -- assessment --------------------------------------------------------

    def prepare(
        self, target: LibraryTarget, item_keys: tuple[str, ...]
    ) -> tuple[AcquirableModule, tuple[MediaItem, ...], DecisionPolicy]:
        """Resolve one request's module, items and policy, or say why not."""

        module, items = self.resolve(target, item_keys)
        return module, items, self._policy_for(target)

    def resolve(
        self, target: LibraryTarget, item_keys: tuple[str, ...]
    ) -> tuple[AcquirableModule, tuple[MediaItem, ...]]:
        """Resolve one request's module and items, or say why not.

        Validating a request needs no policy: building one reads the profile
        and every format, and an RSS pass validates a set per wanted item set
        before its job judges it with a policy of its own.
        """

        if not item_keys:
            raise ValueError("at least one item key is required")
        if len(set(item_keys)) != len(item_keys):
            raise ValueError("item keys must be unique")
        module = self._module_for(target.owner)
        if module is None:
            raise LookupError(f"no media module owns targets of kind {target.owner!r}")
        self._require_enabled(target.owner)
        if not self._acquisition_enabled(target.owner):
            raise ValueError(f"acquisition is disabled for media type {target.owner!r}")
        expanded = {item.key: item for item in module.expand(target)}
        missing = [key for key in item_keys if key not in expanded]
        if missing:
            raise LookupError(f"unknown item keys: {', '.join(sorted(missing))}")
        return module, tuple(expanded[key] for key in item_keys)

    def assess(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        *,
        operation_guard: Callable[[], float] | None = None,
        supplied: Sequence[tuple[Release, str]] | None = None,
    ) -> Assessment:
        """Search every capable indexer for one request and judge the answers.

        ``supplied`` releases are judged instead of searching; only those from
        an indexer the target's tags admit are considered.
        """

        module, items, policy = self.prepare(target, item_keys)
        query = module.search_query(items)
        if supplied is not None:
            admitted, running = self._indexers.capable_selection(
                frozenset(), target_tag_ids=frozenset(self._tag_ids_for(target))
            )
            offered = [(release, key) for release, key in supplied if key in admitted]
            graded = _ordered(
                self.judge(target, module, items, policy, item_keys, offered, feed=True),
                policy.profile,
                datetime.now(UTC),
            )
            graded = self._enrich_graded(
                target,
                module,
                items,
                policy,
                item_keys,
                graded,
                feed=True,
                operation_guard=operation_guard,
            )
            return Assessment(
                module,
                items,
                policy,
                query,
                bool(offered),
                graded,
                (),
                len({key for _, key in offered}),
                ineligible=None if admitted or not running else IneligibleIndexers.TAGS,
            )
        queries = module.search_queries(items)
        candidates: list[tuple[Release, str]] = []
        unavailable: list[str] = []
        eligible, capable = self._indexers.capable_selection(
            frozenset({"search"}), target_tag_ids=frozenset(self._tag_ids_for(target))
        )
        kinds = {search_query.kind for search_query in queries}

        def serves(key: str) -> bool:
            return any(self._indexers.searches(key, kind) for kind in kinds)

        # Outside video, a declining indexer takes no part: it would answer
        # without a request, clearing its back-off and hiding an outage.
        # Video searches keep counting it, as they always have, and ask no
        # further once one indexer serves them.
        if module.reader.domain != VIDEO_DOMAIN:
            serving = tuple(filter(serves, eligible))
        else:
            serving = eligible if any(map(serves, eligible)) else ()
        if eligible and not serving:
            logger.info(
                "no indexer searches for %s titles; declined by %s",
                ", ".join(sorted(kinds)),
                ", ".join(map(self._indexers.display_name, eligible)),
            )
            return Assessment(
                module,
                items,
                policy,
                query,
                False,
                (),
                ineligible=IneligibleIndexers.KIND,
            )
        eligible = serving
        # An indexer backed off after failures is not asked, as upstream's
        # enabled lists leave it out, but it still counts as eligible: when
        # every eligible indexer is backed off the search is an outage
        # (ADR-0059).
        blocked = self._indexers.blocked(eligible)
        searchable = tuple(key for key in eligible if key not in blocked)

        def ask(indexer_key: str) -> tuple[bool, list[Release]]:
            """One indexer's queries in order under its own budget."""

            limit = self._indexers.answer_limit(indexer_key, SEARCH_LIMIT)
            deadline = self._clock() + limit
            seen: set[tuple[str, str]] = set()
            found: list[Release] = []
            answered = failed = False
            for search_query in queries:
                own_budget = True
                try:
                    remaining = limit if operation_guard is None else operation_guard()
                    own_budget = remaining >= deadline - self._clock()
                    budget = min(deadline - self._clock(), remaining)
                    if budget <= 0:
                        # Earlier queries spent the shared budget; the indexer
                        # answered, so this is no provider fault.
                        logger.info(
                            "indexer %r search budget spent before %r",
                            self._indexers.display_name(indexer_key),
                            search_query.query,
                        )
                        break
                    releases = self._indexers.search_with_timeout(indexer_key, search_query, budget)
                    if operation_guard is not None:
                        operation_guard()
                except PluginStarting:
                    break
                except PluginUnavailable as error:
                    # The host stopped or replaced the worker (a restart, a
                    # saved configuration): no fault of the indexer's, so no
                    # back-off.
                    logger.warning(
                        "indexer %r was unavailable for the search %r: %s",
                        self._indexers.display_name(indexer_key),
                        search_query.query,
                        error,
                    )
                    break
                except (ActivationError, TimeoutError) as error:
                    if isinstance(error, TimeoutError):
                        logger.warning(
                            "indexer %r did not answer the search %r in time",
                            self._indexers.display_name(indexer_key),
                            search_query.query,
                        )
                    else:
                        # The boundary's message names the indexer and its
                        # reason: a refused key and an unreachable host need
                        # different fixes.
                        logger.warning("%s (search %r)", error, search_query.query)
                    # A timeout is the indexer's failure only when it had its
                    # own full budget: not when the operation's deadline cut
                    # the query short, nor when earlier queries it answered
                    # spent the budget (as the branch above says).
                    failed = not isinstance(error, TimeoutError) or (own_budget and not answered)
                    break
                answered = True
                for release in releases:
                    identity = (release.protocol, release.download_url)
                    if identity not in seen:
                        seen.add(identity)
                        found.append(release)
            # One outcome per indexer per search, as upstream records once
            # per FetchReleases.
            if failed:
                self._indexers.record_failure(indexer_key)
            elif answered:
                self._indexers.record_success(indexer_key)
            return answered, found

        # Every indexer at once, as upstream Dispatch does; answers are kept in
        # ``eligible`` order so judging and its tie-breaks never depend on
        # which indexer replied first.
        answers = dict(
            zip(
                searchable,
                self._indexer_slots.fan_out(searchable, ask, waiting=operation_guard),
                strict=True,
            )
        )
        for indexer_key in eligible:
            answered, found = answers.get(indexer_key, (False, []))
            if not answered:
                unavailable.append(indexer_key)
            candidates.extend((release, indexer_key) for release in found)
        graded = _ordered(
            self.judge(target, module, items, policy, item_keys, candidates),
            policy.profile,
            datetime.now(UTC),
        )
        graded = self._enrich_graded(
            target,
            module,
            items,
            policy,
            item_keys,
            graded,
            feed=False,
            operation_guard=operation_guard,
        )
        return Assessment(
            module,
            items,
            policy,
            query,
            bool(candidates),
            graded,
            tuple(unavailable),
            len(eligible),
            tuple(blocked.items()),
            None if eligible or not capable else IneligibleIndexers.TAGS,
        )

    def _enrich_graded(
        self,
        target: LibraryTarget,
        module: AcquirableModule,
        items: tuple[MediaItem, ...],
        policy: DecisionPolicy,
        item_keys: tuple[str, ...],
        graded: tuple[Graded, ...],
        *,
        feed: bool,
        operation_guard: Callable[[], float] | None,
    ) -> tuple[Graded, ...]:
        """Fetch NFO metadata for unclear releases best-first and re-judge changed ones."""

        if not isinstance(module, ReleaseEnrichingModule) or not isinstance(
            self._indexers, NfoSources
        ):
            return graded
        wanted = frozenset(items)
        pass_deadline = self._clock() + NFO_PASS_LIMIT
        skip_indexers: set[str] = set()
        network_exhausted = False
        lookups = 0
        updated: dict[int, tuple[Release, str]] = {}
        for index, entry in enumerate(graded):
            if (
                not entry.claims_target
                or entry.reading is None
                or entry.release.protocol != "usenet"
                or entry.release.has_nfo is False
                or entry.blocklist_id is not None
            ):
                continue
            if entry.grade is None and (
                entry.category is not RejectionCategory.MISMATCH
                or (entry.quality is not None and policy.profile.rank(entry.quality) is None)
            ):
                continue
            claim = MediaClaim(target, entry.reading, entry.items)
            if not module.needs_release_nfo(
                claim, wanted, None if entry.grade is not None else entry.reason
            ):
                continue
            nfo = self._indexers.cached_nfo(entry.indexer, entry.release)
            if nfo is None:
                if (
                    network_exhausted
                    or entry.indexer in skip_indexers
                    or lookups >= self._max_nfo_lookups
                ):
                    continue
                if operation_guard is not None:
                    remaining_op = operation_guard()
                    if remaining_op <= NFO_MIN_OPERATION_HEADROOM:
                        network_exhausted = True
                        continue
                    op_budget = remaining_op - NFO_MIN_OPERATION_HEADROOM
                else:
                    op_budget = NFO_REQUEST_TIMEOUT
                pass_left = pass_deadline - self._clock()
                if pass_left <= 0:
                    network_exhausted = True
                    continue
                budget = min(NFO_REQUEST_TIMEOUT, pass_left, op_budget)
                lookups += 1
                nfo = self._indexers.read_nfo(entry.indexer, entry.release, timeout=budget)
                if nfo is None:
                    skip_indexers.add(entry.indexer)
                    continue
            if nfo.status == "ok":
                merged = module.apply_release_nfo(entry.release, nfo)
                if merged != entry.release:
                    updated[index] = (merged, entry.indexer)
        if not updated:
            return graded
        indices = tuple(updated)
        rejudged = self.judge(
            target,
            module,
            items,
            policy,
            item_keys,
            [updated[index] for index in indices],
            feed=feed,
        )
        combined = list(graded)
        for index, entry in zip(indices, rejudged, strict=True):
            combined[index] = entry
        return _ordered(combined, policy.profile, datetime.now(UTC))

    def judge(
        self,
        target: LibraryTarget,
        module: AcquirableModule,
        items: tuple[MediaItem, ...],
        policy: DecisionPolicy,
        item_keys: tuple[str, ...],
        candidates: Sequence[tuple[Release, str]],
        *,
        feed: bool = False,
    ) -> tuple[Graded, ...]:
        """Apply the claim and then the profile to each release, in that order.

        ``feed`` marks releases RSS sync read, which take a proper or repack
        only of a file added in the last week (upstream's ``ProperSpecification``).
        """

        wanted = frozenset(items)
        oldest = feed_since(datetime.now(UTC)) if feed else None
        now = datetime.now(UTC)
        today = now.date()
        scoped = module if isinstance(module, ClaimScopedModule) else None
        # A scoped resolve only ever consults the target's own module.
        coordinator = ClaimCoordinator((module,))
        # Read at most once per request, and only if something needs them.
        files = cache(partial(self._files.get, target))
        runtime = cache(partial(self._runtime, target, module))
        limits = cache(partial(self._size_limits, target))
        records = cache(partial(self._store.list, target, rejections=False))
        queued = cache(lambda: self._queued_files(target, records(), module.reader))
        removed = cache(partial(self._store.removed_imports, target))
        pack_rule = cache(self._pack_rule)
        monitored = cache(partial(self._monitored_flags, target))
        minimum_seeders = cache(self._indexers.minimum_seeders)
        presented = cache(partial(presented_items, module, target))

        def named(keys: Collection[str]) -> str:
            return describe_items(presented(), keys, names=False)

        # Read once per judgement, from durable rows: a restart or an unblock
        # is seen by the very next assessment (ADR-0046 Decision 4).
        blocked_releases = self._blocklist_for(target)
        graded: list[Graded] = []
        for release, indexer_key in candidates:
            claims = coordinator.resolve(release.title, scope=(target,), offered=release)
            selected = module.select(target, claims)
            if not selected:
                graded.append(
                    Graded(
                        release,
                        indexer_key,
                        None,
                        "no claim covers this target",
                        False,
                        category=RejectionCategory.MISMATCH,
                    )
                )
                continue
            # Only the module's preferred reading counts (ADR-0023): a lesser
            # reading that happens to fit the requested items is evidence for
            # a different release, not this acquisition. It must cover some
            # requested item, as upstream's EpisodeRequestedSpecification, and
            # may cover more: a season pack for some of its episodes.
            preferred = selected[0]
            reading = preferred.reading
            covered = tuple(preferred.items)
            mismatch = (
                None
                if wanted & frozenset(covered)
                else "the preferred reading covers "
                f"{named({item.key for item in covered})}, not the requested items"
            )
            if mismatch is None and scoped is not None:
                mismatch = scoped.claim_mismatch(preferred, wanted)
            if mismatch is not None:
                graded.append(
                    Graded(
                        release,
                        indexer_key,
                        None,
                        mismatch,
                        False,
                        category=RejectionCategory.MISMATCH,
                        reading=reading,
                    )
                )
                continue
            preference = () if scoped is None else scoped.claim_preference(preferred)
            # Every file already present among the covered items is a bar an
            # upgrade must clear (ADR-0022 Decision 5), as upstream checks each
            # episode file. A file the profile does not list is a bar too. The
            # saved rule may let a pack through that clears only some of them
            # (ADR-0085); import then keeps the files it would make worse.
            present = tuple(
                item_file for item in covered if (item_file := files(item.key)) is not None
            )
            # An item that lost some of its files some time ago is fetched again
            # whole (ADR-0091). The release that brought what is left always
            # may: its files are known, whatever its name says of them.
            due = [item_file for item_file in present if repair_due(item_file, now)]
            repairing = (
                frozenset(item_file.item_key for item_file in due)
                if due and replacement_checkable(module, covered)
                else frozenset[str]()
            )
            present = tuple(
                item_file
                for item_file in present
                if item_file.item_key not in repairing
                or item_file.release_title.casefold() != release.title.casefold()
            )
            noun = None if scoped is None else scoped.claim_pack(preferred)
            pack = None if noun is None else PackScope(len(covered), noun, pack_rule())
            context = ReleaseContext(preferred.reading, release.size)
            blocked = matching_entry(blocked_releases, release, indexer_key)
            shape = None if scoped is None else scoped.claim_refusal(preferred, wanted, today)
            beyond = self._beyond_request_bar(
                wanted, covered, release, queued(), monitored(), named
            )
            refusal = beyond
            if shape is not None:
                # A person may overrule the shape (a pack of several seasons),
                # and the grab then takes every covered item: name what else
                # it would take too, as upstream lists every rejection.
                refusal = (
                    RejectionCategory.MISMATCH,
                    shape if beyond is None else f"{shape}; {beyond[1]}",
                )
            assessment = (
                ReleaseAssessment(None, refusal[1], refusal[0])
                if refusal is not None
                else policy.assess(
                    context, present, feed_since=oldest, pack=pack, repairing=repairing
                )
            )
            # A name that lied once would pass for an upgrade over what replaced
            # the files it brought.
            if (
                assessment.grade is not None
                and present
                and isinstance(module, ImportVerifyingModule)
            ):
                held = {item_file.item_key for item_file in present}
                lie = _mislabelled(
                    _imports_of(records(), removed(), release, held),
                    preferred.reading.quality_definition_id or "unknown",
                    policy.name_of,
                )
                if lie is not None:
                    assessment = ReleaseAssessment(None, lie, RejectionCategory.NOT_UPGRADE)
            if (
                pack is not None
                and assessment.grade is not None
                and assessment.kept
                and any(_imports_of(records(), removed(), release, {item.key for item in covered}))
            ):
                # An episode this pack turned out not to hold is still missing,
                # and would let the same pack through on every pass.
                assessment = ReleaseAssessment(
                    None,
                    "this pack was already imported; it would now add or improve "
                    f"{pack.total - assessment.kept} of its {pack.total} {pack.noun}, "
                    "so it is only grabbed again by hand",
                    RejectionCategory.NOT_UPGRADE,
                )
            # The same release again is the same transfer, which the client
            # reuses, never a second download.
            downloading = tuple(
                entry[0]
                for item in covered
                if (entry := queued().get(item.key)) is not None
                and entry[0] is not None
                and entry[1] != release.download_url
            )
            if assessment.grade is not None and downloading:
                # Upstream's QueueSpecification: a requested item already
                # downloading takes another release only as an upgrade over
                # the queued one, so two passes never fetch it twice.
                over_queue = policy.assess(context, downloading)
                if over_queue.grade is None:
                    # Not the profile's own words: they call the queued
                    # release a file that is present, and none is.
                    qualities = sorted({policy.quality_name(item) for item in downloading})
                    assessment = ReleaseAssessment(
                        None,
                        f"already downloading {named({item.item_key for item in downloading})} "
                        f"in {', '.join(qualities)}, which the profile does not replace with this release",
                        RejectionCategory.DOWNLOADING,
                    )
            if blocked is not None:
                # After the claim, before the profile: this target's release,
                # refused by a person rather than by the policy, so a manual
                # grab may still overrule it. The block is named first; a
                # profile refusal is named too, so a person overruling the
                # block knows the profile would also have refused it.
                identified = policy.identify(context)
                reason = _blocked_reason(blocked)
                if assessment.grade is None:
                    reason = f"{reason}; {assessment.reason}"
                graded.append(
                    Graded(
                        release,
                        indexer_key,
                        None,
                        reason,
                        True,
                        None if identified is None else identified.id,
                        blocked.id,
                        covered,
                        preference,
                        RejectionCategory.BLOCKLISTED,
                        reading=reading,
                    )
                )
                continue
            if assessment.grade is None:
                identified = policy.identify(context)
                graded.append(
                    Graded(
                        release,
                        indexer_key,
                        None,
                        assessment.reason,
                        True,
                        None if identified is None else identified.id,
                        items=covered,
                        preference=preference,
                        category=assessment.category,
                        reading=reading,
                    )
                )
                continue
            grade = assessment.grade
            reason = assessment.reason
            # The size gate follows the profile's (ADR-0048 Decision 1): same
            # verdict for the automatic pick and the manual list, and a refusal
            # a person may still overrule by grabbing. A pack is judged by
            # every episode it covers.
            limit = limits().get(grade.definition.id)
            if limit is not None and limit.enabled:
                verdict = check_size(limit, release.size, runtime(covered), grade.definition.name)
                if verdict.refusal is not None:
                    graded.append(
                        Graded(
                            release,
                            indexer_key,
                            None,
                            verdict.refusal,
                            True,
                            grade.definition.id,
                            items=covered,
                            preference=preference,
                            category=RejectionCategory.SIZE,
                            reading=reading,
                        )
                    )
                    continue
                if verdict.note:
                    reason = f"{reason}; {verdict.note}"
            # Upstream's TorrentSeedingSpecification, beside the size gate: a
            # refusal a person may still overrule by grabbing. Unknown seeders
            # pass, as upstream's do.
            minimum = minimum_seeders(indexer_key)
            if release.seeders is not None and release.seeders < minimum:
                graded.append(
                    Graded(
                        release,
                        indexer_key,
                        None,
                        f"seeders {release.seeders} is below the indexer's {minimum} minimum",
                        True,
                        grade.definition.id,
                        items=covered,
                        preference=preference,
                        category=RejectionCategory.SEEDERS,
                        reading=reading,
                    )
                )
                continue
            # Upstream's last tie-break: closest to the preferred size, or the
            # largest with none (ADR-0048 amendment).
            preferred = None if limit is None else limit.preferred
            graded.append(
                Graded(
                    release,
                    indexer_key,
                    grade,
                    reason,
                    True,
                    grade.definition.id,
                    items=covered,
                    preference=preference,
                    size_rank=size_rank(
                        preferred, release.size, None if preferred is None else runtime(covered)
                    ),
                    reading=reading,
                )
            )
        return tuple(graded)

    @staticmethod
    def _beyond_request_bar(
        wanted: frozenset[MediaItem],
        covered: tuple[MediaItem, ...],
        release: Release,
        queued: Mapping[str, tuple[ItemFile | None, str]],
        flags: Mapping[str, bool],
        named: Callable[[Collection[str]], str],
    ) -> tuple[RejectionCategory, str] | None:
        """Why a release may not take the items it covers beyond the request.

        Upstream's season search runs ``MonitoredEpisodeSpecification`` with
        ``MonitoredEpisodesOnly``, so a pack with an unmonitored episode is
        refused; the requested items are what a person or the host chose, so
        only the others are asked. An item another acquisition is downloading
        is not taken a second time, by the same live-acquisition
        rule as a requested item: the queued release itself is exempt.
        """

        extra = sorted(item.key for item in covered if item not in wanted)
        if not extra:
            return None
        unmonitored = [key for key in extra if flags.get(key) is False]
        if unmonitored:
            return (
                RejectionCategory.MISMATCH,
                f"the release also covers unmonitored {named(unmonitored)}",
            )
        downloading = [
            key
            for key in extra
            if (entry := queued.get(key)) is not None and entry[1] != release.download_url
        ]
        if downloading:
            return (
                RejectionCategory.DOWNLOADING,
                f"the release also covers {named(downloading)}, already downloading",
            )
        return None

    def _monitored_flags(self, target: LibraryTarget) -> Mapping[str, bool]:
        return {} if self._monitored_for is None else self._monitored_for(target)

    @staticmethod
    def _queued_files(
        target: LibraryTarget, records: Sequence[AcquisitionRecord], reader: ReleaseReader
    ) -> Mapping[str, tuple[ItemFile | None, str]]:
        """Each item a live acquisition of the target is downloading: the file it
        brings (None when its quality is unknown), and the release's download link."""

        queued: dict[str, tuple[ItemFile | None, str]] = {}
        for record in records:
            if record.state is not AcquisitionState.GRABBED:
                continue
            release = record.release
            if release is None or record.quality is None:
                url = "" if release is None else release.download_url
                queued.update((key, (None, url)) for key in record.item_keys)
                continue
            reading = reader.parse_title(release.title)
            revision = reading.revision if reading is not None else Revision()
            for key in record.item_keys:
                queued[key] = (
                    ItemFile(
                        None,
                        target,
                        key,
                        # Never a file on disk: only the bar the queued release sets.
                        f"acquisition:{record.id}",
                        record.quality,
                        revision,
                        release.size,
                        record.format_score,
                        release.title,
                        record.id,
                    ),
                    release.download_url,
                )
        return queued

    def _size_limits(self, target: LibraryTarget) -> Mapping[str, SizeLimit]:
        return {} if self._size_limits_for is None else self._size_limits_for(target)

    def _runtime(
        self, target: LibraryTarget, module: AcquirableModule, items: tuple[MediaItem, ...]
    ) -> int | None:
        metadata = None if self._metadata_for is None else self._metadata_for(target)
        return module.runtime_minutes(items, metadata)
