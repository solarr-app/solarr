"""Native JSON payload projections for sessions, preferences, and users."""

from __future__ import annotations

from dataclasses import asdict, replace

from solarr.accounts.preferences import (
    PREFERENCES_VERSION,
    AddPageView,
    InterfacePreferences,
    LibraryFieldId,
    PageViews,
)
from solarr.accounts.service import Account, Principal
from solarr.api.accounts.models import (
    AddPageViewModel,
    BlocklistPageViewModel,
    CalendarPageViewModel,
    CleanupPageViewModel,
    DisplayPreferencesModel,
    HistoryPageViewModel,
    InterfacePreferencesResponse,
    LibraryPageViewModel,
    LibraryPreferencesResponse,
    LibraryViewsResponse,
    ListViewResponse,
    NoticePreferencesResponse,
    PageViewsModel,
    PosterViewResponse,
    QueuePageViewModel,
    RequestAllowanceResponse,
    RequestsPageViewModel,
    SessionResponse,
    SessionUserResponse,
    ShellPreferencesModel,
    TableViewResponse,
    UserResponse,
    WantedPageViewModel,
)
from solarr.api.kernel import Runtime


def _listed(value: tuple[LibraryFieldId, ...] | None) -> list[LibraryFieldId] | None:
    return None if value is None else list(value)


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
        requests=RequestsPageViewModel.model_validate(asdict(pages.requests)),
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
            else SessionUserResponse(id=account.id, username=account.username, role=account.role)
        ),
        permissions=[] if principal is None else sorted(principal.permissions),
        preferences=(
            None
            if principal is None or account is None
            else preferences_payload(host.preferences.get(account.id), principal)
        ),
        shows_requests=(
            requests_on and principal is not None and principal.allows("requests.view")
        ),
        requests_enabled=principal is not None and requests_on,
    )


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
