"""Native API models for sessions, preferences, and users."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

from solarr.accounts.external import ImportCandidateStatus
from solarr.accounts.preferences import (
    HOST_WORD_PATTERN,
    MAX_ADD_KINDS,
    MAX_CHOICE_LENGTH,
    MAX_REQUEST_KINDS,
    AgendaDays,
    CalendarView,
    CleanupPresetChoice,
    CleanupSort,
    CleanupStatusChoice,
    DateStyle,
    HourCycle,
    LibraryFieldId,
    LibraryLayout,
    LongDateStyle,
    MutableNotice,
    PageSize,
    PosterSize,
    SortDirection,
    StartPage,
    Weekday,
)
from solarr.accounts.service import (
    Permission,
    Role,
)


class ExternalSignInOptionResponse(BaseModel):
    server_key: str
    name: str
    plugin_display_name: str
    supports_quick_connect: bool


class SessionUserResponse(BaseModel):
    id: int
    username: str
    role: Role
    auth_source: Literal["local", "external"] = "local"
    auth_server_name: str | None = None


class TableViewResponse(BaseModel):
    #: The shown columns after the title, in order; null is the built-in set.
    columns: list[LibraryFieldId] | None


class ListViewResponse(BaseModel):
    #: The facts under each title, in order; null is the built-in set.
    facts: list[LibraryFieldId] | None


class PosterViewResponse(BaseModel):
    facts: list[LibraryFieldId] | None
    size: PosterSize | None


class LibraryViewsResponse(BaseModel):
    """Each Library layout's view options."""

    table: TableViewResponse
    list: ListViewResponse
    poster: PosterViewResponse


class LibraryPreferencesResponse(BaseModel):
    default_layout: LibraryLayout | None
    views: LibraryViewsResponse
    #: Per-media-kind overrides; omitted keys inherit from ``views``.
    views_by_kind: dict[str, LibraryViewsResponse] = Field(
        default_factory=dict[str, LibraryViewsResponse]
    )


def _distinct_fields(value: list[LibraryFieldId] | None) -> list[LibraryFieldId] | None:
    if value is not None and len(set(value)) != len(value):
        raise ValueError("a field may be listed once")
    return value


#: A saved field list: catalog ids other than the title, each at most once.
FieldList = Annotated[list[LibraryFieldId] | None, AfterValidator(_distinct_fields)]


class TableViewOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: FieldList = None


class ListViewOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facts: FieldList = None


class PosterViewOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facts: FieldList = None
    size: PosterSize | None = None


class LibraryViewsOptions(BaseModel):
    """Strict view options, as a whole document or as a merge patch of one."""

    model_config = ConfigDict(extra="forbid")

    table: TableViewOptions | None = None
    list: ListViewOptions | None = None
    poster: PosterViewOptions | None = None


#: A media kind, acquisition state or history event, as a page remembers it.
HostWord = Annotated[str, StringConstraints(pattern=HOST_WORD_PATTERN)]


AddChoice = Annotated[str, StringConstraints(min_length=1, max_length=MAX_CHOICE_LENGTH)]


def _not_a_flag(value: object) -> object:
    # JSON's true equals 1, which a numeric Literal would otherwise take as Monday.
    if isinstance(value, bool):
        raise ValueError("a day of the week is a number, not true or false")  # noqa: TRY004 - pydantic answers ValueError as a 422; TypeError would be a 500
    return value


FirstWeekday = Annotated[Weekday, BeforeValidator(_not_a_flag)]


# Each page's remembered arrangement and filters (ADR-0068). One model per page
# serves as the answer, the whole document and a merge patch: every key is
# optional and null is "not remembered".


class LibraryPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sort: LibraryFieldId | None = None
    descending: bool | None = None
    kind: HostWord | None = None
    monitored: bool | None = None
    missing_only: bool | None = None
    cutoff_unmet: bool | None = None


class CalendarPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view: CalendarView | None = None
    kind: HostWord | None = None
    monitored: bool | None = None
    days: AgendaDays | None = None


class QueuePageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: HostWord | None = None
    page_size: PageSize | None = None


class HistoryPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: HostWord | None = None
    page_size: PageSize | None = None


class BlocklistPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_size: PageSize | None = None


class WantedPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: HostWord | None = None
    missing_only: bool | None = None
    cutoff_unmet: bool | None = None
    page_size: PageSize | None = None


class CleanupPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: CleanupPresetChoice | None = None
    status: CleanupStatusChoice | None = None
    sort: CleanupSort | None = None
    direction: SortDirection | None = None
    page_size: PageSize | None = None


class AddChoicesModel(BaseModel):
    """What the last title of one media kind was added with."""

    model_config = ConfigDict(extra="forbid")

    root_folder: AddChoice | None = None
    profile: AddChoice | None = None
    monitor: HostWord | None = None
    minimum_availability: HostWord | None = None
    search: bool | None = None


def _host_word_keys[T](value: dict[str, T]) -> dict[str, T]:
    if any(re.match(HOST_WORD_PATTERN, kind) is None for kind in value):
        raise ValueError("a media kind is a lower-case word")
    return value


# Keys checked here rather than typed: a pattern on them makes the generated
# clients lose the values' type.
KindChoices = Annotated[
    dict[str, AddChoicesModel], Field(max_length=MAX_ADD_KINDS), AfterValidator(_host_word_keys)
]

LibraryViewsByKind = Annotated[
    dict[str, LibraryViewsOptions],
    Field(max_length=MAX_ADD_KINDS),
    AfterValidator(_host_word_keys),
]

LibraryViewsByKindPatch = Annotated[
    dict[str, LibraryViewsOptions | None],
    Field(max_length=MAX_ADD_KINDS),
    AfterValidator(_host_word_keys),
]


class AddPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: By media kind.
    kinds: KindChoices | None = None


def _distinct_kinds(value: list[HostWord]) -> list[HostWord]:
    if len(set(value)) != len(value):
        raise ValueError("a media kind may be listed once")
    return value


RequestKinds = Annotated[
    list[HostWord],
    Field(min_length=1, max_length=MAX_REQUEST_KINDS),
    AfterValidator(_distinct_kinds),
]


class RequestsPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Media kinds shown on Discover; null is every allowed kind.
    kinds: RequestKinds | None = None


class PageViewsModel(BaseModel):
    """What each page reopens with (ADR-0068)."""

    model_config = ConfigDict(extra="forbid")

    library: LibraryPageViewModel | None = None
    calendar: CalendarPageViewModel | None = None
    queue: QueuePageViewModel | None = None
    history: HistoryPageViewModel | None = None
    blocklist: BlocklistPageViewModel | None = None
    wanted: WantedPageViewModel | None = None
    cleanup: CleanupPageViewModel | None = None
    add: AddPageViewModel | None = None
    requests: RequestsPageViewModel | None = None


class ShellPreferencesModel(BaseModel):
    """Choices about the application frame rather than one page."""

    model_config = ConfigDict(extra="forbid")

    start_page: StartPage | None = None


class DisplayPreferencesModel(BaseModel):
    """How dates and weeks are drawn everywhere."""

    model_config = ConfigDict(extra="forbid")

    first_day_of_week: FirstWeekday | None = None
    date_style: DateStyle | None = None
    long_date_style: LongDateStyle | None = None
    hour_cycle: HourCycle | None = None
    relative_dates: bool | None = None


class NoticePreferencesResponse(BaseModel):
    """Routine activity notices the reader silenced; failures always show."""

    muted: list[MutableNotice]


class InterfacePreferencesResponse(BaseModel):
    """The signed-in account's interface preferences document (ADR-0062).

    A null value is "not chosen": the client uses its built-in default.
    """

    version: Literal[2]
    library: LibraryPreferencesResponse
    notices: NoticePreferencesResponse
    pages: PageViewsModel
    shell: ShellPreferencesModel
    display: DisplayPreferencesModel


class SessionResponse(BaseModel):
    """Who this caller is to the host; answered to signed-out callers too.

    ``setup_required`` is true while the host has no account, which is what
    sends every page to creating the first administrator (ADR-0066).
    ``preferences`` is the signed-in account's own document, answered with the
    session so the first page drawn already knows the reader's defaults; null
    for any principal that is not an account.
    """

    authenticated: bool
    setup_required: bool
    #: Whether the five local setup prerequisites are satisfied (metadata
    #: provider, root folder, quality profile per enabled quality domain,
    #: indexer, download client). False when unauthenticated or lacking
    #: ``library.read``; strictly separate from ``setup_required``.
    setup_complete: bool
    principal: Literal["user", "api_key"] | None
    user: SessionUserResponse | None
    permissions: list[Permission]
    preferences: InterfacePreferencesResponse | None
    #: For ``requests.view``: requests are switched on for this host, so the
    #: Requests section is offered in navigation. False for everybody else.
    shows_requests: bool
    #: Whether requests are switched on for this host; false when signed out.
    requests_enabled: bool
    #: Enabled auth-capable media servers offered on the sign-in page (signed out, post-setup).
    external_sign_in: list[ExternalSignInOptionResponse] = Field(default_factory=list)


class RequestAllowanceResponse(BaseModel):
    kind: str
    allowed: bool
    weekly_limit: int | None
    #: True when this media type inherits the host-wide default allowance (ADR-0102).
    inherited: bool = False


class UserResponse(BaseModel):
    id: int
    username: str
    role: Role
    created_at: datetime
    updated_at: datetime
    #: Effective allowances for enabled media types: a requester's (inheriting
    #: host defaults for any kind without a per-user override), or a former
    #: requester's kept custom overrides (not currently in use). Null for a
    #: non-requester with no stored custom overrides.
    requests: list[RequestAllowanceResponse] | None
    #: True for a requester with zero stored override rows across all kinds
    #: (disabled included), False when any stored override exists (requester or
    #: former requester), and None for a non-requester with no overrides.
    uses_default_requests: bool | None = None
    auth_source: Literal["local", "external"] = "local"
    auth_server_key: str | None = None
    auth_server_name: str | None = None
    auth_server_available: bool | None = None
    external_user_id: str | None = None


class ExternalSignInSettingsResponse(BaseModel):
    auto_create: bool


class ImportSourceResponse(BaseModel):
    key: str
    name: str
    plugin_id: str
    plugin_display_name: str
    enabled: bool
    status: str


class ImportCandidateResponse(BaseModel):
    id: str
    username: str
    disabled: bool
    status: ImportCandidateStatus
    linked_user_id: int | None = None
    linked_username: str | None = None


class QuickConnectStartResponse(BaseModel):
    challenge_id: str
    code: str
    expires_in: int


class QuickConnectPollResponse(BaseModel):
    status: Literal["pending", "authenticated"]
    session: SessionResponse | None = None


class RemovedUserResponse(BaseModel):
    id: int
    removed: bool
