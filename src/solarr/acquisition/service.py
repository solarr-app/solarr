"""The minimal search → decision → grab → import → rename pipeline (ADR-0021).

Transport-independent and media-kind-blind: media identity, search phrasing,
and destination naming come from the owning media module; indexer and
download-client instances are selected by contract kind and capabilities only
(ADR-0020 Decision 1). Which release wins is the target's quality profile's
decision, applied through the ordered gates of ADR-0022 Decision 3.
Acquisition state is durable and host-owned (ADR-0022 Decision 4): the queue
answers what is happening, the append-only history answers what happened, and a
second host over the same database resumes a grabbed transfer.
"""

from __future__ import annotations

import logging
import secrets
from collections import Counter, OrderedDict
from collections.abc import Callable, Collection, Iterable, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from threading import Lock
from time import monotonic, sleep
from typing import Protocol
from urllib.parse import urlsplit

from solarr.acquisition.contract import AcquirableModule, TransferLifecycle
from solarr.acquisition.judging import (
    Assessment,
    Graded,
    NoEligibleIndexers,
    ReleaseJudge,
)
from solarr.acquisition.search_verdict import (
    failure_message,
    refusal_detail,
    search_failure,
    unavailable_text,
)
from solarr.events import AcquisitionGrabbed, EventBus
from solarr.host import WriteCoordinator
from solarr.log_text import counted, strip_urls
from solarr.media import (
    FileFacts,
    ImportUnit,
    LibraryTarget,
    MediaItem,
    classifier_for,
)
from solarr.plugins.channel import PluginCallInterrupted
from solarr.plugins.download_clients import DownloadClientService, ReleaseNotFetchedError
from solarr.plugins.indexers import IndexerService
from solarr.plugins.registry import ActivationError
from solarr.queue import (
    REUSED_TRANSFER,
    AcquisitionRecord,
    AcquisitionState,
    AcquisitionSummary,
    AcquisitionTransition,
    AutomaticResult,
    DispatchStatusUnknown,
    RejectedRelease,
    RejectionCategory,
    RemovedEntry,
    SearchFailure,
)
from solarr.storage.acquisitions import AcquisitionStore
from solarr_parser import Language, parse_languages
from solarr_plugin_api import (
    DownloadHandle,
    DownloadRequest,
    DownloadState,
    DownloadTelemetry,
    Release,
)

logger = logging.getLogger("solarr.acquisition")


class AutomaticSubmit(Protocol):
    """The runtime owner that every automatic search is routed through."""

    def __call__(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> AcquisitionRecord: ...


@dataclass(frozen=True, slots=True)
class ReleaseCandidate:
    """One indexer release, judged for one requested set of items.

    A manual search is the automatic one with its verdict shown rather than
    acted on, so a release the profile refused is carried with the reason it
    lost instead of being dropped: "nothing was found" and "four releases were
    found and every one is worse than the file you already have" are different
    answers, and only the second tells a person what to do next.

    ``grabbable`` separates the two kinds of refusal. Whether a release is good
    enough is a judgement a person may overrule; whether it is this target's
    release at all is not, because importing a file no claim covered files the
    wrong thing under the wrong name.
    """

    release: Release
    indexer: str
    accepted: bool
    reason: str
    grabbable: bool
    quality: str | None = None
    #: What the profile's formats make of it, refused releases included.
    format_score: int = 0
    matched_formats: tuple[str, ...] = ()
    #: The audio languages its name states; empty when it states none.
    languages: tuple[str, ...] = ()
    #: Which gate refused it; None when accepted.
    category: RejectionCategory | None = None
    #: The blocklist entry that refused this release, when one did (ADR-0046).
    blocklist_id: str | None = None
    #: The live acquisition already downloading this very release, when one is.
    acquisition_id: str | None = None
    #: Opaque server-held ID returned to POST /api/v1/releases/grab.
    id: str = ""


CANDIDATE_TTL_SECONDS = 1800.0
MAX_HELD_CANDIDATES = 4096

#: The longest one add may take, its release's download included.
ADD_SECONDS = 30.0
#: Between two downloads from one host, as upstream's ``DownloadService`` spaces them.
LINK_SPACING_SECONDS = 2.0
#: Failed links after which a search asks an indexer for no more: it is down or
#: limiting downloads, and further requests could prolong that.
MAX_FAILED_LINKS = 5


@dataclass(frozen=True, slots=True)
class _HeldCandidate:
    target: LibraryTarget
    items: tuple[str, ...]
    release: Release
    indexer: str
    expires_at: float


@dataclass(frozen=True, slots=True)
class LiveDownloadStatus:
    """One live adapter observation, or an explicit unavailable result."""

    available: bool
    state: DownloadState | None
    message: str
    telemetry: DownloadTelemetry | None
    stalled: bool = False
    #: Whether the client is finished with the transfer (ADR-0071); None when unknown.
    seed_goal_met: bool | None = None


def _keys(items: Sequence[MediaItem]) -> tuple[str, ...]:
    """An item set's stable identity, as ``normalize_items`` states it."""

    return tuple(sorted({item.key for item in items}))


def _rejection(entry: Graded) -> RejectedRelease:
    return RejectedRelease(
        entry.release.title,
        entry.indexer,
        entry.reason,
        entry.category or RejectionCategory.OTHER,
    )


def _link_host(release: Release) -> str | None:
    """The host a release is downloaded from; None for a magnet, which asks none."""

    try:
        return urlsplit(release.download_url).hostname
    except ValueError:
        return None


class AcquisitionService:
    def __init__(
        self,
        *,
        judging: ReleaseJudge,
        file_facts: Callable[[LibraryTarget, str | None, Release | None], FileFacts | None],
        indexers: IndexerService,
        download_clients: DownloadClientService,
        store: AcquisitionStore,
        writes: WriteCoordinator,
        transfer_lifecycle: TransferLifecycle,
        events: EventBus | None = None,
        clock: Callable[[], float] = monotonic,
        candidate_ttl_seconds: float = CANDIDATE_TTL_SECONDS,
        max_candidates: int = MAX_HELD_CANDIDATES,
        pause: Callable[[float], None] = sleep,
    ) -> None:
        """
        ``judging`` searches indexers and judges what they return.
        ``file_facts`` states what a file name may say about a release, which an
        import's destination layout reads (ADR-0050 Decision 9).
        ``transfer_lifecycle`` holds the per-transfer locks this service shares
        with import and removal: they act on the same external transfer and its
        destination, and must not interleave without holding the host-wide
        write lock across network or filesystem IO.
        ``pause`` waits between two download links of one host.
        """

        if candidate_ttl_seconds <= 0:
            raise ValueError("candidate TTL must be positive")
        if max_candidates < 1:
            raise ValueError("max held candidates must be positive")
        self._judging = judging
        self._file_facts = file_facts
        self._indexers = indexers
        self._download_clients = download_clients
        self._store = store
        self._writes = writes
        self._transfer_lifecycle = transfer_lifecycle
        self._events = events
        self._clock = clock
        self._candidate_ttl_seconds = candidate_ttl_seconds
        self._max_candidates = max_candidates
        self._pause = pause
        self._candidates_guard = Lock()
        self._candidates: OrderedDict[str, _HeldCandidate] = OrderedDict()
        self._automatic_submit: AutomaticSubmit | None = None
        # One automatic dispatch per target at a time, from its last judgement
        # to its commit. Searches reserve the items they asked for,
        # but a grab takes the items its release covers.
        self._dispatching: dict[LibraryTarget, Lock] = {}
        self._dispatching_guard = Lock()

    def _prune_candidates(self, now: float) -> None:
        expired = [key for key, entry in self._candidates.items() if entry.expires_at <= now]
        for key in expired:
            del self._candidates[key]

    def candidates(
        self, target: LibraryTarget, item_keys: tuple[str, ...]
    ) -> tuple[ReleaseCandidate, ...]:
        """Every release the automatic search would have considered, judged.

        The order is the automatic search's own: accepted first and best first,
        then the refused ones. A person choosing from this list is overruling
        the profile rather than the search, so they see the same evidence in
        the same order the host used. Among the refused, this target's
        releases come first, best ranked first, and releases that are not this
        target's last: those are the ones nobody can grab (``_ordered``).
        """

        assessment = self._judging.assess(target, item_keys)
        if assessment.ineligible is not None:
            raise NoEligibleIndexers(assessment.ineligible)
        downloading = {
            record.release.download_url: record.id
            for record in self._store.list(target, rejections=False)
            if record.state is AcquisitionState.GRABBED and record.release is not None
        }

        def candidate(entry: Graded, candidate_id: str) -> ReleaseCandidate:
            release = entry.release
            # A refusal carries no grade, and a person comparing it still needs
            # the score it would have had.
            score, matched = (
                assessment.policy.title_score(release.title, release.size)
                if entry.grade is None
                else (entry.grade.format_score, entry.grade.matched_formats)
            )
            languages = (
                entry.reading.languages
                if entry.reading is not None
                else parse_languages(release.title)
            )
            return ReleaseCandidate(
                release,
                entry.indexer,
                entry.grade is not None,
                entry.reason,
                entry.claims_target,
                quality=entry.quality,
                format_score=score,
                matched_formats=matched,
                languages=tuple(
                    language.value for language in languages if language is not Language.UNKNOWN
                ),
                category=entry.category,
                blocklist_id=entry.blocklist_id,
                acquisition_id=downloading.get(release.download_url),
                id=candidate_id,
            )

        now = self._clock()
        expires_at = now + self._candidate_ttl_seconds
        held: list[ReleaseCandidate] = []
        with self._candidates_guard:
            self._prune_candidates(now)
            for entry in assessment.graded:
                # Hex, not urlsafe base64: an ID starting with `-` reads as a
                # command-line option to `solarr release grab`.
                candidate_id = secrets.token_hex(16)
                self._candidates[candidate_id] = _HeldCandidate(
                    target, item_keys, entry.release, entry.indexer, expires_at
                )
                held.append(candidate(entry, candidate_id))
            while len(self._candidates) > self._max_candidates:
                self._candidates.popitem(last=False)
        return tuple(held)

    def grab_candidate(self, candidate_id: str, category: str = "") -> AcquisitionRecord:
        """Grab a release previously returned by ``candidates()`` using its opaque ID."""

        with self._candidates_guard:
            self._prune_candidates(self._clock())
            held = self._candidates.get(candidate_id)
        if held is None:
            raise LookupError("release candidate is unknown or expired; search again")
        return self.grab(held.target, held.items, held.release, held.indexer, category)

    def start(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> AcquisitionRecord:
        """Search for and grab one release for the items.

        ``quiet`` logs the search's summary line at DEBUG: a scheduled sweep
        reports its own pass in one line, and a line per searched item would
        bury everything else in the diagnostic log (ADR-0055). A grab still
        has its own activity line.

        ``candidates`` are releases already read, each with the indexer that
        offered it: they are judged in place of a search (RSS sync, ADR-0057).
        When none is chosen nothing is recorded, and the returned record has
        no id.
        """

        if self._automatic_submit is not None:
            return self._automatic_submit(
                target, item_keys, category, quiet=quiet, candidates=candidates
            )
        return self.run_automatic(
            target, item_keys, category, quiet=quiet, candidates=candidates
        ).record

    def coordinate_automatic(self, submit: AutomaticSubmit) -> None:
        """Route every automatic caller through the runtime operation owner."""

        if self._automatic_submit is not None:
            raise RuntimeError("automatic acquisition coordinator is already configured")
        self._automatic_submit = submit

    def run_automatic(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        authorize_dispatch: Callable[[], None] | None = None,
        operation_guard: Callable[[], float] | None = None,
        retry_time: Callable[[], float] | None = None,
        late_dispatch: Callable[[AcquisitionRecord, PurePosixPath | None], None] | None = None,
        quiet: bool = False,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> AutomaticResult:
        assessment = self._judging.assess(
            target, item_keys, operation_guard=operation_guard, supplied=candidates
        )
        with ExitStack() as held:
            if any(entry.grade is not None for entry in assessment.graded):
                held.callback(self._hold_dispatch(target, operation_guard).release)
                assessment = self._rejudged(
                    target, item_keys, assessment, feed=candidates is not None
                )
            return self._dispatch_automatic(
                target,
                item_keys,
                category,
                assessment,
                authorize_dispatch=authorize_dispatch,
                operation_guard=operation_guard,
                retry_time=retry_time,
                late_dispatch=late_dispatch,
                quiet=quiet,
                candidates=candidates,
            )

    def _hold_dispatch(
        self, target: LibraryTarget, operation_guard: Callable[[], float] | None
    ) -> Lock:
        with self._dispatching_guard:
            lock = self._dispatching.setdefault(target, Lock())
        if operation_guard is None:
            lock.acquire()
            return lock
        # The guard raises once the operation's deadline passes or it ends.
        while not lock.acquire(timeout=min(1.0, operation_guard())):
            pass
        return lock

    def _rejudged(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        assessment: Assessment,
        *,
        feed: bool,
    ) -> Assessment:
        """The accepted releases judged again under the target's dispatch.

        Another search may have grabbed some of their items since the first
        judgement, so the queue and disk are read again. Refusals
        stand as they were.
        """

        accepted = [entry for entry in assessment.graded if entry.grade is not None]
        again = self._judging.judge(
            target,
            assessment.module,
            assessment.items,
            assessment.policy,
            item_keys,
            [(entry.release, entry.indexer) for entry in accepted],
            feed=feed,
        )
        verdicts = dict(zip((id(entry) for entry in accepted), again, strict=True))
        return replace(
            assessment,
            graded=tuple(verdicts.get(id(entry), entry) for entry in assessment.graded),
        )

    def _dispatch_automatic(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str,
        assessment: Assessment,
        *,
        authorize_dispatch: Callable[[], None] | None,
        operation_guard: Callable[[], float] | None,
        retry_time: Callable[[], float] | None,
        late_dispatch: Callable[[AcquisitionRecord, PurePosixPath | None], None] | None,
        quiet: bool,
        candidates: Sequence[tuple[Release, str]] | None,
    ) -> AutomaticResult:
        accepted = any(entry.grade is not None for entry in assessment.graded)
        dispatch_authorized = False

        def authorize() -> None:
            nonlocal dispatch_authorized
            if authorize_dispatch is not None:
                authorize_dispatch()
            dispatch_authorized = True

        failure = search_failure(assessment)
        record = AcquisitionRecord(
            # The id is the store's to assign, so an acquisition is numbered
            # once and by the thing that outlives the process.
            "",
            target,
            item_keys,
            AcquisitionState.FAILED,
            assessment.query,
            # ``_transfer`` words the outcome of a chosen release.
            failure_message(assessment, failure, self._indexers.display_name)
            if not accepted
            else "",
            profile=assessment.policy.profile.key,
            rejections=tuple(
                _rejection(entry) for entry in assessment.graded if entry.grade is None
            ),
            # A chosen release is no search failure; ``_transfer`` says if it
            # could not be fetched.
            search_failure=failure if not accepted else None,
        )
        layout: PurePosixPath | None = None
        if accepted:
            record, layout = self._transfer_first_fetched(
                record,
                assessment,
                category,
                feed=candidates is not None,
                authorize_dispatch=authorize if authorize_dispatch is not None else None,
                operation_guard=operation_guard,
                retry_time=retry_time,
                late_dispatch=late_dispatch,
            )
        if operation_guard is not None and not dispatch_authorized:
            operation_guard()
        stored, reused = (
            # Releases nobody searched for, all refused, are no acquisition:
            # RSS sync would otherwise record a failure per pass (ADR-0057).
            # The unsaved record, without an id, carries the verdict.
            (record, False)
            if candidates is not None and not accepted
            else self._commit_reusing(
                record,
                layout,
                lock_timeout=30.0 if operation_guard is not None else None,
            )
        )
        if logger.isEnabledFor(logging.DEBUG):
            if assessment.unavailable:
                # The message only counts them.
                logger.debug(
                    "indexers unavailable for %s: %s",
                    assessment.query,
                    unavailable_text(assessment, self._indexers.display_name),
                )
            # At the debug level, why each release lost, as upstream's debug
            # log says it (ADR-0049).
            for entry in assessment.graded:
                if entry.grade is None:
                    logger.debug(
                        "release %r from %r rejected for the following reasons: %s",
                        entry.release.title,
                        self._indexers.display_name(entry.indexer),
                        strip_urls(entry.reason),
                    )
        # The refusals are summed up only here, so a sweep's search that had
        # releases to refuse is logged too (ADR-0055 Decision 9). A feed pass
        # judges releases nobody searched for, and stays quiet.
        all_refused = stored.search_failure is SearchFailure.NOTHING_ACCEPTED
        logger.log(
            logging.DEBUG
            if quiet and (candidates is not None or not all_refused)
            else logging.INFO,
            "automatic search for %s: %s from %d of %s, %d accepted; %s",
            assessment.query,
            counted(len(assessment.graded), "release"),
            assessment.provider_count - len(assessment.unavailable),
            counted(assessment.provider_count, "indexer"),
            sum(entry.grade is not None for entry in assessment.graded),
            (
                "nothing grabbed: "
                + strip_urls(
                    f"{stored.message}; refused: {refusal_detail(assessment)}"
                    if all_refused
                    else stored.message
                )
                if stored.state is not AcquisitionState.GRABBED or stored.release is None
                else f"reused the active transfer of {stored.release.title}"
                if reused
                # The grab's own activity line names the release.
                else "grabbed"
            ),
        )
        return AutomaticResult(stored, reused)

    def normalize_items(self, target: LibraryTarget, item_keys: tuple[str, ...]) -> tuple[str, ...]:
        """Validate an operation scope and return its stable set identity."""

        normalized = tuple(sorted(set(item_keys)))
        self._judging.resolve(target, normalized)
        return normalized

    def grab(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        release: Release,
        indexer: str,
        category: str = "",
    ) -> AcquisitionRecord:
        """Grab one release a person chose, for one requested set of items.

        The profile's verdict is recorded rather than enforced — that is what
        makes this manual — but the claim still is, so a release that never
        covered these items is refused instead of imported under their name.
        """

        module, items, policy = self._judging.prepare(target, item_keys)
        entry = self._judging.judge(
            target, module, items, policy, item_keys, ((release, indexer),)
        )[0]
        if not entry.claims_target:
            raise ValueError(entry.reason)
        record = AcquisitionRecord(
            "",
            target,
            _keys(entry.items),
            AcquisitionState.FAILED,
            module.search_query(items),
            "the manual grab did not start",
            profile=policy.profile.key,
            manual=True,
        )
        record, layout = self._transfer(
            record,
            entry,
            module,
            entry.items,
            category,
            "transfer started"
            if entry.grade is not None
            else f"grabbed over the blocklist: {entry.reason}"
            if entry.blocklist_id is not None
            else f"grabbed over the profile: {entry.reason}",
        )
        return self._commit(record, layout)

    # -- transfer ----------------------------------------------------------

    def _transfer_first_fetched(
        self,
        record: AcquisitionRecord,
        assessment: Assessment,
        category: str,
        *,
        feed: bool,
        authorize_dispatch: Callable[[], None] | None,
        operation_guard: Callable[[], float] | None,
        retry_time: Callable[[], float] | None,
        late_dispatch: Callable[[AcquisitionRecord, PurePosixPath | None], None] | None,
    ) -> tuple[AcquisitionRecord, PurePosixPath | None]:
        """Transfer the best accepted release whose download link works.

        Only a failed link moves on to the next release, as upstream's
        ``ProcessDownloadDecisions`` does. A client that refused or never
        answered ends the search, even where another protocol's client could go on.
        Nothing is remembered, so a link that failed for a moment is tried
        again by the next search (ADR-0055 decision 8).

        ``retry_time`` answers the seconds left for another release, and 0 once
        the search should start nothing more.
        """

        best: AcquisitionRecord | None = None
        lost: list[RejectedRelease] = []
        refused_since: list[RejectedRelease] = []
        # Hosts contacted since the last pause.
        asked: set[str] = set()
        dead: Counter[str] = Counter()

        def time_for(seconds: float) -> bool:
            return retry_time is None or retry_time() >= seconds

        for entry in assessment.graded:
            if entry.grade is None:
                continue
            host = _link_host(entry.release)
            if lost:
                if dead[entry.indexer] >= MAX_FAILED_LINKS:
                    continue
                if not self._download_clients.capable_keys(
                    frozenset({"download", entry.release.protocol})
                ):
                    # No client could take it, which must not hide the failed link.
                    logger.debug(
                        "release %r passed over: no download client accepts protocol %r",
                        entry.release.title,
                        entry.release.protocol,
                    )
                    continue
                # Every outcome so far is known; an add cut short ends uncertain.
                ready = time_for(ADD_SECONDS + LINK_SPACING_SECONDS)
                if ready and host in asked:
                    self._pause(LINK_SPACING_SECONDS)
                    asked.clear()
                    ready = time_for(ADD_SECONDS)
                if not ready:
                    logger.info("no further release is tried for %s", assessment.query)
                    break
                # The failed links took time, in which a person may have
                # grabbed these items.
                (entry,) = self._rejudged(
                    record.target,
                    record.item_keys,
                    replace(assessment, graded=(entry,)),
                    feed=feed,
                ).graded
                if entry.grade is None:
                    refused_since.append(_rejection(entry))
                    continue
            if host is not None:
                asked.add(host)
            result, layout = self._transfer(
                # A grab acquires what its release covers, which may be more
                # than was asked for: a season pack for some of its episodes.
                replace(
                    record,
                    item_keys=_keys(entry.items),
                    rejections=(*lost, *refused_since, *record.rejections),
                ),
                entry,
                assessment.module,
                entry.items,
                category,
                "transfer started",
                # The first add passes the dispatch boundary for them all.
                authorize_dispatch=None if lost else authorize_dispatch,
                operation_guard=operation_guard,
                late_dispatch=late_dispatch,
            )
            if result.search_failure is not SearchFailure.RELEASE_NOT_FETCHED:
                return result, layout
            best = best or result
            lost.append(_rejection(replace(entry, category=None, reason=result.message)))
            dead[entry.indexer] += 1
            if dead[entry.indexer] == MAX_FAILED_LINKS:
                logger.warning(
                    "%d download links from %r failed; this search tries no more of them",
                    MAX_FAILED_LINKS,
                    self._indexers.display_name(entry.indexer),
                )
        # Every link failed: the best release stands for the search.
        assert best is not None, "called with an accepted release"
        return replace(best, rejections=(*lost[1:], *refused_since, *record.rejections)), None

    def _transfer(
        self,
        record: AcquisitionRecord,
        entry: Graded,
        module: AcquirableModule,
        items: tuple[MediaItem, ...],
        category: str,
        grabbed_message: str,
        *,
        authorize_dispatch: Callable[[], None] | None = None,
        operation_guard: Callable[[], float] | None = None,
        late_dispatch: Callable[[AcquisitionRecord, PurePosixPath | None], None] | None = None,
    ) -> tuple[AcquisitionRecord, PurePosixPath | None]:
        """Hand one chosen release to a download client, or record why not."""

        release = entry.release
        record = replace(
            record,
            quality=entry.quality,
            format_score=0 if entry.grade is None else entry.grade.format_score,
            matched_formats=() if entry.grade is None else entry.grade.matched_formats,
        )
        client_keys = self._download_clients.capable_keys(frozenset({"download", release.protocol}))
        if not client_keys:
            return (
                replace(
                    record,
                    release=release,
                    indexer=entry.indexer,
                    message=f"no download client accepts protocol {release.protocol!r}",
                ),
                None,
            )
        client_key = client_keys[0]
        if authorize_dispatch is not None:
            authorize_dispatch()
        facts = self._file_facts(record.target, record.quality, release)
        try:
            layout = module.import_layout(items, facts)
        except ValueError:
            # Items no one file can hold (a pack of several seasons)
            # have no single layout: each video is named on its own at import,
            # and the first item's layout is the one the record keeps.
            layout = module.import_layout(items[:1], facts)
            named = items[:1]
        else:
            named = items
        # A module's title folder may be deeper than one folder, which the
        # stored name alone does not say.
        try:
            unit_layout = classifier_for(module).unit_layout(named, ImportUnit(()), facts)
        except Exception:
            logger.warning(
                "the title folder's depth is unknown, so one folder is assumed", exc_info=True
            )
        else:
            record = replace(record, folder_depth=len(unit_layout.target_folder.parts))

        def preserve_late(handle: DownloadHandle) -> None:
            if late_dispatch is None:
                return
            late_dispatch(
                replace(
                    record,
                    state=AcquisitionState.GRABBED,
                    message="download handle arrived after the search deadline",
                    release=release,
                    indexer=entry.indexer,
                    download_client=client_key,
                    handle=handle.id,
                ),
                layout,
            )

        try:
            remaining = ADD_SECONDS if operation_guard is None else operation_guard()
            budget = min(ADD_SECONDS, remaining)
            handle = self._download_clients.start_download_with_timeout(
                client_key,
                DownloadRequest(release, category),
                budget,
                on_late=preserve_late if operation_guard is not None else None,
            )
        except (TimeoutError, PluginCallInterrupted):
            # The client may have taken the download: neither a refusal nor a
            # start can be recorded.
            raise DispatchStatusUnknown from None
        except ActivationError as error:
            logger.warning(
                "release %r from %r was not grabbed: %s",
                release.title,
                self._indexers.display_name(entry.indexer),
                strip_urls(str(error)),
            )
            return (
                replace(
                    record,
                    release=release,
                    indexer=entry.indexer,
                    download_client=client_key,
                    message=str(error),
                    search_failure=(
                        SearchFailure.RELEASE_NOT_FETCHED
                        if isinstance(error, ReleaseNotFetchedError)
                        else None
                    ),
                ),
                None,
            )
        return (
            replace(
                record,
                state=AcquisitionState.GRABBED,
                message=grabbed_message,
                release=release,
                indexer=entry.indexer,
                download_client=client_key,
                handle=handle.id,
            ),
            layout,
        )

    def _commit(
        self,
        record: AcquisitionRecord,
        layout: PurePosixPath | None,
        *,
        lock_timeout: float | None = None,
    ) -> AcquisitionRecord:
        return self._commit_reusing(record, layout, lock_timeout=lock_timeout)[0]

    def _commit_reusing(
        self,
        record: AcquisitionRecord,
        layout: PurePosixPath | None,
        *,
        lock_timeout: float | None = None,
    ) -> tuple[AcquisitionRecord, bool]:
        """Persist ``record``, or adopt the live acquisition that already owns
        its transfer; the record, and whether it was adopted."""

        if record.download_client is not None and record.handle is not None:
            with self._transfer_lifecycle.lock(
                record.download_client, record.handle, timeout=lock_timeout
            ):
                stored, created = self._writes.run(
                    lambda: self._store.resolve_or_add(record, layout)
                )
        else:
            stored, created = self._writes.run(lambda: self._store.resolve_or_add(record, layout))
        if not created:
            stored = replace(stored, message=REUSED_TRANSFER)
        if created and stored.state is AcquisitionState.GRABBED and self._events is not None:
            self._events.publish(AcquisitionGrabbed(stored))
        return stored, not created

    def commit_late(
        self, record: AcquisitionRecord, layout: PurePosixPath | None
    ) -> AcquisitionRecord:
        """Persist a handle returned after its operation became terminal."""

        return self._commit(record, layout, lock_timeout=0.25)

    def get(self, acquisition_id: str) -> AcquisitionRecord:
        return self._store.get(acquisition_id)[0]

    def download_status(self, acquisition_id: str, *, details: bool = False) -> LiveDownloadStatus:
        """Read one canonical transfer through the bounded adapter boundary.

        An imported or failed entry still bound to its transfer is read too, so
        a person about to remove it with its data can see whether it is still
        seeding (ADR-0071 Decision 3).
        """

        initial, _ = self._store.get(acquisition_id)
        with self._transfer_lifecycle.for_record(initial):
            self._store.require_canonical(acquisition_id)
            record, _ = self._store.get(acquisition_id)
            if record.download_client is None or record.handle is None:
                return LiveDownloadStatus(False, None, "download status is unavailable", None)
            try:
                current = self._download_clients.download_status_with_timeout(
                    record.download_client,
                    DownloadHandle(record.handle),
                    details=details,
                    timeout=30.0,
                )
            except (ActivationError, LookupError, TimeoutError):
                return LiveDownloadStatus(False, None, "download status is unavailable", None)
            return LiveDownloadStatus(
                True,
                current.state,
                current.message,
                current.telemetry,
                current.stalled,
                current.seed_goal_met,
            )

    def list(
        self, target: LibraryTarget | None = None, *, rejections: bool = True
    ) -> tuple[AcquisitionRecord, ...]:
        return self._store.list(target, rejections=rejections)

    def live(self) -> tuple[AcquisitionRecord, ...]:
        """Acquisitions whose transfer may still complete and import."""

        return self._store.list(state=AcquisitionState.GRABBED)

    def summaries(
        self,
        target: LibraryTarget | None = None,
        *,
        superseded: bool = False,
        excluding: Collection[str] = (),
    ) -> tuple[AcquisitionSummary, ...]:
        """What a list decides over, leaving the full records to the page it shows."""

        return self._store.summaries(target, superseded=superseded, excluding=excluding)

    def records(
        self, acquisition_ids: Iterable[str], *, rejections: bool = True
    ) -> dict[str, AcquisitionRecord]:
        return self._store.records(acquisition_ids, rejections=rejections)

    def removed(self, of: LibraryTarget | Iterable[str]) -> dict[str, RemovedEntry]:
        return self._store.removed(of)

    def history(
        self, acquisition_id: str | None = None, *, excluding: Collection[str] = ()
    ) -> tuple[AcquisitionTransition, ...]:
        return self._store.history(acquisition_id, excluding=excluding)

    def retry(self, acquisition_id: str, category: str = "") -> AcquisitionRecord:
        """Search and grab again for the same target and items.

        A retry is a new acquisition rather than a rewind of the old one: the
        first attempt's rejections are the evidence for why it failed, and an
        indexer's answer today is not the answer it gave then. The original
        entry stays where it is so the two can be compared.
        """

        self._store.require_canonical(acquisition_id)
        record, _ = self._store.get(acquisition_id)
        return self.start(record.target, record.item_keys, category)

    def reconcile_duplicates(self, *, apply: bool = False) -> dict[str, object]:
        """Dry-run or apply safe legacy active-transfer reconciliation."""

        with ExitStack() as held:
            for client, handle in self._store.active_transfer_keys():
                held.enter_context(self._transfer_lifecycle.lock(client, handle))
            return self._writes.run(lambda: self._store.reconcile_duplicates(apply=apply))
