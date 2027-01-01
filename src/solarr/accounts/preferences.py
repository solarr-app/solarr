"""Per-account interface preferences (ADR-0062).

One versioned JSON document per account holds the choices that follow a person
across browsers: the Library's layout and its per-layout view options
(table columns, the facts under list rows and posters, poster size),
and each page's remembered arrangement and filters (ADR-0068).
A write is a JSON merge
patch (RFC 7386): keys it omits are kept, ``null`` clears a key back to its
default, so each control changes only its own keys and an older client cannot
wipe a key it does not know. The merged document is validated against the known
keys and anything else is refused, so a typo is a 422 rather than a value
nothing will ever read. A stored document is read
tolerantly instead: a key or value this version does not know (a newer Solarr
that was rolled back, say) is ignored and takes its default, so an
unreadable preference never stops the account from signing in.

Appearance (theme, density) and the sidebar fold are deliberately not here:
they stay per browser (maintainer decision, 2026-10-11).
"""

from __future__ import annotations

import json
import re
import types
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, fields, replace
from dataclasses import field as dataclass_field
from datetime import UTC, datetime
from itertools import islice
from typing import (
    TYPE_CHECKING,
    Literal,
    Protocol,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
)

from solarr.host import WriteCoordinator

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

__all__ = [
    "HOST_WORD_PATTERN",
    "LIBRARY_FIELD_IDS",
    "LIBRARY_LAYOUTS",
    "MUTABLE_NOTICES",
    "POSTER_SIZES",
    "PREFERENCES_VERSION",
    "AgendaDays",
    "BlocklistPageView",
    "CalendarPageView",
    "CalendarView",
    "CleanupPageView",
    "CleanupPresetChoice",
    "CleanupSort",
    "CleanupStatusChoice",
    "DateStyle",
    "DisplayPreferences",
    "HistoryPageView",
    "HourCycle",
    "InterfacePreferenceService",
    "InterfacePreferences",
    "LibraryFieldId",
    "LibraryLayout",
    "LibraryPageView",
    "LibraryViewOptions",
    "LongDateStyle",
    "MutableNotice",
    "PageSize",
    "PageViews",
    "PosterSize",
    "PreferencePersistence",
    "QueuePageView",
    "SortDirection",
    "StartPage",
    "WantedPageView",
    "Weekday",
    "merge_patch",
]

#: The document's shape version. Adding an optional key keeps it; changing
#: what an existing key means bumps it, with the upgrade from the older
#: version written here.
PREFERENCES_VERSION: Literal[2] = 2

LibraryLayout = Literal["poster", "list", "table"]
LIBRARY_LAYOUTS: tuple[LibraryLayout, ...] = get_args(LibraryLayout)

#: The Library field catalog's ids (``solarr.readmodel.LIBRARY_FIELDS``), as the
#: saved view options may name them. The title is not among them: every layout
#: always draws it, so it is neither shown nor hidden by choice.
LibraryFieldId = Literal[
    "year",
    "kind",
    "items",
    "files",
    "missing",
    "monitored",
    "size",
    "profile",
    "status",
    "network",
    "release",
    "aired",
    "rating",
    "path",
    "added",
    "author",
    "narrator",
    "runtime",
]
LIBRARY_FIELD_IDS: tuple[LibraryFieldId, ...] = get_args(LibraryFieldId)

PosterSize = Literal["small", "medium", "large"]
POSTER_SIZES: tuple[PosterSize, ...] = get_args(PosterSize)


@dataclass(frozen=True, slots=True)
class LibraryViewOptions:
    """What each Library layout draws; None is "not chosen".

    ``table_columns`` is the table's shown columns in order, after the title;
    a field it leaves out is hidden. ``list_facts`` and ``poster_facts`` are the
    facts under the title, in order.
    """

    table_columns: tuple[LibraryFieldId, ...] | None = None
    list_facts: tuple[LibraryFieldId, ...] | None = None
    poster_facts: tuple[LibraryFieldId, ...] | None = None
    poster_size: PosterSize | None = None


#: Routine activity notices a reader may silence. Failures are not
#: here: they are the notices that need a person, so they always show.
MutableNotice = Literal["grabbed", "imported"]
MUTABLE_NOTICES: tuple[MutableNotice, ...] = get_args(MutableNotice)


#: A word the host or a plugin defines and later versions may extend: a media
#: kind, an acquisition state, a history event. Remembered as written.
HOST_WORD_PATTERN = r"^[a-z][a-z0-9_-]{0,31}$"
_HOST_WORD = re.compile(HOST_WORD_PATTERN)

#: Marks a remembered field that holds a host word rather than a fixed choice.
HostWord = str

CalendarView = Literal["agenda", "week", "month"]
CleanupPresetChoice = Literal["all", "movies", "series", "anime", "audiobooks"]
CleanupStatusChoice = Literal[
    "candidate",
    "all",
    "excluded",
    "protected",
    "watched",
    "young",
    "unknown",
    "unmatched",
    "ambiguous",
    "stale",
    "unavailable",
]
CleanupSort = Literal["title", "age", "size"]
SortDirection = Literal["asc", "desc"]
#: Rows per page a paged list offers; the host's reads cap at 200.
PageSize = Literal[10, 25, 50, 100, 200]
#: Where `/`, the brand link and signing in land.
StartPage = Literal["discover", "library", "wanted", "calendar", "queue"]
#: How many days the calendar's agenda shows from its first.
AgendaDays = Literal[7, 14, 30]
#: The day a week opens on, 1 (Monday) through 7 (Sunday), as `Intl.Locale`
#: week info numbers them.
Weekday = Literal[1, 2, 3, 4, 5, 6, 7]
#: How a date reads where the client shows a plain date, as the
#: `Intl.DateTimeFormat` date styles: 10/24/26, Oct 24, 2026, October 24, 2026.
DateStyle = Literal["short", "medium", "long"]
#: How a date reads where the client spells it out, such as a day's heading.
LongDateStyle = Literal["long", "full"]
#: A 12-hour or 24-hour clock, as `Intl` hour cycles name them.
HourCycle = Literal["h12", "h23"]


@dataclass(frozen=True, slots=True)
class DisplayPreferences:
    """How weeks, dates and times are drawn on every page.

    None is the language's own; ``relative_dates`` None is on.
    """

    first_day_of_week: Weekday | None = None
    date_style: DateStyle | None = None
    long_date_style: LongDateStyle | None = None
    hour_cycle: HourCycle | None = None
    relative_dates: bool | None = None


# Each page's remembered arrangement and filters (ADR-0068). None is "not
# remembered": the page uses its built-in default. Field names are the
# document's keys, so a field added here is a key of ``pages.<page>``.


@dataclass(frozen=True, slots=True)
class LibraryPageView:
    sort: LibraryFieldId | None = None
    descending: bool | None = None
    kind: HostWord | None = None
    monitored: bool | None = None
    missing_only: bool | None = None
    cutoff_unmet: bool | None = None


@dataclass(frozen=True, slots=True)
class CalendarPageView:
    view: CalendarView | None = None
    kind: HostWord | None = None
    monitored: bool | None = None
    days: AgendaDays | None = None


@dataclass(frozen=True, slots=True)
class QueuePageView:
    state: HostWord | None = None
    page_size: PageSize | None = None


@dataclass(frozen=True, slots=True)
class HistoryPageView:
    event: HostWord | None = None
    page_size: PageSize | None = None


@dataclass(frozen=True, slots=True)
class BlocklistPageView:
    page_size: PageSize | None = None


@dataclass(frozen=True, slots=True)
class WantedPageView:
    kind: HostWord | None = None
    missing_only: bool | None = None
    cutoff_unmet: bool | None = None
    page_size: PageSize | None = None


@dataclass(frozen=True, slots=True)
class CleanupPageView:
    preset: CleanupPresetChoice | None = None
    status: CleanupStatusChoice | None = None
    sort: CleanupSort | None = None
    direction: SortDirection | None = None
    page_size: PageSize | None = None


@dataclass(frozen=True, slots=True)
class AddChoices:
    """What the last title of one media kind was added with.

    ``root_folder`` and ``profile`` are the keys an add takes; either may have
    been removed since. ``monitor`` is one of the kind's own choices, or
    ``none`` for a title added without monitoring it.
    """

    root_folder: str | None = None
    profile: str | None = None
    monitor: HostWord | None = None
    minimum_availability: HostWord | None = None
    search: bool | None = None


#: Media kinds one account's Add page remembers; the host has two today.
MAX_ADD_KINDS = 16
#: Media kinds one account's Requests page filter remembers.
MAX_REQUEST_KINDS = 16
#: A folder's path or a profile's key, which no host word holds.
MAX_CHOICE_LENGTH = 1024


@dataclass(frozen=True, slots=True)
class AddPageView:
    kinds: Mapping[HostWord, AddChoices] = dataclass_field(default_factory=dict[str, AddChoices])


@dataclass(frozen=True, slots=True)
class RequestsPageView:
    kinds: tuple[HostWord, ...] | None = None


@dataclass(frozen=True, slots=True)
class PageViews:
    """What each page reopens with; the Library's layout stays ``library_layout``."""

    library: LibraryPageView = LibraryPageView()
    calendar: CalendarPageView = CalendarPageView()
    queue: QueuePageView = QueuePageView()
    history: HistoryPageView = HistoryPageView()
    blocklist: BlocklistPageView = BlocklistPageView()
    wanted: WantedPageView = WantedPageView()
    cleanup: CleanupPageView = CleanupPageView()
    add: AddPageView = AddPageView()
    requests: RequestsPageView = RequestsPageView()


@dataclass(frozen=True, slots=True)
class InterfacePreferences:
    """One account's preferences; None is "not chosen", the built-in default.

    ``library_layout`` is the Library layout last chosen (ADR-0068); before
    that it was an explicit default, and a value saved then reads the same.
    """

    library_layout: LibraryLayout | None = None
    library_views: LibraryViewOptions = LibraryViewOptions()
    library_views_by_kind: Mapping[HostWord, LibraryViewOptions] = dataclass_field(
        default_factory=dict[str, LibraryViewOptions]
    )
    muted_notices: tuple[MutableNotice, ...] = ()
    pages: PageViews = PageViews()
    start_page: StartPage | None = None
    display: DisplayPreferences = DisplayPreferences()


class PreferencePersistence(Protocol):
    def get(self, user_id: int) -> str | None: ...

    def set(self, user_id: int, document: str, now: datetime) -> None: ...


def _now() -> datetime:
    return datetime.now(UTC)


def _fields(value: tuple[LibraryFieldId, ...] | None) -> list[LibraryFieldId] | None:
    return None if value is None else list(value)


def _views_document(views: LibraryViewOptions) -> dict[str, object]:
    return {
        "table": {"columns": _fields(views.table_columns)},
        "list": {"facts": _fields(views.list_facts)},
        "poster": {"facts": _fields(views.poster_facts), "size": views.poster_size},
    }


def _document(preferences: InterfacePreferences) -> dict[str, object]:
    return {
        "version": PREFERENCES_VERSION,
        "library": {
            "default_layout": preferences.library_layout,
            "views": _views_document(preferences.library_views),
            "views_by_kind": {
                kind: _views_document(kind_views)
                for kind, kind_views in preferences.library_views_by_kind.items()
            },
        },
        "notices": {"muted": list(preferences.muted_notices)},
        "pages": asdict(preferences.pages),
        "shell": {"start_page": preferences.start_page},
        "display": asdict(preferences.display),
    }


def merge_patch(target: object, patch: object) -> object:
    """RFC 7386: ``patch`` merged into ``target``; a null member removes its key."""

    if not isinstance(patch, dict):
        return patch
    merged: dict[str, object] = (
        dict(cast("dict[str, object]", target)) if isinstance(target, dict) else {}
    )
    for key, value in cast("dict[str, object]", patch).items():
        if value is None:
            merged.pop(key, None)
        else:
            merged[key] = merge_patch(merged.get(key), value)
    return merged


def _layout(value: object) -> LibraryLayout | None:
    for layout in LIBRARY_LAYOUTS:
        if value == layout:
            return layout
    return None


def _muted(value: object) -> tuple[MutableNotice, ...]:
    if not isinstance(value, list):
        return ()
    listed = cast("list[object]", value)
    return tuple(notice for notice in MUTABLE_NOTICES if notice in listed)


def _field_ids(value: object) -> tuple[LibraryFieldId, ...] | None:
    """A stored field list, keeping the ids this version knows, once each, in order.

    A saved empty list is a choice (show nothing extra); a list naming only
    fields this version does not know is not, so it reads as unsaved and the
    defaults apply rather than an empty layout the reader never chose.
    """

    if not isinstance(value, list):
        return None
    entries = cast("list[object]", value)
    known: list[LibraryFieldId] = []
    for entry in entries:
        for field in LIBRARY_FIELD_IDS:
            if entry == field and field not in known:
                known.append(field)
    return None if entries and not known else tuple(known)


def _poster_size(value: object) -> PosterSize | None:
    for size in POSTER_SIZES:
        if value == size:
            return size
    return None


def _remembered(annotation: object, value: object) -> object:
    """A stored value of one remembered field's type, or None when it is not one."""

    if get_origin(annotation) in (Union, types.UnionType):
        choices = [arg for arg in get_args(annotation) if arg is not type(None)]
        return _remembered(choices[0], value) if len(choices) == 1 else None
    if get_origin(annotation) is Literal:
        # By type as well as value: JSON's 10.0 or true is not the choice 10 or 1.
        known = any(type(value) is type(arg) and value == arg for arg in get_args(annotation))
        return value if known else None
    if annotation is bool:
        return value if isinstance(value, bool) else None
    if annotation is str:
        return value if isinstance(value, str) and _HOST_WORD.match(value) else None
    return None


def _page_view[View: DataclassInstance](kind: type[View], stored: object) -> View:
    """One page's remembered values, each read alone so one bad value costs only itself."""

    hints = get_type_hints(kind)
    return kind(
        **{one.name: _remembered(hints[one.name], _field(stored, one.name)) for one in fields(kind)}
    )


def _add_view(stored: object) -> AddPageView:
    kinds = _field(stored, "kinds")
    if not isinstance(kinds, dict):
        return AddPageView()
    return AddPageView(
        {
            kind: replace(
                _page_view(AddChoices, choices),
                root_folder=_choice(_field(choices, "root_folder")),
                profile=_choice(_field(choices, "profile")),
            )
            for kind, choices in islice(
                (
                    (kind, choices)
                    for kind, choices in cast("dict[str, object]", kinds).items()
                    if _HOST_WORD.match(kind)
                ),
                MAX_ADD_KINDS,
            )
        }
    )


def _choice(value: object) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= MAX_CHOICE_LENGTH else None


def _requests_view(stored: object) -> RequestsPageView:
    raw = _field(stored, "kinds")
    if not isinstance(raw, list):
        return RequestsPageView()
    seen: list[HostWord] = []
    for entry in cast("list[object]", raw):
        if isinstance(entry, str) and _HOST_WORD.match(entry) and entry not in seen:
            seen.append(entry)
            if len(seen) == MAX_REQUEST_KINDS:
                break
    return RequestsPageView(kinds=tuple(seen) if seen else None)


def _pages(stored: object) -> PageViews:
    return PageViews(
        library=_page_view(LibraryPageView, _field(stored, "library")),
        calendar=_page_view(CalendarPageView, _field(stored, "calendar")),
        queue=_page_view(QueuePageView, _field(stored, "queue")),
        history=_page_view(HistoryPageView, _field(stored, "history")),
        blocklist=_page_view(BlocklistPageView, _field(stored, "blocklist")),
        wanted=_page_view(WantedPageView, _field(stored, "wanted")),
        cleanup=_page_view(CleanupPageView, _field(stored, "cleanup")),
        add=_add_view(_field(stored, "add")),
        requests=_requests_view(_field(stored, "requests")),
    )


def _field(document: object, key: str) -> object:
    """One key of a JSON object; None when ``document`` is not an object."""

    return cast("dict[str, object]", document).get(key) if isinstance(document, dict) else None


def _library_view_options(stored: object) -> LibraryViewOptions:
    poster = _field(stored, "poster")
    return LibraryViewOptions(
        table_columns=_field_ids(_field(_field(stored, "table"), "columns")),
        list_facts=_field_ids(_field(_field(stored, "list"), "facts")),
        poster_facts=_field_ids(_field(poster, "facts")),
        poster_size=_poster_size(_field(poster, "size")),
    )


def _library_views_by_kind(stored: object) -> dict[HostWord, LibraryViewOptions]:
    if not isinstance(stored, dict):
        return {}
    return {
        kind: _library_view_options(views)
        for kind, views in islice(
            (
                (kind, views)
                for kind, views in cast("dict[str, object]", stored).items()
                if _HOST_WORD.match(kind) and isinstance(views, dict)
            ),
            MAX_ADD_KINDS,
        )
    }


def _upgrade_document(raw: object) -> dict[str, object] | None:
    """Upgrade a stored preferences JSON object to ``PREFERENCES_VERSION``.

    Returns ``None`` when ``raw`` is not an object of a known version, so
    callers fall back to built-in defaults without blocking sign-in.
    """

    if not isinstance(raw, dict):
        return None
    document = cast("dict[str, object]", raw)
    version = document.get("version")
    if type(version) is not int:
        return None
    if version == PREFERENCES_VERSION:
        return document
    if version != 1:
        return None
    upgraded = dict(document)
    upgraded["version"] = PREFERENCES_VERSION
    raw_shell = upgraded.get("shell")
    if isinstance(raw_shell, dict):
        shell = dict(cast("dict[str, object]", raw_shell))
        if shell.get("start_page") == "requests":
            shell["start_page"] = "discover"
        upgraded["shell"] = shell
    return upgraded


def _parsed(text: str | None) -> InterfacePreferences:
    if text is None:
        return InterfacePreferences()
    try:
        raw: object = json.loads(text)
    except ValueError:
        return InterfacePreferences()
    document = _upgrade_document(raw)
    if document is None:
        return InterfacePreferences()
    library = _field(document, "library")
    return InterfacePreferences(
        library_layout=_layout(_field(library, "default_layout")),
        library_views=_library_view_options(_field(library, "views")),
        library_views_by_kind=_library_views_by_kind(_field(library, "views_by_kind")),
        muted_notices=_muted(_field(_field(document, "notices"), "muted")),
        pages=_pages(_field(document, "pages")),
        start_page=cast(
            "StartPage | None",
            _remembered(StartPage | None, _field(_field(document, "shell"), "start_page")),
        ),
        display=_page_view(DisplayPreferences, _field(document, "display")),
    )


class InterfacePreferenceService:
    """Reads and replaces the signed-in account's own preferences document."""

    def __init__(
        self,
        store: PreferencePersistence,
        writes: WriteCoordinator,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._store = store
        self._writes = writes
        self._clock = clock

    def get(self, user_id: int) -> InterfacePreferences:
        return _parsed(self._store.get(user_id))

    def patch(
        self,
        user_id: int,
        patch: Mapping[str, object],
        validate: Callable[[object], InterfacePreferences],
    ) -> InterfacePreferences:
        """Merge ``patch`` into the saved document and save the validated result.

        ``validate`` reads the merged document strictly (unknown keys refused)
        and raises when it is not one this version accepts; nothing is saved
        then. Read, merge and write run in one critical section, so two patches
        to different keys both survive. Raises LookupError when the account no
        longer exists.
        """

        def write() -> InterfacePreferences:
            merged = merge_patch(_document(self.get(user_id)), dict(patch))
            preferences = validate(merged)
            text = json.dumps(_document(preferences), separators=(",", ":"), sort_keys=True)
            self._store.set(user_id, text, self._clock())
            return preferences

        return self._writes.run(write)
