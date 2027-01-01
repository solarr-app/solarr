"""Joined operational reads for the Phase 3.2 web surfaces (PLAN §5).

The web client is a first-party reader of the native API, so a page that needs
one target's monitoring, its files, what it still wants and what is moving for
it gets one native read that already joins those facts — not five reads it
stitches together in the browser. Doing the join here also keeps the answer the
same for the CLI, a script or a future client.

Everything here is media-kind-blind. Words and orderings that only a media type
can supply arrive through :class:`solarr.media.PresentableModule`; this module
filters, sorts, pages and counts them without reading a kind. ``kind`` is
carried through as opaque presentation text so a reader can facet on it.

Large collections are the normal case rather than the exception, so every list
answer is a page: the host decides what a page is and states the total, and no
caller has to fetch a library to show fifty rows of it.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import replace
from datetime import UTC, date, datetime

from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.upgrades import ItemFileService, UpgradeCandidate, UpgradeService
from solarr.files.item_state import unreleased_items
from solarr.files.records import sizes_by_path
from solarr.library.artwork import LocalPosterIndex
from solarr.library.search import library_match_rank
from solarr.library.service import LibraryDetailService
from solarr.media import (
    AvailabilityGatedModule,
    FutureScopedModule,
    ItemPresentation,
    LibraryFactsModule,
    LibraryTarget,
    NumberedModule,
    PresentableModule,
    TargetPresentation,
    WantedScopedModule,
    item_summary,
)
from solarr.policy.decision import DecisionPolicy
from solarr.policy.profiles import QualityProfileService
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    AcquisitionSummary,
    AcquisitionTransition,
)
from solarr.storage.library_summaries import LibrarySummaryStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.tags import TagStore

from ._readmodel_types import (
    DEFAULT_PAGE_SIZE,
    FIRST_DIRECTION,
    HOME_SAMPLE,
    LIBRARY_FIELDS,
    MAX_PAGE_SIZE,
    SORTS,
    CalendarEntry,
    HistoryEntry,
    ItemPresence,
    LibraryEntry,
    LibraryField,
    Overview,
    Page,
    QueueEntry,
    TargetPresence,
    UnknownSortError,
    WantedEntry,
    WantedTitle,
    calendar_state,
    first_rating,
    has_poster,
    paged,
    release_dates,
    release_entries,
    sort_entries,
)

__all__ = [
    "DEFAULT_PAGE_SIZE",
    "LIBRARY_FIELDS",
    "MAX_PAGE_SIZE",
    "CalendarEntry",
    "HistoryEntry",
    "ItemPresence",
    "LibraryEntry",
    "LibraryField",
    "LibraryReadModel",
    "Overview",
    "Page",
    "QueueEntry",
    "TargetPresence",
    "UnknownSortError",
    "WantedEntry",
    "WantedTitle",
    "calendar_state",
    "first_rating",
    "paged",
    "release_dates",
]


class LibraryReadModel:
    """Joined, paged, media-kind-blind reads over the host's own services."""

    def __init__(
        self,
        modules: Callable[[], Sequence[PresentableModule]],
        details: LibraryDetailService,
        files: ItemFileService,
        profiles: QualityProfileService,
        upgrades: UpgradeService,
        acquisitions: AcquisitionService,
        metadata: TargetMetadataStore,
        local_posters: LocalPosterIndex,
        tags: TagStore,
        target_modules: Callable[[LibraryTarget], Sequence[PresentableModule]] | None = None,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        summaries: LibrarySummaryStore | None = None,
        hidden: Callable[[], Collection[str]] = frozenset,
    ) -> None:
        self._modules = modules
        #: The owners the lists leave out; a question about one title still answers.
        self._hidden = hidden
        self._today = today
        # One target's reads load only that target's record: a detail page
        # that built every owner's library cost seconds on a real one.
        # Without it, the whole library is loaded and searched.
        self._target_modules: Callable[[LibraryTarget], Sequence[PresentableModule]] = (
            target_modules or (lambda _target: self._modules())
        )
        self._details = details
        self._files = files
        self._profiles = profiles
        self._upgrades = upgrades
        self._acquisitions = acquisitions
        self._metadata = metadata
        self._local_posters = local_posters
        self._tags = tags
        self._summaries = summaries

    # -- library -----------------------------------------------------------

    def library(
        self,
        *,
        kind: str | None = None,
        query: str = "",
        monitored: bool | None = None,
        missing_only: bool = False,
        cutoff_unmet: bool = False,
        numbering_suggested: bool = False,
        tag_ids: Sequence[int] = (),
        sort: str = "title",
        descending: bool | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[LibraryEntry]:
        """Every media type's targets in one list, filtered, sorted and paged."""

        selected_tags = frozenset(tag_ids)
        if selected_tags:
            unknown = selected_tags - {tag.id for tag in self._tags.list()}
            if unknown:
                raise LookupError(
                    f"unknown tag ids: {', '.join(str(value) for value in sorted(unknown))}"
                )
        if sort not in SORTS:
            raise UnknownSortError(f"the library cannot be sorted by {sort!r}")
        order_desc = FIRST_DIRECTION[sort] if descending is None else descending
        if self._summaries is not None and not cutoff_unmet and not numbering_suggested:
            answer_page = self._summaries.page(
                kind=kind,
                query=query,
                monitored=monitored,
                missing_only=missing_only,
                tag_ids=selected_tags,
                sort=sort,
                descending=order_desc,
                page=page,
                page_size=page_size,
                max_page_size=MAX_PAGE_SIZE,
                today=self._today(),
                excluding=self._hidden(),
            )
            return Page(
                tuple(
                    LibraryEntry(
                        TargetPresentation(
                            row.target, row.kind, row.title, row.sort_title, row.year, ()
                        ),
                        row.details,
                        row.item_count,
                        row.file_count,
                        row.missing_count,
                        tag_ids=row.tag_ids,
                        poster=row.poster
                        or self._local_posters.has(row.details.path if row.details else None),
                        size=row.size,
                        profile=row.profile,
                        status=row.status,
                        origin=row.origin,
                        release=row.release,
                        aired=row.aired,
                        rating=row.rating,
                        author=row.author,
                        narrator=row.narrator,
                        runtime_minutes=row.runtime_minutes,
                    )
                    for row in answer_page.items
                ),
                answer_page.page,
                answer_page.page_size,
                answer_page.total,
            )
        has_query = bool(query.strip())
        ranked: list[tuple[int, LibraryEntry]] = []
        for entry in self._entries(
            include_local_posters=False,
            cutoff_unmet_only=cutoff_unmet,
            numbering_suggested_only=numbering_suggested,
        ):
            if not (
                (kind is None or entry.presentation.kind == kind)
                and (monitored is None or entry.monitored == monitored)
                and (not missing_only or entry.missing_count > 0)
                and (not selected_tags or bool(selected_tags.intersection(entry.tag_ids)))
            ):
                continue
            rank = (
                library_match_rank(
                    query,
                    title=entry.presentation.title,
                    sort_title=entry.presentation.sort_title,
                    key=entry.presentation.target.key,
                )
                if has_query
                else 0
            )
            if rank is not None:
                ranked.append((rank, entry))
        if has_query and sort == "title" and not order_desc:
            ranked.sort(
                key=lambda pair: (
                    pair[0],
                    pair[1].presentation.sort_title,
                    pair[1].presentation.year is None,
                    pair[1].presentation.year or 0,
                    pair[1].presentation.target.key,
                    pair[1].presentation.target.owner,
                )
            )
            ordered = [entry for _, entry in ranked]
        else:
            ordered = sort_entries([entry for _, entry in ranked], sort, order_desc)
        answer = paged(ordered, page, page_size)
        return Page(
            tuple(
                entry
                if entry.poster
                else replace(
                    entry,
                    poster=self._local_posters.has(entry.details.path if entry.details else None),
                )
                for entry in answer.items
            ),
            answer.page,
            answer.page_size,
            answer.total,
        )

    def _entries(
        self,
        *,
        include_local_posters: bool = True,
        cutoff_unmet_only: bool = False,
        numbering_suggested_only: bool = False,
    ) -> tuple[LibraryEntry, ...]:
        """Every target as a row, on a fixed number of host-owned reads.

        Every host-owned fact this list joins is read once for the whole
        library rather than once per row: a ten-thousand-target collection is
        the normal case, and a query per row is what makes it unreadable.

        The missing count is derived here rather than asked of the upgrade
        loop. An item with no file is wanted whatever its profile says — the
        loop's own first rule — so the count is "out, monitored, and no file",
        which needs no per-target policy lookup and no per-item file read.
        """

        entries: list[LibraryEntry] = []
        present_files = self._files.present()
        stored_details = self._details.all_details()
        item_flags = self._details.all_monitored_items()
        summaries = self._metadata.summaries()
        owned = tuple(
            (module, presentation)
            for module in self._modules()
            for presentation in module.presentations()
        )
        presentations = tuple(presentation for _, presentation in owned)
        profiles = self._profiles.effective_profiles(
            tuple(presentation.target for presentation in presentations)
        )
        today = self._today()
        policies: Mapping[LibraryTarget, DecisionPolicy] = (
            self._profiles.policies(tuple(presentation.target for presentation in presentations))
            if cutoff_unmet_only
            else {}
        )
        # The cutoff filter agrees with Wanted → Cutoff Unmet, which leaves
        # out what the module's upstream leaves out (a special).
        no_cutoff: dict[LibraryTarget, frozenset[str]] = (
            {
                presentation.target: module.wanted_exclusions(presentation.target, today).no_cutoff
                for module, presentation in owned
                if isinstance(module, WantedScopedModule)
            }
            if cutoff_unmet_only
            else {}
        )
        tag_ids = self._tags.tag_ids_for(
            tuple(presentation.target for presentation in presentations)
        )
        for module, presentation in owned:
            target = presentation.target
            if numbering_suggested_only and (
                not isinstance(module, NumberedModule)
                or module.numbering(target, summaries.get(target)).suggested is None
            ):
                continue
            present = present_files.get(target, {})
            details = stored_details.get(target)
            # Unstated monitoring reads as monitored, as every write path does.
            monitored = details is None or details.monitored
            flags = item_flags.get(target, {})
            absent = (
                {
                    item.item.key
                    for item in presentation.items
                    if item.item.key not in present and flags.get(item.item.key) is not False
                }
                if monitored
                else set[str]()
            )
            if absent:
                absent -= unreleased_items(module, target, today)
            if cutoff_unmet_only and (
                not monitored
                or not any(
                    (item_file := present.get(item.item.key)) is not None
                    and flags.get(item.item.key) is not False
                    and item.item.key not in no_cutoff.get(target, frozenset())
                    and policies[target].cutoff_shortfall(item_file) is not None
                    for item in presentation.items
                )
            ):
                continue
            summary = summaries.get(target)
            facts = (
                module.library_facts(
                    target,
                    summary,
                    frozenset(key for key, flag in flags.items() if not flag),
                    today,
                )
                if isinstance(module, LibraryFactsModule)
                else None
            )
            entries.append(
                LibraryEntry(
                    presentation,
                    details,
                    len(presentation.items),
                    sum(1 for item in presentation.items if item.item.key in present),
                    len(absent),
                    tag_ids=tag_ids.get(target, ()),
                    poster=has_poster(summary)
                    or (
                        include_local_posters
                        and self._local_posters.has(details.path if details else None)
                    ),
                    size=sum(sizes_by_path(present.values()).values()),
                    profile=profiles[target].name,
                    status="" if summary is None else summary.status,
                    origin="" if facts is None else facts.origin,
                    release=None if facts is None else facts.upcoming,
                    aired=None if facts is None else facts.latest,
                    rating=first_rating(summary),
                    author="" if facts is None else facts.author,
                    narrator="" if facts is None else facts.narrator,
                    runtime_minutes=None if facts is None else facts.runtime_minutes,
                )
            )
        return tuple(entries)

    # -- one target --------------------------------------------------------

    def presence(self, target: LibraryTarget) -> TargetPresence:
        """One target joined to every host-owned fact about its items.

        A :class:`LookupError` from the owning module is left to propagate: a
        target that no module owns is not an empty detail page, it is a missing
        one.
        """

        module, presentation = self._owning(target)
        files = {item.item_key: item for item in self._files.list(target)}
        monitored = self._details.monitored_items(target)
        reasons = {
            candidate.item_key: candidate.reason
            # Every item's own reason, including those the Wanted lists leave
            # out (an unaired episode, a special below the cutoff).
            for candidate in self._upgrades.cutoff_unmet(target, listed=False)
        }
        latest = self._latest_acquisitions(target)
        details = self._details.get(target)
        today = self._today()
        unreleased = unreleased_items(module, target, today)
        # One read of the stored document, not two: the poster question is
        # answered from the same value the page shows, rather than by asking
        # the store a second time for the one field it decodes narrowly.
        stored = self._metadata.get(target)
        return TargetPresence(
            presentation,
            details,
            self._profiles.assignment(target),
            self._profiles.effective(target).key,
            tuple(
                ItemPresence(
                    item,
                    monitored.get(item.item.key),
                    files.get(item.item.key),
                    item.item.key in unreleased,
                    reasons.get(item.item.key),
                    latest.get(item.item.key),
                )
                for item in presentation.items
            ),
            self._tags.tag_ids(target),
            poster=has_poster(None if stored is None else stored.result)
            or self._local_posters.has(details.path if details else None),
            metadata=stored,
            availability=(
                module.availability(
                    target,
                    None if stored is None else stored.result,
                    today,
                )
                if isinstance(module, AvailabilityGatedModule)
                else None
            ),
            numbering=(
                module.numbering(target, None if stored is None else stored.result)
                if isinstance(module, NumberedModule)
                else None
            ),
            facts=(
                module.library_facts(
                    target,
                    None if stored is None else stored.result,
                    frozenset(key for key, flag in monitored.items() if not flag),
                    today,
                )
                if isinstance(module, LibraryFactsModule)
                else None
            ),
            future_items=(
                module.future_items(target, today)
                if isinstance(module, FutureScopedModule)
                else None
            ),
        )

    def owned(self, target: LibraryTarget) -> bool:
        """Whether any media module owns this target.

        The kind-blind existence question, asked without building the joined
        detail document: a bulk edit needs to know a target is real, not what
        it looks like.
        """

        try:
            self._presentation(target)
        except LookupError:
            return False
        return True

    def named(self, target: LibraryTarget) -> TargetPresentation | None:
        """The target as its module names it, or None once it is gone.

        For records that outlive their queue entry, such as blocklist entries,
        which name the target without carrying a media kind.
        """

        try:
            return self._presentation(target)
        except LookupError:
            return None

    def _presentation(self, target: LibraryTarget) -> TargetPresentation:
        return self._owning(target)[1]

    def _owning(self, target: LibraryTarget) -> tuple[PresentableModule, TargetPresentation]:
        for module in self._target_modules(target):
            try:
                return module, module.presentation(target)
            except (LookupError, ValueError):
                continue
        raise LookupError(f"no media module owns {target.owner} titles")

    def _latest_acquisitions(self, target: LibraryTarget) -> dict[str, AcquisitionRecord]:
        """The last recorded acquisition per item, in store order.

        Later records overwrite earlier ones, so a re-grab after a failure is
        what the item shows rather than the failure it replaced.
        """

        latest: dict[str, AcquisitionRecord] = {}
        for record in self._acquisitions.list(target):
            for item_key in record.item_keys:
                latest[item_key] = record
        return latest

    # -- calendar ----------------------------------------------------------

    def calendar(
        self, start: date, end: date, *, kind: str | None = None, monitored: bool | None = None
    ) -> tuple[CalendarEntry, ...]:
        """Everything dated inside an inclusive window, earliest first.

        Two things can be dated: an item its module places on a date, and a
        target whose stored metadata carries a release date. Both are asked for
        the same way of every media type — a module that dates nothing simply
        contributes nothing.
        """

        if end < start:
            raise ValueError("the calendar window ends before it starts")
        today = self._today()
        entries: list[CalendarEntry] = []
        # Host-owned facts are read once for the window rather than per target:
        # the home asks for this week on every load.
        stored_details = self._details.all_details()
        present_files = self._files.present()
        item_flags = self._details.all_monitored_items()
        # Release dates from every stored document in one read, not one
        # read per target.
        summaries = self._metadata.summaries()
        for module in self._modules():
            for presentation in module.presentations():
                details = stored_details.get(presentation.target)
                target_monitored = details is None or details.monitored
                if kind is not None and presentation.kind != kind:
                    continue
                if monitored is not None and target_monitored != monitored:
                    continue
                present = present_files.get(presentation.target, {})
                item_states = item_flags.get(presentation.target, {})
                for item in presentation.items:
                    if item.dated is None or not start <= item.dated <= end:
                        continue
                    item_monitored = target_monitored and item_states.get(item.item.key, True)
                    has_file = item.item.key in present
                    entries.append(
                        CalendarEntry(
                            item.dated,
                            presentation.target,
                            presentation.kind,
                            presentation.title,
                            item.label,
                            item.name,
                            item.item.key,
                            item_monitored,
                            has_file,
                            calendar_state(item_monitored, has_file, item.dated, today),
                        )
                    )
                entries.extend(
                    release_entries(
                        presentation,
                        summaries.get(presentation.target),
                        start,
                        end,
                        target_monitored,
                        present,
                        today,
                    )
                )
        entries.sort(key=lambda entry: (entry.on, entry.title, entry.label, entry.target.key))
        return tuple(entries)

    # -- queue and history -------------------------------------------------

    def queue(
        self,
        *,
        states: AbstractSet[AcquisitionState] | None = None,
        target: LibraryTarget | None = None,
        current: bool = False,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[QueueEntry]:
        """The durable queue, newest first, filtered to any of ``states``, paged and named.

        ``current`` drops failures that no longer need a person: a search that
        grabbed nothing (there was never a download, and the item stays on
        Wanted) and an attempt whose every item was grabbed again since.
        The upstream queue likewise holds only what reached a download client.
        """

        summaries: Sequence[AcquisitionSummary] = tuple(
            reversed(self._acquisitions.summaries(target))
        )
        if current:
            summaries = _current_summaries(summaries)
        answer = paged(
            [summary for summary in summaries if states is None or summary.state in states],
            page,
            page_size,
        )
        records = self._acquisitions.records(summary.id for summary in answer.items)
        presentations: dict[LibraryTarget, TargetPresentation | None] = {}
        entries: list[QueueEntry] = []
        for summary in answer.items:
            record = records.get(summary.id)
            if record is None:  # A person cleared it since the page was chosen.
                continue
            if record.target not in presentations:
                presentations[record.target] = self.named(record.target)
            presentation = presentations[record.target]
            if presentation is None:
                entries.append(
                    QueueEntry(
                        record,
                        None if record.release is None else record.release.title,
                        (),
                        "",
                    )
                )
                continue
            labels = {item.item.key: item.label for item in presentation.items}
            entries.append(
                QueueEntry(
                    record,
                    presentation.title,
                    tuple(labels[item_key] for item_key in record.item_keys if item_key in labels),
                    item_summary(presentation, record.item_keys),
                )
            )
        return Page(tuple(entries), answer.page, answer.page_size, answer.total)

    def history(
        self,
        *,
        state: AcquisitionState | None = None,
        target: LibraryTarget | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[HistoryEntry]:
        """Recorded transitions, newest first, joined to their acquisition.

        History rows carry only an acquisition id, which says nothing to a
        reader. The join gives every row the target and title it happened to,
        from the queue entry or from what removing it left behind.
        """

        hidden = () if target is not None else self._hidden()
        summaries = {
            summary.id: summary
            for summary in self._acquisitions.summaries(superseded=True, excluding=hidden)
        }
        targets = {identifier: summary.target for identifier, summary in summaries.items()}
        if target is not None:
            targets |= dict.fromkeys(self._acquisitions.removed(target), target)
        matching: list[AcquisitionTransition] = []
        for transition in sorted(
            self._acquisitions.history(excluding=hidden),
            key=lambda item: item.position,
            reverse=True,
        ):
            if state is not None and transition.state is not state:
                continue
            if target is not None and targets.get(transition.acquisition_id) != target:
                continue
            matching.append(transition)
        answer = paged(matching, page, page_size)
        shown = {transition.acquisition_id for transition in answer.items}
        records = self._acquisitions.records(shown & summaries.keys())
        removed = self._acquisitions.removed(shown - summaries.keys())
        subjects = {**removed, **records}
        named = {
            subject: self.named(subject)
            for subject in {entry.target for entry in subjects.values()}
        }

        def entry(transition: AcquisitionTransition) -> HistoryEntry:
            subject = subjects.get(transition.acquisition_id)
            presentation = None if subject is None else named[subject.target]
            return HistoryEntry(
                transition,
                records.get(transition.acquisition_id),
                removed.get(transition.acquisition_id),
                "" if presentation is None else presentation.title,
                ""
                if presentation is None or subject is None
                else item_summary(presentation, subject.item_keys),
            )

        return Page(
            tuple(entry(transition) for transition in answer.items),
            answer.page,
            answer.page_size,
            answer.total,
        )

    # -- home --------------------------------------------------------------

    def overview(self, today: date) -> Overview:
        """One operational answer for the home screen.

        Counts plus a short sample of each attention list: the home exists to
        say what needs a person, and a page that renders every failed import is
        not that.
        """

        # Home returns counts and attention samples, never artwork. In
        # particular a cold start must not scan every media folder for posters.
        entries = self._entries(include_local_posters=False)
        titles = self._titles()
        newest = reversed(self._acquisitions.summaries(excluding=self._hidden()))
        queue = tuple(newest)[:MAX_PAGE_SIZE]
        # The queue retains earlier attempts until a person clears them. Home
        # reports current attention, so an attempt matters only while it is the
        # newest one for at least one item it claimed.
        current: list[AcquisitionSummary] = []
        claimed: set[tuple[LibraryTarget, str]] = set()
        for summary in queue:
            items = {(summary.target, item_key) for item_key in summary.item_keys}
            if items - claimed:
                current.append(summary)
            claimed.update(items)
        downloading = [item for item in current if item.state is AcquisitionState.GRABBED]
        failed = [item for item in current if item.state is AcquisitionState.FAILED]
        # Only the samples the home shows are worth a whole record.
        records = self._acquisitions.records(
            summary.id for summary in (*downloading[:HOME_SAMPLE], *failed[:HOME_SAMPLE])
        )
        upcoming = self.calendar(today, date.fromordinal(today.toordinal() + 6), monitored=True)
        wanted = self._wanted()
        return Overview(
            targets=len(entries),
            monitored_targets=sum(1 for entry in entries if entry.monitored),
            items=sum(entry.item_count for entry in entries),
            items_with_files=sum(entry.file_count for entry in entries),
            missing=sum(1 for candidate in wanted if candidate.present is None),
            upgradeable=sum(1 for candidate in wanted if candidate.present is not None),
            downloading=len(downloading),
            failed=len(failed),
            active=tuple(
                records[item.id] for item in downloading[:HOME_SAMPLE] if item.id in records
            ),
            failures=tuple(records[item.id] for item in failed[:HOME_SAMPLE] if item.id in records),
            upcoming=upcoming[:HOME_SAMPLE],
            titles=titles,
        )

    def wanted(
        self,
        *,
        kind: str | None = None,
        missing_only: bool = False,
        cutoff_unmet: bool = False,
        target: LibraryTarget | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[WantedEntry]:
        """Every item a person should act on, named, explained and paged.

        This is the monitoring-applied sweep the home counts, not the raw
        ``/cutoff-unmet`` one: a view that offered work on an unmonitored target
        would be offering work the host will never do. ``missing_only`` narrows
        it to items with no file at all, which is the question "what do I not
        have", and ``cutoff_unmet`` to "what could be better": upstream's two
        Wanted pages. No item is both.
        """

        return paged(
            self._wanted_entries(kind, missing_only, cutoff_unmet, target), page, page_size
        )

    def wanted_titles(
        self,
        *,
        kind: str | None = None,
        missing_only: bool = False,
        cutoff_unmet: bool = False,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[WantedTitle]:
        """The same items, one row per title and in the same order."""

        titles: dict[LibraryTarget, list[WantedEntry]] = {}
        for entry in self._wanted_entries(kind, missing_only, cutoff_unmet, None):
            titles.setdefault(entry.target, []).append(entry)
        names = {profile.key: profile.name for profile in self._profiles.list()}
        counted = [
            WantedTitle(
                target,
                entries[0].kind,
                entries[0].title,
                entries[0].profile,
                names.get(entries[0].profile, entries[0].profile),
                sum(1 for entry in entries if entry.present is None),
                sum(1 for entry in entries if entry.present is not None),
                entries[0] if len(entries) == 1 else None,
            )
            for target, entries in titles.items()
        ]
        return paged(counted, page, page_size)

    def _wanted_entries(
        self,
        kind: str | None,
        missing_only: bool,
        cutoff_unmet: bool,
        target: LibraryTarget | None,
    ) -> list[WantedEntry]:

        # One sweep of the library for both lookups: presentations are built
        # per call, and a page that materialized them once per dict paid for
        # the whole library twice before reading a single candidate.
        labels: dict[tuple[LibraryTarget, str], ItemPresentation] = {}
        kinds: dict[LibraryTarget, TargetPresentation] = {}
        for presented in self._presented(target):
            kinds[presented.target] = presented
            for entry in presented.items:
                labels[presented.target, entry.item.key] = entry
        entries: list[WantedEntry] = []
        for candidate in self._wanted(target):
            if missing_only and candidate.present is not None:
                continue
            if cutoff_unmet and candidate.present is None:
                continue
            presentation = kinds.get(candidate.target)
            if presentation is None or (kind is not None and presentation.kind != kind):
                continue
            item = labels.get((candidate.target, candidate.item_key))
            entries.append(
                WantedEntry(
                    candidate.target,
                    presentation.kind,
                    presentation.title,
                    candidate.item_key,
                    candidate.item_key if item is None else item.label,
                    None if item is None else item.name,
                    candidate.profile,
                    candidate.reason,
                    candidate.present,
                    None if item is None else item.dated,
                    None if item is None else item.group,
                )
            )
        # Titles in module order, and each one's items as its own page has them.
        places = {target: place for place, target in enumerate(kinds)}

        def place(entry: WantedEntry) -> tuple[int, tuple[int, ...]]:
            item = labels.get((entry.target, entry.item_key))
            return places[entry.target], () if item is None else item.ordering

        return sorted(entries, key=place)

    def _presented(self, target: LibraryTarget | None) -> Iterable[TargetPresentation]:
        """Every title, or the one asked for without building the rest."""

        if target is None:
            return (shown for module in self._modules() for shown in module.presentations())
        try:
            return (self._presentation(target),)
        except LookupError:
            return ()

    def _titles(self) -> dict[LibraryTarget, str]:
        return {
            presentation.target: presentation.title
            for module in self._modules()
            for presentation in module.presentations()
        }

    def _wanted(self, target: LibraryTarget | None = None) -> tuple[UpgradeCandidate, ...]:
        """The monitored unmet items a person should act on."""

        return self._upgrades.monitored_cutoff_unmet(target)


def _current_summaries(newest_first: Sequence[AcquisitionSummary]) -> list[AcquisitionSummary]:
    """Drop failures that never reached a client or whose items all reached one again."""

    retried: set[tuple[LibraryTarget, str]] = set()
    kept: list[AcquisitionSummary] = []
    for summary in newest_first:
        items = {(summary.target, item_key) for item_key in summary.item_keys}
        stale = summary.state is AcquisitionState.FAILED and (
            not summary.released or items <= retried
        )
        if not stale:
            kept.append(summary)
        # Only an attempt that reached a client retries: a later search that
        # accepted nothing leaves the failure before it the one to act on.
        if summary.released:
            retried |= items
    return kept
