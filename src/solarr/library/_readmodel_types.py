"""Read-model data types, Library field catalog, sorting, paging, and release-date helpers."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from math import ceil
from typing import Literal

from solarr.files.records import ItemFile
from solarr.media import (
    Availability,
    ItemGroup,
    ItemPresentation,
    LibraryTarget,
    Numbering,
    TargetFacts,
    TargetPresentation,
)
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionTransition,
    RemovedEntry,
)
from solarr.storage.details import TargetDetails
from solarr.storage.metadata import StoredTargetMetadata
from solarr_plugin_api import MetadataResult

#: The largest page the host will serve. A caller asking for more gets this,
#: because "give me everything" is exactly the request bounded rendering exists
#: to refuse.
MAX_PAGE_SIZE = 200

DEFAULT_PAGE_SIZE = 50

#: How many rows the operational home shows per attention list. The home is a
#: place to notice work, not to work through it; each list links to the page
#: that can.
HOME_SAMPLE = 5


@dataclass(frozen=True, slots=True)
class Page[T]:
    """One page of an answer, with the total the caller needs to page through."""

    items: tuple[T, ...]
    page: int
    page_size: int
    total: int

    @property
    def pages(self) -> int:
        return max(1, ceil(self.total / self.page_size))


@dataclass(frozen=True, slots=True)
class LibraryEntry:
    """One library target as the combined library lists it."""

    presentation: TargetPresentation
    details: TargetDetails | None
    item_count: int
    file_count: int
    #: Items that are out and still want a file, monitoring included.
    missing_count: int
    tag_ids: tuple[int, ...] = ()
    #: Whether this host can serve cover art for the target (ADR-0038). A flag
    #: rather than a URL: the provider's own address is not the browser's to
    #: hold, and the image is a native route addressed by the target itself.
    poster: bool = False
    #: Bytes on disk: each recorded file once, where the import stated a size.
    size: int = 0
    #: The name of the quality profile the target selects releases with.
    profile: str = ""
    #: The provider's status word ("Continuing", "Released"); empty when unsaid.
    status: str = ""
    #: The module's origin fact: a series' network, a movie's studio.
    origin: str = ""
    #: What the target is watched for next: a series' next airing, a movie's
    #: release while it is ahead.
    release: date | None = None
    #: When it last aired or released: a series' previous airing, a movie's
    #: release once passed.
    aired: date | None = None
    #: The provider's first stated rating (0–10); unknown when nobody rated it.
    rating: float | None = None
    #: The work's author (audiobooks); empty when unsaid.
    author: str = ""
    #: The recording's narrator (audiobooks); empty when unsaid.
    narrator: str = ""
    #: The title's runtime in minutes when known.
    runtime_minutes: int | None = None

    @property
    def monitored(self) -> bool:
        """Unstated monitoring reads as monitored, as every write path does."""

        return self.details is None or self.details.monitored


type SortValue = str | float | date | datetime


@dataclass(frozen=True, slots=True)
class LibraryField:
    """One Library property as every layout draws it (R06).

    The catalog is the single statement of what a Library row can show and
    what the whole library can be ordered or narrowed by: a client draws its
    columns, facts and sort choices from it rather than from a list of its own.
    ``format`` says how a value is written (a byte size, a date, a count), so
    a client formats a field it was never taught by its kind. The label is the
    client's, in its reader's language.
    """

    id: str
    format: str
    filterable: bool = False
    #: Whether a fresh sort on this field starts from the largest or latest
    #: value, the question the field is usually asked ("what takes the most
    #: space"); the reader can still flip it.
    descending_first: bool = False
    #: The value the whole library is ordered by; ``None`` (the value) sorts
    #: last in either direction, because "not known" is not a small value.
    order: Callable[[LibraryEntry], SortValue | None] | None = None
    #: Presentation kinds this field applies to; ``None`` means all kinds.
    media_kinds: tuple[str, ...] | None = None

    @property
    def sortable(self) -> bool:
        return self.order is not None


def first_rating(summary: MetadataResult | None) -> float | None:
    """The first rating, unknown when it is a zero nobody voted for.

    A provider answers an unrated title (an unreleased movie) with 0 from 0
    votes, which is no rating; a provider that never states votes is read by
    its value alone.
    """

    if summary is None or not summary.ratings:
        return None
    rating = summary.ratings[0]
    return None if rating.value == 0 and rating.votes == 0 else rating.value


def _text(value: str) -> str | None:
    return " ".join(value.casefold().split()) or None


#: Every Library field, in the order a fresh table draws them. Every field the
#: host offers as a sort orders the whole library before paging: a sort that
#: covered one page only gave a misleading answer (R06).
LIBRARY_FIELDS: tuple[LibraryField, ...] = (
    LibraryField("title", "text", order=lambda entry: entry.presentation.sort_title),
    LibraryField("year", "year", order=lambda entry: entry.presentation.year),
    LibraryField(
        "kind", "kind", filterable=True, order=lambda entry: _text(entry.presentation.kind)
    ),
    LibraryField("items", "count", descending_first=True, order=lambda entry: entry.item_count),
    LibraryField("files", "count", descending_first=True, order=lambda entry: entry.file_count),
    LibraryField(
        "missing",
        "count",
        filterable=True,
        descending_first=True,
        order=lambda entry: entry.missing_count,
    ),
    LibraryField("monitored", "flag", filterable=True, order=lambda entry: entry.monitored),
    LibraryField("size", "bytes", descending_first=True, order=lambda entry: entry.size),
    LibraryField("profile", "text", order=lambda entry: _text(entry.profile)),
    LibraryField("status", "text", order=lambda entry: _text(entry.status)),
    LibraryField(
        "network",
        "text",
        order=lambda entry: _text(entry.origin),
        media_kinds=("movie", "series"),
    ),
    # What comes next reads soonest first, as upstream's Next Airing does;
    # what came out last reads latest first.
    LibraryField("release", "date", order=lambda entry: entry.release),
    LibraryField(
        "aired",
        "date",
        descending_first=True,
        order=lambda entry: entry.aired,
        media_kinds=("movie", "series"),
    ),
    LibraryField("rating", "rating", descending_first=True, order=lambda entry: entry.rating),
    LibraryField(
        "path",
        "path",
        order=lambda entry: None if entry.details is None else entry.details.path,
    ),
    LibraryField(
        "added",
        "instant",
        descending_first=True,
        order=lambda entry: None if entry.details is None else entry.details.added,
    ),
    LibraryField(
        "author",
        "text",
        order=lambda entry: _text(entry.author),
        media_kinds=("audiobook",),
    ),
    LibraryField(
        "narrator",
        "text",
        order=lambda entry: _text(entry.narrator),
        media_kinds=("audiobook",),
    ),
    LibraryField(
        "runtime",
        "duration",
        descending_first=True,
        order=lambda entry: entry.runtime_minutes,
    ),
)

SORTS: Mapping[str, Callable[[LibraryEntry], SortValue | None]] = {
    field.id: field.order for field in LIBRARY_FIELDS if field.order is not None
}


class UnknownSortError(ValueError):
    """A Library sort the catalog does not offer."""


FIRST_DIRECTION: Mapping[str, bool] = {field.id: field.descending_first for field in LIBRARY_FIELDS}


def sort_entries(
    entries: Sequence[LibraryEntry], sort: str, descending: bool | None
) -> list[LibraryEntry]:
    """The whole library in ``sort`` order, unknown values last either way.

    An unstated direction is the field's first one, so ``sort=missing`` alone
    still lists the most missing first, as it did before the catalog. Rows the
    field cannot tell apart keep title order (then year and key) in both
    directions, which makes the order total and paging over it stable.
    """

    value = SORTS.get(sort)
    if value is None:
        raise UnknownSortError(f"the library cannot be sorted by {sort!r}")
    if descending is None:
        descending = FIRST_DIRECTION[sort]
    base = sorted(
        entries,
        key=lambda entry: (
            entry.presentation.sort_title,
            entry.presentation.year is None,
            entry.presentation.year or 0,
            entry.presentation.target.key,
        ),
    )
    keyed = [(value(entry), entry) for entry in base]
    known = [(key, entry) for key, entry in keyed if key is not None]
    # Stable in either direction: equal values keep the title order above.
    known.sort(key=lambda pair: pair[0], reverse=descending)
    return [entry for _, entry in known] + [entry for key, entry in keyed if key is None]


@dataclass(frozen=True, slots=True)
class ItemPresence:
    """What is true of one item right now, across every host-owned fact."""

    presentation: ItemPresentation
    monitored: bool | None
    file: ItemFile | None
    #: Whether it is not out yet, by the host's date; nothing to miss then.
    unreleased: bool
    #: Raw cutoff assessment, including when this item is unmonitored.
    wanted_reason: str | None
    #: The most recently recorded acquisition covering this item, if any.
    acquisition: AcquisitionRecord | None


@dataclass(frozen=True, slots=True)
class TargetPresence:
    """One target's detail page: identity, location, profile and every item."""

    presentation: TargetPresentation
    details: TargetDetails | None
    assigned_profile: str | None
    effective_profile: str
    items: tuple[ItemPresence, ...]
    tag_ids: tuple[int, ...] = ()
    #: Whether this host can serve cover art for the target (ADR-0038).
    poster: bool = False
    #: What a provider said about this target, or ``None`` where none has been
    #: asked. Carried on the detail read alone: the combined library would pay
    #: a stored document per row for facts no row of it shows.
    metadata: StoredTargetMetadata | None = None
    #: The owning module's availability policy, or ``None`` where it has
    #: none (ADR-0060).
    availability: Availability | None = None
    #: How its items are numbered, or ``None`` where its type has no choice (ADR-0098).
    numbering: Numbering | None = None
    #: The dates the Library states for it, or ``None`` where its module states none.
    facts: TargetFacts | None = None
    #: What the ``future`` monitoring preset would monitor today, or ``None``
    #: where the owning module has no such preset.
    future_items: frozenset[str] | None = None

    @property
    def monitored(self) -> bool:
        return self.details is None or self.details.monitored

    @property
    def file_count(self) -> int:
        return sum(1 for item in self.items if item.file is not None)

    @property
    def missing_count(self) -> int:
        """What the Library counts for it: out, monitored and without a file."""

        if not self.monitored:
            return 0
        return sum(
            1
            for item in self.items
            if item.file is None and not item.unreleased and item.monitored is not False
        )


#: Where one dated thing stands for the host.
CalendarState = Literal["not_monitored", "present", "upcoming", "awaiting", "missing"]


def calendar_state(monitored: bool, has_file: bool, on: date, today: date) -> CalendarState:
    """The state a calendar row is in, against the host's date.

    The host's date, not a reader's: the search sweep and Wanted decide on it,
    so a row the calendar calls missing is one they treat as aired. Dated
    today is ``awaiting``, as ``unreleased`` keeps it from searches: a date
    carries no time of day, so it may not be out yet. An unmonitored row is
    never late, whatever its date.
    """

    if not monitored:
        return "not_monitored"
    if has_file:
        return "present"
    if on > today:
        return "upcoming"
    return "awaiting" if on == today else "missing"


@dataclass(frozen=True, slots=True)
class CalendarEntry:
    """One dated thing: an item that airs, or a target that releases."""

    on: date
    target: LibraryTarget
    kind: str
    title: str
    label: str
    #: The item's own name; None where it has none, or the row is the title's.
    name: str | None
    item_key: str | None
    monitored: bool
    has_file: bool
    state: CalendarState


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """One recorded transition, joined to the acquisition it happened to.

    ``removed`` says what that acquisition was about once its queue entry is
    gone. Both are None only for one removed before the host kept it.
    """

    transition: AcquisitionTransition
    acquisition: AcquisitionRecord | None
    removed: RemovedEntry | None
    title: str
    item_summary: str


@dataclass(frozen=True, slots=True)
class QueueEntry:
    """One queue record joined to the names its media module owns."""

    acquisition: AcquisitionRecord
    title: str | None
    item_labels: tuple[str, ...]
    #: What the row names beside its title (``item_summary``).
    item_summary: str


@dataclass(frozen=True, slots=True)
class WantedEntry:
    """One item the host still wants a file for, and why.

    The reason is carried rather than derived, because it is the whole value of
    the view: "not aired yet", "nothing is present" and "the present file is
    below the cutoff" are different work, and a list that only says an item is
    wanted leaves a person to open every target to find out which.
    """

    target: LibraryTarget
    kind: str
    title: str
    item_key: str
    label: str
    name: str | None
    profile: str
    reason: str
    present: ItemFile | None
    dated: date | None
    #: The section it sits in, so a client searches a run part by part.
    group: ItemGroup | None = None


@dataclass(frozen=True, slots=True)
class WantedTitle:
    """One title with everything it still wants counted.

    A list of every item answers "what is missing" one episode at a time: one
    long series fills eight pages before the next title is seen.
    """

    target: LibraryTarget
    kind: str
    title: str
    profile: str
    profile_name: str
    #: Items with no file, and items whose file a better one should replace.
    missing: int
    cutoff_unmet: int
    #: The item itself where the title wants just one: counting it says less.
    only: WantedEntry | None


def paged[T](values: Sequence[T], page: int, page_size: int) -> Page[T]:
    """Clamp a page request into range rather than rejecting it.

    A page number past the end is what a reader gets by holding a link while
    the library shrinks under them; answering with the last page is more useful
    than an error about a page that existed a moment ago.
    """

    size = max(1, min(page_size, MAX_PAGE_SIZE))
    total = len(values)
    last = max(1, ceil(total / size))
    index = min(max(1, page), last)
    start = (index - 1) * size
    return Page(tuple(values[start : start + size]), index, size, total)


def has_poster(result: MetadataResult | None) -> bool:
    """Whether the provider's answer carries artwork this host could serve."""

    return result is not None and any(
        image.kind == "poster" and image.remote_url for image in result.images
    )


def release_dates(result: MetadataResult) -> tuple[tuple[str, date], ...]:
    """The release dates that place a whole title, each by the name the contract gives it."""

    return tuple(
        (name, when)
        for name, when in (
            ("theatrical", result.theatrical_release),
            ("digital", result.digital_release),
            ("physical", result.physical_release),
        )
        if when is not None
    )


def release_entries(
    presentation: TargetPresentation,
    result: MetadataResult | None,
    start: date,
    end: date,
    monitored: bool,
    present: Collection[str],
    today: date,
) -> tuple[CalendarEntry, ...]:
    """Target-level release dates the metadata contract carries, if any.

    The three dates are named by the contract, not by a media kind: any
    target whose provider supplied one is placed on the calendar, and a
    provider that supplied none contributes nothing. ``has_file`` on these
    rows means the target has something rather than a particular item,
    because a release date belongs to the work.
    """

    if result is None:
        return ()
    sole_item_key = presentation.items[0].item.key if len(presentation.items) == 1 else None
    entries: list[CalendarEntry] = []
    for name, when in release_dates(result):
        if not start <= when <= end:
            continue
        entries.append(
            CalendarEntry(
                when,
                presentation.target,
                presentation.kind,
                presentation.title,
                name,
                None,
                sole_item_key,
                monitored,
                bool(present),
                calendar_state(monitored, bool(present), when, today),
            )
        )
    return tuple(entries)


@dataclass(frozen=True, slots=True)
class Overview:
    """The operational home, as one value."""

    targets: int
    monitored_targets: int
    items: int
    items_with_files: int
    missing: int
    upgradeable: int
    downloading: int
    failed: int
    active: tuple[AcquisitionRecord, ...]
    failures: tuple[AcquisitionRecord, ...]
    upcoming: tuple[CalendarEntry, ...]
    titles: Mapping[LibraryTarget, str]
