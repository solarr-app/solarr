"""The API key and the host's task settings."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from starlette.responses import Response

from solarr.acquisition.completed_downloads import CompletedDownloadConfiguration
from solarr.acquisition.rss_sync import RssSyncConfiguration, rss_sync_payload
from solarr.acquisition.search_sweep import SweepConfiguration, search_sweep_payload
from solarr.acquisition.stalled_downloads import StalledDownloadConfiguration
from solarr.api.kernel import LibraryRead, RuntimeDep, SettingsManage, problem
from solarr.api.settings.models import (
    CompletedDownloadsResponse,
    ExtraFilesResponse,
    MediaAnalysisResponse,
    RssSyncResponse,
    SceneNumberingSettingsResponse,
    SearchSweepResponse,
    SeasonPacksResponse,
    StalledDownloadsResponse,
    UnmonitorDeletedResponse,
    UpdateCheckSettingsResponse,
)
from solarr.files.subtitle_files import ExtraFileConfiguration
from solarr.host import ApiKeySource, HostApiKey
from solarr.policy.season_packs import PACK_THRESHOLD_RANGE, PackUpgradeMode, PackUpgradeRule

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.api")


class SearchSweepBody(BaseModel):
    enabled: bool
    interval_hours: int = Field(ge=1, le=168)
    budget: int = Field(ge=1, le=500)


class RssSyncBody(BaseModel):
    enabled: bool
    interval_minutes: int = Field(ge=10, le=120)


class StalledDownloadsBody(BaseModel):
    enabled: bool
    timeout_minutes: int = Field(ge=15, le=1440)


class CompletedDownloadsBody(BaseModel):
    remove: bool


class ExtraFilesBody(BaseModel):
    import_extra_files: bool
    extensions: str = Field(max_length=200)


class SeasonPacksBody(BaseModel):
    upgrade: PackUpgradeMode
    threshold: int = Field(ge=PACK_THRESHOLD_RANGE[0], le=PACK_THRESHOLD_RANGE[1])


class MediaAnalysisBody(BaseModel):
    enabled: bool


class UpdateCheckBody(BaseModel):
    enabled: bool


class UnmonitorDeletedBody(BaseModel):
    enabled: bool


class SceneNumberingBody(BaseModel):
    enabled: bool


class ApiKeyResponse(BaseModel):
    """The host's API key, for an administrator to give other apps (ADR-0066).

    ``source`` is ``environment`` when ``SOLARR_API_KEY`` sets the key, which
    can then be changed only where the host is started, and ``generated`` when
    the host generated it and keeps it in ``config.toml``.
    """

    api_key: str
    source: ApiKeySource


def season_packs_payload(rule: PackUpgradeRule) -> dict[str, object]:
    return {"upgrade": rule.mode, "threshold": rule.threshold}


def build_router(*, host_key: HostApiKey) -> APIRouter:
    router = APIRouter()

    def api_key_payload(response: Response) -> ApiKeyResponse:
        # A credential: no cache between here and the browser may keep it.
        response.headers["Cache-Control"] = "no-store"
        return ApiKeyResponse(api_key=host_key.value, source=host_key.source)

    @router.get("/api/v1/settings/api-key", operation_id="getApiKey", dependencies=[SettingsManage])
    def read_api_key(response: Response) -> ApiKeyResponse:
        """The key indexer managers, request apps and other tools use to reach this host."""

        return api_key_payload(response)

    @router.post(
        "/api/v1/settings/api-key/regenerate",
        operation_id="regenerateApiKey",
        dependencies=[SettingsManage],
    )
    def regenerate_api_key(response: Response) -> ApiKeyResponse:
        """Replace the key; the old one stops working on every surface at once.

        Refused with 409 when ``SOLARR_API_KEY`` sets the key.
        """

        try:
            host_key.regenerate()
        except PermissionError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        logger.info("The API key was regenerated; apps using the old key must be updated")
        return api_key_payload(response)

    @router.get(
        "/api/v1/settings/search-sweep",
        operation_id="getSearchSweep",
        response_model=SearchSweepResponse,
        dependencies=[LibraryRead],
    )
    def read_search_sweep(host: RuntimeDep) -> dict[str, object]:
        """The periodic missing and cutoff search: settings and last pass (ADR-0055)."""

        return search_sweep_payload(host.search_sweep_settings, host.scheduler, host.search_sweep)

    @router.put(
        "/api/v1/settings/search-sweep",
        operation_id="updateSearchSweep",
        response_model=SearchSweepResponse,
        dependencies=[SettingsManage],
    )
    def update_search_sweep(body: SearchSweepBody, host: RuntimeDep) -> dict[str, object]:
        """Save the sweep's settings; the next pass uses them."""

        try:
            host.search_sweep_settings.update(
                SweepConfiguration(body.enabled, body.interval_hours, body.budget)
            )
        except ValueError as error:
            raise problem(error) from error
        return search_sweep_payload(host.search_sweep_settings, host.scheduler, host.search_sweep)

    @router.get(
        "/api/v1/settings/rss-sync",
        operation_id="getRssSync",
        response_model=RssSyncResponse,
        dependencies=[LibraryRead],
    )
    def read_rss_sync(host: RuntimeDep) -> dict[str, object]:
        """RSS sync of each indexer's recent releases: settings and last pass (ADR-0057)."""

        return rss_sync_payload(host.rss_sync_settings, host.scheduler, host.rss_sync)

    @router.put(
        "/api/v1/settings/rss-sync",
        operation_id="updateRssSync",
        response_model=RssSyncResponse,
        dependencies=[SettingsManage],
    )
    def update_rss_sync(body: RssSyncBody, host: RuntimeDep) -> dict[str, object]:
        """Save RSS sync's settings; the next pass uses them."""

        try:
            host.rss_sync_settings.update(RssSyncConfiguration(body.enabled, body.interval_minutes))
        except ValueError as error:
            raise problem(error) from error
        return rss_sync_payload(host.rss_sync_settings, host.scheduler, host.rss_sync)

    @router.get(
        "/api/v1/settings/stalled-downloads",
        operation_id="getStalledDownloads",
        response_model=StalledDownloadsResponse,
        dependencies=[LibraryRead],
    )
    def read_stalled_downloads(host: RuntimeDep) -> dict[str, object]:
        """Whether a download stalled past the timeout is failed and replaced (ADR-0064)."""

        current = host.stalled_download_settings.current()
        return {"enabled": current.enabled, "timeout_minutes": current.timeout_minutes}

    @router.put(
        "/api/v1/settings/stalled-downloads",
        operation_id="updateStalledDownloads",
        response_model=StalledDownloadsResponse,
        dependencies=[SettingsManage],
    )
    def update_stalled_downloads(body: StalledDownloadsBody, host: RuntimeDep) -> dict[str, object]:
        """Save stalled download handling; the next monitor pass uses it."""

        try:
            saved = host.stalled_download_settings.update(
                StalledDownloadConfiguration(body.enabled, body.timeout_minutes)
            )
        except ValueError as error:
            raise problem(error) from error
        return {"enabled": saved.enabled, "timeout_minutes": saved.timeout_minutes}

    @router.get(
        "/api/v1/settings/completed-downloads",
        operation_id="getCompletedDownloads",
        response_model=CompletedDownloadsResponse,
        dependencies=[LibraryRead],
    )
    def read_completed_downloads(host: RuntimeDep) -> dict[str, object]:
        """Whether an imported transfer leaves its client once the client is done (ADR-0071)."""

        return {"remove": host.completed_download_settings.current().remove}

    @router.put(
        "/api/v1/settings/completed-downloads",
        operation_id="updateCompletedDownloads",
        response_model=CompletedDownloadsResponse,
        dependencies=[SettingsManage],
    )
    def update_completed_downloads(
        body: CompletedDownloadsBody, host: RuntimeDep
    ) -> dict[str, object]:
        """Save completed download handling; the next monitor pass uses it."""

        saved = host.completed_download_settings.update(CompletedDownloadConfiguration(body.remove))
        return {"remove": saved.remove}

    @router.get(
        "/api/v1/settings/unmonitor-deleted",
        operation_id="getUnmonitorDeleted",
        response_model=UnmonitorDeletedResponse,
        dependencies=[LibraryRead],
    )
    def read_unmonitor_deleted(host: RuntimeDep) -> dict[str, object]:
        """Whether an item whose file is deleted outside Solarr stops being monitored (ADR-0078)."""

        return {"enabled": host.unmonitor_deleted_settings.enabled()}

    @router.put(
        "/api/v1/settings/unmonitor-deleted",
        operation_id="updateUnmonitorDeleted",
        response_model=UnmonitorDeletedResponse,
        dependencies=[SettingsManage],
    )
    def update_unmonitor_deleted(body: UnmonitorDeletedBody, host: RuntimeDep) -> dict[str, object]:
        """Save it; the next refresh that finds a file gone follows it."""

        return {"enabled": host.unmonitor_deleted_settings.set_enabled(body.enabled)}

    @router.get(
        "/api/v1/settings/scene-numbering",
        operation_id="getSceneNumbering",
        response_model=SceneNumberingSettingsResponse,
        dependencies=[LibraryRead],
    )
    def read_scene_numbering(host: RuntimeDep) -> dict[str, object]:
        """Whether TV series add and refresh fetch scene numbering from TheXEM (ADR-0080)."""

        return {"enabled": host.scene_numbering_settings.enabled()}

    @router.put(
        "/api/v1/settings/scene-numbering",
        operation_id="updateSceneNumbering",
        response_model=SceneNumberingSettingsResponse,
        dependencies=[SettingsManage],
    )
    def update_scene_numbering(body: SceneNumberingBody, host: RuntimeDep) -> dict[str, object]:
        """Turn TheXEM scene numbering on or off; held numbers stay as they are."""

        return {"enabled": host.scene_numbering_settings.set_enabled(body.enabled)}

    @router.get(
        "/api/v1/settings/update-check",
        operation_id="getUpdateCheck",
        response_model=UpdateCheckSettingsResponse,
        dependencies=[LibraryRead],
    )
    def read_update_check(host: RuntimeDep) -> dict[str, object]:
        """Whether the host may ask GitHub for newer releases (ADR-0087)."""

        return {"enabled": host.update_check_settings.enabled()}

    @router.put(
        "/api/v1/settings/update-check",
        operation_id="updateUpdateCheck",
        response_model=UpdateCheckSettingsResponse,
        dependencies=[SettingsManage],
    )
    def save_update_check(body: UpdateCheckBody, host: RuntimeDep) -> dict[str, object]:
        """Turn the update check on or off; off, GitHub is never asked."""

        return {"enabled": host.update_check_settings.set_enabled(body.enabled)}

    @router.get(
        "/api/v1/settings/extra-files",
        operation_id="getExtraFiles",
        response_model=ExtraFilesResponse,
        dependencies=[LibraryRead],
    )
    def read_extra_files(host: RuntimeDep) -> dict[str, object]:
        """Whether an import places the release's subtitle files beside the video (ADR-0069)."""

        current = host.extra_file_settings.current()
        return {"import_extra_files": current.import_files, "extensions": current.extensions}

    @router.put(
        "/api/v1/settings/extra-files",
        operation_id="updateExtraFiles",
        response_model=ExtraFilesResponse,
        dependencies=[SettingsManage],
    )
    def update_extra_files(body: ExtraFilesBody, host: RuntimeDep) -> dict[str, object]:
        """Save extra-file import; the next import uses it."""

        try:
            saved = host.extra_file_settings.update(
                ExtraFileConfiguration(body.import_extra_files, body.extensions)
            )
        except ValueError as error:
            raise problem(error) from error
        return {"import_extra_files": saved.import_files, "extensions": saved.extensions}

    @router.get(
        "/api/v1/settings/season-packs",
        operation_id="getSeasonPacks",
        response_model=SeasonPacksResponse,
        dependencies=[LibraryRead],
    )
    def read_season_packs(host: RuntimeDep) -> dict[str, object]:
        """How many of a season pack's episodes it must add or improve (ADR-0085)."""

        return season_packs_payload(host.season_pack_settings.current())

    @router.put(
        "/api/v1/settings/season-packs",
        operation_id="updateSeasonPacks",
        response_model=SeasonPacksResponse,
        dependencies=[SettingsManage],
    )
    def update_season_packs(body: SeasonPacksBody, host: RuntimeDep) -> dict[str, object]:
        """Save the season pack rule; the next search and RSS sync use it."""

        return season_packs_payload(
            host.season_pack_settings.update(PackUpgradeRule(body.upgrade, body.threshold))
        )

    @router.get(
        "/api/v1/settings/media-analysis",
        operation_id="getMediaAnalysis",
        response_model=MediaAnalysisResponse,
        dependencies=[LibraryRead],
    )
    def read_media_analysis(host: RuntimeDep) -> dict[str, object]:
        """Whether managed files are analysed with ffprobe, and which one (ADR-0070)."""

        return {
            "enabled": host.media_analysis.settings.enabled(),
            "ffprobe": host.media_analysis.ffprobe_path(),
        }

    @router.put(
        "/api/v1/settings/media-analysis",
        operation_id="updateMediaAnalysis",
        response_model=MediaAnalysisResponse,
        dependencies=[SettingsManage],
    )
    def update_media_analysis(body: MediaAnalysisBody, host: RuntimeDep) -> dict[str, object]:
        """Turn file analysis on or off; the next import and hourly pass follow it."""

        return {
            "enabled": host.media_analysis.settings.set_enabled(body.enabled),
            "ffprobe": host.media_analysis.ffprobe_path(),
        }

    return router
