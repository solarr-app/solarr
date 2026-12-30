"""Health checks, host status, log entries, log settings and log files."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from starlette.responses import Response

from solarr import __version__
from solarr.api.diagnostics.models import (
    DiagnosticEntryPageResponse,
    HealthReportResponse,
    HostStatusResponse,
    LogSettingsResponse,
    UpdateReportResponse,
)
from solarr.api.kernel import LibraryRead, RuntimeDep, SettingsManage
from solarr.system.diagnostics import (
    EntryLevel,
    LogLevel,
    entry_page_payload,
    health_report_payload,
    host_status_payload,
    log_settings_payload,
)


class LogSettingsBody(BaseModel):
    level: LogLevel


class HealthResponse(BaseModel):
    status: str


def build_router(*, database: Path, started: datetime) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/health", operation_id="getHealth", dependencies=[LibraryRead])
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @router.get(
        "/api/v1/diagnostics/health",
        operation_id="getHealthReport",
        response_model=HealthReportResponse,
        dependencies=[LibraryRead],
    )
    def health_report(host: RuntimeDep) -> dict[str, object]:
        """The latest result of every host, storage and provider check."""

        return health_report_payload(host.diagnostics.report())

    @router.post(
        "/api/v1/diagnostics/health",
        operation_id="runHealthChecks",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=HealthReportResponse,
        dependencies=[SettingsManage],
    )
    def run_health_checks(host: RuntimeDep) -> dict[str, object]:
        """Start a health run, or join the one already in progress."""

        try:
            host.diagnostics.run()
        except RuntimeError as error:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None
        return health_report_payload(host.diagnostics.report())

    @router.get(
        "/api/v1/diagnostics/status",
        operation_id="getHostStatus",
        response_model=HostStatusResponse,
        dependencies=[LibraryRead],
    )
    def host_status(host: RuntimeDep) -> dict[str, object]:
        """Version, start time, data directory and live disk space per filesystem."""

        return host_status_payload(
            version=__version__,
            started=started,
            data_directory=database.parent,
            disks=host.diagnostics.disk_space(),
        )

    @router.get(
        "/api/v1/diagnostics/updates",
        operation_id="getUpdates",
        response_model=UpdateReportResponse,
        dependencies=[LibraryRead],
    )
    def updates(host: RuntimeDep) -> dict[str, object]:
        """Releases newer than this one, with their notes; may first ask GitHub."""

        report = host.update_checker.report()
        return {
            "current_version": __version__,
            "development": host.update_checker.development,
            "status": report.status,
            "latest_version": report.latest and report.latest.version,
            "latest_published_at": report.latest and report.latest.published_at,
            "releases": [asdict(release) for release in report.releases],
            "checked_at": report.checked_at,
            "failed": report.failed,
        }

    @router.get(
        "/api/v1/diagnostics/entries",
        operation_id="listDiagnosticEntries",
        response_model=DiagnosticEntryPageResponse,
        dependencies=[LibraryRead],
    )
    def diagnostic_entries(
        host: RuntimeDep,
        level: EntryLevel = EntryLevel.INFO,
        component: Annotated[str | None, Query(max_length=200)] = None,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> dict[str, object]:
        """Redacted host log entries, newest first, filtered and paged."""

        return entry_page_payload(
            host.diagnostic_log.page(
                level=level, component=component or None, page=page, page_size=page_size
            )
        )

    @router.get(
        "/api/v1/diagnostics/logging",
        operation_id="getLogSettings",
        response_model=LogSettingsResponse,
        dependencies=[LibraryRead],
    )
    def read_log_settings(host: RuntimeDep) -> dict[str, object]:
        """The saved log level and the rotating log files present (ADR-0049)."""

        return log_settings_payload(host.log_settings)

    @router.put(
        "/api/v1/diagnostics/logging",
        operation_id="updateLogSettings",
        response_model=LogSettingsResponse,
        dependencies=[SettingsManage],
    )
    def update_log_settings(body: LogSettingsBody, host: RuntimeDep) -> dict[str, object]:
        """Save the log level; it applies at once and after a restart."""

        host.log_settings.set_level(body.level)
        return log_settings_payload(host.log_settings)

    @router.get(
        "/api/v1/diagnostics/log-files/{name}",
        operation_id="downloadLogFile",
        response_class=Response,
        responses={200: {"content": {"text/plain": {}}}},
        dependencies=[LibraryRead],
    )
    def download_log_file(name: str, host: RuntimeDep) -> Response:
        """One current log file, as an attachment; any other name is a 404."""

        try:
            # Read whole: the current file grows while it is sent, and a
            # streamed body would outrun the length announced before it. It
            # is bounded at about a mebibyte.
            content = host.log_settings.path(name).read_bytes()
        except (LookupError, OSError) as error:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
        return Response(
            content,
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    return router
