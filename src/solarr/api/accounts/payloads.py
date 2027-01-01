"""Native JSON payload projections for sessions, preferences, and users."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import asdict, replace

from solarr.accounts.preferences import (
    PREFERENCES_VERSION,
    AddPageView,
    InterfacePreferences,
    LibraryFieldId,
    LibraryViewOptions,
    PageViews,
)
from solarr.accounts.service import Account, Principal, RequestAllowance
from solarr.api.accounts.models import (
    AddPageViewModel,
    BlocklistPageViewModel,
    CalendarPageViewModel,
    CleanupPageViewModel,
    DisplayPreferencesModel,
    ExternalSignInOptionResponse,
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

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.api")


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


def _views_payload(views: LibraryViewOptions) -> LibraryViewsResponse:
    return LibraryViewsResponse(
        table=TableViewResponse(columns=_listed(views.table_columns)),
        list=ListViewResponse(facts=_listed(views.list_facts)),
        poster=PosterViewResponse(facts=_listed(views.poster_facts), size=views.poster_size),
    )


def preferences_payload(
    preferences: InterfacePreferences, principal: Principal
) -> InterfacePreferencesResponse:
    pages = preferences.pages
    # Add choices name folders and profiles. They stay saved, and are
    # answered again once the account may read the library.
    if not principal.allows("library.read"):
        pages = replace(pages, add=AddPageView())
    return InterfacePreferencesResponse(
        version=PREFERENCES_VERSION,
        library=LibraryPreferencesResponse(
            default_layout=preferences.library_layout,
            views=_views_payload(preferences.library_views),
            views_by_kind={
                kind: _views_payload(kind_views)
                for kind, kind_views in preferences.library_views_by_kind.items()
            },
        ),
        notices=NoticePreferencesResponse(muted=list(preferences.muted_notices)),
        pages=_page_views_payload(pages),
        shell=ShellPreferencesModel(start_page=preferences.start_page),
        display=DisplayPreferencesModel.model_validate(asdict(preferences.display)),
    )


def _setup_complete(host: Runtime) -> bool:
    """Whether the host's five local readiness prerequisites are satisfied.

    Mirrors ``SetupChecklist`` without outbound calls and never lets a local
    store failure break session resolution.
    """

    try:
        if not host.root_folders.list():
            return False
        enabled_domains = {
            descriptor.quality_domain
            for descriptor in host.media_types.descriptors
            if host.media_types.enabled(descriptor.owner)
        }
        profile_domains = {profile.domain for profile in host.profiles.list()}
        if not enabled_domains or not enabled_domains <= profile_domains:
            return False
        return (
            any(status.instance.enabled for status in host.metadata_providers.list())
            and any(status.instance.enabled for status in host.indexers.list())
            and any(status.instance.enabled for status in host.download_clients.list())
        )
    except Exception:
        logger.warning("Could not compute setup_complete for session", exc_info=True)
        return False


def session_payload(host: Runtime, principal: Principal | None) -> SessionResponse:
    account = None if principal is None else principal.account
    requests_on = host.request_switch.enabled()
    setup_needed = host.accounts.setup_required()
    can_read_library = principal is not None and principal.allows("library.read")
    options = (
        [
            ExternalSignInOptionResponse(
                server_key=option.server_key,
                name=option.name,
                plugin_display_name=option.plugin_display_name,
                supports_quick_connect=option.supports_quick_connect,
            )
            for option in host.accounts.external_sign_in_options()
        ]
        if principal is None and not setup_needed
        else []
    )
    return SessionResponse(
        authenticated=principal is not None,
        setup_required=setup_needed,
        setup_complete=can_read_library and _setup_complete(host),
        principal=None if principal is None else principal.kind,
        user=(
            None
            if account is None
            else SessionUserResponse(
                id=account.id,
                username=account.username,
                role=account.role,
                auth_source="external" if account.is_external else "local",
                auth_server_name=host.accounts.server_display_name(account.auth_server_key),
            )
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
        external_sign_in=options,
    )


def user_payload(
    host: Runtime,
    account: Account,
    *,
    stored_allowances: Sequence[RequestAllowance] | None = None,
    defaults: Sequence[RequestAllowance] | None = None,
) -> UserResponse:
    allowances, uses_defaults = host.accounts.effective_allowances(
        account, stored=stored_allowances, defaults=defaults
    )
    is_external = account.is_external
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
                    kind=entry.kind,
                    allowed=entry.allowed,
                    weekly_limit=entry.weekly_limit,
                    inherited=entry.inherited,
                )
                for entry in allowances
            ]
        ),
        uses_default_requests=uses_defaults,
        auth_source="external" if is_external else "local",
        auth_server_key=account.auth_server_key,
        auth_server_name=host.accounts.server_display_name(account.auth_server_key),
        auth_server_available=(
            host.accounts.server_available(account.auth_server_key) if is_external else None
        ),
        external_user_id=account.external_user_id,
    )


def user_payloads(host: Runtime, accounts: Sequence[Account]) -> list[UserResponse]:
    """Project multiple accounts using one allowance batch read and one default snapshot."""

    if not accounts:
        return []
    by_user = host.requests.all_allowances()
    defaults = host.accounts.default_allowances()
    return [
        user_payload(
            host,
            account,
            stored_allowances=by_user.get(account.id, ()),
            defaults=defaults,
        )
        for account in accounts
    ]
