"""Sign-in sessions, a user's own settings and user administration."""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Sequence
from typing import Literal, cast

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
)
from starlette.responses import Response

from solarr.accounts.external import ExternalUsernameConflictError
from solarr.accounts.preferences import (
    MUTABLE_NOTICES,
    PREFERENCES_VERSION,
    AddChoices,
    AddPageView,
    BlocklistPageView,
    CalendarPageView,
    CleanupPageView,
    DisplayPreferences,
    HistoryPageView,
    InterfacePreferences,
    LibraryFieldId,
    LibraryLayout,
    LibraryPageView,
    LibraryViewOptions,
    MutableNotice,
    PageViews,
    QueuePageView,
    RequestsPageView,
    WantedPageView,
)
from solarr.accounts.service import (
    SESSION_IDLE_LIFETIME,
    AllowanceChoice,
    LastAdminError,
    LoginAttempt,
    LoginThrottle,
    Principal,
    Role,
    Unstated,
    setup_code_matches,
    username_key,
)
from solarr.api.accounts.models import (
    AddPageViewModel,
    BlocklistPageViewModel,
    CalendarPageViewModel,
    CleanupPageViewModel,
    DisplayPreferencesModel,
    ExternalSignInSettingsResponse,
    HistoryPageViewModel,
    ImportCandidateResponse,
    ImportSourceResponse,
    InterfacePreferencesResponse,
    LibraryPageViewModel,
    LibraryViewsByKind,
    LibraryViewsByKindPatch,
    LibraryViewsOptions,
    ListViewOptions,
    PageViewsModel,
    PosterViewOptions,
    QueuePageViewModel,
    QuickConnectPollResponse,
    QuickConnectStartResponse,
    RemovedUserResponse,
    RequestsPageViewModel,
    SessionResponse,
    ShellPreferencesModel,
    TableViewOptions,
    UserResponse,
    WantedPageViewModel,
)
from solarr.api.accounts.payloads import (
    preferences_payload,
    session_payload,
    user_payload,
    user_payloads,
)
from solarr.api.kernel import (
    SESSION_COOKIE,
    MaybeSignedIn,
    RuntimeDep,
    SignedIn,
    SignedInUser,
    UsersManage,
    UsersManageOrFirstRun,
    _check_origin,
    problem,
    session_path,
    set_session_cookie,
)
from solarr.plugins.media_servers import MediaServerUnreachable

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
    #: When set, verify credentials against this linked media server (ADR-0101).
    server_key: str | None = None


class ExternalSignInSettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_create: bool


class ImportUsersBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_key: str
    external_user_ids: list[str]
    role: Literal["requester", "viewer", "editor"] | None = None
    requests: list[RequestAllowanceBody] | None = None


class LinkUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_key: str
    external_user_id: str


class UnlinkUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str


class QuickConnectStartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_key: str


class QuickConnectPollBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_id: str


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
        requests=RequestsPageView(
            kinds=(
                None
                if (req_kinds := (pages.requests or RequestsPageViewModel()).kinds) is None
                else tuple(req_kinds)
            )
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


class LibraryPreferencesDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_layout: LibraryLayout | None = None
    views: LibraryViewsOptions | None = None
    views_by_kind: LibraryViewsByKind | None = None


class NoticePreferencesDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    muted: list[MutableNotice] = Field(default_factory=list[MutableNotice])


class InterfacePreferencesDocument(BaseModel):
    """A whole preferences document as this version accepts it (strict)."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[2]
    library: LibraryPreferencesDocument = Field(default_factory=LibraryPreferencesDocument)
    notices: NoticePreferencesDocument = Field(default_factory=NoticePreferencesDocument)
    pages: PageViewsModel | None = None
    shell: ShellPreferencesModel | None = None
    display: DisplayPreferencesModel | None = None


class LibraryPreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_layout: LibraryLayout | None = None
    views: LibraryViewsOptions | None = None
    views_by_kind: LibraryViewsByKindPatch | None = None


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

    version: Literal[2] | None = None
    library: LibraryPreferencesPatch | None = None
    notices: NoticePreferencesPatch | None = None
    pages: PageViewsModel | None = None
    shell: ShellPreferencesModel | None = None
    display: DisplayPreferencesModel | None = None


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
    #: For a requester only; media types listed here are stored as per-user overrides.
    requests: list[RequestAllowanceBody] | None = None
    #: Media types whose per-user override rows should be deleted to restore host defaults.
    reset_request_kinds: list[str] | None = None
    #: Delete every stored per-user override row (including disabled kinds).
    reset_all_requests: bool = False


class BulkUserRequestsBody(BaseModel):
    """Atomically apply or reset request allowances for multiple requesters."""

    model_config = ConfigDict(extra="forbid")

    user_ids: list[int] = Field(min_length=1)
    requests: list[RequestAllowanceBody] | None = None
    reset_request_kinds: list[str] | None = None
    reset_all_requests: bool = False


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
    # Quick Connect initiations, per process, separate from password sign-in.
    qc_throttle = LoginThrottle()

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
        """Sign in with a username and password (local or linked media server)."""

        if body.username is None or body.password is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "username and password are required"
            )
        # The address is a hard pre-check, held while the password is
        # checked. The username only ever turns a failure into a 429: a
        # correct password always opens its account, so nobody can lock
        # someone else out by guessing at their name.
        attempt = reserve([address_key(request)])
        target_user_key = (
            user_key(body.username)
            if body.server_key is None
            else f"ext:{body.server_key}:{user_key(body.username)}"
        )
        try:
            if body.server_key is None:
                # One step: a password changed while this one was being checked opens
                # no session.
                signed_in = host.accounts.sign_in(body.username, body.password)
            else:
                signed_in = host.accounts.sign_in_external(
                    body.server_key, body.username, body.password
                )
        except MediaServerUnreachable as error:
            throttle.release(attempt)
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                {"code": "auth_server_unreachable", "message": str(error)},
            ) from None
        except ExternalUsernameConflictError as error:
            throttle.release(attempt)
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {"code": "username_taken", "message": str(error)},
            ) from None
        if signed_in is None:
            wait = throttle.fail([target_user_key])
            if wait is not None:
                raise throttled(wait)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid username or password")
        throttle.release(attempt)
        throttle.clear(target_user_key)
        _account, token = signed_in
        previous = request.cookies.get(SESSION_COOKIE)
        if previous:
            host.accounts.close_session(previous)
        set_session_cookie(request, response, token, lifetime=SESSION_IDLE_LIFETIME.total_seconds())
        return session_payload(host, host.accounts.principal(token))

    @router.post("/api/v1/session/quick-connect", operation_id="startQuickConnect")
    def start_quick_connect(
        body: QuickConnectStartBody, request: Request, host: RuntimeDep
    ) -> QuickConnectStartResponse:
        """Start a Quick Connect sign-in challenge on an eligible media server."""

        if "Origin" in request.headers:
            _check_origin(request)
        attempt = qc_throttle.reserve([address_key(request)])
        if isinstance(attempt, int):
            raise throttled(attempt)
        if not host.accounts.is_external_sign_in_allowed(body.server_key):
            qc_throttle.release(attempt)
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "this media server is not available for sign-in"
            )
        if not host.media_servers.supports_quick_connect(body.server_key):
            qc_throttle.release(attempt)
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "code": "quick_connect_disabled",
                    "message": "Quick Connect is not supported by this server.",
                },
            )
        try:
            if not host.media_servers.quick_connect_enabled(body.server_key):
                name = host.accounts.server_display_name(body.server_key) or body.server_key
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    {
                        "code": "quick_connect_disabled",
                        "message": f"Quick Connect is turned off on {name}.",
                    },
                )
            challenge = host.media_servers.start_quick_connect(body.server_key)
        except MediaServerUnreachable as error:
            qc_throttle.release(attempt)
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                {"code": "auth_server_unreachable", "message": str(error)},
            ) from None
        challenge_id, expires_in = host.quick_connect.create(body.server_key, challenge.secret)
        return QuickConnectStartResponse(
            challenge_id=challenge_id, code=challenge.code, expires_in=expires_in
        )

    @router.post("/api/v1/session/quick-connect/poll", operation_id="pollQuickConnect")
    def poll_quick_connect(
        body: QuickConnectPollBody, request: Request, response: Response, host: RuntimeDep
    ) -> QuickConnectPollResponse:
        """Poll a Quick Connect challenge and open a Solarr session once approved."""

        if "Origin" in request.headers:
            _check_origin(request)
        claimed = host.quick_connect.begin_poll(body.challenge_id)
        if claimed is None:
            raise HTTPException(
                status.HTTP_410_GONE,
                {
                    "code": "quick_connect_expired",
                    "message": "Quick Connect code expired. Start a new one.",
                },
            )
        if claimed == "busy":
            return QuickConnectPollResponse(status="pending")
        server_key, secret = claimed
        should_consume = False
        try:
            try:
                state = host.media_servers.check_quick_connect(server_key, secret)
            except MediaServerUnreachable as error:
                raise HTTPException(
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                    {"code": "auth_server_unreachable", "message": str(error)},
                ) from None
            if state == "expired":
                should_consume = True
                raise HTTPException(
                    status.HTTP_410_GONE,
                    {
                        "code": "quick_connect_expired",
                        "message": "Quick Connect code expired. Start a new one.",
                    },
                )
            if state == "pending":
                return QuickConnectPollResponse(status="pending")
            try:
                remote_user = host.media_servers.complete_quick_connect(server_key, secret)
            except MediaServerUnreachable as error:
                # Keep the challenge alive so the caller can retry after a transient outage.
                raise HTTPException(
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                    {"code": "auth_server_unreachable", "message": str(error)},
                ) from None
            should_consume = True
            if remote_user is None:
                raise HTTPException(
                    status.HTTP_401_UNAUTHORIZED, "Quick Connect sign-in was refused."
                )
            try:
                signed_in = host.accounts.complete_external_sign_in(server_key, remote_user)
            except ExternalUsernameConflictError as error:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    {"code": "username_taken", "message": str(error)},
                ) from None
            if signed_in is None:
                raise HTTPException(
                    status.HTTP_401_UNAUTHORIZED,
                    "this account is not allowed to sign in to Solarr",
                )
        finally:
            host.quick_connect.end_poll(body.challenge_id, consume=should_consume)
        _account, token = signed_in
        previous = request.cookies.get(SESSION_COOKIE)
        if previous:
            host.accounts.close_session(previous)
        set_session_cookie(request, response, token, lifetime=SESSION_IDLE_LIFETIME.total_seconds())
        return QuickConnectPollResponse(
            status="authenticated",
            session=session_payload(host, host.accounts.principal(token)),
        )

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

    def _library_view_options(views: LibraryViewsOptions | None) -> LibraryViewOptions:
        resolved = views or LibraryViewsOptions()
        table = resolved.table or TableViewOptions()
        rows = resolved.list or ListViewOptions()
        poster = resolved.poster or PosterViewOptions()
        return LibraryViewOptions(
            table_columns=_tupled(table.columns),
            list_facts=_tupled(rows.facts),
            poster_facts=_tupled(poster.facts),
            poster_size=poster.size,
        )

    def strict_preferences(document: object) -> InterfacePreferences:
        if isinstance(document, dict):
            # The version is the host's to state; a patch cannot remove it.
            document = {**cast("dict[str, object]", document), "version": PREFERENCES_VERSION}
        valid = InterfacePreferencesDocument.model_validate(document)
        return InterfacePreferences(
            library_layout=valid.library.default_layout,
            library_views=_library_view_options(valid.library.views),
            library_views_by_kind={
                kind: _library_view_options(kind_views)
                for kind, kind_views in (valid.library.views_by_kind or {}).items()
            },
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

    @router.get("/api/v1/users", operation_id="listUsers", dependencies=[UsersManage])
    def list_users(host: RuntimeDep) -> list[UserResponse]:
        return user_payloads(host, host.accounts.list())

    @router.post(
        "/api/v1/users/bulk-requests",
        operation_id="bulkUpdateUserRequests",
        dependencies=[UsersManage],
    )
    def bulk_update_user_requests(
        body: BulkUserRequestsBody, host: RuntimeDep
    ) -> list[UserResponse]:
        """Atomically set or reset request allowances across multiple requesters."""

        try:
            accounts = host.accounts.bulk_update_requests(
                body.user_ids,
                requests=_allowances(body.requests),
                reset_request_kinds=body.reset_request_kinds,
                reset_all_requests=body.reset_all_requests,
            )
        except LookupError as error:
            raise problem(error) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return user_payloads(host, accounts)

    @router.get(
        "/api/v1/users/external-sign-in",
        operation_id="getExternalSignInSettings",
        dependencies=[UsersManage],
    )
    def get_external_sign_in_settings(host: RuntimeDep) -> ExternalSignInSettingsResponse:
        return ExternalSignInSettingsResponse(auto_create=host.accounts.auto_create_enabled())

    @router.put(
        "/api/v1/users/external-sign-in",
        operation_id="setExternalSignInSettings",
        dependencies=[UsersManage],
    )
    def set_external_sign_in_settings(
        body: ExternalSignInSettingsBody, host: RuntimeDep
    ) -> ExternalSignInSettingsResponse:
        return ExternalSignInSettingsResponse(
            auto_create=host.accounts.set_auto_create(body.auto_create)
        )

    @router.get(
        "/api/v1/users/import-sources",
        operation_id="listUserImportSources",
        dependencies=[UsersManage],
    )
    def list_user_import_sources(host: RuntimeDep) -> list[ImportSourceResponse]:
        return [
            ImportSourceResponse(
                key=source.key,
                name=source.name,
                plugin_id=source.plugin_id,
                plugin_display_name=source.plugin_display_name,
                enabled=source.enabled,
                status=source.status,
            )
            for source in host.accounts.import_sources()
        ]

    @router.get(
        "/api/v1/users/import-candidates",
        operation_id="listUserImportCandidates",
        dependencies=[UsersManage],
    )
    def list_user_import_candidates(
        host: RuntimeDep, server_key: str = Query(..., min_length=1)
    ) -> list[ImportCandidateResponse]:
        try:
            candidates = host.accounts.import_candidates(server_key)
        except MediaServerUnreachable as error:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                {"code": "auth_server_unreachable", "message": str(error)},
            ) from None
        except LookupError as error:
            raise problem(error) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return [
            ImportCandidateResponse(
                id=candidate.id,
                username=candidate.username,
                disabled=candidate.disabled,
                status=candidate.status,
                linked_user_id=candidate.linked_user_id,
                linked_username=candidate.linked_username,
            )
            for candidate in candidates
        ]

    @router.post(
        "/api/v1/users/import",
        operation_id="importUsers",
        status_code=status.HTTP_201_CREATED,
        dependencies=[UsersManage],
    )
    def import_users(body: ImportUsersBody, host: RuntimeDep) -> list[UserResponse]:
        try:
            accounts = host.accounts.import_external(
                body.server_key,
                body.external_user_ids,
                role=body.role,
                requests=_allowances(body.requests),
            )
        except MediaServerUnreachable as error:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                {"code": "auth_server_unreachable", "message": str(error)},
            ) from None
        except FileExistsError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except LookupError as error:
            raise problem(error) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return user_payloads(host, accounts)

    @router.post(
        "/api/v1/users/{user_id}/link",
        operation_id="linkUser",
        dependencies=[UsersManage],
    )
    def link_user(user_id: int, body: LinkUserBody, host: RuntimeDep) -> UserResponse:
        try:
            account = host.accounts.link_external(user_id, body.server_key, body.external_user_id)
        except MediaServerUnreachable as error:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                {"code": "auth_server_unreachable", "message": str(error)},
            ) from None
        except FileExistsError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except LookupError as error:
            raise problem(error) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return user_payload(host, account)

    @router.post(
        "/api/v1/users/{user_id}/unlink",
        operation_id="unlinkUser",
        dependencies=[UsersManage],
    )
    def unlink_user(user_id: int, body: UnlinkUserBody, host: RuntimeDep) -> UserResponse:
        try:
            account = host.accounts.unlink_external(user_id, body.password)
        except LookupError as error:
            raise problem(error) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return user_payload(host, account)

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
                reset_request_kinds=body.reset_request_kinds,
                reset_all_requests=body.reset_all_requests,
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
