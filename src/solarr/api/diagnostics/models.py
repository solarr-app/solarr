"""Native API response and request models for diagnostics."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthCheckResponse(BaseModel):
    """One host, storage or provider component's latest observed state (ADR-0049).

    ``stale`` means the observation is older than the report's
    ``stale_after_seconds``; ``unknown`` means it was never observed. Neither is
    healthy. ``guidance`` is a stable recovery code the client words itself.
    """

    id: str
    category: Literal["host", "storage", "provider"]
    component: str
    kind: str | None
    key: str | None
    status: Literal["ok", "warning", "error", "disabled", "unknown"]
    stale: bool
    message: str
    guidance: str | None
    checked_at: str | None
    duration_ms: int | None


class HealthRunResponse(BaseModel):
    """The latest health-check job, queued, running or finished."""

    id: str
    state: str
    created: str
    started: str | None
    ended: str | None
    message: str


class HealthReportResponse(BaseModel):
    checks: list[HealthCheckResponse]
    run: HealthRunResponse | None
    running: bool
    checked_at: str | None
    stale_after_seconds: int


class DiskLocationResponse(BaseModel):
    """A configured storage location: the data directory or a root folder."""

    kind: Literal["data-directory", "root-folder"]
    key: str | None
    path: str


class DiskSpaceResponse(BaseModel):
    """One filesystem with every configured location on it.

    ``free_bytes`` and ``total_bytes`` are null when the location could not be
    read within the local check deadline (missing, unreadable or hung).
    """

    locations: list[DiskLocationResponse]
    free_bytes: int | None
    total_bytes: int | None


class HostStatusResponse(BaseModel):
    """What this host is, since when it runs, and the space where it keeps files."""

    version: str
    started_at: str
    uptime_seconds: int
    data_directory: str
    python_version: str
    sqlite_version: str
    disks: list[DiskSpaceResponse]


class ReleaseResponse(BaseModel):
    """One published Solarr release; ``notes`` is Markdown."""

    version: str
    published_at: str | None
    url: str
    notes: str


class UpdateReportResponse(BaseModel):
    """The running version against the published releases (ADR-0087).

    ``releases`` holds every newer release, newest first. With none, it holds
    the release this version is or was built after. ``unknown`` is a version or
    a release list the host does not have, and ``failed`` a last request that
    did not work, so the rest is what an earlier one found.
    """

    current_version: str
    #: Built from a commit that is not a release.
    development: bool
    status: Literal["available", "current", "unknown", "off"]
    latest_version: str | None
    latest_published_at: str | None
    releases: list[ReleaseResponse]
    checked_at: str | None
    failed: bool


class DiagnosticEntryResponse(BaseModel):
    """One redacted host log record."""

    id: int
    time: str
    level: Literal["info", "warning", "error"]
    component: str
    message: str


class LogFileResponse(BaseModel):
    """One of the host's rotating log files (ADR-0049)."""

    name: str
    size: int
    modified: str


class LogSettingsResponse(BaseModel):
    """The saved log level and the log files present, current file first.

    ``files`` is empty on a host started without a log directory.
    """

    level: Literal["info", "debug"]
    files: list[LogFileResponse]


class DiagnosticEntryPageResponse(BaseModel):
    """A page of the bounded diagnostic log, newest first.

    ``components`` lists every component present in the retained log, and
    ``capacity`` is how many entries the host retains at most.
    """

    items: list[DiagnosticEntryResponse]
    page: int
    page_size: int
    pages: int
    total: int
    components: list[str]
    capacity: int
