"""Health check data types, evaluators, disk readers, run logging, and payloads (ADR-0049)."""

from __future__ import annotations

import logging
import os
import platform
import shutil
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from typing import Protocol, cast

from solarr.plugins.channel import PluginStarting
from solarr.plugins.lifecycle import InstanceStatus
from solarr.plugins.registry import PluginDiagnostic
from solarr.system.jobs import TERMINAL_JOB_STATES, Job
from solarr.timestamps import format_instant
from solarr_plugin_api import ProbeResult

from ._diagnostics_log import bounded

logger = logging.getLogger("solarr.system.diagnostics")

CHECK_CONCURRENCY = 4
LOW_SPACE_WARNING = 1024**3
LOW_SPACE_ERROR = 100 * 1024**2
MESSAGE_LIMIT = 500


class CheckStatus(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    DISABLED = "disabled"
    UNKNOWN = "unknown"


class CheckCategory(StrEnum):
    HOST = "host"
    STORAGE = "storage"
    PROVIDER = "provider"


_CATEGORY_ORDER = {CheckCategory.HOST: 0, CheckCategory.STORAGE: 1, CheckCategory.PROVIDER: 2}


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One component's latest observed state.

    ``kind`` and ``key`` address the configuration record a provider or root
    folder result is about, so a client can link to the page that fixes it.
    """

    id: str
    category: CheckCategory
    component: str
    kind: str | None
    key: str | None
    status: CheckStatus
    message: str
    guidance: str | None
    checked_at: datetime | None
    duration_ms: int | None
    stale: bool = False


@dataclass(frozen=True, slots=True)
class HealthReport:
    checks: tuple[CheckResult, ...]
    run: Job | None
    checked_at: datetime | None
    stale_after: timedelta


type Outcome = tuple[CheckStatus, str, str | None]


@dataclass(frozen=True, slots=True)
class Plan:
    """One check to run, and the guidance a missed deadline means for it."""

    identity: CheckResult
    run: Callable[[], Outcome]
    timeout: float
    timeout_guidance: str


class ProviderSource(Protocol):
    """A plugin instance service, as health checks read it."""

    def list(self) -> tuple[InstanceStatus, ...]: ...

    def probe(self, key: str) -> ProbeResult: ...

    def answer_limit(self, key: str, usual: float) -> float: ...

    def secret_values(self) -> tuple[str, ...]: ...

    @property
    def discovery_diagnostics(self) -> tuple[PluginDiagnostic, ...]: ...


class RootFolderView(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def path(self) -> str: ...


class DiskLocationKind(StrEnum):
    DATA_DIRECTORY = "data-directory"
    ROOT_FOLDER = "root-folder"


@dataclass(frozen=True, slots=True)
class DiskLocation:
    """A configured place the host stores files: its data directory or a root folder."""

    kind: DiskLocationKind
    key: str | None
    path: str


@dataclass(frozen=True, slots=True)
class DiskSpace:
    """One filesystem and every configured location on it.

    One row per filesystem rather than per folder, so four folders on one
    volume are one fact (ADR-0049 records the upstream reference). The row
    names the configured locations instead of the mount point, because those
    are what the operator set up. A location that could not be read in time is
    its own row with no figures.
    """

    locations: tuple[DiskLocation, ...]
    free_bytes: int | None
    total_bytes: int | None


class DiskRead:
    """One in-flight ``stat`` of a path, shared by every caller that asks meanwhile."""

    def __init__(self) -> None:
        self.done = Event()
        self.reading: tuple[int, int, int] | None = None


def read_disk(path: str, read: DiskRead) -> None:
    try:
        device = os.stat(path).st_dev
        usage = shutil.disk_usage(path)
        read.reading = (device, usage.total, usage.free)
    except Exception:  # noqa: BLE001 -- any failure is an unreadable location
        read.reading = None
    finally:
        read.done.set()


def identity(
    check_id: str,
    category: CheckCategory,
    component: str,
    *,
    kind: str | None = None,
    key: str | None = None,
    status: CheckStatus = CheckStatus.UNKNOWN,
    message: str = "",
    guidance: str | None = None,
    checked_at: datetime | None = None,
) -> CheckResult:
    return CheckResult(
        check_id, category, component, kind, key, status, message, guidance, checked_at, None
    )


def _gib(size: int) -> str:
    return f"{size / 1024**3:.1f} GiB"


def space_outcome(path: Path, *, guidance: str, error_below: int | None) -> Outcome:
    free = shutil.disk_usage(path).free
    if error_below is not None and free < error_below:
        return CheckStatus.ERROR, f"Only {_gib(free)} free on {path}", guidance
    if free < LOW_SPACE_WARNING:
        return CheckStatus.WARNING, f"Only {_gib(free)} free on {path}", guidance
    return CheckStatus.OK, f"{_gib(free)} free", None


def folder_outcome(path: str) -> Outcome:
    folder = Path(path)
    if not folder.exists():
        return CheckStatus.ERROR, f"Root folder does not exist: {path}", "storage-missing"
    if not folder.is_dir():
        return CheckStatus.ERROR, f"Root folder is not a directory: {path}", "storage-missing"
    if not os.access(folder, os.R_OK | os.W_OK | os.X_OK):
        return (
            CheckStatus.ERROR,
            f"Solarr cannot read and write the root folder: {path}",
            "storage-permissions",
        )
    return space_outcome(folder, guidance="storage-space", error_below=None)


def indexer_backoff_outcome(
    enabled: int, backed_off: Sequence[str], shared_source: bool
) -> Outcome:
    """Upstream's ``IndexerStatusCheck``: an error when every indexer is backed off.

    The message stays upstream's; a source several of them share is guidance.
    """

    if not backed_off:
        return CheckStatus.OK, "No indexer is backed off after failures", None
    guidance = "indexers-shared-source" if shared_source else "provider-unreachable"
    if len(backed_off) >= enabled:
        return (
            CheckStatus.ERROR,
            "All indexers are unavailable due to failures",
            guidance,
        )
    return (
        CheckStatus.WARNING,
        f"Indexers unavailable due to failures: {', '.join(backed_off)}",
        guidance,
    )


def stuck_imports_outcome(stuck: Sequence[tuple[str, str]], manual: Sequence[str] = ()) -> Outcome:
    """Imports that keep failing to place a file, each by acquisition, and
    manual imports that stopped, each by title."""

    said: list[str] = []
    if stuck:
        named = "; ".join(f"download {identifier}: {reason}" for identifier, reason in stuck)
        said.append(f"Imports retrying for over an hour: {named}")
    if manual:
        named = ", ".join(manual)
        said.append(f"Unfinished manual imports (repeat one to finish it or see why): {named}")
    if not said:
        return CheckStatus.OK, "No import is stuck retrying", None
    return CheckStatus.WARNING, ". ".join(said), None


def file_analysis_outcome(enabled: bool, ffprobe: str | None) -> Outcome:
    """ADR-0070: analysis that is on needs an ffprobe to run."""

    if not enabled:
        return CheckStatus.DISABLED, "File analysis is turned off", None
    if ffprobe is None:
        return (
            CheckStatus.WARNING,
            "ffprobe was not found, so files are not analysed",
            "host-ffprobe",
        )
    return CheckStatus.OK, f"Files are analysed with {ffprobe}", None


def probe_outcome(source: ProviderSource, key: str) -> Outcome:
    try:
        result = source.probe(key)
    except PluginStarting:
        return CheckStatus.UNKNOWN, "Plugin instance starting", None
    except LookupError as error:
        return CheckStatus.ERROR, str(error), "provider-unavailable"
    except RuntimeError as error:
        return CheckStatus.ERROR, str(error), "provider-unavailable"
    if result.ok:
        return CheckStatus.OK, result.message or "Connected", None
    return (
        CheckStatus.ERROR,
        result.message or "The provider did not answer",
        "provider-unreachable",
    )


def run_plans(
    plans: Sequence[Plan], now: Callable[[], datetime], redact: Callable[[str], str]
) -> list[CheckResult]:
    """Run every plan on its own thread, at most ``CHECK_CONCURRENCY`` at once.

    Each check has a hard deadline measured from its batch's start. A check
    that misses it is recorded as timed out and its thread is abandoned: it is a
    daemon, and the answer it may still produce is simply never read. The
    shortest deadlines go first, so no check is waited on past its own, and
    slow ones share a batch.
    """

    plans = sorted(plans, key=lambda plan: plan.timeout)
    results: list[CheckResult] = []
    for start in range(0, len(plans), CHECK_CONCURRENCY):
        batch = plans[start : start + CHECK_CONCURRENCY]
        answers: list[Queue[tuple[Outcome, float]]] = []
        began = monotonic()
        for plan in batch:
            answer: Queue[tuple[Outcome, float]] = Queue(maxsize=1)
            answers.append(answer)
            Thread(
                target=_attempt,
                args=(plan.run, answer),
                name="solarr-health-check",
                daemon=True,
            ).start()
        for plan, answer in zip(batch, answers, strict=True):
            try:
                outcome, elapsed = answer.get(timeout=max(0.0, began + plan.timeout - monotonic()))
            except Empty:
                outcome = (
                    CheckStatus.ERROR,
                    f"No answer within {plan.timeout:g} seconds",
                    plan.timeout_guidance,
                )
                elapsed = plan.timeout
            status, message, guidance = outcome
            results.append(
                replace(
                    plan.identity,
                    status=status,
                    message=bounded(redact(message), MESSAGE_LIMIT),
                    guidance=guidance,
                    checked_at=now(),
                    duration_ms=round(elapsed * 1000),
                )
            )
    return results


def _attempt(run: Callable[[], Outcome], answer: Queue[tuple[Outcome, float]]) -> None:
    began = monotonic()
    try:
        outcome = run()
    except Exception as error:  # noqa: BLE001 -- one failed check must not fail the run
        outcome = (
            CheckStatus.ERROR,
            f"The check itself failed: {type(error).__name__}: {error}",
            "check-failed",
        )
    answer.put((outcome, monotonic() - began))


_PROBLEMS = frozenset((CheckStatus.ERROR, CheckStatus.WARNING))
# Discovery statuses that mean a plugin, or a copy of one, did not load;
# "available" is a success.
PLUGIN_FAILURES = frozenset(("broken", "incompatible", "duplicate", "shadowed"))


# A low-space message states the free amount, which moves on every run while
# a disk fills; the fault is the same until its status or guidance changes.
_MEASURED = frozenset(("host-space", "storage-space"))


def _fault(result: CheckResult | None) -> tuple[CheckStatus, str, str | None] | None:
    if result is None or result.status not in _PROBLEMS:
        return None
    message = "" if result.guidance in _MEASURED else result.message
    return result.status, message, result.guidance


def _grouped(
    results: Iterable[CheckResult], key_fn: Callable[[CheckResult], object]
) -> list[list[CheckResult]]:
    groups: dict[object, list[CheckResult]] = {}
    for result in results:
        groups.setdefault(key_fn(result), []).append(result)
    return list(groups.values())


def _fault_identity(result: CheckResult) -> object:
    # The System view's distinct faults: provider instances reporting
    # the same fault under one name are one; host and storage never merge.
    if result.category is CheckCategory.PROVIDER:
        return (result.kind, result.component, *(_fault(result) or ()))
    return result.id


def _named(group: Sequence[CheckResult]) -> str:
    # A provider's name need not be unique, so its instance keys say which.
    first = group[0]
    keys = [result.key for result in group if result.key is not None]
    if first.category is not CheckCategory.PROVIDER or not keys:
        return first.component
    return f"{first.component} ({', '.join(keys)})"


def log_run(previous: Mapping[str, CheckResult], results: Sequence[CheckResult]) -> None:
    """Log what changed since the last known run, then the run's summary.

    ``previous`` is the last run's results, restored at startup, so a fault
    that outlived a restart is no transition. A fault is logged when it starts
    or changes and a check when it recovers; an unchanged fault is counted in
    the summary only (ADR-0049).
    """

    faults = _grouped((result for result in results if result.status in _PROBLEMS), _fault_identity)
    for group in faults:
        current = _fault(group[0])
        before = {_fault(previous.get(result.id)) for result in group}
        if before == {current}:
            continue
        first = group[0]
        log = logger.error if first.status is CheckStatus.ERROR else logger.warning
        log(
            "%s check %s for %s: %s",
            first.category.value,
            # An instance joining a fault others already had is still a start.
            "started failing" if before <= {None, current} else "failure changed",
            _named(group),
            first.message,
        )
    recovered = [
        result
        for result in results
        if result.status is CheckStatus.OK and _fault(previous.get(result.id)) is not None
    ]
    for group in _grouped(recovered, _fault_identity):
        logger.info(
            "%s check recovered for %s: %s",
            group[0].category.value,
            _named(group),
            group[0].message,
        )
    logger.info("health checks finished: %d checked, %d with problems", len(results), len(faults))


def stored_check(result: CheckResult) -> dict[str, object]:
    return {
        "id": result.id,
        "category": result.category.value,
        "component": result.component,
        "kind": result.kind,
        "key": result.key,
        "status": result.status.value,
        "message": result.message,
        "guidance": result.guidance,
        "checked_at": None if result.checked_at is None else result.checked_at.isoformat(),
        "duration_ms": result.duration_ms,
    }


def restored_check(value: object) -> CheckResult:
    if not isinstance(value, dict):
        raise TypeError("stored check must be an object")
    item = cast(dict[str, object], value)
    checked_at = item["checked_at"]
    duration = item["duration_ms"]
    return CheckResult(
        cast(str, item["id"]),
        CheckCategory(cast(str, item["category"])),
        cast(str, item["component"]),
        cast("str | None", item["kind"]),
        cast("str | None", item["key"]),
        CheckStatus(cast(str, item["status"])),
        cast(str, item["message"]),
        cast("str | None", item["guidance"]),
        None if checked_at is None else datetime.fromisoformat(cast(str, checked_at)),
        None if duration is None else cast(int, duration),
    )


def check_payload(result: CheckResult) -> dict[str, object]:
    return {
        "id": result.id,
        "category": result.category.value,
        "component": result.component,
        "kind": result.kind,
        "key": result.key,
        "status": result.status.value,
        "stale": result.stale,
        "message": result.message,
        "guidance": result.guidance,
        "checked_at": None if result.checked_at is None else format_instant(result.checked_at),
        "duration_ms": result.duration_ms,
    }


def health_run_payload(job: Job) -> dict[str, object]:
    return {
        "id": str(job.id),
        "state": job.state.value,
        "created": format_instant(job.created),
        "started": None if job.started is None else format_instant(job.started),
        "ended": None if job.ended is None else format_instant(job.ended),
        "message": job.message,
    }


def health_report_payload(report: HealthReport) -> dict[str, object]:
    return {
        "checks": [check_payload(check) for check in report.checks],
        "run": None if report.run is None else health_run_payload(report.run),
        "running": report.run is not None and report.run.state not in TERMINAL_JOB_STATES,
        "checked_at": None if report.checked_at is None else format_instant(report.checked_at),
        "stale_after_seconds": int(report.stale_after.total_seconds()),
    }


def disk_space_payload(disk: DiskSpace) -> dict[str, object]:
    return {
        "locations": [
            {"kind": location.kind.value, "key": location.key, "path": location.path}
            for location in disk.locations
        ],
        "free_bytes": disk.free_bytes,
        "total_bytes": disk.total_bytes,
    }


def host_status_payload(
    *,
    version: str,
    started: datetime,
    data_directory: Path,
    disks: Iterable[DiskSpace],
    now: datetime | None = None,
) -> dict[str, object]:
    """What the host is and where it keeps its files, for the System status page.

    Uptime is counted here, on the host's clock, so a browser whose clock
    differs cannot show a wrong one.
    """

    current = datetime.now(UTC) if now is None else now
    return {
        "version": version,
        "started_at": format_instant(started),
        "uptime_seconds": max(0, int((current - started).total_seconds())),
        "data_directory": str(data_directory),
        "python_version": platform.python_version(),
        "sqlite_version": sqlite3.sqlite_version,
        "disks": [disk_space_payload(disk) for disk in disks],
    }
