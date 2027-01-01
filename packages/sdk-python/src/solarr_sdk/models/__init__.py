"""Contains all the data models used in inputs/outputs"""

from .acquisition_body import AcquisitionBody
from .acquisition_release_response import AcquisitionReleaseResponse
from .acquisition_row_response import AcquisitionRowResponse
from .acquisition_transition_response import AcquisitionTransitionResponse
from .activity_event_response import ActivityEventResponse
from .activity_event_response_kind import ActivityEventResponseKind
from .activity_response import ActivityResponse
from .add_choices_model import AddChoicesModel
from .add_page_view_model import AddPageViewModel
from .add_page_view_model_kinds_type_0 import AddPageViewModelKindsType0
from .add_target_body import AddTargetBody
from .added_target_response import AddedTargetResponse
from .alias_body import AliasBody
from .api_key_response import ApiKeyResponse
from .api_key_response_source import ApiKeyResponseSource
from .assumed_language_response import AssumedLanguageResponse
from .audio_track_response import AudioTrackResponse
from .availability_body import AvailabilityBody
from .block_outcome_response import BlockOutcomeResponse
from .block_releases_body import BlockReleasesBody
from .block_releases_response import BlockReleasesResponse
from .blocklist_entry_response import BlocklistEntryResponse
from .blocklist_page_view_model import BlocklistPageViewModel
from .blocklist_page_view_model_page_size_type_0 import (
    BlocklistPageViewModelPageSizeType0,
)
from .bulk_edit_body import BulkEditBody
from .bulk_edit_outcome_response import BulkEditOutcomeResponse
from .bulk_edit_response import BulkEditResponse
from .bulk_removal_body import BulkRemovalBody
from .bulk_removal_response import BulkRemovalResponse
from .bulk_user_requests_body import BulkUserRequestsBody
from .calendar_page_view_model import CalendarPageViewModel
from .calendar_page_view_model_days_type_0 import CalendarPageViewModelDaysType0
from .calendar_page_view_model_view_type_0 import CalendarPageViewModelViewType0
from .calendar_row_response import CalendarRowResponse
from .calendar_row_response_state import CalendarRowResponseState
from .calendar_window_response import CalendarWindowResponse
from .change_event_response import ChangeEventResponse
from .cleanup_candidate_page_response import CleanupCandidatePageResponse
from .cleanup_candidate_response import CleanupCandidateResponse
from .cleanup_candidate_response_preset import CleanupCandidateResponsePreset
from .cleanup_candidate_response_status import CleanupCandidateResponseStatus
from .cleanup_candidate_response_verdict import CleanupCandidateResponseVerdict
from .cleanup_exclusion_body import CleanupExclusionBody
from .cleanup_exclusion_response import CleanupExclusionResponse
from .cleanup_page_view_model import CleanupPageViewModel
from .cleanup_page_view_model_direction_type_0 import CleanupPageViewModelDirectionType0
from .cleanup_page_view_model_page_size_type_0 import CleanupPageViewModelPageSizeType0
from .cleanup_page_view_model_preset_type_0 import CleanupPageViewModelPresetType0
from .cleanup_page_view_model_sort_type_0 import CleanupPageViewModelSortType0
from .cleanup_page_view_model_status_type_0 import CleanupPageViewModelStatusType0
from .cleanup_scan_body import CleanupScanBody
from .cleanup_scan_response import CleanupScanResponse
from .cleanup_scan_response_state import CleanupScanResponseState
from .cleanup_scans_response import CleanupScansResponse
from .cleanup_target_body import CleanupTargetBody
from .cleanup_target_response import CleanupTargetResponse
from .coded_problem_detail import CodedProblemDetail
from .completed_downloads_body import CompletedDownloadsBody
from .completed_downloads_response import CompletedDownloadsResponse
from .custom_format_export_response import CustomFormatExportResponse
from .custom_format_import_response import CustomFormatImportResponse
from .custom_format_response import CustomFormatResponse
from .custom_format_translation_response import CustomFormatTranslationResponse
from .cutoff_unmet_response import CutoffUnmetResponse
from .default_allowance_body import DefaultAllowanceBody
from .default_allowances_body import DefaultAllowancesBody
from .default_library_views_response import DefaultLibraryViewsResponse
from .details_body import DetailsBody
from .diagnostic_entry_page_response import DiagnosticEntryPageResponse
from .diagnostic_entry_response import DiagnosticEntryResponse
from .diagnostic_entry_response_level import DiagnosticEntryResponseLevel
from .directory_entry_response import DirectoryEntryResponse
from .directory_listing_response import DirectoryListingResponse
from .discover_requestable_response import DiscoverRequestableResponse
from .discovery_feed import DiscoveryFeed
from .disk_location_response import DiskLocationResponse
from .disk_location_response_kind import DiskLocationResponseKind
from .disk_space_response import DiskSpaceResponse
from .display_preferences_model import DisplayPreferencesModel
from .display_preferences_model_date_style_type_0 import (
    DisplayPreferencesModelDateStyleType0,
)
from .display_preferences_model_first_day_of_week_type_0 import (
    DisplayPreferencesModelFirstDayOfWeekType0,
)
from .display_preferences_model_hour_cycle_type_0 import (
    DisplayPreferencesModelHourCycleType0,
)
from .display_preferences_model_long_date_style_type_0 import (
    DisplayPreferencesModelLongDateStyleType0,
)
from .download_status_response import DownloadStatusResponse
from .download_telemetry_response import DownloadTelemetryResponse
from .duplicate_reconciliation_response import DuplicateReconciliationResponse
from .duplicate_transfer_response import DuplicateTransferResponse
from .edited_alias_body import EditedAliasBody
from .edition_body import EditionBody
from .entry_level import EntryLevel
from .episode_body import EpisodeBody
from .exported_format_response import ExportedFormatResponse
from .exported_format_response_document import ExportedFormatResponseDocument
from .external_link_response import ExternalLinkResponse
from .external_sign_in_option_response import ExternalSignInOptionResponse
from .external_sign_in_settings_body import ExternalSignInSettingsBody
from .external_sign_in_settings_response import ExternalSignInSettingsResponse
from .extra_files_body import ExtraFilesBody
from .extra_files_response import ExtraFilesResponse
from .file_organization_apply_body import FileOrganizationApplyBody
from .file_organization_entry_response import FileOrganizationEntryResponse
from .file_organization_entry_response_status import FileOrganizationEntryResponseStatus
from .file_organization_operation_response import FileOrganizationOperationResponse
from .file_organization_operation_response_state import (
    FileOrganizationOperationResponseState,
)
from .file_organization_operations_response import FileOrganizationOperationsResponse
from .file_organization_preview_body import FileOrganizationPreviewBody
from .file_organization_target_body import FileOrganizationTargetBody
from .file_organization_target_response import FileOrganizationTargetResponse
from .file_removal_outcome_response import FileRemovalOutcomeResponse
from .file_removal_outcome_response_status import FileRemovalOutcomeResponseStatus
from .format_body import FormatBody
from .format_export_body import FormatExportBody
from .format_import_body import FormatImportBody
from .format_import_body_documents_item import FormatImportBodyDocumentsItem
from .format_test_body import FormatTestBody
from .format_test_response import FormatTestResponse
from .format_verdict_response import FormatVerdictResponse
from .grab_body import GrabBody
from .health_check_response import HealthCheckResponse
from .health_check_response_category import HealthCheckResponseCategory
from .health_check_response_status import HealthCheckResponseStatus
from .health_report_response import HealthReportResponse
from .health_response import HealthResponse
from .health_run_response import HealthRunResponse
from .held_target_response import HeldTargetResponse
from .history_page_view_model import HistoryPageViewModel
from .history_page_view_model_page_size_type_0 import HistoryPageViewModelPageSizeType0
from .history_row_response import HistoryRowResponse
from .host_status_response import HostStatusResponse
from .http_validation_error import HTTPValidationError
from .import_candidate_response import ImportCandidateResponse
from .import_candidate_response_status import ImportCandidateResponseStatus
from .import_failure_response import ImportFailureResponse
from .import_source_response import ImportSourceResponse
from .import_users_body import ImportUsersBody
from .import_users_body_role_type_0 import ImportUsersBodyRoleType0
from .imported_format_response import ImportedFormatResponse
from .indexer_status_response import IndexerStatusResponse
from .instance_body import InstanceBody
from .instance_body_configuration import InstanceBodyConfiguration
from .instance_test_body import InstanceTestBody
from .instance_test_body_configuration import InstanceTestBodyConfiguration
from .instance_test_response import InstanceTestResponse
from .instance_update_body import InstanceUpdateBody
from .instance_update_body_configuration import InstanceUpdateBodyConfiguration
from .interface_preferences_patch import InterfacePreferencesPatch
from .interface_preferences_response import InterfacePreferencesResponse
from .interpretation_response import InterpretationResponse
from .item_description_response import ItemDescriptionResponse
from .item_file_part_response import ItemFilePartResponse
from .item_file_part_response_role import ItemFilePartResponseRole
from .item_file_response import ItemFileResponse
from .item_group_response import ItemGroupResponse
from .item_media_part_response import ItemMediaPartResponse
from .item_media_part_response_state import ItemMediaPartResponseState
from .item_media_response import ItemMediaResponse
from .item_media_response_state import ItemMediaResponseState
from .item_row_response import ItemRowResponse
from .library_field_response import LibraryFieldResponse
from .library_page_view_model import LibraryPageViewModel
from .library_page_view_model_sort_type_0 import LibraryPageViewModelSortType0
from .library_preferences_patch import LibraryPreferencesPatch
from .library_preferences_patch_default_layout_type_0 import (
    LibraryPreferencesPatchDefaultLayoutType0,
)
from .library_preferences_patch_views_by_kind_type_0 import (
    LibraryPreferencesPatchViewsByKindType0,
)
from .library_preferences_response import LibraryPreferencesResponse
from .library_preferences_response_default_layout_type_0 import (
    LibraryPreferencesResponseDefaultLayoutType0,
)
from .library_preferences_response_views_by_kind import (
    LibraryPreferencesResponseViewsByKind,
)
from .library_removal_response import LibraryRemovalResponse
from .library_removal_response_state import LibraryRemovalResponseState
from .library_removal_title_response import LibraryRemovalTitleResponse
from .library_removal_title_response_state import LibraryRemovalTitleResponseState
from .library_resolve_batch_body import LibraryResolveBatchBody
from .library_resolve_batch_item import LibraryResolveBatchItem
from .library_resolve_batch_match_response import LibraryResolveBatchMatchResponse
from .library_resolve_batch_match_response_status import (
    LibraryResolveBatchMatchResponseStatus,
)
from .library_resolve_batch_response import LibraryResolveBatchResponse
from .library_resolve_response import LibraryResolveResponse
from .library_resolve_response_unavailable_reason_type_0 import (
    LibraryResolveResponseUnavailableReasonType0,
)
from .library_row_response import LibraryRowResponse
from .library_views_options import LibraryViewsOptions
from .library_views_response import LibraryViewsResponse
from .link_user_body import LinkUserBody
from .list_view_options import ListViewOptions
from .list_view_options_facts_type_0_item import ListViewOptionsFactsType0Item
from .list_view_response import ListViewResponse
from .list_view_response_facts_type_0_item import ListViewResponseFactsType0Item
from .listed_request_response import ListedRequestResponse
from .listed_request_response_cover_aspect import ListedRequestResponseCoverAspect
from .listed_request_response_status import ListedRequestResponseStatus
from .log_file_response import LogFileResponse
from .log_level import LogLevel
from .log_settings_body import LogSettingsBody
from .log_settings_response import LogSettingsResponse
from .log_settings_response_level import LogSettingsResponseLevel
from .manual_import_body import ManualImportBody
from .manual_import_candidate_response import ManualImportCandidateResponse
from .manual_import_file_body import ManualImportFileBody
from .manual_import_file_response import ManualImportFileResponse
from .manual_import_file_response_match import ManualImportFileResponseMatch
from .manual_import_part_response import ManualImportPartResponse
from .manual_import_preview_response import ManualImportPreviewResponse
from .manual_import_preview_response_status import ManualImportPreviewResponseStatus
from .manual_import_reading_response import ManualImportReadingResponse
from .manual_import_result_response import ManualImportResultResponse
from .manual_import_result_response_status import ManualImportResultResponseStatus
from .manual_import_run_response import ManualImportRunResponse
from .manual_import_scan_response import ManualImportScanResponse
from .media_analysis_body import MediaAnalysisBody
from .media_analysis_response import MediaAnalysisResponse
from .media_facts_response import MediaFactsResponse
from .media_kind_body import MediaKindBody
from .media_kind_response import MediaKindResponse
from .media_kind_response_cover_aspect import MediaKindResponseCoverAspect
from .metadata_alternate_title_response import MetadataAlternateTitleResponse
from .metadata_candidate_response import MetadataCandidateResponse
from .metadata_identifier_response import MetadataIdentifierResponse
from .metadata_rating_response import MetadataRatingResponse
from .minimum_availability import MinimumAvailability
from .monitoring_action_response import MonitoringActionResponse
from .monitoring_action_response_preset import MonitoringActionResponsePreset
from .monitoring_body import MonitoringBody
from .monitoring_body_items import MonitoringBodyItems
from .monitoring_body_preset_type_0 import MonitoringBodyPresetType0
from .monitoring_response import MonitoringResponse
from .movie_body import MovieBody
from .movie_edition_response import MovieEditionResponse
from .movie_response import MovieResponse
from .naming_body import NamingBody
from .naming_body_values import NamingBodyValues
from .naming_example_response import NamingExampleResponse
from .naming_field_response import NamingFieldResponse
from .naming_field_response_role import NamingFieldResponseRole
from .naming_preview_response import NamingPreviewResponse
from .naming_preview_response_problems import NamingPreviewResponseProblems
from .naming_preview_response_values import NamingPreviewResponseValues
from .naming_scheme_response import NamingSchemeResponse
from .naming_settings_response import NamingSettingsResponse
from .naming_token_response import NamingTokenResponse
from .new_requester_response import NewRequesterResponse
from .notice_preferences_patch import NoticePreferencesPatch
from .notice_preferences_patch_muted_type_0_item import (
    NoticePreferencesPatchMutedType0Item,
)
from .notice_preferences_response import NoticePreferencesResponse
from .notice_preferences_response_muted_item import NoticePreferencesResponseMutedItem
from .numbering_body import NumberingBody
from .overview_response import OverviewResponse
from .own_request_response import OwnRequestResponse
from .own_request_response_cover_aspect import OwnRequestResponseCoverAspect
from .own_request_response_status import OwnRequestResponseStatus
from .pack_upgrade_mode import PackUpgradeMode
from .page_envelope_blocklist_entry_response import PageEnvelopeBlocklistEntryResponse
from .page_envelope_history_row_response import PageEnvelopeHistoryRowResponse
from .page_envelope_library_row_response import PageEnvelopeLibraryRowResponse
from .page_envelope_queue_row_response import PageEnvelopeQueueRowResponse
from .page_envelope_wanted_row_response import PageEnvelopeWantedRowResponse
from .page_envelope_wanted_title_response import PageEnvelopeWantedTitleResponse
from .page_views_model import PageViewsModel
from .parsed_episodes_response import ParsedEpisodesResponse
from .parsed_quality_response import ParsedQualityResponse
from .part_removal_outcome_response import PartRemovalOutcomeResponse
from .part_removal_outcome_response_status import PartRemovalOutcomeResponseStatus
from .password_change_body import PasswordChangeBody
from .plugin_instance_response import PluginInstanceResponse
from .plugin_instance_response_configuration import PluginInstanceResponseConfiguration
from .plugin_manifest_response import PluginManifestResponse
from .plugin_manifest_response_configuration_schema import (
    PluginManifestResponseConfigurationSchema,
)
from .poster_view_options import PosterViewOptions
from .poster_view_options_facts_type_0_item import PosterViewOptionsFactsType0Item
from .poster_view_options_size_type_0 import PosterViewOptionsSizeType0
from .poster_view_response import PosterViewResponse
from .poster_view_response_facts_type_0_item import PosterViewResponseFactsType0Item
from .poster_view_response_size_type_0 import PosterViewResponseSizeType0
from .problem import Problem
from .profile_assignment_body import ProfileAssignmentBody
from .profile_body import ProfileBody
from .profile_body_format_scores import ProfileBodyFormatScores
from .quality_assignment_response import QualityAssignmentResponse
from .quality_definition_response import QualityDefinitionResponse
from .quality_profile_response import QualityProfileResponse
from .quality_profile_response_format_scores import QualityProfileResponseFormatScores
from .quality_size_body import QualitySizeBody
from .quality_size_response import QualitySizeResponse
from .queue_page_view_model import QueuePageViewModel
from .queue_page_view_model_page_size_type_0 import QueuePageViewModelPageSizeType0
from .queue_row_response import QueueRowResponse
from .quick_connect_poll_body import QuickConnectPollBody
from .quick_connect_poll_response import QuickConnectPollResponse
from .quick_connect_poll_response_status import QuickConnectPollResponseStatus
from .quick_connect_start_body import QuickConnectStartBody
from .quick_connect_start_response import QuickConnectStartResponse
from .refresh_response import RefreshResponse
from .rejected_release_response import RejectedReleaseResponse
from .rejected_release_response_category import RejectedReleaseResponseCategory
from .release_candidate_response import ReleaseCandidateResponse
from .release_candidate_response_category_type_0 import (
    ReleaseCandidateResponseCategoryType0,
)
from .release_response import ReleaseResponse
from .remaining_requests_response import RemainingRequestsResponse
from .remaining_requests_response_cover_aspect import (
    RemainingRequestsResponseCoverAspect,
)
from .remove_transfers_body import RemoveTransfersBody
from .removed_acquisition_response import RemovedAcquisitionResponse
from .removed_item_file_response import RemovedItemFileResponse
from .removed_item_file_response_status import RemovedItemFileResponseStatus
from .removed_response import RemovedResponse
from .removed_series_alias_response import RemovedSeriesAliasResponse
from .removed_target_response import RemovedTargetResponse
from .removed_transfer_response import RemovedTransferResponse
from .removed_transfers_response import RemovedTransfersResponse
from .removed_user_response import RemovedUserResponse
from .request_allowance_body import RequestAllowanceBody
from .request_allowance_response import RequestAllowanceResponse
from .request_candidate_response import RequestCandidateResponse
from .request_candidate_response_cover_aspect import RequestCandidateResponseCoverAspect
from .request_candidate_response_request_status_type_0 import (
    RequestCandidateResponseRequestStatusType0,
)
from .request_date_response import RequestDateResponse
from .request_defaults_body import RequestDefaultsBody
from .request_defaults_response import RequestDefaultsResponse
from .request_holding_response import RequestHoldingResponse
from .request_holding_response_status import RequestHoldingResponseStatus
from .request_removed_response import RequestRemovedResponse
from .request_variant_defaults_response import RequestVariantDefaultsResponse
from .requestable_cast_member_response import RequestableCastMemberResponse
from .requestable_collection_response import RequestableCollectionResponse
from .requestable_crew_member_response import RequestableCrewMemberResponse
from .requestable_part_item_response import RequestablePartItemResponse
from .requestable_part_response import RequestablePartResponse
from .requestable_person_credit_response import RequestablePersonCreditResponse
from .requestable_person_credit_response_department import (
    RequestablePersonCreditResponseDepartment,
)
from .requestable_person_response import RequestablePersonResponse
from .requestable_title_explore_response import RequestableTitleExploreResponse
from .requestable_title_response import RequestableTitleResponse
from .requestable_title_response_cover_aspect import RequestableTitleResponseCoverAspect
from .requests_enabled_body import RequestsEnabledBody
from .requests_enabled_response import RequestsEnabledResponse
from .requests_page_view_model import RequestsPageViewModel
from .resolution_response import ResolutionResponse
from .resolve_body import ResolveBody
from .resolved_claim_response import ResolvedClaimResponse
from .revision_response import RevisionResponse
from .root_folder_body import RootFolderBody
from .root_folder_name_body import RootFolderNameBody
from .root_folder_response import RootFolderResponse
from .rss_sync_body import RssSyncBody
from .rss_sync_response import RssSyncResponse
from .scene_number_body import SceneNumberBody
from .scene_number_body_source_type_0 import SceneNumberBodySourceType0
from .scene_number_response import SceneNumberResponse
from .scene_number_response_source import SceneNumberResponseSource
from .scene_numbering_body import SceneNumberingBody
from .scene_numbering_settings_response import SceneNumberingSettingsResponse
from .search_answer_response import SearchAnswerResponse
from .search_operation_response import SearchOperationResponse
from .search_operation_response_outcome import SearchOperationResponseOutcome
from .search_operation_response_phase import SearchOperationResponsePhase
from .search_sweep_body import SearchSweepBody
from .search_sweep_response import SearchSweepResponse
from .season_packs_body import SeasonPacksBody
from .season_packs_response import SeasonPacksResponse
from .series_alias_response import SeriesAliasResponse
from .series_aliases_body import SeriesAliasesBody
from .series_aliases_response import SeriesAliasesResponse
from .series_body import SeriesBody
from .series_episode_response import SeriesEpisodeResponse
from .series_response import SeriesResponse
from .series_scene_numbers_body import SeriesSceneNumbersBody
from .series_scene_numbers_response import SeriesSceneNumbersResponse
from .series_title_holder_response import SeriesTitleHolderResponse
from .series_title_response import SeriesTitleResponse
from .session_body import SessionBody
from .session_response import SessionResponse
from .session_response_permissions_item import SessionResponsePermissionsItem
from .session_response_principal_type_0 import SessionResponsePrincipalType0
from .session_user_response import SessionUserResponse
from .session_user_response_auth_source import SessionUserResponseAuthSource
from .session_user_response_role import SessionUserResponseRole
from .shell_preferences_model import ShellPreferencesModel
from .shell_preferences_model_start_page_type_0 import (
    ShellPreferencesModelStartPageType0,
)
from .specification_body import SpecificationBody
from .specification_body_parameters import SpecificationBodyParameters
from .specification_loss_response import SpecificationLossResponse
from .specification_response import SpecificationResponse
from .specification_response_parameters import SpecificationResponseParameters
from .specification_verdict_response import SpecificationVerdictResponse
from .specification_verdict_response_parameters import (
    SpecificationVerdictResponseParameters,
)
from .stalled_downloads_body import StalledDownloadsBody
from .stalled_downloads_response import StalledDownloadsResponse
from .subtitle_track_response import SubtitleTrackResponse
from .table_view_options import TableViewOptions
from .table_view_options_columns_type_0_item import TableViewOptionsColumnsType0Item
from .table_view_response import TableViewResponse
from .table_view_response_columns_type_0_item import TableViewResponseColumnsType0Item
from .tag_assignment_body import TagAssignmentBody
from .tag_assignment_response import TagAssignmentResponse
from .tag_body import TagBody
from .tag_removed_response import TagRemovedResponse
from .tag_response import TagResponse
from .target_availability_response import TargetAvailabilityResponse
from .target_details_response import TargetDetailsResponse
from .target_metadata_response import TargetMetadataResponse
from .target_numbering_response import TargetNumberingResponse
from .target_removal_outcome_response import TargetRemovalOutcomeResponse
from .target_row_response import TargetRowResponse
from .tested_release_response import TestedReleaseResponse
from .title_removed_response import TitleRemovedResponse
from .title_removed_response_kind import TitleRemovedResponseKind
from .title_request_body import TitleRequestBody
from .transfer_body import TransferBody
from .translated_format_response import TranslatedFormatResponse
from .unavailable_kind_response import UnavailableKindResponse
from .unblock_releases_body import UnblockReleasesBody
from .unblock_releases_response import UnblockReleasesResponse
from .unlink_user_body import UnlinkUserBody
from .unlisted_client_response import UnlistedClientResponse
from .unmonitor_deleted_body import UnmonitorDeletedBody
from .unmonitor_deleted_response import UnmonitorDeletedResponse
from .unused_transfer_response import UnusedTransferResponse
from .unused_transfers_response import UnusedTransfersResponse
from .update_check_body import UpdateCheckBody
from .update_check_settings_response import UpdateCheckSettingsResponse
from .update_report_response import UpdateReportResponse
from .update_report_response_status import UpdateReportResponseStatus
from .user_body import UserBody
from .user_body_role import UserBodyRole
from .user_response import UserResponse
from .user_response_auth_source import UserResponseAuthSource
from .user_response_role import UserResponseRole
from .user_update_body import UserUpdateBody
from .user_update_body_role_type_0 import UserUpdateBodyRoleType0
from .validation_error import ValidationError
from .validation_error_context import ValidationErrorContext
from .video_track_response import VideoTrackResponse
from .wanted_page_view_model import WantedPageViewModel
from .wanted_page_view_model_page_size_type_0 import WantedPageViewModelPageSizeType0
from .wanted_row_response import WantedRowResponse
from .wanted_title_response import WantedTitleResponse

__all__ = (
    "AcquisitionBody",
    "AcquisitionReleaseResponse",
    "AcquisitionRowResponse",
    "AcquisitionTransitionResponse",
    "ActivityEventResponse",
    "ActivityEventResponseKind",
    "ActivityResponse",
    "AddChoicesModel",
    "AddedTargetResponse",
    "AddPageViewModel",
    "AddPageViewModelKindsType0",
    "AddTargetBody",
    "AliasBody",
    "ApiKeyResponse",
    "ApiKeyResponseSource",
    "AssumedLanguageResponse",
    "AudioTrackResponse",
    "AvailabilityBody",
    "BlocklistEntryResponse",
    "BlocklistPageViewModel",
    "BlocklistPageViewModelPageSizeType0",
    "BlockOutcomeResponse",
    "BlockReleasesBody",
    "BlockReleasesResponse",
    "BulkEditBody",
    "BulkEditOutcomeResponse",
    "BulkEditResponse",
    "BulkRemovalBody",
    "BulkRemovalResponse",
    "BulkUserRequestsBody",
    "CalendarPageViewModel",
    "CalendarPageViewModelDaysType0",
    "CalendarPageViewModelViewType0",
    "CalendarRowResponse",
    "CalendarRowResponseState",
    "CalendarWindowResponse",
    "ChangeEventResponse",
    "CleanupCandidatePageResponse",
    "CleanupCandidateResponse",
    "CleanupCandidateResponsePreset",
    "CleanupCandidateResponseStatus",
    "CleanupCandidateResponseVerdict",
    "CleanupExclusionBody",
    "CleanupExclusionResponse",
    "CleanupPageViewModel",
    "CleanupPageViewModelDirectionType0",
    "CleanupPageViewModelPageSizeType0",
    "CleanupPageViewModelPresetType0",
    "CleanupPageViewModelSortType0",
    "CleanupPageViewModelStatusType0",
    "CleanupScanBody",
    "CleanupScanResponse",
    "CleanupScanResponseState",
    "CleanupScansResponse",
    "CleanupTargetBody",
    "CleanupTargetResponse",
    "CodedProblemDetail",
    "CompletedDownloadsBody",
    "CompletedDownloadsResponse",
    "CustomFormatExportResponse",
    "CustomFormatImportResponse",
    "CustomFormatResponse",
    "CustomFormatTranslationResponse",
    "CutoffUnmetResponse",
    "DefaultAllowanceBody",
    "DefaultAllowancesBody",
    "DefaultLibraryViewsResponse",
    "DetailsBody",
    "DiagnosticEntryPageResponse",
    "DiagnosticEntryResponse",
    "DiagnosticEntryResponseLevel",
    "DirectoryEntryResponse",
    "DirectoryListingResponse",
    "DiscoverRequestableResponse",
    "DiscoveryFeed",
    "DiskLocationResponse",
    "DiskLocationResponseKind",
    "DiskSpaceResponse",
    "DisplayPreferencesModel",
    "DisplayPreferencesModelDateStyleType0",
    "DisplayPreferencesModelFirstDayOfWeekType0",
    "DisplayPreferencesModelHourCycleType0",
    "DisplayPreferencesModelLongDateStyleType0",
    "DownloadStatusResponse",
    "DownloadTelemetryResponse",
    "DuplicateReconciliationResponse",
    "DuplicateTransferResponse",
    "EditedAliasBody",
    "EditionBody",
    "EntryLevel",
    "EpisodeBody",
    "ExportedFormatResponse",
    "ExportedFormatResponseDocument",
    "ExternalLinkResponse",
    "ExternalSignInOptionResponse",
    "ExternalSignInSettingsBody",
    "ExternalSignInSettingsResponse",
    "ExtraFilesBody",
    "ExtraFilesResponse",
    "FileOrganizationApplyBody",
    "FileOrganizationEntryResponse",
    "FileOrganizationEntryResponseStatus",
    "FileOrganizationOperationResponse",
    "FileOrganizationOperationResponseState",
    "FileOrganizationOperationsResponse",
    "FileOrganizationPreviewBody",
    "FileOrganizationTargetBody",
    "FileOrganizationTargetResponse",
    "FileRemovalOutcomeResponse",
    "FileRemovalOutcomeResponseStatus",
    "FormatBody",
    "FormatExportBody",
    "FormatImportBody",
    "FormatImportBodyDocumentsItem",
    "FormatTestBody",
    "FormatTestResponse",
    "FormatVerdictResponse",
    "GrabBody",
    "HealthCheckResponse",
    "HealthCheckResponseCategory",
    "HealthCheckResponseStatus",
    "HealthReportResponse",
    "HealthResponse",
    "HealthRunResponse",
    "HeldTargetResponse",
    "HistoryPageViewModel",
    "HistoryPageViewModelPageSizeType0",
    "HistoryRowResponse",
    "HostStatusResponse",
    "HTTPValidationError",
    "ImportCandidateResponse",
    "ImportCandidateResponseStatus",
    "ImportedFormatResponse",
    "ImportFailureResponse",
    "ImportSourceResponse",
    "ImportUsersBody",
    "ImportUsersBodyRoleType0",
    "IndexerStatusResponse",
    "InstanceBody",
    "InstanceBodyConfiguration",
    "InstanceTestBody",
    "InstanceTestBodyConfiguration",
    "InstanceTestResponse",
    "InstanceUpdateBody",
    "InstanceUpdateBodyConfiguration",
    "InterfacePreferencesPatch",
    "InterfacePreferencesResponse",
    "InterpretationResponse",
    "ItemDescriptionResponse",
    "ItemFilePartResponse",
    "ItemFilePartResponseRole",
    "ItemFileResponse",
    "ItemGroupResponse",
    "ItemMediaPartResponse",
    "ItemMediaPartResponseState",
    "ItemMediaResponse",
    "ItemMediaResponseState",
    "ItemRowResponse",
    "LibraryFieldResponse",
    "LibraryPageViewModel",
    "LibraryPageViewModelSortType0",
    "LibraryPreferencesPatch",
    "LibraryPreferencesPatchDefaultLayoutType0",
    "LibraryPreferencesPatchViewsByKindType0",
    "LibraryPreferencesResponse",
    "LibraryPreferencesResponseDefaultLayoutType0",
    "LibraryPreferencesResponseViewsByKind",
    "LibraryRemovalResponse",
    "LibraryRemovalResponseState",
    "LibraryRemovalTitleResponse",
    "LibraryRemovalTitleResponseState",
    "LibraryResolveBatchBody",
    "LibraryResolveBatchItem",
    "LibraryResolveBatchMatchResponse",
    "LibraryResolveBatchMatchResponseStatus",
    "LibraryResolveBatchResponse",
    "LibraryResolveResponse",
    "LibraryResolveResponseUnavailableReasonType0",
    "LibraryRowResponse",
    "LibraryViewsOptions",
    "LibraryViewsResponse",
    "LinkUserBody",
    "ListedRequestResponse",
    "ListedRequestResponseCoverAspect",
    "ListedRequestResponseStatus",
    "ListViewOptions",
    "ListViewOptionsFactsType0Item",
    "ListViewResponse",
    "ListViewResponseFactsType0Item",
    "LogFileResponse",
    "LogLevel",
    "LogSettingsBody",
    "LogSettingsResponse",
    "LogSettingsResponseLevel",
    "ManualImportBody",
    "ManualImportCandidateResponse",
    "ManualImportFileBody",
    "ManualImportFileResponse",
    "ManualImportFileResponseMatch",
    "ManualImportPartResponse",
    "ManualImportPreviewResponse",
    "ManualImportPreviewResponseStatus",
    "ManualImportReadingResponse",
    "ManualImportResultResponse",
    "ManualImportResultResponseStatus",
    "ManualImportRunResponse",
    "ManualImportScanResponse",
    "MediaAnalysisBody",
    "MediaAnalysisResponse",
    "MediaFactsResponse",
    "MediaKindBody",
    "MediaKindResponse",
    "MediaKindResponseCoverAspect",
    "MetadataAlternateTitleResponse",
    "MetadataCandidateResponse",
    "MetadataIdentifierResponse",
    "MetadataRatingResponse",
    "MinimumAvailability",
    "MonitoringActionResponse",
    "MonitoringActionResponsePreset",
    "MonitoringBody",
    "MonitoringBodyItems",
    "MonitoringBodyPresetType0",
    "MonitoringResponse",
    "MovieBody",
    "MovieEditionResponse",
    "MovieResponse",
    "NamingBody",
    "NamingBodyValues",
    "NamingExampleResponse",
    "NamingFieldResponse",
    "NamingFieldResponseRole",
    "NamingPreviewResponse",
    "NamingPreviewResponseProblems",
    "NamingPreviewResponseValues",
    "NamingSchemeResponse",
    "NamingSettingsResponse",
    "NamingTokenResponse",
    "NewRequesterResponse",
    "NoticePreferencesPatch",
    "NoticePreferencesPatchMutedType0Item",
    "NoticePreferencesResponse",
    "NoticePreferencesResponseMutedItem",
    "NumberingBody",
    "OverviewResponse",
    "OwnRequestResponse",
    "OwnRequestResponseCoverAspect",
    "OwnRequestResponseStatus",
    "PackUpgradeMode",
    "PageEnvelopeBlocklistEntryResponse",
    "PageEnvelopeHistoryRowResponse",
    "PageEnvelopeLibraryRowResponse",
    "PageEnvelopeQueueRowResponse",
    "PageEnvelopeWantedRowResponse",
    "PageEnvelopeWantedTitleResponse",
    "PageViewsModel",
    "ParsedEpisodesResponse",
    "ParsedQualityResponse",
    "PartRemovalOutcomeResponse",
    "PartRemovalOutcomeResponseStatus",
    "PasswordChangeBody",
    "PluginInstanceResponse",
    "PluginInstanceResponseConfiguration",
    "PluginManifestResponse",
    "PluginManifestResponseConfigurationSchema",
    "PosterViewOptions",
    "PosterViewOptionsFactsType0Item",
    "PosterViewOptionsSizeType0",
    "PosterViewResponse",
    "PosterViewResponseFactsType0Item",
    "PosterViewResponseSizeType0",
    "Problem",
    "ProfileAssignmentBody",
    "ProfileBody",
    "ProfileBodyFormatScores",
    "QualityAssignmentResponse",
    "QualityDefinitionResponse",
    "QualityProfileResponse",
    "QualityProfileResponseFormatScores",
    "QualitySizeBody",
    "QualitySizeResponse",
    "QueuePageViewModel",
    "QueuePageViewModelPageSizeType0",
    "QueueRowResponse",
    "QuickConnectPollBody",
    "QuickConnectPollResponse",
    "QuickConnectPollResponseStatus",
    "QuickConnectStartBody",
    "QuickConnectStartResponse",
    "RefreshResponse",
    "RejectedReleaseResponse",
    "RejectedReleaseResponseCategory",
    "ReleaseCandidateResponse",
    "ReleaseCandidateResponseCategoryType0",
    "ReleaseResponse",
    "RemainingRequestsResponse",
    "RemainingRequestsResponseCoverAspect",
    "RemovedAcquisitionResponse",
    "RemovedItemFileResponse",
    "RemovedItemFileResponseStatus",
    "RemovedResponse",
    "RemovedSeriesAliasResponse",
    "RemovedTargetResponse",
    "RemovedTransferResponse",
    "RemovedTransfersResponse",
    "RemovedUserResponse",
    "RemoveTransfersBody",
    "RequestableCastMemberResponse",
    "RequestableCollectionResponse",
    "RequestableCrewMemberResponse",
    "RequestablePartItemResponse",
    "RequestablePartResponse",
    "RequestablePersonCreditResponse",
    "RequestablePersonCreditResponseDepartment",
    "RequestablePersonResponse",
    "RequestableTitleExploreResponse",
    "RequestableTitleResponse",
    "RequestableTitleResponseCoverAspect",
    "RequestAllowanceBody",
    "RequestAllowanceResponse",
    "RequestCandidateResponse",
    "RequestCandidateResponseCoverAspect",
    "RequestCandidateResponseRequestStatusType0",
    "RequestDateResponse",
    "RequestDefaultsBody",
    "RequestDefaultsResponse",
    "RequestHoldingResponse",
    "RequestHoldingResponseStatus",
    "RequestRemovedResponse",
    "RequestsEnabledBody",
    "RequestsEnabledResponse",
    "RequestsPageViewModel",
    "RequestVariantDefaultsResponse",
    "ResolutionResponse",
    "ResolveBody",
    "ResolvedClaimResponse",
    "RevisionResponse",
    "RootFolderBody",
    "RootFolderNameBody",
    "RootFolderResponse",
    "RssSyncBody",
    "RssSyncResponse",
    "SceneNumberBody",
    "SceneNumberBodySourceType0",
    "SceneNumberingBody",
    "SceneNumberingSettingsResponse",
    "SceneNumberResponse",
    "SceneNumberResponseSource",
    "SearchAnswerResponse",
    "SearchOperationResponse",
    "SearchOperationResponseOutcome",
    "SearchOperationResponsePhase",
    "SearchSweepBody",
    "SearchSweepResponse",
    "SeasonPacksBody",
    "SeasonPacksResponse",
    "SeriesAliasesBody",
    "SeriesAliasesResponse",
    "SeriesAliasResponse",
    "SeriesBody",
    "SeriesEpisodeResponse",
    "SeriesResponse",
    "SeriesSceneNumbersBody",
    "SeriesSceneNumbersResponse",
    "SeriesTitleHolderResponse",
    "SeriesTitleResponse",
    "SessionBody",
    "SessionResponse",
    "SessionResponsePermissionsItem",
    "SessionResponsePrincipalType0",
    "SessionUserResponse",
    "SessionUserResponseAuthSource",
    "SessionUserResponseRole",
    "ShellPreferencesModel",
    "ShellPreferencesModelStartPageType0",
    "SpecificationBody",
    "SpecificationBodyParameters",
    "SpecificationLossResponse",
    "SpecificationResponse",
    "SpecificationResponseParameters",
    "SpecificationVerdictResponse",
    "SpecificationVerdictResponseParameters",
    "StalledDownloadsBody",
    "StalledDownloadsResponse",
    "SubtitleTrackResponse",
    "TableViewOptions",
    "TableViewOptionsColumnsType0Item",
    "TableViewResponse",
    "TableViewResponseColumnsType0Item",
    "TagAssignmentBody",
    "TagAssignmentResponse",
    "TagBody",
    "TagRemovedResponse",
    "TagResponse",
    "TargetAvailabilityResponse",
    "TargetDetailsResponse",
    "TargetMetadataResponse",
    "TargetNumberingResponse",
    "TargetRemovalOutcomeResponse",
    "TargetRowResponse",
    "TestedReleaseResponse",
    "TitleRemovedResponse",
    "TitleRemovedResponseKind",
    "TitleRequestBody",
    "TransferBody",
    "TranslatedFormatResponse",
    "UnavailableKindResponse",
    "UnblockReleasesBody",
    "UnblockReleasesResponse",
    "UnlinkUserBody",
    "UnlistedClientResponse",
    "UnmonitorDeletedBody",
    "UnmonitorDeletedResponse",
    "UnusedTransferResponse",
    "UnusedTransfersResponse",
    "UpdateCheckBody",
    "UpdateCheckSettingsResponse",
    "UpdateReportResponse",
    "UpdateReportResponseStatus",
    "UserBody",
    "UserBodyRole",
    "UserResponse",
    "UserResponseAuthSource",
    "UserResponseRole",
    "UserUpdateBody",
    "UserUpdateBodyRoleType0",
    "ValidationError",
    "ValidationErrorContext",
    "VideoTrackResponse",
    "WantedPageViewModel",
    "WantedPageViewModelPageSizeType0",
    "WantedRowResponse",
    "WantedTitleResponse",
)
