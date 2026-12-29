"""SQLite persistence for module-owned library records."""

from .accounts import AccountStore
from .acquisitions import (
    AcquisitionStore,
    SupersededAcquisitionError,
    TransferOwnershipError,
)
from .activity import ActivityCursor, ActivityKind, ActivityRow, ActivityStore
from .blocklist import BlocklistStore
from .cleanup import CleanupStore
from .compat import CompatibilityIndexer, CompatibilityIndexerStore
from .database import LibraryStore, OwnerStorageAdapter, create_library_engine, migrate
from .details import (
    ItemMonitoring,
    ItemMonitoringStore,
    TargetDetails,
    TargetDetailStore,
)
from .file_organization import FileOrganizationStore
from .files import ItemFileStore
from .folders import RootFolder, RootFolderStore, normalize_root_path
from .formats import CustomFormatStore
from .host_settings import HostSettingsStore
from .import_journal import (
    ImportJournalStore,
    JournalEntry,
    JournalPart,
    JournalPhase,
    ManualInventory,
    PartIdentity,
    SupersededPart,
)
from .imports import ImportMappingStore
from .jobs import JobStore
from .library_summaries import LibrarySummaryPage, LibrarySummaryRecord, LibrarySummaryStore
from .media_info import MediaInfoReading, MediaInfoStore
from .metadata import StoredTargetMetadata, TargetMetadataStore
from .new_host import is_new_host
from .plugins import PluginInstance, PluginInstanceStore
from .projection import (
    EPISODE,
    EPISODE_FILE,
    MOVIE,
    MOVIE_FILE,
    SERIES,
    CompatProjection,
    CompatResource,
    CompatResourceStore,
    native_item_key,
    native_target_key,
)
from .provider_status import ProviderStatus, ProviderStatusStore
from .quality import QualityProfileStore
from .quality_sizes import QualitySize, QualitySizeStore
from .requests import NewRequest, RequestStore, TitleRequest
from .scheduled_tasks import ScheduledTaskStore, SearchSweepStore, SweepBackoff, TaskRun
from .search_operations import SearchOperationStore
from .tags import (
    CompatibilityTag,
    CompatibilityTagStore,
    NativeTag,
    TagReferencedError,
    TagReferences,
    TagStore,
)

__all__ = [
    "EPISODE",
    "EPISODE_FILE",
    "MOVIE",
    "MOVIE_FILE",
    "SERIES",
    "AccountStore",
    "AcquisitionStore",
    "ActivityCursor",
    "ActivityKind",
    "ActivityRow",
    "ActivityStore",
    "BlocklistStore",
    "CleanupStore",
    "CompatProjection",
    "CompatResource",
    "CompatResourceStore",
    "CompatibilityIndexer",
    "CompatibilityIndexerStore",
    "CompatibilityTag",
    "CompatibilityTagStore",
    "CustomFormatStore",
    "FileOrganizationStore",
    "HostSettingsStore",
    "ImportJournalStore",
    "ImportMappingStore",
    "ItemFileStore",
    "ItemMonitoring",
    "ItemMonitoringStore",
    "JobStore",
    "JournalEntry",
    "JournalPart",
    "JournalPhase",
    "LibraryStore",
    "LibrarySummaryPage",
    "LibrarySummaryRecord",
    "LibrarySummaryStore",
    "ManualInventory",
    "MediaInfoReading",
    "MediaInfoStore",
    "NativeTag",
    "NewRequest",
    "OwnerStorageAdapter",
    "PartIdentity",
    "PluginInstance",
    "PluginInstanceStore",
    "ProviderStatus",
    "ProviderStatusStore",
    "QualityProfileStore",
    "QualitySize",
    "QualitySizeStore",
    "RequestStore",
    "RootFolder",
    "RootFolderStore",
    "ScheduledTaskStore",
    "SearchOperationStore",
    "SearchSweepStore",
    "StoredTargetMetadata",
    "SupersededAcquisitionError",
    "SupersededPart",
    "SweepBackoff",
    "TagReferencedError",
    "TagReferences",
    "TagStore",
    "TargetDetailStore",
    "TargetDetails",
    "TargetMetadataStore",
    "TaskRun",
    "TitleRequest",
    "TransferOwnershipError",
    "create_library_engine",
    "is_new_host",
    "migrate",
    "native_item_key",
    "native_target_key",
    "normalize_root_path",
]
