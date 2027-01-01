"""Host service graph construction for the Solarr composition root."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from sqlalchemy import Engine, text

from solarr.accounts.external import (
    ExternalAuthPolicy,
    ExternalSignInSwitch,
    ImportSource,
    QuickConnectStore,
)
from solarr.accounts.preferences import InterfacePreferenceService
from solarr.accounts.service import AccountService, InitialAdmin, RequestAllowance, RequestPolicy
from solarr.acquisition.availability import AvailabilityGate
from solarr.acquisition.blocklist import BlocklistEntry, BlocklistService
from solarr.acquisition.completed_downloads import CompletedDownloads, CompletedDownloadSettings
from solarr.acquisition.contract import TransferLifecycle
from solarr.acquisition.judging import ReleaseJudge
from solarr.acquisition.monitor import AcquisitionMonitor, ClientReachability
from solarr.acquisition.rejection_retention import RejectionRetention
from solarr.acquisition.repairs import IncompleteCheck
from solarr.acquisition.replacement import search_replacement
from solarr.acquisition.rss_sync import RssSync, RssSyncSettings
from solarr.acquisition.search_operations import SearchOperation, SearchOperationCoordinator
from solarr.acquisition.search_sweep import SearchSweep, SearchSweepSettings
from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.stalled_downloads import (
    StallClock,
    StalledDownloads,
    StalledDownloadSettings,
)
from solarr.acquisition.unused_transfers import UnusedTransfers
from solarr.acquisition.upgrades import ItemFileService, UpgradeService
from solarr.api.kernel import Runtime
from solarr.api.notifications import ImportNotifications
from solarr.api.root_folders.directory_listing import DirectoryBrowser
from solarr.compat.definitions import size_tables
from solarr.compat.import_events import CompatImportEvents
from solarr.compat.schema import surfaces
from solarr.events import (
    EventBus,
    EventSubscription,
    ImportCompleted,
    ItemFileChanged,
    MediaKindSwitched,
    RequestsSwitched,
)
from solarr.files.records import paths_of
from solarr.files.subtitle_files import ExtraFileSettings
from solarr.host import DatabaseLease, HostApiKey, WriteCoordinator
from solarr.imports.manual import ManualImportService
from solarr.imports.placement import ImportPlacement
from solarr.imports.removal import AcquisitionRemoval
from solarr.imports.unit import unfinished_import
from solarr.library.activity import ActivityLog, RecentActivity
from solarr.library.artwork import ArtworkService, Fetch, LocalPosterIndex, PosterDirectory
from solarr.library.catalog_refresh import CatalogRefreshService
from solarr.library.cleanup import CleanupInventory, CleanupService
from solarr.library.discovery import DiscoveryService, KindBinding
from solarr.library.file_organization import FileOrganizationService, ManagedLocation
from solarr.library.media_analysis import MediaAnalysisService, MediaAnalysisSettings
from solarr.library.media_server_updates import MediaServerUpdates
from solarr.library.media_types import (
    REQUEST_DEFAULTS,
    DefaultLibraryViews,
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
)
from solarr.library.target_removal import TargetRemovalService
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
    NumberingWrite,
    SeriesNumbering,
    TvModule,
)
from solarr.media.cleanup import CleanupDescriptor
from solarr.media_kinds import MediaKindSettings
from solarr.plugins.default_sources import (
    offer_kind_metadata_source,
    offer_kind_quality_profile,
)
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.indexers import IndexerService
from solarr.plugins.managed.startup import prepare as prepare_managed_plugins
from solarr.plugins.media_servers import MediaServerService, MediaServerUnreachable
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
from solarr.requests.browsing import (
    BROWSED_ARTWORK_BYTES,
    BROWSED_HELD,
    BROWSED_LIFETIME,
    RequestBrowser,
)
from solarr.requests.identity import HeldTitleFinder
from solarr.requests.resolve import OperatorResolveService
from solarr.requests.service import RequestService
from solarr.requests.settings import (
    RequestDefaultSettings,
    RequesterAllowanceDefaults,
    RequestSwitch,
)
from solarr.requests.status import RequestStatusService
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
    MediaServerUser,
    MetadataResult,
)


class _MediaServerIdentityAdapter:
    """Adapt layer-5 ``MediaServerService`` to layer-1 ``ExternalIdentityProvider``."""

    def __init__(self, servers: MediaServerService) -> None:
        self._servers = servers

    def import_sources(self) -> tuple[ImportSource, ...]:
        return tuple(
            ImportSource(
                key=status.instance.key,
                name=status.instance.name,
                plugin_id=status.instance.plugin_id,
                plugin_display_name=self._servers.plugin_display_name(status.instance.plugin_id),
                enabled=status.instance.enabled,
                status=status.status,
            )
            for status in self._servers.auth_sources()
        )

    def is_auth_capable(self, key: str) -> bool:
        return self._servers.is_auth_capable(key)

    def supports_quick_connect(self, key: str) -> bool:
        return self._servers.supports_quick_connect(key)

    def server_name(self, key: str) -> str | None:
        if not self._servers.is_auth_capable(key):
            return None
        try:
            return self._servers.get(key).instance.name
        except LookupError:
            return None

    def list_users(self, key: str) -> tuple[MediaServerUser, ...]:
        return self._servers.list_users(key)

    def authenticate_user(self, key: str, username: str, password: str) -> MediaServerUser | None:
        try:
            return self._servers.authenticate_user(key, username, password)
        except (LookupError, ValueError):
            raise MediaServerUnreachable(f"Could not reach {key}.", server_name=key) from None


logger = logging.getLogger("solarr.api")


@dataclass(frozen=True, slots=True)
class HostOptions:
    """Configuration passed into :func:`solarr.api.app.create_app`."""

    database: Path
    host_key: HostApiKey
    started: datetime
    events: EventBus
    compat_events: CompatImportEvents
    library_root: Path | None
    artwork_fetch: Fetch
    scene_numbering_fetch: XemFetch | None
    update_fetch: Callable[[], bytes] | None
    health_check_interval: float | None
    log_directory: Path | None
    scheduled_tasks: bool
    plugins: HostPlugins | None
    plugins_dir: Path | None
    stall_clock: Callable[[], float]
    initial_admin: InitialAdmin | None
    web_url: str | None


@dataclass
class HostResources:
    """Resources acquired during startup so shutdown tears down every live one."""

    lease: DatabaseLease
    prepared_records: HeldRecords
    engine: Engine | None = None
    installed: HostPlugins | None = None
    diagnostic_log: DiagnosticLog | None = None
    log_files: LogFiles | None = None
    health_monitor: HealthCheckMonitor | None = None
    scheduler: TaskScheduler | None = None
    analysis_subscriptions: tuple[EventSubscription, ...] = ()
    notification_subscription: EventSubscription | None = None
    activity: ActivityLog | None = None
    media_analysis: MediaAnalysisService | None = None
    jobs: JobService | None = None
    search_operations: SearchOperationCoordinator | None = None
    removal_runner: LibraryRemovalRunner | None = None
    acquisition_monitor: AcquisitionMonitor | None = None
    notifiers: NotifierService | None = None
    media_server_updates: MediaServerUpdates | None = None
    stop_plugin_startups: list[Callable[[], None]] = field(default_factory=list)
    join_plugin_startups: list[Callable[[], None]] = field(default_factory=list)
    providers: dict[str, ProviderSource] = field(default_factory=dict)


def _answer_database(engine: Engine) -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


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


def _build_media_types(
    library: LibraryStore,
    library_writes: LibraryWriteService,
    get_naming: Callable[[], NamingService],
) -> MediaTypeRegistry:
    """Single host registry of built-in media types (ADR-0089).

    Closures read ``get_naming()`` per call so a save names the next import
    without a restart; records are reread only once the catalog changed.
    """

    return MediaTypeRegistry(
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
                    "movie", get_naming().values("movie"), key=key
                ),
                discovery=KindBinding(
                    "movie",
                    library_writes.add_movie,
                    lambda metadata: get_naming().metadata_folder("movie", metadata),
                    {
                        stage.value: partial(library_writes.add_movie, minimum_availability=stage)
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
                request_variants=("anime",),
                request_default=REQUEST_DEFAULTS["tv"][1],
                request_word="TV",
                build_module=lambda key=None: library.module(
                    "tv", get_naming().values("tv"), key=key
                ),
                discovery=KindBinding(
                    "tv",
                    library_writes.add_series,
                    lambda metadata: get_naming().metadata_folder("tv", metadata),
                    prepare=library_writes.prepare_series,
                    numbering_prepares={
                        numbering.value: partial(library_writes.prepare_series, numbering=numbering)
                        for numbering in SeriesNumbering
                    },
                    quick_add=partial(
                        library_writes.add_series, fetch_mappings=lambda _tvdb_id: None
                    ),
                    after_quick_add=library_writes.populate_scene_numbers,
                    monitoring_choices={
                        choice.value: partial(episode_monitoring, choice)
                        for choice in EpisodeChoice
                    },
                ),
                remove_target=library.remove_tv,
                refresh_target=library_writes.refresh_series,
                numbering_write=NumberingWrite(
                    tuple(numbering.value for numbering in SeriesNumbering),
                    library.set_series_numbering,
                ),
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
                    "audiobook", get_naming().values("audiobook"), key=key
                ),
                discovery=KindBinding(
                    "audiobook",
                    library_writes.add_audiobook,
                    lambda metadata: get_naming().metadata_folder("audiobook", metadata),
                    disambiguated_folders=lambda metadata: AUDIOBOOK_NAMING.disambiguated_folders(
                        get_naming().values("audiobook"), metadata
                    ),
                ),
                remove_target=library.remove_audiobook,
                refresh_target=library_writes.refresh_audiobook,
                optional=True,
                label="Audiobooks",
                default_source="audible",
                cover_aspect="square",
                default_library_views=DefaultLibraryViews(
                    table_columns=("author", "narrator", "runtime", "year", "files", "monitored"),
                    list_facts=("author", "narrator", "runtime", "files", "missing"),
                    poster_facts=("author", "narrator", "runtime"),
                ),
            ),
        )
    )


def build_services(
    options: HostOptions,
    resources: HostResources,
    runtime_of_app: Callable[[], Runtime],
) -> Runtime:
    """Migrate the database, construct every service, and record teardown handles."""

    database = options.database
    events = options.events
    host_key = options.host_key

    migrate(database)
    engine = create_library_engine(database)
    resources.engine = engine

    with resources.prepared_records:
        installed = (
            options.plugins if options.plugins is not None else _host_plugins(options.plugins_dir)
        )
        resources.installed = installed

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
        fetch=(
            urlopen_thexem
            if options.scene_numbering_fetch is None
            else options.scene_numbering_fetch
        ),
    )
    update_check_settings = UpdateCheckSettings(HostSettingsStore(engine))
    update_checker = UpdateChecker(
        update_check_settings,
        fetch=fetch_github_releases if options.update_fetch is None else options.update_fetch,
    )
    library_writes = LibraryWriteService(
        engine, writes, events, scene_numbers=scene_numbering_client
    )
    target_metadata = TargetMetadataStore(engine)
    item_files = ItemFileStore(engine)
    tags = TagStore(engine)
    formats = CustomFormatService(CustomFormatStore(engine), writes, lambda: media_types.owners)
    registry = QualityRegistry()
    quality_catalog = QualityCatalog.default(registry)
    quality_sizes = QualitySizeService(QualitySizeStore(engine), writes, size_tables(registry))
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
            started=options.started,
        ),
    )
    resources.stop_plugin_startups.append(indexers.stop_startup)
    resources.join_plugin_startups.append(indexers.join_startup)
    download_clients = DownloadClientService(
        installed.download_clients,
        PluginInstanceStore(engine, kind=DOWNLOAD_CLIENT_KIND),
        writes,
        channel=installed.channel,
    )
    resources.stop_plugin_startups.append(download_clients.stop_startup)
    resources.join_plugin_startups.append(download_clients.join_startup)
    metadata_providers = MetadataProviderService(
        installed.metadata_providers,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        writes,
        channel=installed.channel,
    )
    resources.stop_plugin_startups.append(metadata_providers.stop_startup)
    resources.join_plugin_startups.append(metadata_providers.join_startup)
    media_servers = MediaServerService(
        installed.media_servers,
        PluginInstanceStore(engine, kind=MEDIA_SERVER_KIND),
        writes,
        channel=installed.channel,
    )
    resources.stop_plugin_startups.append(media_servers.stop_startup)
    resources.join_plugin_startups.append(media_servers.join_startup)
    notifiers = NotifierService(
        installed.notifiers,
        PluginInstanceStore(engine, kind=NOTIFIER_KIND),
        writes,
        channel=installed.channel,
    )
    resources.notifiers = notifiers
    resources.stop_plugin_startups.append(notifiers.stop_startup)
    resources.join_plugin_startups.append(notifiers.join_startup)
    providers: dict[str, ProviderSource] = {
        "indexer": indexers,
        "download-client": download_clients,
        "metadata-provider": metadata_providers,
        "media-server": media_servers,
        "notifier": notifiers,
    }
    resources.providers = providers
    # Redaction is applied where text is captured (ADR-0049), so it knows every
    # stored secret and the host's own key at that moment. The stored set is
    # reread only after a configuration write (or a key change) rather than for
    # every captured record.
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
    resources.diagnostic_log = diagnostic_log
    diagnostic_log.attach(logging.getLogger("solarr"))
    log_settings = LogSettings(HostSettingsStore(engine), None)
    if options.log_directory is not None:
        log_files = LogFiles(options.log_directory, redact)
        resources.log_files = log_files
        log_files.attach(logging.getLogger("solarr"), log_settings.level())
        log_settings = LogSettings(HostSettingsStore(engine), log_files)
    resources.prepared_records.replay()

    naming: NamingService
    media_types = _build_media_types(library, library_writes, lambda: naming)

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
    naming = NamingService(media_types.naming_schemes(), NamingSettingsStore(engine), writes)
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
    # Removing a target by its opaque owner is the same registry idea as the
    # builders and discovery bindings above: the library drops are stated once,
    # here, and `library/target_removal.py` reads no media kind to perform one. Built
    # before acquisitions, whose upgrades remove a superseded file through its
    # authorized unlink (ADR-0050).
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
    resources.removal_runner = removal_runner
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
    resources.media_analysis = media_analysis
    reachability = ClientReachability(download_clients.display_name)
    stalls = StallClock(options.stall_clock)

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

    def replace_blocked(entry: BlocklistEntry) -> None:
        target = entry.target
        if not media_types.acquisition_enabled_for(target.owner):
            return
        module = media_types.module_for(target.owner, target.key)
        if availability.held(module, target) is not None:
            return

        def submit_replacement(target: LibraryTarget, items: tuple[str, ...]) -> SearchOperation:
            def require_eligible() -> None:
                stored = detail_store.get(target)
                flags = details.monitored_items(target)
                if (stored is not None and not stored.monitored) or any(
                    flags.get(item) is False for item in items
                ):
                    raise ValueError(
                        "replacement search stopped because an item is no longer monitored"
                    )

            return search_operations.submit(target, items, require_eligible=require_eligible)

        search_replacement(
            entry, blocklist_store.for_target, upgrades, acquisitions, submit_replacement
        )

    imports = ImportPlacement(
        module_for=module_for,
        policy_for=profiles.policy,
        download_clients=download_clients,
        store=acquisition_store,
        writes=writes,
        files=item_files,
        events=events,
        transfer_lifecycle=transfer_lifecycle,
        library_root=options.library_root,
        path_for=path_for,
        target_exists=target_exists,
        metadata_for=metadata_for,
        block_release=blocklist_store.block,
        replace_blocked=replace_blocked,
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
    # Before the job service ends every unfinished job, so a search interrupted
    # after dispatch keeps its "status unknown" message. Recovery itself frees
    # those searches in either order.
    operation_store.recover()
    jobs = JobService(JobStore(engine), writes)
    resources.jobs = jobs
    search_operations = SearchOperationCoordinator(
        operation_store, jobs, acquisitions, events=events
    )
    resources.search_operations = search_operations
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
    resources.acquisition_monitor = acquisition_monitor

    import_notifications = ImportNotifications(options.compat_events, runtime_of_app, media_types)

    def dispatch_notification(event: ImportCompleted) -> None:
        notification = import_notifications.notification(event)
        if notification is not None:
            notifiers.dispatch(notification)

    resources.notification_subscription = events.subscribe(ImportCompleted, dispatch_notification)

    def changed_folder(target: LibraryTarget) -> tuple[str, str] | None:
        # A kind that is off says nothing, as in its notifications.
        if not media_types.enabled(target.owner) or not (path := path_for(target)):
            return None
        return media_types.get(target.owner).external_kind, path

    resources.media_server_updates = MediaServerUpdates(media_servers, changed_folder)
    resources.media_server_updates.subscribe(events)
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
    # Automatic acquisition waits for a target's availability; a search a
    # person starts does not (ADR-0060).
    availability = AvailabilityGate(
        lambda target: None if (stored := target_metadata.get(target)) is None else stored.result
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
    resources.scheduler = scheduler
    # One index, shared by the rows that ask whether art exists and the route
    # that serves it, so a library page settles each folder once.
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
    resources.activity = activity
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
    request_switch = RequestSwitch(
        HostSettingsStore(engine),
        writes,
        lambda: events.publish(RequestsSwitched()),
    )
    allowance_defaults = RequesterAllowanceDefaults(
        HostSettingsStore(engine),
        writes,
        {
            descriptor.metadata_kind.value: RequestAllowance(
                descriptor.metadata_kind.value,
                descriptor.request_default.allowed,
                descriptor.request_default.weekly_limit,
            )
            for descriptor in media_types.descriptors
        },
        lambda: events.publish(RequestsSwitched()),
    )
    external_sign_in_switch = ExternalSignInSwitch(HostSettingsStore(engine), writes)
    accounts = AccountService(
        AccountStore(engine),
        writes,
        requests=RequestPolicy(
            request_store,
            allowance_defaults.all_limits,
            lambda: allowance_defaults.for_kinds(
                tuple(
                    descriptor.metadata_kind.value
                    for descriptor in media_types.descriptors
                    if media_types.enabled(descriptor.owner)
                )
            ),
            enabled=request_switch.enabled,
        ),
        external=ExternalAuthPolicy(
            _MediaServerIdentityAdapter(media_servers),
            external_sign_in_switch,
        ),
    )
    quick_connect = QuickConnectStore()
    # What requesters looked up, apart from what the library asked.
    browsed = AnswerCache(lifetime=BROWSED_LIFETIME, size=BROWSED_HELD)

    def being_removed() -> set[LibraryTarget]:
        return {*removal.removing(), *removal_runner.waiting()}

    held_finder = HeldTitleFinder(engine, target_metadata)
    title_requests = RequestService(
        accounts,
        request_store,
        RequestDefaultSettings(
            HostSettingsStore(engine),
            root_folders,
            profiles,
            {kind.metadata_kind.value: kind.quality_domain for kind in media_types.descriptors},
            {kind.metadata_kind.value: kind.request_variants for kind in media_types.descriptors},
        ),
        media_types,
        discovery,
        held_finder,
        details,
        files,
        writes,
        search_operations,
        availability,
        acquisitions.live,
        being_removed,
        answers=browsed,
        enabled=request_switch.enabled,
        providers=metadata_providers,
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
        download_progress=stalls.progress,
    )
    operator_resolve = OperatorResolveService(
        media_types,
        metadata_providers,
        held_finder,
        request_status,
        being_removed,
        answers=browsed,
        bridge_cache=title_requests.bridge_cache,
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
            fetch=options.artwork_fetch,
            max_bytes=BROWSED_ARTWORK_BYTES,
        ),
        discovery,
        request_status,
        being_removed,
        target_metadata.poster_url,
        bridge_cache=title_requests.bridge_cache,
    )
    return Runtime(
        library,
        root_folders,
        DirectoryBrowser(options.library_root),
        details,
        TargetMonitoringService(engine, media_types.all_modules, writes, events),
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
        # Cached beside the database, which is the host's own data directory:
        # artwork is derived state that belongs with the deployment it was
        # fetched for, not with the installation.
        ArtworkService(database.parent / "artwork", fetch=options.artwork_fetch),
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
        # Existence is asked of the read model rather than of a store: a bulk
        # edit addresses opaque targets, and only the modules know which of
        # them are real.
        BulkTargetEditService(
            details, profiles, reads.owned, writes, media_types.numbering_writes()
        ),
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
        resources.lease,
        ManualImportService(
            modules,
            acquisitions,
            imports,
            profiles.policy,
            files,
            writes,
            lambda: (
                tuple(Path(folder.path) for folder in root_folders.list())
                + (() if options.library_root is None else (options.library_root,))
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
        quick_connect=quick_connect,
        requests=request_store,
        request_switch=request_switch,
        allowance_defaults=allowance_defaults,
        title_requests=title_requests,
        request_status=request_status,
        request_browser=request_browser,
        operator_resolve=operator_resolve,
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
        numbering_writes=media_types.numbering_writes(),
        events=events,
        imports=imports,
        acquisition_removal=acquisition_removal,
        media_types=media_types,
        media_kinds=media_kinds,
    )
