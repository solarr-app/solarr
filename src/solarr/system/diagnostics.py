"""Host, storage and provider health checks, and the bounded diagnostic log.

ADR-0049 owns the contract: what is checked and how long each check may take,
what "stale" and "unknown" mean, how text is redacted before it is kept, and
how long diagnostic entries are retained. Nothing here reads a media kind.
"""

from __future__ import annotations

import logging
import os  # noqa: F401 -- kept for monkeypatch targets on diagnostics.os
import shutil  # noqa: F401 -- kept for monkeypatch targets on diagnostics.shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from typing import cast

from solarr.log_text import counted
from solarr.plugins.registry import PluginDiagnostic
from solarr.system.jobs import TERMINAL_JOB_STATES, Job, JobService, JobState

from ._diagnostics_checks import (
    CHECK_CONCURRENCY,
    LOW_SPACE_ERROR,
    LOW_SPACE_WARNING,
    MESSAGE_LIMIT,
    PLUGIN_FAILURES,
    CheckCategory,
    CheckResult,
    CheckStatus,
    DiskLocation,
    DiskLocationKind,
    DiskRead,
    DiskSpace,
    HealthReport,
    Outcome,
    Plan,
    ProviderSource,
    RootFolderView,
    check_payload,
    disk_space_payload,
    file_analysis_outcome,
    folder_outcome,
    health_report_payload,
    health_run_payload,
    host_status_payload,
    identity,
    indexer_backoff_outcome,
    log_run,
    probe_outcome,
    read_disk,
    restored_check,
    run_plans,
    space_outcome,
    stored_check,
    stuck_imports_outcome,
)
from ._diagnostics_checks import log_run as _log_run  # noqa: F401 -- tested directly
from ._diagnostics_log import (
    DEBUG_LOG_FILE_NAME,
    ENTRY_CAPACITY,
    ENTRY_MESSAGE_LIMIT,
    LOG_FILE_BACKUPS,
    LOG_FILE_BYTES,
    LOG_FILE_NAME,
    LOG_LEVEL_SETTING,
    DiagnosticEntry,
    DiagnosticLog,
    EntryLevel,
    EntryPage,
    HeldRecords,
    LogFile,
    LogFiles,
    LogLevel,
    LogSettings,
    Redactor,
    SettingValues,
    bounded,
    entry_page_payload,
    entry_payload,
    log_file_payload,
    log_settings_payload,
)

logger = logging.getLogger(__name__)

HEALTH_JOB_KIND = "diagnostics.health"
DEFAULT_HEALTH_CHECK_INTERVAL = 6 * 60 * 60.0
DEFAULT_STALE_AFTER = timedelta(hours=12)
PROVIDER_CHECK_TIMEOUT = 15.0
LOCAL_CHECK_TIMEOUT = 5.0

__all__ = [
    "CHECK_CONCURRENCY",
    "DEBUG_LOG_FILE_NAME",
    "DEFAULT_HEALTH_CHECK_INTERVAL",
    "DEFAULT_STALE_AFTER",
    "ENTRY_CAPACITY",
    "ENTRY_MESSAGE_LIMIT",
    "HEALTH_JOB_KIND",
    "LOCAL_CHECK_TIMEOUT",
    "LOG_FILE_BACKUPS",
    "LOG_FILE_BYTES",
    "LOG_FILE_NAME",
    "LOG_LEVEL_SETTING",
    "LOW_SPACE_ERROR",
    "LOW_SPACE_WARNING",
    "MESSAGE_LIMIT",
    "PROVIDER_CHECK_TIMEOUT",
    "CheckCategory",
    "CheckResult",
    "CheckStatus",
    "DiagnosticEntry",
    "DiagnosticLog",
    "DiagnosticsService",
    "DiskLocation",
    "DiskLocationKind",
    "DiskSpace",
    "EntryLevel",
    "EntryPage",
    "HealthCheckMonitor",
    "HealthReport",
    "HeldRecords",
    "LogFile",
    "LogFiles",
    "LogLevel",
    "LogSettings",
    "ProviderSource",
    "Redactor",
    "RootFolderView",
    "SettingValues",
    "check_payload",
    "disk_space_payload",
    "entry_page_payload",
    "entry_payload",
    "health_report_payload",
    "health_run_payload",
    "host_status_payload",
    "log_file_payload",
    "log_settings_payload",
]


class DiagnosticsService:
    """Runs health checks as jobs and answers the latest state of each component.

    The component list is read live from configuration on every report, so a
    removed provider disappears and a new one shows as unknown until checked.
    """

    def __init__(
        self,
        jobs: JobService,
        providers: Mapping[str, ProviderSource],
        folders: Callable[[], Sequence[RootFolderView]],
        database_check: Callable[[], None],
        app_data: Path,
        redact: Callable[[str], str],
        *,
        plugin_problems: Sequence[PluginDiagnostic] = (),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        provider_timeout: float = PROVIDER_CHECK_TIMEOUT,
        local_timeout: float = LOCAL_CHECK_TIMEOUT,
        stale_after: timedelta = DEFAULT_STALE_AFTER,
        indexer_backoff: Callable[[], tuple[int, tuple[str, ...], bool]] | None = None,
        file_analysis: Callable[[], tuple[bool, str | None]] | None = None,
        stuck_imports: Callable[[], Sequence[tuple[str, str]]] | None = None,
        manual_imports: Callable[[], Sequence[str]] = tuple,
    ) -> None:
        self._jobs = jobs
        self._stuck_imports = stuck_imports
        self._manual_imports = manual_imports
        self._indexer_backoff = indexer_backoff
        self._file_analysis = file_analysis
        self._providers = providers
        self._plugin_problems = tuple(plugin_problems)
        self._folders = folders
        self._database_check = database_check
        self._app_data = app_data
        self._redact = redact
        self._now = now
        self._provider_timeout = provider_timeout
        self._local_timeout = local_timeout
        self._stale_after = stale_after
        self._lock = Lock()
        self._latest: dict[str, CheckResult] = {}
        # The latest disk-space read per path, so a stuck one is not repeated.
        self._disk_reads: dict[str, DiskRead] = {}
        self._checked_at: datetime | None = None
        self._run_id: int | str | None = None
        self._restore()

    @property
    def stale_after(self) -> timedelta:
        return self._stale_after

    def run(self) -> Job:
        """Start a health run, or return the one already queued or running."""

        with self._lock:
            current = self._job(self._run_id)
            if current is not None and current.state not in TERMINAL_JOB_STATES:
                return current
            job = self._jobs.submit(HEALTH_JOB_KIND, {}, self._evaluate)
            self._run_id = job.id
            return job

    def report(self) -> HealthReport:
        now = self._now()
        with self._lock:
            latest = dict(self._latest)
            checked_at = self._checked_at
            run_id = self._run_id
        run = self._job(run_id)
        checks: list[CheckResult] = []
        for check_identity, live in self._components(now):
            if live:
                checks.append(check_identity)
                continue
            known = latest.get(check_identity.id)
            if known is None:
                checks.append(check_identity)
                continue
            checks.append(
                replace(
                    known,
                    component=check_identity.component,
                    stale=known.checked_at is None or now - known.checked_at > self._stale_after,
                )
            )
        return HealthReport(tuple(checks), run, checked_at, self._stale_after)

    def disk_space(self) -> tuple[DiskSpace, ...]:
        """Free and total space of the data directory and every root folder.

        Read live, one filesystem per row in first-seen order, under the local
        check deadline: a ``stat`` on a dead network mount can block forever,
        so each path is read on its own daemon thread and a late one is
        reported unreadable. A path has at most one read in flight: a caller
        that finds one waits on it, under its own deadline, instead of
        starting another, so concurrent viewers share a read and a page
        polling a dead mount holds one thread for it, not one per request.
        """

        locations = [
            DiskLocation(DiskLocationKind.DATA_DIRECTORY, None, str(self._app_data)),
            *(
                DiskLocation(DiskLocationKind.ROOT_FOLDER, folder.key, folder.path)
                for folder in self._folders()
            ),
        ]
        paths = list(dict.fromkeys(location.path for location in locations))
        with self._lock:
            # Forget finished reads and paths no longer configured; a read still
            # in flight is kept so no second thread is started for its path.
            self._disk_reads = {
                path: read
                for path, read in self._disk_reads.items()
                if path in paths and not read.done.is_set()
            }
            reads: dict[str, DiskRead] = {}
            for path in paths:
                read = self._disk_reads.get(path)
                if read is None:
                    read = DiskRead()
                    self._disk_reads[path] = read
                    Thread(
                        target=read_disk,
                        args=(path, read),
                        name="solarr-disk-space",
                        daemon=True,
                    ).start()
                reads[path] = read
        deadline = monotonic() + self._local_timeout
        readings: dict[str, tuple[int, int, int] | None] = {}
        for path, read in reads.items():
            answered = read.done.wait(timeout=max(0.0, deadline - monotonic()))
            readings[path] = read.reading if answered else None
        with self._lock:
            for path, read in reads.items():
                if read.done.is_set() and self._disk_reads.get(path) is read:
                    del self._disk_reads[path]
        rows: dict[tuple[str, object], tuple[list[DiskLocation], int | None, int | None]] = {}
        for location in locations:
            reading = readings[location.path]
            if reading is None:
                rows.setdefault(("unread", location.path), ([], None, None))[0].append(location)
                continue
            device, total, free = reading
            rows.setdefault(("device", device), ([], free, total))[0].append(location)
        return tuple(
            DiskSpace(tuple(members), free, total) for members, free, total in rows.values()
        )

    def _components(self, now: datetime) -> list[tuple[CheckResult, bool]]:
        """Every component to report, and whether its state is a live fact.

        A disabled or unactivated provider is known from configuration alone,
        so it is reported as it is now rather than as of the last run.
        """

        components: list[tuple[CheckResult, bool]] = [
            (identity("host:database", CheckCategory.HOST, "Database"), False),
            (identity("host:app-data", CheckCategory.HOST, "App data storage"), False),
            (identity("host:plugins", CheckCategory.HOST, "Plugins"), False),
        ]
        if self._indexer_backoff is not None:
            # Read from the back-off itself, so it is a live fact like a
            # disabled provider rather than the result of a run.
            status, message, guidance = indexer_backoff_outcome(*self._indexer_backoff())
            components.append(
                (
                    replace(
                        identity("host:indexer-status", CheckCategory.HOST, "Indexer availability"),
                        status=status,
                        message=bounded(self._redact(message), MESSAGE_LIMIT),
                        guidance=guidance,
                        checked_at=now,
                    ),
                    True,
                )
            )
        if self._file_analysis is not None:
            # Read from the setting and PATH, so it is a live fact too.
            status, message, guidance = file_analysis_outcome(*self._file_analysis())
            components.append(
                (
                    replace(
                        identity("host:file-analysis", CheckCategory.HOST, "File analysis"),
                        status=status,
                        message=bounded(self._redact(message), MESSAGE_LIMIT),
                        guidance=guidance,
                        checked_at=now,
                    ),
                    True,
                )
            )
        if self._stuck_imports is not None:
            # Read from the import service, so it is a live fact too.
            status, message, guidance = stuck_imports_outcome(
                self._stuck_imports(), self._manual_imports()
            )
            components.append(
                (
                    replace(
                        identity("host:imports", CheckCategory.HOST, "Imports"),
                        status=status,
                        message=bounded(self._redact(message), MESSAGE_LIMIT),
                        guidance=guidance,
                        checked_at=now,
                    ),
                    True,
                )
            )
        for folder in self._folders():
            components.append(
                (
                    identity(
                        f"storage:{folder.key}",
                        CheckCategory.STORAGE,
                        folder.path,
                        kind="root-folder",
                        key=folder.key,
                    ),
                    False,
                )
            )
        for kind, source in self._providers.items():
            for view in source.list():
                instance = view.instance
                check_identity = identity(
                    f"{kind}:{instance.key}",
                    CheckCategory.PROVIDER,
                    instance.name,
                    kind=kind,
                    key=instance.key,
                )
                if view.status == "disabled":
                    components.append(
                        (
                            replace(
                                check_identity, status=CheckStatus.DISABLED, message=view.message
                            ),
                            True,
                        )
                    )
                elif view.status == "starting":
                    components.append(
                        (
                            replace(
                                check_identity, status=CheckStatus.UNKNOWN, message=view.message
                            ),
                            True,
                        )
                    )
                elif view.status == "unavailable":
                    components.append(
                        (
                            replace(
                                check_identity,
                                status=CheckStatus.ERROR,
                                message=bounded(self._redact(view.message), MESSAGE_LIMIT),
                                guidance="provider-unavailable",
                                checked_at=now,
                            ),
                            True,
                        )
                    )
                else:
                    components.append((check_identity, False))
        return components

    def _plans(self) -> list[Plan]:
        local = self._local_timeout
        plans: list[Plan] = []
        for check_identity, live in self._components(self._now()):
            if live:
                continue
            if check_identity.id == "host:database":
                plans.append(Plan(check_identity, self._database_outcome, local, "host-database"))
            elif check_identity.id == "host:app-data":
                plans.append(Plan(check_identity, self._app_data_outcome, local, "host-space"))
            elif check_identity.id == "host:plugins":
                plans.append(Plan(check_identity, self._plugins_outcome, local, "host-plugins"))
            elif check_identity.category is CheckCategory.STORAGE:
                path = check_identity.component
                plans.append(
                    Plan(
                        check_identity,
                        lambda path=path: folder_outcome(path),
                        local,
                        "storage-missing",
                    )
                )
            elif check_identity.kind is not None and check_identity.key is not None:
                source = self._providers[check_identity.kind]
                key = check_identity.key
                plans.append(
                    Plan(
                        check_identity,
                        lambda source=source, key=key: probe_outcome(source, key),
                        source.answer_limit(key, self._provider_timeout),
                        "provider-timeout",
                    )
                )
        return plans

    def _database_outcome(self) -> Outcome:
        try:
            self._database_check()
        except Exception as error:  # noqa: BLE001 -- the check reports, never raises
            return CheckStatus.ERROR, f"The database did not answer: {error}", "host-database"
        return CheckStatus.OK, "The database answers", None

    def _app_data_outcome(self) -> Outcome:
        return space_outcome(self._app_data, guidance="host-space", error_below=LOW_SPACE_ERROR)

    def _plugins_outcome(self) -> Outcome:
        # Discovery records loaded plugins too; each duplicate source is its own
        # diagnostic, but they name one plugin. An ignored copy is named by its
        # source, since the plugin itself works.
        failed: dict[tuple[str, str], None] = {}
        outdated: dict[tuple[str, str], None] = {}
        for source in self._providers.values():
            for diagnostic in source.discovery_diagnostics:
                if diagnostic.status in PLUGIN_FAILURES:
                    plugin = None if diagnostic.status == "shadowed" else diagnostic.plugin_id
                    failed[plugin or diagnostic.source, diagnostic.message] = None
                elif diagnostic.status == "deprecated":
                    outdated[diagnostic.plugin_id or diagnostic.source, diagnostic.message] = None
        # A managed plugin's problem kept it from discovery, so it is stated first.
        parts = [f"{problem.source}: {problem.message}" for problem in self._plugin_problems]
        if failed:
            named = ", ".join(f"{name} ({message})" for name, message in failed)
            parts.append(f"{counted(len(failed), 'plugin')} could not be loaded: {named}")
        # Loaded plugins on the previous contract work; they only need updating.
        parts += (f"{plugin} {message}; update it" for plugin, message in outdated)
        if not parts:
            return CheckStatus.OK, "Every installed plugin loaded", None
        # The guidance says to reinstall what failed, which an old contract did not.
        broken = bool(failed or self._plugin_problems)
        return CheckStatus.WARNING, "; ".join(parts), "host-plugins" if broken else None

    def _job(self, job_id: int | str | None) -> Job | None:
        """The addressed run, or none when there is none or its row is gone."""

        if job_id is None:
            return None
        try:
            return self._jobs.get(job_id)
        except LookupError:
            return None

    def _evaluate(self) -> Mapping[str, object]:
        try:
            plans = self._plans()
        except Exception as error:  # noqa: BLE001 -- re-raised, only redacted
            # The job keeps this text as its message, which the report returns:
            # it is captured here, so it is redacted here (ADR-0049).
            raise RuntimeError(self._redact(str(error) or type(error).__name__)) from None
        results = run_plans(plans, self._now, self._redact)
        finished = self._now()
        with self._lock:
            previous = self._latest
            self._latest = {result.id: result for result in results}
            self._checked_at = finished
        log_run(previous, results)
        return {
            "checked_at": finished.isoformat(),
            "checks": [stored_check(result) for result in results],
        }

    def _restore(self) -> None:
        """Adopt the latest completed run, so a restart keeps what was known.

        The latest run of any outcome is still the one reported, so a failed or
        interrupted run after the last completed one is not hidden.
        """

        runs = [job for job in self._jobs.list() if job.kind == HEALTH_JOB_KIND]
        if not runs:
            return
        self._run_id = max(runs, key=lambda job: job.created).id
        completed = [job for job in runs if job.state is JobState.COMPLETED]
        if not completed:
            return
        latest = max(completed, key=lambda job: job.ended or job.created)
        try:
            checks = [restored_check(item) for item in cast(list[object], latest.result["checks"])]
            checked_at = datetime.fromisoformat(cast(str, latest.result["checked_at"]))
        except (KeyError, TypeError, ValueError):
            logger.warning("could not restore health check results from job %s", latest.id)
            return
        self._latest = {check.id: check for check in checks}
        self._checked_at = checked_at


class HealthCheckMonitor:
    """Starts a health run at startup and then at a fixed interval."""

    def __init__(self, service: DiagnosticsService, *, interval: float) -> None:
        if interval <= 0:
            raise ValueError("health check interval must be positive")
        self._service = service
        self._interval = interval
        self._stopped = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("health check monitor is already started")
        self._thread = Thread(target=self._loop, name="solarr-health-monitor", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        thread = self._thread
        if thread is None:
            return
        self._stopped.set()
        thread.join()

    def _loop(self) -> None:
        while not self._stopped.is_set():
            try:
                self._service.run()
            except RuntimeError:
                # The job service is shutting down with the host.
                return
            if self._stopped.wait(self._interval):
                return
