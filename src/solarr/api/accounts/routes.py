"""Sign-in sessions, a user's own settings and user administration."""

from __future__ import annotations

import ipaddress
import logging
import re
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import datetime
from typing import Annotated, Literal, cast

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)
from starlette.responses import Response

from solarr.accounts.preferences import (
    HOST_WORD_PATTERN,
    MAX_ADD_KINDS,
    MAX_CHOICE_LENGTH,
    MUTABLE_NOTICES,
    PREFERENCES_VERSION,
    AddChoices,
    AddPageView,
    AgendaDays,
    BlocklistPageView,
    CalendarPageView,
    CalendarView,
    CleanupPageView,
    CleanupPresetChoice,
    CleanupSort,
    CleanupStatusChoice,
    DateStyle,
    DisplayPreferences,
    HistoryPageView,
    HourCycle,
    InterfacePreferences,
    LibraryFieldId,
    LibraryLayout,
    LibraryPageView,
    LibraryViewOptions,
    LongDateStyle,
    MutableNotice,
    PageSize,
    PageViews,
    PosterSize,
    QueuePageView,
    SortDirection,
    StartPage,
    WantedPageView,
    Weekday,
)
from solarr.accounts.service import (
    SESSION_IDLE_LIFETIME,
    Account,
    AllowanceChoice,
    LastAdminError,
    LoginAttempt,
    LoginThrottle,
    Permission,
    Principal,
    Role,
    Unstated,
    setup_code_matches,
    username_key,
)
from solarr.api.kernel import (
    SESSION_COOKIE,
    MaybeSignedIn,
    Runtime,
    RuntimeDep,
    SignedIn,
    SignedInUser,
    UsersManage,
    UsersManageOrFirstRun,
    problem,
    session_path,
    set_session_cookie,
)

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.api")


class SessionBody(BaseModel):
    """Sign in with an account's username and password.

    Nothing else is accepted: the browser never signs in with the API key
    (ADR-0054), and a host with no account needs no sign-in to create its
    first administrator (ADR-0066).
    """

    model_config = ConfigDict(extra="forbid")

    username: str | None = None
    password: str | None = None


class SessionUserResponse(BaseModel):
    id: int
    username: str
    role: Role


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


def _host_word_keys(value: dict[str, AddChoicesModel]) -> dict[str, AddChoicesModel]:
    if any(re.match(HOST_WORD_PATTERN, kind) is None for kind in value):
        raise ValueError("a media kind is a lower-case word")
    return value


# Keys checked here rather than typed: a pattern on them makes the generated
# clients lose the values' type.
KindChoices = Annotated[
    dict[str, AddChoicesModel], Field(max_length=MAX_ADD_KINDS), AfterValidator(_host_word_keys)
]


class AddPageViewModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: By media kind.
    kinds: KindChoices | None = None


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


def _page_views(model: PageViewsModel | None) -> PageViews:
    pages = model or PageViewsModel()
    return PageViews(
        library=LibraryPageView(**(pages.library or LibraryPageViewModel()).model_dump()),
        calendar=CalendarPageView(**(pages.calendar or CalendarPageViewModel()).model_dump()),
        queue=QueuePageView(**(pages.queue or QueuePageViewModel()).model_dump()),
        history=HistoryPageView(**(pages.history or HistoryPageViewModel()).model_dump()),
        blocklist=BlocklistPageView(**(pages.blocklist or BlocklistPageViewModel()).model_dump()),
        wanted=WantedPageView(**(pages.wanted or WantedPageViewModel()).model_dump()),
        cleanup=CleanupPageView(**(pages.cleanup or CleanupPageViewModel()).model_dump()),
        add=AddPageView(
            {
                kind: AddChoices(**choices.model_dump())
                for kind, choices in ((pages.add or AddPageViewModel()).kinds or {}).items()
            }
        ),
    )


def _display(model: DisplayPreferencesModel) -> DisplayPreferences:
    return DisplayPreferences(
        first_day_of_week=model.first_day_of_week,
        date_style=model.date_style,
        long_date_style=model.long_date_style,
        hour_cycle=model.hour_cycle,
        relative_dates=model.relative_dates,
    )


def _page_views_payload(pages: PageViews) -> PageViewsModel:
    return PageViewsModel(
        library=LibraryPageViewModel.model_validate(asdict(pages.library)),
        calendar=CalendarPageViewModel.model_validate(asdict(pages.calendar)),
        queue=QueuePageViewModel.model_validate(asdict(pages.queue)),
        history=HistoryPageViewModel.model_validate(asdict(pages.history)),
        blocklist=BlocklistPageViewModel.model_validate(asdict(pages.blocklist)),
        wanted=WantedPageViewModel.model_validate(asdict(pages.wanted)),
        cleanup=CleanupPageViewModel.model_validate(asdict(pages.cleanup)),
        add=AddPageViewModel.model_validate(asdict(pages.add)),
    )


class NoticePreferencesResponse(BaseModel):
    """Routine activity notices the reader silenced; failures always show."""

    muted: list[MutableNotice]


class InterfacePreferencesResponse(BaseModel):
    """The signed-in account's interface preferences document (ADR-0062).

    A null value is "not chosen": the client uses its built-in default.
    """

    version: Literal[1]
    library: LibraryPreferencesResponse
    notices: NoticePreferencesResponse
    pages: PageViewsModel
    shell: ShellPreferencesModel
    display: DisplayPreferencesModel


class LibraryPreferencesDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_layout: LibraryLayout | None = None
    views: LibraryViewsOptions | None = None


class NoticePreferencesDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    muted: list[MutableNotice] = Field(default_factory=list[MutableNotice])


class InterfacePreferencesDocument(BaseModel):
    """A whole preferences document as this version accepts it (strict)."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    library: LibraryPreferencesDocument = Field(default_factory=LibraryPreferencesDocument)
    notices: NoticePreferencesDocument = Field(default_factory=NoticePreferencesDocument)
    pages: PageViewsModel | None = None
    shell: ShellPreferencesModel | None = None
    display: DisplayPreferencesModel | None = None


class LibraryPreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_layout: LibraryLayout | None = None
    views: LibraryViewsOptions | None = None


class NoticePreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: The whole muted set: a list is replaced, never merged (RFC 7386).
    muted: list[MutableNotice] | None = None


class InterfacePreferencesPatch(BaseModel):
    """A JSON merge patch (RFC 7386) of the document (ADR-0062).

    An omitted key keeps its saved value; ``null`` clears it back to the
    default. Unknown keys are refused, and the merged document is validated
    as a whole before anything is saved.
    """

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] | None = None
    library: LibraryPreferencesPatch | None = None
    notices: NoticePreferencesPatch | None = None
    pages: PageViewsModel | None = None
    shell: ShellPreferencesModel | None = None
    display: DisplayPreferencesModel | None = None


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
    principal: Literal["user", "api_key"] | None
    user: SessionUserResponse | None
    permissions: list[Permission]
    preferences: InterfacePreferencesResponse | None
    #: For ``requests.view``: an account is a requester or a request exists, so
    #: there is a list of requests to offer. False for everybody else.
    shows_requests: bool
    #: Whether requests are switched on for this host; false when signed out.
    requests_enabled: bool


class PasswordChangeBody(BaseModel):
    current_password: str
    new_password: str


class RequestAllowanceBody(BaseModel):
    """Whether a requester may ask for one media type, and how many in seven days."""

    kind: str
    allowed: bool
    #: Null is no limit. Left out, the stored limit stays, or else the media
    #: type's default. No default in the schema: a client must not fill in null.
    weekly_limit: int | None = Field(default_factory=lambda: None)


class RequestAllowanceResponse(BaseModel):
    kind: str
    allowed: bool
    weekly_limit: int | None


class UserBody(BaseModel):
    """``setup_code`` is the one-time code from the log that a caller without
    a credential needs to create the first administrator (ADR-0066)."""

    username: str
    password: str
    role: Role
    setup_code: str | None = None
    #: For a requester only; a media type left out gets its default.
    requests: list[RequestAllowanceBody] | None = None


class UserUpdateBody(BaseModel):
    """An omitted field keeps its value."""

    role: Role | None = None
    password: str | None = None
    #: For a requester only; a media type left out keeps its allowance.
    requests: list[RequestAllowanceBody] | None = None


class UserResponse(BaseModel):
    id: int
    username: str
    role: Role
    created_at: datetime
    updated_at: datetime
    #: The allowances for the media types that are on: a requester's, or what a
    #: former requester kept, which is not in use. Null if it never was one.
    requests: list[RequestAllowanceResponse] | None


class RemovedUserResponse(BaseModel):
    id: int
    removed: bool


def _listed(value: tuple[LibraryFieldId, ...] | None) -> list[LibraryFieldId] | None:
    return None if value is None else list(value)


def _tupled(value: list[LibraryFieldId] | None) -> tuple[LibraryFieldId, ...] | None:
    return None if value is None else tuple(value)


def _allowances(
    bodies: list[RequestAllowanceBody] | None,
) -> list[AllowanceChoice] | None:
    if bodies is None:
        return None
    return [
        AllowanceChoice(
            body.kind,
            body.allowed,
            body.weekly_limit if "weekly_limit" in body.model_fields_set else Unstated.LIMIT,
        )
        for body in bodies
    ]


def _forwarded_hosts(header: str) -> set[str]:
    return {entry.strip() for entry in header.split(",")}


def _client_network(address: str) -> str:
    """The unit one client controls: an IPv6 /64 is routinely one host's or one home's."""

    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is None:
        return str(ipaddress.IPv6Network((parsed, 64), strict=False))
    return address


def build_router() -> APIRouter:
    router = APIRouter()

    # Failed sign-ins, per process (ADR-0054 Brute force).
    throttle = LoginThrottle()

    def session_payload(host: Runtime, principal: Principal | None) -> SessionResponse:
        account = None if principal is None else principal.account
        requests_on = host.request_switch.enabled()
        return SessionResponse(
            authenticated=principal is not None,
            setup_required=host.accounts.setup_required(),
            principal=None if principal is None else principal.kind,
            user=(
                None
                if account is None
                else SessionUserResponse(
                    id=account.id, username=account.username, role=account.role
                )
            ),
            permissions=[] if principal is None else sorted(principal.permissions),
            preferences=(
                None
                if principal is None or account is None
                else preferences_payload(host.preferences.get(account.id), principal)
            ),
            shows_requests=(
                requests_on
                and principal is not None
                and principal.allows("requests.view")
                and host.requests.anything_to_show()
            ),
            requests_enabled=principal is not None and requests_on,
        )

    def preferences_payload(
        preferences: InterfacePreferences, principal: Principal
    ) -> InterfacePreferencesResponse:
        views = preferences.library_views
        pages = preferences.pages
        # Add choices name folders and profiles. They stay saved, and are
        # answered again once the account may read the library.
        if not principal.allows("library.read"):
            pages = replace(pages, add=AddPageView())
        return InterfacePreferencesResponse(
            version=PREFERENCES_VERSION,
            library=LibraryPreferencesResponse(
                default_layout=preferences.library_layout,
                views=LibraryViewsResponse(
                    table=TableViewResponse(columns=_listed(views.table_columns)),
                    list=ListViewResponse(facts=_listed(views.list_facts)),
                    poster=PosterViewResponse(
                        facts=_listed(views.poster_facts), size=views.poster_size
                    ),
                ),
            ),
            notices=NoticePreferencesResponse(muted=list(preferences.muted_notices)),
            pages=_page_views_payload(pages),
            shell=ShellPreferencesModel(start_page=preferences.start_page),
            display=DisplayPreferencesModel.model_validate(asdict(preferences.display)),
        )

    proxy_warned = False

    def address_key(request: Request) -> str:
        nonlocal proxy_warned
        address = "" if request.client is None else request.client.host
        forwarded = request.headers.get("x-forwarded-for")
        # Trusted, the proxy's header named the client; untrusted, the proxy's
        # own address stands for every client, so one person's failures
        # throttle everyone's sign-in.
        if forwarded and not proxy_warned and address not in _forwarded_hosts(forwarded):
            proxy_warned = True
            logger.warning(
                "sign-in throttling sees %s for every client behind an untrusted proxy; "
                "trust it with --forwarded-allow-ips",
                address,
            )
        return f"address:{_client_network(address)}"

    def user_key(username: str) -> str:
        # The account lookup's own key, so every spelling that opens an account
        # shares its bucket; names no account can have share one bucket.
        key = username_key(username)
        return "user:" if key is None else f"user:{key}"

    def throttled(wait: int) -> HTTPException:
        return HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many failed sign-in attempts; try again later",
            headers={"Retry-After": str(wait)},
        )

    def reserve(keys: Sequence[str]) -> LoginAttempt:
        attempt = throttle.reserve(keys)
        if isinstance(attempt, int):
            raise throttled(attempt)
        return attempt

    def check_setup_code(request: Request, given: str | None) -> None:
        """Refuse a first-run create without this start's setup code.

        Wrong codes count against the caller's address in the sign-in
        throttle, so the code cannot be guessed (ADR-0066).
        """

        attempt = reserve([address_key(request)])
        issued: str | None = request.app.state.setup_code
        if issued is None:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "no setup code is in force; restart Solarr to have it log a new one",
            )
        if given is None or not setup_code_matches(issued, given):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "the setup code is missing or wrong; copy it from Solarr's log",
            )
        throttle.release(attempt)

    @router.post("/api/v1/session", operation_id="createSession")
    def create_session(
        body: SessionBody, request: Request, response: Response, host: RuntimeDep
    ) -> SessionResponse:
        """Sign in with a username and password."""

        if body.username is None or body.password is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "username and password are required"
            )
        # The address is a hard pre-check, held while the password is
        # checked. The username only ever turns a failure into a 429: a
        # correct password always opens its account, so nobody can lock
        # someone else out by guessing at their name.
        attempt = reserve([address_key(request)])
        # One step: a password changed while this one was being checked opens
        # no session.
        signed_in = host.accounts.sign_in(body.username, body.password)
        if signed_in is None:
            wait = throttle.fail([user_key(body.username)])
            if wait is not None:
                raise throttled(wait)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid username or password")
        throttle.release(attempt)
        throttle.clear(user_key(body.username))
        _account, token = signed_in
        previous = request.cookies.get(SESSION_COOKIE)
        if previous:
            host.accounts.close_session(previous)
        set_session_cookie(request, response, token, lifetime=SESSION_IDLE_LIFETIME.total_seconds())
        return session_payload(host, host.accounts.principal(token))

    @router.get("/api/v1/session", operation_id="getSession")
    def get_session(
        request: Request, response: Response, host: RuntimeDep, principal: MaybeSignedIn
    ) -> SessionResponse:
        """Who the caller is; a signed-out caller is answered, not refused."""

        if principal is None and SESSION_COOKIE in request.cookies:
            # A cookie naming no live session (expired, revoked, or one from a
            # version whose cookie held the API key) is dropped.
            response.delete_cookie(SESSION_COOKIE, path=session_path(request))
        return session_payload(host, principal)

    @router.delete("/api/v1/session", operation_id="deleteSession")
    def delete_session(
        request: Request, response: Response, host: RuntimeDep, principal: SignedIn
    ) -> SessionResponse:
        if principal.token is not None:
            host.accounts.close_session(principal.token)
        response.delete_cookie(SESSION_COOKIE, path=session_path(request))
        return session_payload(host, None)

    @router.put("/api/v1/session/password", operation_id="changeOwnPassword")
    def change_own_password(
        body: PasswordChangeBody, host: RuntimeDep, principal: SignedInUser
    ) -> SessionResponse:
        """Change the signed-in account's password; its other sessions end."""

        account = principal.account
        if account is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "this requires a signed-in account")
        # Its own bucket per account: only that account's sessions can fill
        # it, so failed sign-ins by others never block a password change.
        attempt = reserve([f"password-change:{account.id}"])
        try:
            host.accounts.change_own_password(
                account.id, body.current_password, body.new_password, keeping=principal.token
            )
        except PermissionError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        except LookupError as error:
            throttle.release(attempt)
            raise problem(error) from None
        except ValueError as error:
            throttle.release(attempt)
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        throttle.release(attempt)
        return session_payload(host, principal)

    # The current account's own preferences (ADR-0062). No route names an
    # account: the signed-in principal is the only one a caller can reach, so
    # every role may read and replace its own document and nobody else's.

    @router.get("/api/v1/session/preferences", operation_id="getOwnPreferences")
    def get_own_preferences(
        host: RuntimeDep, principal: SignedInUser
    ) -> InterfacePreferencesResponse:
        account = principal.account
        if account is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "this requires a signed-in account")
        return preferences_payload(host.preferences.get(account.id), principal)

    def strict_preferences(document: object) -> InterfacePreferences:
        if isinstance(document, dict):
            # The version is the host's to state; a patch cannot remove it.
            document = {**cast("dict[str, object]", document), "version": PREFERENCES_VERSION}
        valid = InterfacePreferencesDocument.model_validate(document)
        views = valid.library.views or LibraryViewsOptions()
        table = views.table or TableViewOptions()
        rows = views.list or ListViewOptions()
        poster = views.poster or PosterViewOptions()
        return InterfacePreferences(
            library_layout=valid.library.default_layout,
            library_views=LibraryViewOptions(
                table_columns=_tupled(table.columns),
                list_facts=_tupled(rows.facts),
                poster_facts=_tupled(poster.facts),
                poster_size=poster.size,
            ),
            # One entry per notice, in the host's order, however it was sent.
            muted_notices=tuple(
                notice for notice in MUTABLE_NOTICES if notice in valid.notices.muted
            ),
            pages=_page_views(valid.pages),
            start_page=(valid.shell or ShellPreferencesModel()).start_page,
            display=_display(valid.display or DisplayPreferencesModel()),
        )

    @router.patch("/api/v1/session/preferences", operation_id="updateOwnPreferences")
    def update_own_preferences(
        body: InterfacePreferencesPatch, host: RuntimeDep, principal: SignedInUser
    ) -> InterfacePreferencesResponse:
        """Merge a JSON merge patch into the signed-in account's preferences.

        The answer is the whole saved document.
        """

        account = principal.account
        if account is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "this requires a signed-in account")
        try:
            saved = host.preferences.patch(
                account.id, body.model_dump(exclude_unset=True), strict_preferences
            )
        except ValidationError as error:
            # The error quotes the saved document, which may hold folder and
            # profile choices made in a role that could read the library.
            detail = (
                str(error)
                if principal.allows("library.read")
                else "these preferences could not be saved"
            )
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from None
        except LookupError:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "this account no longer exists"
            ) from None
        return preferences_payload(saved, principal)

    def user_payload(host: Runtime, account: Account) -> UserResponse:
        allowances = host.accounts.kept_allowances(account)
        return UserResponse(
            id=account.id,
            username=account.username,
            role=account.role,
            created_at=account.created_at,
            updated_at=account.updated_at,
            requests=(
                None
                if allowances is None
                else [
                    RequestAllowanceResponse(
                        kind=entry.kind, allowed=entry.allowed, weekly_limit=entry.weekly_limit
                    )
                    for entry in allowances
                ]
            ),
        )

    @router.get("/api/v1/users", operation_id="listUsers", dependencies=[UsersManage])
    def list_users(host: RuntimeDep) -> list[UserResponse]:
        return [user_payload(host, account) for account in host.accounts.list()]

    @router.post("/api/v1/users", operation_id="createUser", status_code=status.HTTP_201_CREATED)
    def create_user(
        body: UserBody,
        request: Request,
        response: Response,
        host: RuntimeDep,
        principal: UsersManageOrFirstRun,
    ) -> UserResponse:
        """Add an account. While the host has none, a caller with the setup
        code from the log may add the first, an admin, and is signed in as it
        (ADR-0066)."""

        first_run = principal is None
        if first_run:
            check_setup_code(request, body.setup_code)
        try:
            account = host.accounts.create(
                body.username,
                body.password,
                body.role,
                first_only=first_run,
                requests=_allowances(body.requests),
            )
        except FileExistsError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except PermissionError as error:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        if first_run:
            # The code has done its one job; the route is closed from here on.
            request.app.state.setup_code = None
            # Whoever created the first administrator is signed in as it.
            set_session_cookie(
                request,
                response,
                host.accounts.open_session(account.id),
                lifetime=SESSION_IDLE_LIFETIME.total_seconds(),
            )
        return user_payload(host, account)

    def own_token(principal: Principal, user_id: int) -> str | None:
        account = principal.account
        return principal.token if account is not None and account.id == user_id else None

    @router.put("/api/v1/users/{user_id}", operation_id="updateUser")
    def update_user(
        user_id: int, body: UserUpdateBody, host: RuntimeDep, principal: UsersManage
    ) -> UserResponse:
        """Change a role and/or password; that account's other sessions end."""

        try:
            account = host.accounts.update(
                user_id,
                role=body.role,
                password=body.password,
                keeping=own_token(principal, user_id),
                requests=_allowances(body.requests),
            )
        except LastAdminError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except LookupError as error:
            raise problem(error) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return user_payload(host, account)

    @router.delete("/api/v1/users/{user_id}", operation_id="removeUser", dependencies=[UsersManage])
    def remove_user(user_id: int, host: RuntimeDep) -> RemovedUserResponse:
        try:
            host.accounts.remove(user_id)
        except LastAdminError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except LookupError as error:
            raise problem(error) from None
        return RemovedUserResponse(id=user_id, removed=True)

    return router
