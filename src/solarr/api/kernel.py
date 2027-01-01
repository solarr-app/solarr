"""What every native route module shares: the host runtime, access and error answers."""

from __future__ import annotations

import hmac
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from typing import Annotated, Any, override

from fastapi import Depends, FastAPI, HTTPException, Request, Security, status
from fastapi.dependencies.models import Dependant
from fastapi.security import APIKeyCookie, APIKeyHeader
from starlette.requests import HTTPConnection
from starlette.responses import Response

from solarr.accounts.external import QuickConnectStore
from solarr.accounts.preferences import InterfacePreferenceService
from solarr.accounts.service import (
    ADMIN_PERMISSIONS,
    SESSION_IDLE_LIFETIME,
    AccountService,
    Permission,
    Principal,
)
from solarr.acquisition.blocklist import BlocklistService
from solarr.acquisition.completed_downloads import CompletedDownloadSettings
from solarr.acquisition.monitor import AcquisitionMonitor
from solarr.acquisition.rss_sync import RssSync, RssSyncSettings
from solarr.acquisition.search_operations import SearchOperationCoordinator
from solarr.acquisition.search_sweep import SearchSweep, SearchSweepSettings
from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.stalled_downloads import StalledDownloadSettings
from solarr.acquisition.unused_transfers import UnusedTransfers
from solarr.acquisition.upgrades import ItemFileService, UpgradeService
from solarr.api.root_folders.directory_listing import DirectoryBrowser
from solarr.events import EventBus
from solarr.files.subtitle_files import ExtraFileSettings
from solarr.host import DatabaseLease, HostApiKey, WriteCoordinator
from solarr.imports.manual import ManualImportService
from solarr.imports.placement import ImportPlacement
from solarr.imports.removal import AcquisitionRemoval
from solarr.library.activity import RecentActivity
from solarr.library.artwork import (
    Artwork,
    ArtworkFetchError,
    ArtworkService,
    LocalPosterIndex,
    PosterDirectory,
)
from solarr.library.catalog_refresh import CatalogRefreshService
from solarr.library.cleanup import CleanupService
from solarr.library.discovery import DiscoveryService
from solarr.library.file_organization import FileOrganizationService
from solarr.library.media_analysis import MediaAnalysisService
from solarr.library.media_types import MediaTypeRegistry
from solarr.library.missing_files import UnmonitorDeletedSettings
from solarr.library.naming import NamingService
from solarr.library.readmodel import LibraryReadModel
from solarr.library.removals import LibraryRemovalRunner
from solarr.library.scene_numbering import SceneNumberingSettings
from solarr.library.service import (
    BulkTargetEditService,
    LibraryDetailService,
    RootFolderService,
    TargetMonitoringService,
)
from solarr.library.target_removal import FileRemovalOutcome, TargetRemovalService
from solarr.library.writes import LibraryWriteService
from solarr.media import LibraryTarget, NumberingWrite
from solarr.media_kinds import MediaKindDisabled, MediaKindRequired, MediaKindSettings
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.indexers import IndexerService
from solarr.plugins.media_servers import MediaServerService
from solarr.plugins.metadata import MetadataProviderService
from solarr.plugins.notifications import NotifierService
from solarr.plugins.provisioning import IndexerProvisioning
from solarr.policy.profiles import CustomFormatService, QualityProfileService, QualitySizeService
from solarr.policy.season_packs import SeasonPackSettings
from solarr.requests.browsing import RequestBrowser
from solarr.requests.resolve import OperatorResolveService
from solarr.requests.service import RequestService
from solarr.requests.settings import RequesterAllowanceDefaults, RequestSwitch
from solarr.requests.status import RequestStatusService
from solarr.storage.database import LibraryStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.projection import CompatResourceStore
from solarr.storage.requests import RequestStore
from solarr.storage.tags import CompatibilityTagStore, TagStore
from solarr.system.diagnostics import DiagnosticLog, DiagnosticsService, LogSettings
from solarr.system.jobs import JobService
from solarr.system.scheduler import TaskScheduler
from solarr.system.update_check import UpdateChecker, UpdateCheckSettings

SESSION_COOKIE = "solarr_session"

#: The longest release name or path a caller may ask the host to read. Reading
#: one takes time quadratic in its length and holds the interpreter, so without
#: a bound one request from a read-only account stalls every other. Four times
#: the longest file name a filesystem takes.
MAX_NAME_LENGTH = 1024


class _PresentedKey(APIKeyHeader):
    """The key header exactly as sent: an empty key is a wrong key, not none (ADR-0066)."""

    @override
    async def __call__(self, request: HTTPConnection) -> str | None:
        return request.headers.get(self.model.name)


#: How a native caller proves who it is (ADR-0054), declared as security
#: schemes rather than as a header parameter on every operation, so a generated
#: client carries the key once. Either one is enough.
API_KEY = _PresentedKey(
    name="X-Api-Key",
    scheme_name="ApiKey",
    description="The host's API key, which holds an administrator's permissions.",
    auto_error=False,
)
SESSION = APIKeyCookie(
    name=SESSION_COOKIE,
    scheme_name="Session",
    description="A signed-in account's session; a change must also come from this host's page (Origin).",
    auto_error=False,
)


@dataclass(slots=True)
class Runtime:
    library: LibraryStore
    root_folders: RootFolderService
    directories: DirectoryBrowser
    details: LibraryDetailService
    monitoring: TargetMonitoringService
    library_writes: LibraryWriteService
    target_metadata: TargetMetadataStore
    profiles: QualityProfileService
    formats: CustomFormatService
    quality_sizes: QualitySizeService
    item_files: ItemFileService
    removals: TargetRemovalService
    upgrades: UpgradeService
    indexers: IndexerService
    download_clients: DownloadClientService
    metadata_providers: MetadataProviderService
    media_servers: MediaServerService
    discovery: DiscoveryService
    artwork: ArtworkService
    posters: PosterDirectory
    local_posters: LocalPosterIndex
    notifiers: NotifierService
    acquisitions: AcquisitionService
    acquisition_monitor: AcquisitionMonitor
    jobs: JobService
    search_operations: SearchOperationCoordinator
    library_removals: LibraryRemovalRunner
    blocklist: BlocklistService
    reads: LibraryReadModel
    bulk_edits: BulkTargetEditService
    provisioning: Mapping[str, IndexerProvisioning]
    compat_ids: CompatResourceStore
    compat_tags: CompatibilityTagStore
    tags: TagStore
    writes: WriteCoordinator
    lease: DatabaseLease
    manual_imports: ManualImportService
    diagnostics: DiagnosticsService
    diagnostic_log: DiagnosticLog
    naming: NamingService
    file_organizations: FileOrganizationService
    cleanup: CleanupService
    accounts: AccountService
    quick_connect: QuickConnectStore
    preferences: InterfacePreferenceService
    log_settings: LogSettings
    search_sweep: SearchSweep
    search_sweep_settings: SearchSweepSettings
    rss_sync: RssSync
    rss_sync_settings: RssSyncSettings
    stalled_download_settings: StalledDownloadSettings
    completed_download_settings: CompletedDownloadSettings
    unmonitor_deleted_settings: UnmonitorDeletedSettings
    scene_numbering_settings: SceneNumberingSettings
    update_check_settings: UpdateCheckSettings
    update_checker: UpdateChecker
    unused_transfers: UnusedTransfers
    extra_file_settings: ExtraFileSettings
    season_pack_settings: SeasonPackSettings
    media_analysis: MediaAnalysisService
    catalog_refresh: CatalogRefreshService
    scheduler: TaskScheduler
    activity: RecentActivity
    #: Each owner's store for a target's minimum availability, for owners
    #: whose module has one (ADR-0060).
    availability_writes: Mapping[str, Callable[[LibraryTarget, str], None]]
    #: The same for how a target is numbered (ADR-0098).
    numbering_writes: Mapping[str, NumberingWrite]
    events: EventBus
    #: Importing finished transfers (ADR-0021, ADR-0047).
    imports: ImportPlacement
    #: Removing acquisitions and releasing their transfers (ADR-0071).
    acquisition_removal: AcquisitionRemoval
    #: Built-in media type registry composed at startup (ADR-0089).
    media_types: MediaTypeRegistry
    media_kinds: MediaKindSettings
    #: What people asked for; the lists read it directly.
    requests: RequestStore
    request_switch: RequestSwitch
    allowance_defaults: RequesterAllowanceDefaults
    title_requests: RequestService
    request_status: RequestStatusService
    request_browser: RequestBrowser
    operator_resolve: OperatorResolveService


def runtime_of(request: Request) -> Runtime:
    app: FastAPI = request.app
    value = getattr(app.state, "runtime", None)
    if not isinstance(value, Runtime):
        raise TypeError("host is not running")
    return value


def api_key_matches(request: Request, presented: str | None) -> bool:
    """Whether ``presented`` is the host's key now; read per call, so a
    regenerated key takes effect on every surface at once (ADR-0066)."""

    app: FastAPI = request.app
    host_key = getattr(app.state, "host_key", None)
    return (
        isinstance(host_key, HostApiKey)
        and presented is not None
        and hmac.compare_digest(presented.encode("utf-8"), host_key.value.encode("utf-8"))
    )


def session_path(request: Request) -> str:
    root_path = request.scope.get("root_path")
    return root_path if isinstance(root_path, str) and root_path else "/"


_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True, slots=True)
class Access:
    """What one native route demands of its caller (ADR-0054).

    ``permission`` is the named permission required; None asks only for a
    signed-in principal. ``first_run`` admits a caller with no credential
    while the host has no account at all, so the holder of the setup code can
    create the first administrator (ADR-0066); ``users_only`` refuses the API key (a
    right that belongs to an account, such as changing one's own password),
    and ``anonymous`` answers a caller with no credential at all rather than
    refusing it.
    """

    permission: Permission | None = None
    any_of: tuple[Permission, ...] = ()
    first_run: bool = False
    users_only: bool = False
    anonymous: bool = False

    @property
    def label(self) -> str:
        if self.anonymous:
            return "public"
        if self.any_of:
            base = "|".join(self.any_of)
        else:
            base = self.permission or ("user" if self.users_only else "signed-in")
        return f"{base}+first-run" if self.first_run else base

    def permits(self, permissions: frozenset[Permission]) -> bool:
        if self.any_of:
            return any(permission in permissions for permission in self.any_of)
        return self.permission is None or self.permission in permissions


#: Every requirement a route can declare, keyed by its dependency callable, so
#: a test can read back what each route demands (``access_of``).
_ACCESS_RULES: dict[Callable[..., Principal | None], Access] = {}


def set_session_cookie(
    request: Request, response: Response, token: str, *, lifetime: float
) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(lifetime),
        httponly=True,
        path=session_path(request),
        samesite="strict",
        secure=(request.app.state.public_origin or str(request.url)).startswith("https://"),
    )


def _resolve_principal(
    request: Request, x_api_key: str | None, token: str | None
) -> Principal | None:
    if api_key_matches(request, x_api_key):
        return Principal("api_key", ADMIN_PERMISSIONS)
    if x_api_key is not None:
        # A wrong key is refused as itself, never rescued by a cookie riding
        # along: a client that sends a key means that key (ADR-0066).
        return None
    if not token:
        return None
    return runtime_of(request).accounts.principal(token)


def _check_origin(request: Request) -> None:
    origin = request.headers.get("Origin")
    request_origin = request.app.state.public_origin or (
        f"{request.url.scheme}://{request.url.netloc}"
    )
    if origin != request_origin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid request origin")


def _requirement(access: Access) -> Callable[..., Principal | None]:
    def principal(
        request: Request,
        response: Response,
        x_api_key: Annotated[str | None, Security(API_KEY)] = None,
        session: Annotated[str | None, Security(SESSION)] = None,
    ) -> Principal | None:
        found = _resolve_principal(request, x_api_key, session)
        if found is None:
            if access.anonymous:
                return None
            if (
                access.first_run
                and x_api_key is None
                and runtime_of(request).accounts.setup_required()
            ):
                # The route itself asks for the setup code from the log; a
                # browser must also be on this host's own page (Origin).
                if "Origin" in request.headers:
                    _check_origin(request)
                return None
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "authentication required" if x_api_key is None else "invalid API key",
            )
        # A cookie is sent by the browser on its own; the Origin check is what
        # makes a cookie-authenticated change one this host's page asked for.
        if found.token is not None and request.method not in _SAFE_METHODS:
            _check_origin(request)
        if access.users_only and found.kind != "user":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "this requires a signed-in account")
        if access.any_of:
            if not any(found.allows(permission) for permission in access.any_of):
                names = " or ".join(access.any_of)
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, f"this requires the {names} permission"
                )
        elif access.permission is not None and not found.allows(access.permission):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"this requires the {access.permission} permission"
            )
        if found.renewed and found.token is not None:
            set_session_cookie(
                request, response, found.token, lifetime=SESSION_IDLE_LIFETIME.total_seconds()
            )
        return found

    _ACCESS_RULES[principal] = access
    return principal


def access_of(route: object) -> Access | None:
    """The requirement a native route declares, or None when it declares none."""

    dependant = getattr(route, "dependant", None)
    pending: list[Dependant] = [dependant] if isinstance(dependant, Dependant) else []
    while pending:
        current = pending.pop()
        call = current.call
        if call is not None and call in _ACCESS_RULES:
            return _ACCESS_RULES[call]
        pending.extend(current.dependencies)
    return None


RuntimeDep = Annotated[Runtime, Depends(runtime_of)]
LibraryRead = Annotated[Principal, Depends(_requirement(Access("library.read")))]
LibraryManage = Annotated[Principal, Depends(_requirement(Access("library.manage")))]
SettingsManage = Annotated[Principal, Depends(_requirement(Access("settings.manage")))]
UsersManage = Annotated[Principal, Depends(_requirement(Access("users.manage")))]
DiscoverBrowse = Annotated[
    Principal,
    Depends(_requirement(Access(any_of=("requests.own", "discover.browse"), users_only=True))),
]
RequestsSubmit = Annotated[
    Principal,
    Depends(
        _requirement(
            Access(any_of=("requests.own", "library.manage", "requests.view"), users_only=True)
        )
    ),
]
RequestsSelf = Annotated[
    Principal,
    Depends(_requirement(Access(any_of=("requests.own", "library.manage"), users_only=True))),
]
RequestsOwn = Annotated[Principal, Depends(_requirement(Access("requests.own", users_only=True)))]
RequestsRemove = Annotated[
    Principal,
    Depends(_requirement(Access(any_of=("requests.own", "library.manage", "requests.view")))),
]
RequestsView = Annotated[Principal, Depends(_requirement(Access("requests.view")))]
UsersManageOrFirstRun = Annotated[
    Principal | None, Depends(_requirement(Access("users.manage", first_run=True)))
]
SignedIn = Annotated[Principal, Depends(_requirement(Access()))]
SignedInUser = Annotated[Principal, Depends(_requirement(Access(users_only=True)))]
MaybeSignedIn = Annotated[Principal | None, Depends(_requirement(Access(anonymous=True)))]


#: Both poster routes answer image bytes, never a document. Declared so the
#: contract stays honest: an operation whose success is an image must not
#: appear in OpenAPI as an untyped JSON body the generated client would try to
#: parse (ADR-0030 Decision 3).
ARTWORK_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/*": {}}, "description": "The cached cover art."},
    404: {"description": "No provider vended cover art for this identity."},
    502: {"description": "Cover art was vended but could not be fetched."},
}


async def artwork_response(
    host: Runtime, request: Request, url: str, *, cache_control: str
) -> Response:
    """One provider-vended image, or the host's own account of why not.

    404 and 502 are deliberately different: "this title has no poster" is an
    answer a client can cache and stop asking for, while "the provider's CDN
    did not respond" is a retry. Awaited, so a poster waiting for its image
    host holds no worker a page's reads need.
    """

    if not url:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no cover art is recorded")
    try:
        artwork = await host.artwork.serve(url)
    except ArtworkFetchError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None
    return image_response(artwork, request, cache_control=cache_control)


def image_response(artwork: Artwork, request: Request, *, cache_control: str) -> Response:
    tag = f'"{artwork.digest}"'
    # One browser serves several accounts, and who may see an image differs.
    headers = {"Cache-Control": cache_control, "ETag": tag, "Vary": "Cookie"}
    if request.headers.get("If-None-Match") == tag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(artwork.body, media_type=artwork.content_type, headers=headers)


def problem(error: Exception) -> HTTPException:
    if isinstance(error, (MediaKindDisabled, MediaKindRequired)):
        return HTTPException(status.HTTP_409_CONFLICT, {"code": error.code, "message": str(error)})
    code = status.HTTP_404_NOT_FOUND if isinstance(error, LookupError) else status.HTTP_409_CONFLICT
    if isinstance(error, (TypeError, ValueError)):
        code = status.HTTP_422_UNPROCESSABLE_CONTENT
    return HTTPException(code, str(error))


def parse_target(specification: str) -> LibraryTarget:
    owner, separator, key = specification.partition("/")
    if not separator or not owner.strip() or not key.strip():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid target; expected OWNER/KEY"
        )
    return LibraryTarget(owner, key)


def file_removal_payload(outcome: FileRemovalOutcome) -> dict[str, object]:
    return {
        "item": outcome.item,
        "path": outcome.path,
        "removed": outcome.record_removed,
        "record_removed": outcome.record_removed,
        "status": outcome.status,
        "error": outcome.error,
        "parts": [asdict(part) for part in outcome.parts],
    }
