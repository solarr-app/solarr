"""Authenticated native HTTP adapter for the Solarr host."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, status
from sqlalchemy import Engine, text
from starlette.responses import JSONResponse, PlainTextResponse, Response

from solarr import __version__
from solarr.accounts.preferences import InterfacePreferenceService
from solarr.accounts.service import (
    AccountService,
    InitialAdmin,
    RequestPolicy,
    generate_setup_code,
)
from solarr.acquisition.availability import AvailabilityGate
from solarr.acquisition.blocklist import BlocklistService
from solarr.acquisition.completed_downloads import CompletedDownloads, CompletedDownloadSettings
from solarr.acquisition.contract import TransferLifecycle
from solarr.acquisition.judging import ReleaseJudge
from solarr.acquisition.monitor import AcquisitionMonitor, ClientReachability
from solarr.acquisition.rejection_retention import RejectionRetention
from solarr.acquisition.repairs import IncompleteCheck
from solarr.acquisition.rss_sync import RssSync, RssSyncSettings
from solarr.acquisition.search_operations import SearchOperationCoordinator
from solarr.acquisition.search_sweep import SearchSweep, SearchSweepSettings
from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.stalled_downloads import (
    StallClock,
    StalledDownloads,
    StalledDownloadSettings,
)
from solarr.acquisition.unused_transfers import UnusedTransfers
from solarr.acquisition.upgrades import ItemFileService, UpgradeService
from solarr.api import (
    accounts,
    blocklist,
    change_feed,
    cleanup,
    contract,
    file_organization,
    library_removals,
    metadata,
    naming,
    requests,
    resolve,
    tags,
)
from solarr.api.acquisitions import routes as acquisitions
from solarr.api.diagnostics import routes as diagnostics
from solarr.api.http.body_limit import BodyLimit
from solarr.api.http.compression import PrecompressedFiles, ResponseCompression
from solarr.api.http.frontend_cache import (
    FrontendCachePolicy,
    SecurityHeaders,
    content_security_policy,
)
from solarr.api.item_files import routes as item_files
from solarr.api.kernel import Runtime, SignedIn, api_key_matches, runtime_of
from solarr.api.library import routes as library
from solarr.api.manual_import import routes as manual_import
from solarr.api.notifications import ImportNotifications
from solarr.api.plugin_instances import routes as plugin_instances
from solarr.api.quality import routes as quality
from solarr.api.root_folders import routes as root_folders
from solarr.api.root_folders.directory_listing import DirectoryBrowser
from solarr.api.settings import routes as settings
from solarr.api.titles import routes as titles
from solarr.api.views import routes as views
from solarr.changefeed import ChangeFeed, publish_changes
from solarr.compat.blocklist import routes as compat_blocklist_routes
from solarr.compat.custom_formats import routes as compat_format_routes
from solarr.compat.definitions import routes as compat_definition_routes
from solarr.compat.definitions import size_tables
from solarr.compat.import_events import CompatImportEvents
from solarr.compat.indexers import routes as indexer_routes
from solarr.compat.kernel import (
    NormalizedPaths,
    conflict_failure,
    constraint_failed,
    credential,
    on_compat_surface,
    unexpected_failure,
    unrouted,
)
from solarr.compat.library_reads import routes as compat_library_routes
from solarr.compat.naming_config import routes as compat_naming_routes
from solarr.compat.quality_profiles import routes as compat_profile_routes
from solarr.compat.reads import routes as compat_read_routes
from solarr.compat.schema import surfaces
from solarr.compat.signalr import routes as signalr_routes
from solarr.compat.tags import routes as compat_tag_routes
from solarr.compat.writes import routes as compat_write_routes
from solarr.compat.writes import status_caches
from solarr.events import (
    EventBus,
    EventSubscription,
    ImportCompleted,
    ItemFileChanged,
    MediaKindSwitched,
)
from solarr.files.records import paths_of
from solarr.files.subtitle_files import ExtraFileSettings
from solarr.host import DatabaseLease, HostApiKey, WriteCoordinator
from solarr.imports.manual import ManualImportService
from solarr.imports.placement import ImportPlacement
from solarr.imports.removal import AcquisitionRemoval
from solarr.imports.unit import unfinished_import
from solarr.library.activity import ActivityLog, RecentActivity
from solarr.library.artwork import (
    ArtworkService,
    Fetch,
    LocalPosterIndex,
    PosterDirectory,
    urlopen_artwork,
)
from solarr.library.catalog_refresh import CatalogRefreshService
from solarr.library.cleanup import CleanupInventory, CleanupService
from solarr.library.discovery import DiscoveryService, KindBinding
from solarr.library.file_organization import FileOrganizationService, ManagedLocation
from solarr.library.media_analysis import MediaAnalysisService, MediaAnalysisSettings
from solarr.library.media_types import (
    BUILTIN_OWNERS,
    REQUEST_DEFAULTS,
    HostMediaModule,
    MediaTypeDescriptor,
    MediaTypeRegistry,
)
from solarr.library.missing_files import MissingFileScan, UnmonitorDeletedSettings
from solarr.library.naming import NamingService
from solarr.library.readmodel import LibraryReadModel
from solarr.library.removals import LibraryRemovalRunner
from solarr.library.scene_numbering import (
    SceneNumberingSettings,
    TheXemClient,
    XemFetch,
    urlopen_thexem,
)
from solarr.library.service import (
    BulkTargetEditService,
    LibraryDetailService,
    RootFolderService,
    TargetMonitoringService,
    TargetRemovalService,
)
from solarr.library.writes import LibraryWriteService, episode_monitoring
from solarr.media import (
    AUDIOBOOK_EXTERNAL_KIND,
    AUDIOBOOK_NAMING,
    DEFAULT_AUDIOBOOK_READER,
    DEFAULT_VIDEO_READER,
    MOVIE_EXTERNAL_KIND,
    MOVIE_NAMING,
    TV_EXTERNAL_KIND,
    TV_NAMING,
    AudiobookModule,
    EpisodeChoice,
    LibraryTarget,
    MinimumAvailability,
    MovieModule,
    TvModule,
)
from solarr.media.cleanup import CleanupDescriptor
from solarr.media_kinds import MediaKindSettings
from solarr.plugins.default_sources import (
    offer_default_metadata_sources,
    offer_kind_metadata_source,
    offer_kind_quality_profile,
    offer_missed_quality_profiles,
)
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.indexers import IndexerService
from solarr.plugins.lifecycle import InstanceConflict
from solarr.plugins.managed.startup import prepare as prepare_managed_plugins
from solarr.plugins.media_servers import MediaServerService
from solarr.plugins.metadata import AnswerCache, MetadataProviderService
from solarr.plugins.notifications import NotifierService
from solarr.plugins.provider_status import ProviderStatusService
from solarr.plugins.provisioning import IndexerProvisioning
from solarr.plugins.registry import HostPlugins, PluginDiagnostic
from solarr.policy.profiles import CustomFormatService, QualityProfileService, QualitySizeService
from solarr.policy.season_packs import SeasonPackSettings
from solarr.quality.definitions import (
    AUDIOBOOK_DOMAIN,
    VIDEO_DOMAIN,
    QualityCatalog,
    QualityRegistry,
)
from solarr.queue import ImportUnfinishedError
from solarr.requests.browsing import (
    BROWSED_ARTWORK_BYTES,
    BROWSED_HELD,
    BROWSED_LIFETIME,
    RequestBrowser,
)
from solarr.requests.identity import HeldTitleFinder
from solarr.requests.service import RequestService
from solarr.requests.settings import RequestDefaultSettings
from solarr.requests.status import RequestStatusService
from solarr.reserved_paths import everything_under
from solarr.storage.accounts import AccountStore
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.activity import ActivityStore
from solarr.storage.blocklist import BlocklistStore
from solarr.storage.cleanup import CleanupStore
from solarr.storage.compat import CompatibilityIndexerStore
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
from solarr.storage.file_organization import FileOrganizationStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolderStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.import_journal import ImportJournalStore
from solarr.storage.jobs import JobStore
from solarr.storage.library_summaries import LibrarySummaryStore
from solarr.storage.media_info import MediaInfoStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.naming import NamingSettingsStore
from solarr.storage.plugins import PluginInstanceStore
from solarr.storage.preferences import InterfacePreferenceStore
from solarr.storage.projection import CompatResourceStore
from solarr.storage.provider_status import ProviderStatusStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.quality_sizes import QualitySizeStore
from solarr.storage.requests import RequestStore
from solarr.storage.scheduled_tasks import ScheduledTaskStore, SearchSweepStore
from solarr.storage.search_operations import SearchOperationStore
from solarr.storage.tags import CompatibilityTagStore, TagStore
from solarr.system.diagnostics import (
    DiagnosticLog,
    DiagnosticsService,
    HealthCheckMonitor,
    HeldRecords,
    LogFiles,
    LogSettings,
    ProviderSource,
    Redactor,
)
from solarr.system.jobs import JobService
from solarr.system.scheduler import TaskScheduler
from solarr.system.update_check import UpdateChecker, UpdateCheckSettings, fetch_github_releases
from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    INDEXER_KIND,
    MEDIA_SERVER_KIND,
    METADATA_PROVIDER_KIND,
    NOTIFIER_KIND,
    MetadataResult,
)


def _answer_database(engine: Engine) -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


logger = logging.getLogger("solarr.api")

#: The owners this application composes a media module for, which are the
#: media kinds a custom format can be scoped to. Derived from the built-in
#: media type registry so offline commands and callers see the same tuple.
MEDIA_KINDS: tuple[str, ...] = BUILTIN_OWNERS


def _log_startup(database: Path, providers: Mapping[str, ProviderSource]) -> None:
    """One line saying what came up, so a restart is visible in the log.

    Each plugin kind gives its running count and names any instance that
    could not start; disabled ones are counted, never contacted.
    """

    kinds: list[str] = []
    for kind, source in providers.items():
        statuses = source.list()
        running = sum(1 for status in statuses if status.status == "available")
        text = f"{kind} {running} running"
        if disabled := sum(1 for status in statuses if status.status == "disabled"):
            text += f", {disabled} disabled"
        if unavailable := [s.instance.name for s in statuses if s.status == "unavailable"]:
            text += f", unavailable: {', '.join(unavailable)}"
        kinds.append(text)
    logger.info(
        "Solarr %s started with data in %s; %s", __version__, database.parent, "; ".join(kinds)
    )


def _seed_first_admin(accounts: AccountService, admin: InitialAdmin) -> None:
    """Create the deployment's first administrator, only on a host with none (ADR-0066)."""

    created = accounts.seed_first_admin(admin.username, admin.password)
    if created is None:
        logger.info("SOLARR_ADMIN_USERNAME is set but this host already has accounts; ignoring it")
    else:
        logger.info(
            "Created the first administrator %r from SOLARR_ADMIN_USERNAME", created.username
        )


def _warn_open_first_run(web_url: str | None, setup_code: str) -> None:
    """Hand the operator the setup code, where an operator looks (ADR-0066).

    Logged to the host's own log and to the server console, which an operator
    starting ``serve`` by hand reads, and the diagnostic log does not reach.
    The code is the log's to show: nothing else ever logs it.
    """

    where = "the web UI" if web_url is None else web_url
    message = (
        f"No administrator yet. Open {where} and create one now with setup code "
        f"{setup_code} (valid until an administrator exists; restarting issues a new "
        "code). Automated deployments seed it with SOLARR_ADMIN_USERNAME and "
        "SOLARR_ADMIN_PASSWORD_FILE instead, or run "
        "'solarr --database PATH user create NAME --role admin' with the host stopped."
    )
    logger.warning(message)
    logging.getLogger("uvicorn.error").warning(message)


async def _unhandled(request: Request, error: Exception) -> Response:
    """Record a request that failed with an unhandled exception.

    Starlette sends these to the server's own logger, which reaches stderr
    only; this puts them where the System page reads. The path, not the URL:
    a query string can carry a key. A compatibility surface answers as upstream
    does, and everything else with Starlette's own plain 500. The error is
    re-raised after, so stderr keeps the traceback.
    """

    logger.error("%s %s failed unexpectedly", request.method, request.url.path, exc_info=error)
    if on_compat_surface(request.scope):
        if constraint_failed(request.method, error):
            return conflict_failure()
        return unexpected_failure()
    return PlainTextResponse("Internal Server Error", status.HTTP_500_INTERNAL_SERVER_ERROR)


def _missing_asset(_request: Request) -> Response:
    raise HTTPException(status.HTTP_404_NOT_FOUND)


def _install_frontend(app: FastAPI, frontend_root: Path | None) -> None:
    root = frontend_root or Path(__file__).resolve().parents[1] / "web" / "client"
    index = root / "index.html"
    if not index.is_file():
        return

    app.add_middleware(FrontendCachePolicy)

    assets = root / "assets"
    if assets.is_dir():
        # A concrete mount makes an absent fingerprinted asset a real 404 even
        # when a browser navigation advertises that it accepts HTML.
        app.mount("/assets", PrecompressedFiles(directory=assets), name="frontend-assets")
        # The mount does not match a path holding a line break.
        app.add_route(everything_under("/assets"), _missing_asset, include_in_schema=False)
    # FastAPI's frontend router is lower priority than normal routes. The
    # explicit native catch-all and asset mount above reserve their namespaces.
    app.frontend("/", directory=root, fallback="index.html", check_dir=True)


def _host_plugins(root: Path | None) -> HostPlugins:
    """The installed plugins, and the managed ones in ``root`` once their folders are ready."""

    try:
        prepared = prepare_managed_plugins(root, environment=os.environ)
    except Exception:  # a plugin problem never stops the host starting
        logger.exception("managed plugins could not be prepared; starting without them")
        problem = PluginDiagnostic(
            str(root), None, "broken", "managed plugins could not be prepared"
        )
        return HostPlugins.installed(problems=(problem,))
    return HostPlugins.installed(prepared.folders, prepared.problems)


def create_app(
    database: Path,
    api_key: str | None = None,
    library_root: Path | None = None,
    frontend_root: Path | None = None,
    artwork_fetch: Fetch = urlopen_artwork,
    scene_numbering_fetch: XemFetch | None = None,
    update_fetch: Callable[[], bytes] | None = None,
    public_origin: str | None = None,
    health_check_interval: float | None = None,
    log_directory: Path | None = None,
    scheduled_tasks: bool = False,
    plugins: HostPlugins | None = None,
    plugins_dir: Path | None = None,
    stall_clock: Callable[[], float] = monotonic,
    initial_admin: InitialAdmin | None = None,
    web_url: str | None = None,
) -> FastAPI:
    """The native and compatibility surfaces over one library database.

    ``api_key`` is the operator's override (``SOLARR_API_KEY``). Left unset,
    the host reads its generated key from ``config.toml`` beside the
    database, generating it on the first start (ADR-0066).

    ``initial_admin`` is created as the first administrator when the host
    starts with no account, and ignored with a log line when it has one.

    ``web_url`` is where an operator opens the web UI, named in the startup
    warning of a host that has no administrator yet.

    ``artwork_fetch`` is the only transport this host performs on a reader's
    behalf that is not a plugin's, so it is injected rather than reached for:
    a test states what a provider's CDN answers instead of opening a socket.

    ``health_check_interval`` schedules health runs (ADR-0049); left unset, a
    host runs them only when asked, so no test probes its fixtures unasked.

    ``log_directory`` is where the rotating log files go (ADR-0049);
    left unset, a host writes none, so tests and embedders leave no files.

    ``scheduled_tasks`` starts the periodic host tasks (ADR-0055), such as the
    missing and cutoff search sweep; left off, they run only when asked.

    ``plugins`` are the registries the host runs with; left unset, each start
    discovers the installed entry points and the managed plugins in
    ``plugins_dir`` (``SOLARR_PLUGINS_DIR`` for ``serve``). A test passes the
    plugins it controls instead of replacing discovery behind the host's back.

    ``stall_clock`` is the monotonic time the stalled-download clock reads
    (ADR-0064), so a test advances it instead of waiting out a timeout.
    """

    host_key = HostApiKey(database.parent, api_key)
    if public_origin is not None:
        parsed_origin = urlsplit(public_origin)
        if (
            parsed_origin.scheme not in {"http", "https"}
            or not parsed_origin.hostname
            or parsed_origin.username is not None
            or parsed_origin.password is not None
            or public_origin != f"{parsed_origin.scheme}://{parsed_origin.netloc}"
            or any(character.isspace() for character in public_origin)
        ):
            raise ValueError(
                "public origin must be an HTTP(S) origin without a path or credentials"
            )
        # Accessing port validates its syntax and range before the host starts.
        _ = parsed_origin.port

    started = datetime.now(UTC)
    events = EventBus()
    # The change feed is a subscriber of the host's own domain events rather
    # than a second publication every service performs: a write already says
    # what it did, and saying it twice is how the two accounts drift apart.
    changes = ChangeFeed()
    publish_changes(events, changes)
    notification_subscription: EventSubscription | None = None

    queue_statuses = status_caches()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        nonlocal notification_subscription
        lease = DatabaseLease(database).acquire()
        for statuses in queue_statuses.values():
            statuses.open()
        diagnostic_log: DiagnosticLog | None = None
        log_files: LogFiles | None = None
        health_monitor: HealthCheckMonitor | None = None
        scheduler: TaskScheduler | None = None
        analysis_subscriptions: tuple[EventSubscription, ...] = ()
        activity: ActivityLog | None = None
        engine: Engine | None = None
        installed: HostPlugins | None = None
        media_analysis: MediaAnalysisService | None = None
        jobs: JobService | None = None
        search_operations: SearchOperationCoordinator | None = None
        removal_runner: LibraryRemovalRunner | None = None
        acquisition_monitor: AcquisitionMonitor | None = None
        notifiers: NotifierService | None = None
        stop_plugin_startups: list[Callable[[], None]] = []
        join_plugin_startups: list[Callable[[], None]] = []
        # What preparing managed plugins logs (rebuilds, changed dependencies,
        # pruning) waits for the redacting handlers attached below.
        prepared_records = HeldRecords(logging.getLogger("solarr"))
        try:
            migrate(database)
            engine = create_library_engine(database)
            with prepared_records:
                installed = plugins if plugins is not None else _host_plugins(plugins_dir)
            writes = WriteCoordinator()
            library = LibraryStore(engine=engine)
            root_folders = RootFolderService(RootFolderStore(engine), writes)
            detail_store = TargetDetailStore(engine)
            monitoring_store = ItemMonitoringStore(engine)
            import_journal = ImportJournalStore(engine)
            details = LibraryDetailService(
                detail_store,
                monitoring_store,
                writes,
                events,
                partial(unfinished_import, import_journal),
            )
            scene_numbering_settings = SceneNumberingSettings(HostSettingsStore(engine))
            scene_numbering_client = TheXemClient(
                scene_numbering_settings,
                fetch=urlopen_thexem if scene_numbering_fetch is None else scene_numbering_fetch,
            )
            update_check_settings = UpdateCheckSettings(HostSettingsStore(engine))
            update_checker = UpdateChecker(
                update_check_settings,
                fetch=fetch_github_releases if update_fetch is None else update_fetch,
            )
            library_writes = LibraryWriteService(
                engine, writes, events, scene_numbers=scene_numbering_client
            )
            target_metadata = TargetMetadataStore(engine)
            item_files = ItemFileStore(engine)
            tags = TagStore(engine)
            formats = CustomFormatService(
                CustomFormatStore(engine), writes, lambda: media_types.owners
            )
            registry = QualityRegistry()
            quality_catalog = QualityCatalog.default(registry)
            quality_sizes = QualitySizeService(
                QualitySizeStore(engine), writes, size_tables(registry)
            )
            profiles = QualityProfileService(
                registry,
                QualityProfileStore(engine),
                writes,
                formats,
                target_metadata,
                catalog=quality_catalog,
                reader_for=lambda owner: media_types.reader_for(owner),
            )
            indexers = IndexerService(
                installed.indexers,
                PluginInstanceStore(engine, kind=INDEXER_KIND),
                writes,
                channel=installed.channel,
                status=ProviderStatusService(
                    ProviderStatusStore(engine, kind=INDEXER_KIND),
                    kind_label="indexer",
                    started=started,
                ),
            )
            stop_plugin_startups.append(indexers.stop_startup)
            join_plugin_startups.append(indexers.join_startup)
            download_clients = DownloadClientService(
                installed.download_clients,
                PluginInstanceStore(engine, kind=DOWNLOAD_CLIENT_KIND),
                writes,
                channel=installed.channel,
            )
            stop_plugin_startups.append(download_clients.stop_startup)
            join_plugin_startups.append(download_clients.join_startup)
            metadata_providers = MetadataProviderService(
                installed.metadata_providers,
                PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
                writes,
                channel=installed.channel,
            )
            stop_plugin_startups.append(metadata_providers.stop_startup)
            join_plugin_startups.append(metadata_providers.join_startup)
            media_servers = MediaServerService(
                installed.media_servers,
                PluginInstanceStore(engine, kind=MEDIA_SERVER_KIND),
                writes,
                channel=installed.channel,
            )
            stop_plugin_startups.append(media_servers.stop_startup)
            join_plugin_startups.append(media_servers.join_startup)
            notifiers = NotifierService(
                installed.notifiers,
                PluginInstanceStore(engine, kind=NOTIFIER_KIND),
                writes,
                channel=installed.channel,
            )
            stop_plugin_startups.append(notifiers.stop_startup)
            join_plugin_startups.append(notifiers.join_startup)
            providers: dict[str, ProviderSource] = {
                "indexer": indexers,
                "download-client": download_clients,
                "metadata-provider": metadata_providers,
                "media-server": media_servers,
                "notifier": notifiers,
            }
            # Redaction is applied where text is captured (ADR-0049), so it
            # knows every stored secret and the host's own key at that moment.
            # The stored set is reread only after a configuration write (or a
            # key change) rather than for every captured record.
            instance_services = (
                indexers,
                download_clients,
                metadata_providers,
                media_servers,
                notifiers,
            )
            redact = Redactor(
                lambda: (
                    host_key.value,
                    *(value for source in providers.values() for value in source.secret_values()),
                ),
                lambda: (
                    host_key.value,
                    *(service.configuration_generation for service in instance_services),
                ),
            )
            diagnostic_log = DiagnosticLog(redact)
            diagnostic_log.attach(logging.getLogger("solarr"))
            log_settings = LogSettings(HostSettingsStore(engine), None)
            if log_directory is not None:
                log_files = LogFiles(log_directory, redact)
                log_files.attach(logging.getLogger("solarr"), log_settings.level())
                log_settings = LogSettings(HostSettingsStore(engine), log_files)
            prepared_records.replay()

            # Single host registry of built-in media types (ADR-0089). Each
            # descriptor supplies its naming scheme, module builder, discovery
            # binding, removal/refresh hooks and optional availability write.
            # Closures read ``naming`` per call so a save names the next import
            # without a restart; records are reread only once the catalog changed.
            media_types = MediaTypeRegistry(
                (
                    MediaTypeDescriptor(
                        owner="movie",
                        presentation_kind="movie",
                        external_kind=MOVIE_EXTERNAL_KIND,
                        quality_domain=VIDEO_DOMAIN,
                        reader=DEFAULT_VIDEO_READER,
                        naming=MOVIE_NAMING,
                        feed_categories=(2000,),
                        metadata_kind=REQUEST_DEFAULTS["movie"][0],
                        requestable=MovieModule("movie", ()),
                        request_default=REQUEST_DEFAULTS["movie"][1],
                        request_word="Movie",
                        build_module=lambda key=None: library.module(
                            "movie", naming.values("movie"), key=key
                        ),
                        discovery=KindBinding(
                            "movie",
                            library_writes.add_movie,
                            lambda metadata: naming.metadata_folder("movie", metadata),
                            {
                                stage.value: partial(
                                    library_writes.add_movie, minimum_availability=stage
                                )
                                for stage in MinimumAvailability
                            },
                        ),
                        remove_target=library.remove_movie,
                        refresh_target=library_writes.refresh_movie,
                        availability_write=library.set_minimum_availability,
                    ),
                    MediaTypeDescriptor(
                        owner="tv",
                        presentation_kind="series",
                        external_kind=TV_EXTERNAL_KIND,
                        quality_domain=VIDEO_DOMAIN,
                        reader=DEFAULT_VIDEO_READER,
                        naming=TV_NAMING,
                        feed_categories=(5000,),
                        metadata_kind=REQUEST_DEFAULTS["tv"][0],
                        requestable=TvModule("tv", ()),
                        request_default=REQUEST_DEFAULTS["tv"][1],
                        request_word="TV",
                        build_module=lambda key=None: library.module(
                            "tv", naming.values("tv"), key=key
                        ),
                        discovery=KindBinding(
                            "tv",
                            library_writes.add_series,
                            lambda metadata: naming.metadata_folder("tv", metadata),
                            prepare=library_writes.prepare_series,
                            monitoring_choices={
                                choice.value: partial(episode_monitoring, choice)
                                for choice in EpisodeChoice
                            },
                        ),
                        remove_target=library.remove_tv,
                        refresh_target=library_writes.refresh_series,
                    ),
                    MediaTypeDescriptor(
                        owner="audiobook",
                        presentation_kind="audiobook",
                        external_kind=AUDIOBOOK_EXTERNAL_KIND,
                        quality_domain=AUDIOBOOK_DOMAIN,
                        reader=DEFAULT_AUDIOBOOK_READER,
                        naming=AUDIOBOOK_NAMING,
                        feed_categories=(3030,),
                        metadata_kind=REQUEST_DEFAULTS["audiobook"][0],
                        requestable=AudiobookModule("audiobook", ()),
                        request_default=REQUEST_DEFAULTS["audiobook"][1],
                        request_word="Audiobook",
                        build_module=lambda key=None: library.module(
                            "audiobook", naming.values("audiobook"), key=key
                        ),
                        discovery=KindBinding(
                            "audiobook",
                            library_writes.add_audiobook,
                            lambda metadata: naming.metadata_folder("audiobook", metadata),
                            disambiguated_folders=lambda metadata: (
                                AUDIOBOOK_NAMING.disambiguated_folders(
                                    naming.values("audiobook"), metadata
                                )
                            ),
                        ),
                        remove_target=library.remove_audiobook,
                        refresh_target=library_writes.refresh_audiobook,
                        optional=True,
                        label="Audiobooks",
                        default_source="audible",
                    ),
                )
            )

            def offer_kind_defaults(owner: str) -> None:
                kind = media_types.get(owner)
                offer_kind_quality_profile(engine, writes, profiles, owner, kind.quality_domain)
                offer_kind_metadata_source(
                    engine,
                    writes,
                    metadata_providers,
                    owner,
                    kind.metadata_kind.value,
                    kind.default_source,
                )

            media_kinds = MediaKindSettings(
                media_types,
                HostSettingsStore(engine),
                writes,
                offer_kind_defaults,
                lambda owner: events.publish(MediaKindSwitched(owner)),
            )
            naming = NamingService(
                media_types.naming_schemes(), NamingSettingsStore(engine), writes
            )
            discovery = DiscoveryService(
                metadata_providers,
                root_folders,
                media_types.discovery_bindings(),
                library_writes.held,
                path_in_use=detail_store.path_in_use,
                enabled=media_types.enabled,
                require_enabled=media_types.require_enabled,
            )

            def module_for(owner: str) -> HostMediaModule | None:
                # Only the addressed owner's library is loaded per acquisition.
                return media_types.module_for(owner)

            def modules() -> tuple[HostMediaModule, ...]:
                # The libraries of the kinds that are on, as of now: the store
                # reuses a module until a catalog write makes it stale.
                return media_types.modules()

            def target_modules(target: LibraryTarget) -> tuple[HostMediaModule, ...]:
                # A question about one target loads that target's record only:
                # a detail page that built the whole library took seconds.
                module = media_types.module_for(target.owner, target.key)
                return () if module is None else (module,)

            def path_for(target: LibraryTarget) -> str | None:
                """The folder this target's content is filed under, if recorded.

                Read per import rather than held, because a target's path is a
                host-owned fact a write can change between two acquisitions.
                """

                recorded = details.get(target)
                return None if recorded is None else recorded.path

            def organization_location(target: LibraryTarget) -> ManagedLocation | None:
                recorded = details.get(target)
                if recorded is None or recorded.path is None or recorded.root_folder is None:
                    return None
                try:
                    root = root_folders.get(recorded.root_folder)
                except LookupError:
                    return None
                return ManagedLocation(recorded.path, root.key, root.path)

            reads: LibraryReadModel | None = None

            def target_exists(target: LibraryTarget) -> bool:
                current = reads
                return current is not None and current.owned(target)

            def target_title(target: LibraryTarget) -> str | None:
                # Naming is narration: a failure to name must not stop a removal.
                try:
                    named = None if reads is None else reads.named(target)
                except Exception:  # noqa: BLE001
                    return None
                return None if named is None else named.title

            files = ItemFileService(item_files, writes, events)
            # Removing a target by its opaque owner is the same registry idea
            # as the builders and discovery bindings above: the two library
            # drops are stated once, here, and `library.py` reads no media kind
            # to perform one. Built before acquisitions, whose upgrades remove
            # a superseded file through its authorized unlink (ADR-0050).
            removal = TargetRemovalService(
                profiles,
                files,
                details,
                root_folders,
                writes,
                media_types.removers(),
                events,
                target_title,
                partial(unfinished_import, import_journal),
                # Built below, after what it needs.
                lambda target: imports.units.releasing(target),
            )
            removal_runner = LibraryRemovalRunner(removal)
            blocklist_store = BlocklistStore(engine)
            extra_file_settings = ExtraFileSettings(HostSettingsStore(engine))
            season_pack_settings = SeasonPackSettings(HostSettingsStore(engine))
            # ADR-0070: what is inside each managed file, read outside the
            # host write by its own worker and an hourly pass.
            media_analysis = MediaAnalysisService(
                MediaInfoStore(engine),
                lambda: paths_of(files.list()),
                lambda target, item_keys: paths_of(
                    present for key in item_keys if (present := files.get(target, key)) is not None
                ),
                MediaAnalysisSettings(HostSettingsStore(engine)),
            )
            reachability = ClientReachability(download_clients.display_name)
            stalls = StallClock(stall_clock)

            def metadata_for(target: LibraryTarget) -> MetadataResult | None:
                stored = target_metadata.get(target)
                return None if stored is None else stored.result

            acquisition_store = AcquisitionStore(engine)
            # Search, import and removal act on the same external transfers;
            # one set of per-transfer locks keeps them from interleaving.
            transfer_lifecycle = TransferLifecycle()
            organization_journal = FileOrganizationStore(engine)

            def organizing() -> tuple[LibraryTarget, ...]:
                return tuple(operation.target for operation in organization_journal.active())

            def publication_busy(target: LibraryTarget) -> str | None:
                if target in organizing():
                    return "the title's files are being organized"
                if target in removal.removing():
                    return "the title's files are being removed"
                return None

            def root_folder_of(target: LibraryTarget) -> str | None:
                location = organization_location(target)
                return None if location is None else location.root_path

            imports = ImportPlacement(
                module_for=module_for,
                policy_for=profiles.policy,
                download_clients=download_clients,
                store=acquisition_store,
                writes=writes,
                files=item_files,
                events=events,
                transfer_lifecycle=transfer_lifecycle,
                library_root=library_root,
                path_for=path_for,
                target_exists=target_exists,
                metadata_for=metadata_for,
                block_release=blocklist_store.block,
                remove_file=removal.remove_superseded,
                observe_status=reachability.observe,
                observe_transfer=stalls.observe,
                extra_files=extra_file_settings.current,
                remove_subtitles=removal.remove_subtitles,
                read_source=media_analysis.read_source,
                stored_media=media_analysis.stored_facts,
                journal=import_journal,
                root_for=root_folder_of,
                busy=publication_busy,
            )
            acquisition_removal = AcquisitionRemoval(
                download_clients=download_clients,
                events=events,
                files=item_files,
                store=acquisition_store,
                transfer_lifecycle=transfer_lifecycle,
                writes=writes,
                imports=imports.units,
            )
            acquisitions = AcquisitionService(
                judging=ReleaseJudge(
                    module_for=module_for,
                    policy_for=profiles.policy,
                    indexers=indexers,
                    store=acquisition_store,
                    files=item_files,
                    tag_ids_for=tags.tag_ids,
                    blocklist_for=blocklist_store.for_target,
                    size_limits_for=lambda target: quality_sizes.policy(target.owner),
                    metadata_for=metadata_for,
                    monitored_for=details.monitored_items,
                    pack_rule=season_pack_settings.current,
                    acquisition_enabled=media_types.acquisition_enabled_for,
                    require_enabled=media_types.require_enabled,
                ),
                file_facts=imports.file_facts,
                indexers=indexers,
                download_clients=download_clients,
                store=acquisition_store,
                writes=writes,
                transfer_lifecycle=transfer_lifecycle,
                events=events,
            )
            operation_store = SearchOperationStore(engine)
            # Before the job service ends every unfinished job, so a search
            # interrupted after dispatch keeps its "status unknown" message.
            # Recovery itself frees those searches in either order.
            operation_store.recover()
            jobs = JobService(JobStore(engine), writes)
            search_operations = SearchOperationCoordinator(
                operation_store, jobs, acquisitions, events=events
            )
            blocklist = BlocklistService(
                blocklist_store, writes, acquisitions, acquisition_removal, search_operations.submit
            )
            stalled_download_settings = StalledDownloadSettings(HostSettingsStore(engine))
            completed_download_settings = CompletedDownloadSettings(HostSettingsStore(engine))
            acquisition_monitor = AcquisitionMonitor(
                acquisitions,
                imports,
                reachability=reachability,
                stalls=StalledDownloads(
                    stalled_download_settings,
                    blocklist,
                    acquisition_removal,
                    stalls,
                    lambda identifier: import_journal.open_entry(identifier) is not None,
                    searched=lambda identifier: media_types.enabled(
                        acquisitions.get(identifier).target.owner
                    ),
                ),
                completed=CompletedDownloads(completed_download_settings, acquisition_removal),
                finish_retiring=partial(imports.units.finish_all, "retiring"),
            )

            import_notifications = ImportNotifications(
                compat_events, lambda: app.state.runtime, media_types
            )

            def dispatch_notification(event: ImportCompleted) -> None:
                notification = import_notifications.notification(event)
                if notification is not None:
                    notifiers.dispatch(notification)

            notification_subscription = events.subscribe(ImportCompleted, dispatch_notification)
            unmonitor_deleted_settings = UnmonitorDeletedSettings(HostSettingsStore(engine))
            missing_files = MissingFileScan(
                files,
                details,
                root_folders.get,
                organizing,
                removal.removing,
                lambda target: next(iter(target_modules(target)), None),
                unmonitor_deleted_settings,
                writes,
                import_journal.active_targets,
            )
            upgrades = UpgradeService(
                modules,
                files,
                profiles,
                acquisitions,
                details,
                target_modules,
                acquisition_enabled=media_types.acquisition_enabled_for,
                require_enabled=media_types.require_enabled,
                incomplete=IncompleteCheck(missing_files.scan, module_for),
            )
            # Automatic acquisition waits for a target's availability; a
            # search a person starts does not (ADR-0060).
            availability = AvailabilityGate(
                lambda target: (
                    None if (stored := target_metadata.get(target)) is None else stored.result
                )
            )
            search_sweep_settings = SearchSweepSettings(HostSettingsStore(engine))
            search_sweep = SearchSweep(
                media_types.acquirable_modules,
                upgrades,
                acquisitions,
                SearchSweepStore(engine),
                search_sweep_settings,
                availability=availability,
                indexers=indexers,
            )
            rss_sync_settings = RssSyncSettings(HostSettingsStore(engine))
            rss_sync = RssSync(
                modules,
                indexers,
                upgrades,
                acquisitions,
                tags.tag_ids,
                rss_sync_settings,
                availability=availability,
                pack_rule=season_pack_settings.current,
                acquisition_enabled=media_types.acquisition_enabled_for,
            )
            catalog_refresh = CatalogRefreshService(
                media_types.refreshers(),
                lambda: tuple(
                    presentation for module in modules() for presentation in module.presentations()
                ),
                metadata_providers,
                target_metadata,
                rescan=missing_files.scan,
                mark_checked=lambda targets, moment: writes.run(
                    lambda: target_metadata.mark_checked(targets, moment)
                ),
                require_enabled=media_types.require_enabled,
            )
            scheduler = TaskScheduler(
                ScheduledTaskStore(engine),
                (
                    search_sweep.task(),
                    rss_sync.task(),
                    catalog_refresh.task(),
                    media_analysis.task(),
                    RejectionRetention(acquisition_store, writes).task(),
                ),
            )
            # One index, shared by the rows that ask whether art exists and the
            # route that serves it, so a library page settles each folder once.
            local_posters = LocalPosterIndex()
            library_summaries = LibrarySummaryStore(
                engine,
                writes.run,
                media_types.all_modules,
                target_modules,
                detail_store,
                monitoring_store,
                item_files,
                target_metadata,
                default_profiles={
                    descriptor.owner: quality_catalog.default_profile(descriptor.quality_domain)
                    for descriptor in media_types.descriptors
                },
            )
            writes.on_before_commit(library_summaries.sync_in_transaction)
            reads = LibraryReadModel(
                modules,
                details,
                files,
                profiles,
                upgrades,
                acquisitions,
                target_metadata,
                local_posters,
                tags,
                target_modules,
                summaries=library_summaries,
                hidden=media_types.disabled_owners,
            )
            activity = ActivityLog(
                events,
                reads.named,
                indexer_name=indexers.display_name,
                client_name=download_clients.display_name,
            )
            activity.attach()
            file_organizations = FileOrganizationService(
                FileOrganizationStore(engine),
                jobs,
                writes,
                module_for,
                item_files.list,
                organization_location,
                lambda target, layout, suffix, item_keys, folder_depth: imports.import_destination(
                    target, layout, suffix, item_keys=item_keys, folder_depth=folder_depth
                ),
                lambda target, item_key: events.publish(ItemFileChanged(target, item_key)),
                imports.stored_file_facts,
                media_analysis.awaits_reading,
                partial(unfinished_import, import_journal),
            )
            cleanup_store = CleanupStore(engine)

            def cleanup_descriptor(target: LibraryTarget) -> CleanupDescriptor | None:
                module = media_types.module_for(target.owner, target.key)
                if module is None:
                    return None
                descriptors = module.cleanup_descriptors()
                return descriptors[0] if descriptors else None

            cleanup = CleanupService(
                cleanup_store,
                jobs,
                writes,
                media_servers.snapshot,
                media_servers.identity,
                modules,
                item_files.list,
                inventory=CleanupInventory(
                    cleanup_store.inventory_revision,
                    cleanup_store.changed_inventory,
                    cleanup_descriptor,
                    item_files.list,
                ),
                kinds_of=media_servers.capabilities,
                known_kinds=media_types.external_kinds,
                hidden=media_types.disabled_owners,
                require_enabled=media_types.require_enabled,
            )
            request_store = RequestStore(engine)
            accounts = AccountService(
                AccountStore(engine),
                writes,
                requests=RequestPolicy(
                    request_store, media_types.request_limits(), media_types.request_defaults
                ),
            )
            # What requesters looked up, apart from what the library asked.
            browsed = AnswerCache(lifetime=BROWSED_LIFETIME, size=BROWSED_HELD)
            title_requests = RequestService(
                accounts,
                request_store,
                RequestDefaultSettings(
                    HostSettingsStore(engine),
                    root_folders,
                    profiles,
                    {
                        kind.metadata_kind.value: kind.quality_domain
                        for kind in media_types.descriptors
                    },
                ),
                media_types,
                discovery,
                HeldTitleFinder(engine, target_metadata),
                details,
                files,
                writes,
                search_operations,
                availability,
                acquisitions.live,
                lambda: {*removal.removing(), *removal_runner.waiting()},
                answers=browsed,
            )
            request_browser = RequestBrowser(
                accounts,
                request_store,
                title_requests,
                metadata_providers,
                browsed,
                # A cache of its own, kept within a size: anyone may walk ids.
                ArtworkService(
                    database.parent / "request-artwork",
                    fetch=artwork_fetch,
                    max_bytes=BROWSED_ARTWORK_BYTES,
                ),
            )
            request_status = RequestStatusService(
                request_store,
                media_types,
                details,
                files,
                target_metadata,
                import_journal,
                acquisitions.live,
                search_operations.list_active,
            )
            host_runtime = Runtime(
                library,
                root_folders,
                DirectoryBrowser(library_root),
                details,
                TargetMonitoringService(
                    engine,
                    media_types.all_modules,
                    writes,
                    events,
                ),
                library_writes,
                target_metadata,
                profiles,
                formats,
                quality_sizes,
                files,
                removal,
                upgrades,
                indexers,
                download_clients,
                metadata_providers,
                media_servers,
                discovery,
                # Cached beside the database, which is the host's own data
                # directory: artwork is derived state that belongs with the
                # deployment it was fetched for, not with the installation.
                ArtworkService(database.parent / "artwork", fetch=artwork_fetch),
                PosterDirectory(metadata_providers, lambda: discovery.kinds),
                local_posters,
                notifiers,
                acquisitions,
                acquisition_monitor,
                jobs,
                search_operations,
                removal_runner,
                blocklist,
                reads,
                # Existence is asked of the read model rather than of a store:
                # a bulk edit addresses opaque targets, and only the modules
                # know which of them are real.
                BulkTargetEditService(details, profiles, reads.owned, writes),
                {
                    surface: IndexerProvisioning(
                        indexers,
                        CompatibilityIndexerStore(engine, surface=surface),
                        writes,
                        surface=surface,
                    )
                    for surface in surfaces()
                },
                CompatResourceStore(engine),
                CompatibilityTagStore(engine),
                tags,
                writes,
                lease,
                ManualImportService(
                    modules,
                    acquisitions,
                    imports,
                    profiles.policy,
                    files,
                    writes,
                    lambda: (
                        tuple(Path(folder.path) for folder in root_folders.list())
                        + (() if library_root is None else (library_root,))
                    ),
                    extra_files=extra_file_settings.current,
                    read_source=media_analysis.read_source,
                    all_modules=media_types.all_modules,
                    require_enabled=media_types.require_enabled,
                ),
                DiagnosticsService(
                    jobs,
                    providers,
                    root_folders.list,
                    lambda: _answer_database(engine),
                    database.parent,
                    redact,
                    plugin_problems=installed.problems,
                    indexer_backoff=indexers.unavailable_after_failures,
                    stuck_imports=imports.stuck_imports,
                    manual_imports=imports.unfinished_manual_imports,
                    file_analysis=lambda: (
                        media_analysis.settings.enabled(),
                        media_analysis.ffprobe_path(),
                    ),
                ),
                diagnostic_log,
                naming=naming,
                file_organizations=file_organizations,
                cleanup=cleanup,
                accounts=accounts,
                requests=request_store,
                title_requests=title_requests,
                request_status=request_status,
                request_browser=request_browser,
                preferences=InterfacePreferenceService(InterfacePreferenceStore(engine), writes),
                log_settings=log_settings,
                search_sweep=search_sweep,
                search_sweep_settings=search_sweep_settings,
                rss_sync=rss_sync,
                rss_sync_settings=rss_sync_settings,
                stalled_download_settings=stalled_download_settings,
                completed_download_settings=completed_download_settings,
                unmonitor_deleted_settings=unmonitor_deleted_settings,
                scene_numbering_settings=scene_numbering_settings,
                update_check_settings=update_check_settings,
                update_checker=update_checker,
                unused_transfers=UnusedTransfers(
                    download_clients, acquisition_removal, acquisition_removal
                ),
                extra_file_settings=extra_file_settings,
                season_pack_settings=season_pack_settings,
                media_analysis=media_analysis,
                catalog_refresh=catalog_refresh,
                scheduler=scheduler,
                activity=RecentActivity(
                    ActivityStore(engine), reads.named, hidden=media_types.disabled_owners
                ),
                availability_writes=media_types.availability_writes(),
                events=events,
                imports=imports,
                acquisition_removal=acquisition_removal,
                media_types=media_types,
                media_kinds=media_kinds,
            )
            app.state.runtime = host_runtime
            offer_default_metadata_sources(engine, writes, metadata_providers)
            offer_missed_quality_profiles(
                engine,
                writes,
                profiles,
                {
                    kind.owner: kind.quality_domain
                    for kind in media_types.descriptors
                    if kind.optional
                },
            )
            _log_startup(database, providers)
            if initial_admin is not None:
                _seed_first_admin(host_runtime.accounts, initial_admin)
            if host_runtime.accounts.setup_required():
                # In memory only: a restart issues a new code and the old dies.
                app.state.setup_code = generate_setup_code()
                _warn_open_first_run(web_url, app.state.setup_code)
            # Before the monitor, which would import over an unfinished one.
            imports.units.finish_all()
            acquisition_monitor.start()
            if health_check_interval is not None:
                health_monitor = HealthCheckMonitor(
                    host_runtime.diagnostics, interval=health_check_interval
                )
                health_monitor.start()
            if scheduled_tasks:
                # Imports queue files for analysis only on a host that runs
                # its own tasks; the hourly pass reads what others placed.
                analysis_subscriptions = media_analysis.subscribe(events)
                media_analysis.start()
                scheduler.start()
            yield
        finally:
            # A start that failed before the log handlers were attached still says
            # what preparation did, wherever the handlers there are let it.
            prepared_records.replay()
            # Quiesce producers before draining jobs. Keep the channel and
            # event subscribers available to work that is already admitted.
            if scheduler is not None:
                scheduler.stop()
            if health_monitor is not None:
                health_monitor.shutdown()
            if acquisition_monitor is not None:
                acquisition_monitor.shutdown()
            for statuses in queue_statuses.values():
                statuses.close()
            if removal_runner is not None:
                removal_runner.shutdown()
            if jobs is not None:
                jobs.shutdown()
            if scheduler is not None:
                scheduler.shutdown()
            if search_operations is not None:
                search_operations.shutdown()
            if notification_subscription is not None:
                events.unsubscribe(notification_subscription)
                notification_subscription = None
            if notifiers is not None:
                notifiers.drain_deliveries()
            for stop_startup in stop_plugin_startups:
                stop_startup()
            if installed is not None:
                installed.channel.shutdown()
            for join_startup in join_plugin_startups:
                join_startup()
            if media_analysis is not None:
                media_analysis.shutdown()
            for subscription in analysis_subscriptions:
                events.unsubscribe(subscription)
            analysis_subscriptions = ()
            if activity is not None:
                activity.detach()
            if engine is not None:
                engine.dispose()
            if log_files is not None:
                log_files.detach()
            if diagnostic_log is not None:
                diagnostic_log.detach()
            lease.close()

    app = contract.NativeApp(
        title="Solarr native API",
        version="1",
        lifespan=lifespan,
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )

    @app.get("/openapi.json", dependencies=[SignedIn], include_in_schema=False)
    def openapi_schema() -> dict[str, object]:
        return app.openapi()

    @app.exception_handler(ImportUnfinishedError)
    async def import_unfinished(_request: Request, error: ImportUnfinishedError) -> Response:
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(InstanceConflict)
    async def instance_conflict(_request: Request, error: InstanceConflict) -> Response:
        return JSONResponse({"detail": str(error)}, status_code=409)

    app.state.host_key = host_key
    # Ended by the server as it shuts down (solarr.server).
    app.state.change_feed = changes
    app.state.setup_code = None
    app.state.public_origin = public_origin

    # Failed sign-ins, per process (ADR-0054 Brute force).

    # Native routes, one router per domain. Since FastAPI 0.165 an
    # included router stays a lazy entry in app.routes; walk them with
    # fastapi.routing.iter_route_contexts. No two native paths can answer the
    # same request, so their order is free.
    app.include_router(accounts.build_router())
    app.include_router(acquisitions.build_router())
    app.include_router(blocklist.build_router())
    app.include_router(cleanup.build_router())
    app.include_router(diagnostics.build_router(database=database, started=started))
    app.include_router(change_feed.build_router(changes=changes, host_key=host_key))
    app.include_router(file_organization.build_router())
    app.include_router(item_files.build_router())
    app.include_router(library.build_router())
    app.include_router(library_removals.build_router())
    app.include_router(manual_import.build_router())
    app.include_router(metadata.build_router())
    app.include_router(naming.build_router())
    app.include_router(plugin_instances.build_router())
    app.include_router(quality.build_router())
    app.include_router(requests.build_router())
    app.include_router(resolve.build_router())
    app.include_router(root_folders.build_router())
    app.include_router(settings.build_router(host_key=host_key))
    app.include_router(tags.build_router())
    app.include_router(titles.build_router(events=events))
    app.include_router(views.build_router())

    # Compatibility transports run inside this host, over the same services and
    # write coordinator as the native adapter above — never over loopback HTTP.
    # The ecosystem authenticates by header or by query parameter depending on
    # the tool, so the credential comes from the kernel rather than one header.
    def compat_authenticated(request: Request) -> bool:
        return api_key_matches(request, credential(request))

    app.router.routes.extend(
        indexer_routes(
            lambda request, surface: runtime_of(request).provisioning[surface],
            compat_authenticated,
        )
    )
    app.router.routes.extend(compat_read_routes(database.parent, started, compat_authenticated))
    app.router.routes.extend(compat_tag_routes(runtime_of, compat_authenticated))
    # The library projection reads the same services the native adapter does;
    # `Runtime` is what a library read needs, so it is passed as itself.
    app.router.routes.extend(compat_library_routes(runtime_of, compat_authenticated))
    # The quality surfaces read and write the same profiles, formats and size
    # limits the native adapter does; `Runtime` is what each of them needs, so
    # it is passed as itself the way the library projection's is.
    app.router.routes.extend(compat_definition_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_naming_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_format_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_profile_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_write_routes(runtime_of, compat_authenticated, queue_statuses))
    app.router.routes.extend(compat_blocklist_routes(runtime_of, compat_authenticated))
    compat_events = CompatImportEvents(events, lambda: app.state.runtime)
    app.router.routes.extend(signalr_routes(compat_authenticated, compat_events.subscribe))
    # Registered after every compatibility resource, so it only answers paths no
    # surface serves — with upstream's bodiless 404 rather than FastAPI's.
    app.router.routes.extend(unrouted(surface) for surface in surfaces())
    # Upstream routes case-insensitively and ignores a trailing slash; the
    # ecosystem relies on both (docs/compat-scope-capture.md).
    app.add_middleware(NormalizedPaths)
    app.add_exception_handler(Exception, _unhandled)

    # FastAPI's frontend fallback is content-negotiated, so reserve the native
    # namespace explicitly: an HTML navigation typo under /api must remain an
    # API 404 rather than returning the application shell.
    @app.api_route(everything_under("/api"), methods=["GET", "HEAD"], include_in_schema=False)
    def unrouted_native(unrouted: str) -> None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no native route for {unrouted!r}")

    # This catch-all is deliberately last. It serves the first-party SPA while
    # leaving every native, compatibility, OpenAPI and SignalR route under its
    # owning adapter.
    _install_frontend(app, frontend_root)
    index_html = (
        frontend_root or Path(__file__).resolve().parents[1] / "web" / "client"
    ) / "index.html"
    app.add_middleware(
        SecurityHeaders,
        csp=content_security_policy(index_html if index_html.is_file() else None),
    )
    # Outside every layer that sets a header it reads, inside the body limit.
    app.add_middleware(ResponseCompression)
    # Outermost, so no other layer buffers a body before it is counted.
    app.add_middleware(BodyLimit)

    return app
