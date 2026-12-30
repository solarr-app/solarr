"""ADR-0049: health checks, staleness, the bounded diagnostic log and redaction."""

from __future__ import annotations

import builtins
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep
from typing import Any

import pytest
from fastapi.testclient import TestClient

import solarr
from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.log_text import REMOVED
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.indexers import IndexerService
from solarr.plugins.lifecycle import InstanceStatus
from solarr.plugins.registry import PluginDiagnostic, discover_indexers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.jobs import JobStore
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.system import _diagnostics_checks
from solarr.system._diagnostics_checks import log_run
from solarr.system.diagnostics import (
    CheckCategory,
    CheckResult,
    CheckStatus,
    DiagnosticLog,
    DiagnosticsService,
    DiskLocationKind,
    DiskSpace,
    EntryLevel,
    ProviderSource,
    Redactor,
)
from solarr.system.jobs import JobService, JobState
from solarr_plugin_api import INDEXER_KIND, ProbeResult

SECRET = "sk-9f8e7d6c5b4a"


def _instance(key: str, *, enabled: bool = True, name: str | None = None) -> PluginInstance:
    return PluginInstance(
        None, key, name or key.title(), "org.example.fake", 1, {"api_key": SECRET}, enabled
    )


@dataclass
class FakeProviders:
    statuses: builtins.list[InstanceStatus] = field(default_factory=list)
    probes: dict[str, Callable[[], ProbeResult]] = field(default_factory=dict)
    discovery_diagnostics: tuple[PluginDiagnostic, ...] = ()
    answer_timeouts: dict[str, float] = field(default_factory=dict)

    def add(
        self,
        key: str,
        probe: Callable[[], ProbeResult] | None = None,
        *,
        status: str = "available",
        name: str | None = None,
    ) -> None:
        message = {"available": "adapter available", "disabled": "instance disabled"}.get(
            status, f"activation failed with api_key={SECRET}"
        )
        self.statuses.append(
            InstanceStatus(
                _instance(key, enabled=status != "disabled", name=name), status, message, {}
            )
        )
        if probe is not None:
            self.probes[key] = probe

    def list(self) -> tuple[InstanceStatus, ...]:
        return tuple(self.statuses)

    def probe(self, key: str) -> ProbeResult:
        return self.probes[key]()

    def answer_limit(self, key: str, usual: float) -> float:
        return max(usual, self.answer_timeouts.get(key, 0.0))

    def secret_values(self) -> tuple[str, ...]:
        return (SECRET,)


@dataclass(frozen=True)
class Folder:
    key: str
    path: str


class Clock:
    def __init__(self) -> None:
        self.value = datetime(2026, 9, 25, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.value


def _jobs(tmp_path: Path) -> JobService:
    database = tmp_path / "library.db"
    migrate(database)
    return JobService(JobStore(create_library_engine(database)), WriteCoordinator())


def _service(
    jobs: JobService,
    tmp_path: Path,
    providers: dict[str, ProviderSource],
    folders: list[Folder],
    *,
    clock: Clock | None = None,
    database_check: Callable[[], None] = lambda: None,
    indexer_backoff: Callable[[], tuple[int, tuple[str, ...], bool]] | None = None,
    stuck_imports: Callable[[], tuple[tuple[str, str], ...]] | None = None,
) -> DiagnosticsService:
    return DiagnosticsService(
        jobs,
        providers,
        lambda: folders,
        database_check,
        tmp_path,
        Redactor(lambda: (SECRET,)),
        now=clock or (lambda: datetime.now(UTC)),
        provider_timeout=0.3,
        local_timeout=0.3,
        indexer_backoff=indexer_backoff,
        stuck_imports=stuck_imports,
    )


def test_health_names_each_import_stuck_retrying(tmp_path: Path) -> None:
    """Read live from the import service, like indexer availability."""

    stuck: list[tuple[str, str]] = []
    service = _service(_jobs(tmp_path), tmp_path, {}, [], stuck_imports=lambda: tuple(stuck))

    quiet = {check.id: check for check in service.report().checks}["host:imports"]
    assert (quiet.status, quiet.message) == (CheckStatus.OK, "No import is stuck retrying")
    stuck.append(("12", "S01E03.mkv: [Errno 13] Permission denied"))
    check = {check.id: check for check in service.report().checks}["host:imports"]

    assert check.status is CheckStatus.WARNING
    assert check.message == (
        "Imports retrying for over an hour: download 12: S01E03.mkv: [Errno 13] Permission denied"
    )


def _finish(jobs: JobService, service: DiagnosticsService) -> None:
    job = service.run()
    assert job.id is not None
    finished = jobs.poll(job.id, timeout=10)
    assert finished.state is JobState.COMPLETED, finished.message


def test_redactor_removes_known_secrets_and_credential_shapes() -> None:
    redact = Redactor(lambda: ("hunter2-long-secret",))

    text = redact(
        "GET http://admin:pa55@indexer.local/api?t=caps&apikey=abc123&q=x "
        "password=letmein token=tok-1 Authorization: Bearer eyJhbGciOi "
        "X-Api-Key: 0123456789 "
        '{"api_key": "json-secret"} '
        "https://tracker.example/announce/0123456789abcdef0123 "
        "configured hunter2-long-secret"
    )

    for leaked in (
        "admin",
        "pa55",
        "abc123",
        "letmein",
        "tok-1",
        "eyJhbGciOi",
        "0123456789",
        "json-secret",
        "0123456789abcdef0123",
        "hunter2-long-secret",
    ):
        assert leaked not in text
    assert "t=caps" in text and "q=x" in text
    assert text.count(REMOVED) == 9


def test_redactor_never_fails_when_the_secret_source_does() -> None:
    def broken() -> tuple[str, ...]:
        raise RuntimeError("store closed")

    assert Redactor(broken)("url?apikey=abc") == f"url?apikey={REMOVED}"


def test_diagnostic_log_is_bounded_filtered_paged_and_redacted_at_capture() -> None:
    log = DiagnosticLog(Redactor(lambda: (SECRET,)), capacity=3)
    target = logging.getLogger("solarr.test_diagnostics_log")
    target.propagate = False
    log.attach(target)
    try:
        target.info("first")
        target.info("second")
        target.warning("third with %s", SECRET)
        try:
            raise ValueError(f"boom http://x/?apikey={SECRET}")
        except ValueError:
            target.exception("fourth")
        target.debug("below the floor")
    finally:
        log.detach()
        target.propagate = True
    target.info("after detach")

    everything = log.page()
    assert [entry.message.split(" ")[0] for entry in everything.items] == [
        "fourth",
        "third",
        "second",
    ]
    assert everything.total == 3 and everything.capacity == 3
    assert all(SECRET not in entry.message for entry in everything.items)
    assert "ValueError: boom" in everything.items[0].message
    assert "Traceback" not in everything.items[0].message
    assert everything.items[0].level is EntryLevel.ERROR
    assert everything.components == ("test_diagnostics_log",)

    warnings = log.page(level=EntryLevel.WARNING)
    assert [entry.level for entry in warnings.items] == [EntryLevel.ERROR, EntryLevel.WARNING]
    second_page = log.page(page=2, page_size=2)
    assert [entry.message for entry in second_page.items] == ["second"]
    assert second_page.pages == 2
    assert log.page(component="elsewhere").total == 0
    with pytest.raises(ValueError, match="positive"):
        log.page(page=0)


def test_health_run_reports_each_failure_with_guidance_inside_its_deadline(
    tmp_path: Path,
) -> None:
    library = tmp_path / "library"
    library.mkdir()
    indexers = FakeProviders()
    indexers.add("healthy", lambda: ProbeResult(True, "caps answered"))
    indexers.add(
        "refusing",
        lambda: ProbeResult(False, f"http://user:pw@host/api?apikey={SECRET} refused"),
    )

    def hang() -> ProbeResult:
        sleep(5)
        return ProbeResult(True, "too late")

    indexers.add("hung", hang)
    indexers.add("off", status="disabled")
    indexers.add("broken", status="unavailable")

    def dead_database() -> None:
        raise OSError("disk I/O error")

    with _jobs(tmp_path) as jobs:
        service = _service(
            jobs,
            tmp_path,
            {"indexer": indexers},
            [Folder("media", str(library)), Folder("gone", str(tmp_path / "unmounted"))],
            database_check=dead_database,
        )
        started = monotonic()
        _finish(jobs, service)
        elapsed = monotonic() - started
        checks = {check.id: check for check in service.report().checks}

    assert elapsed < 3, "a hung provider must not hold the run past its deadline"
    assert checks["indexer:healthy"].status is CheckStatus.OK
    refusing = checks["indexer:refusing"]
    assert refusing.status is CheckStatus.ERROR
    assert refusing.guidance == "provider-unreachable"
    assert SECRET not in refusing.message and "pw@" not in refusing.message
    hung = checks["indexer:hung"]
    assert (hung.status, hung.guidance) == (CheckStatus.ERROR, "provider-timeout")
    assert hung.duration_ms is not None and hung.duration_ms < 1000
    assert checks["indexer:off"].status is CheckStatus.DISABLED
    broken = checks["indexer:broken"]
    assert (broken.status, broken.guidance) == (CheckStatus.ERROR, "provider-unavailable")
    assert SECRET not in broken.message
    assert checks["storage:media"].status in {CheckStatus.OK, CheckStatus.WARNING}
    gone = checks["storage:gone"]
    assert (gone.status, gone.guidance) == (CheckStatus.ERROR, "storage-missing")
    assert gone.kind == "root-folder" and gone.key == "gone"
    database = checks["host:database"]
    assert (database.status, database.guidance) == (CheckStatus.ERROR, "host-database")
    assert checks["host:plugins"].status is CheckStatus.OK
    assert all(
        check.checked_at is not None for check in checks.values() if check.id != "indexer:off"
    )


def _loaded(plugin_id: str) -> PluginDiagnostic:
    return PluginDiagnostic(f"{plugin_id}-dist", plugin_id, "available", "adapter available")


def test_plugins_that_loaded_are_not_reported_as_failures(tmp_path: Path) -> None:
    indexers = FakeProviders(discovery_diagnostics=(_loaded("org.solarr.newznab"),))
    clients = FakeProviders(discovery_diagnostics=(_loaded("org.solarr.qbittorrent"),))
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"indexer": indexers, "download": clients}, [])
        _finish(jobs, service)
        plugins = {check.id: check for check in service.report().checks}["host:plugins"]

    assert (plugins.status, plugins.message) == (CheckStatus.OK, "Every installed plugin loaded")
    assert plugins.guidance is None


def test_plugin_warning_counts_and_names_only_the_plugins_that_failed(tmp_path: Path) -> None:
    indexers = FakeProviders(
        discovery_diagnostics=(
            _loaded("org.solarr.newznab"),
            PluginDiagnostic("broken-dist", None, "broken", "entry point could not be loaded"),
            PluginDiagnostic(
                "old-dist", "org.example.old", "incompatible", "unsupported contract version"
            ),
        )
    )
    clients = FakeProviders(
        discovery_diagnostics=(
            _loaded("org.solarr.qbittorrent"),
            PluginDiagnostic(
                "dup-a", "org.example.dup", "duplicate", "duplicate plugin ID quarantined"
            ),
            PluginDiagnostic(
                "dup-b", "org.example.dup", "duplicate", "duplicate plugin ID quarantined"
            ),
        )
    )
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"indexer": indexers, "download": clients}, [])
        _finish(jobs, service)
        plugins = {check.id: check for check in service.report().checks}["host:plugins"]

    assert (plugins.status, plugins.guidance) == (CheckStatus.WARNING, "host-plugins")
    assert plugins.message == (
        "3 plugins could not be loaded: "
        "broken-dist (entry point could not be loaded), "
        "org.example.old (unsupported contract version), "
        "org.example.dup (duplicate plugin ID quarantined)"
    )


def test_plugin_warning_names_the_ignored_copy_not_the_plugin_that_works(tmp_path: Path) -> None:
    message = "managed package copy ignored: Solarr already provides org.solarr.webhook"
    notifiers = FakeProviders(
        discovery_diagnostics=(
            _loaded("org.solarr.webhook"),
            PluginDiagnostic("copy", "org.solarr.webhook", "shadowed", message),
        )
    )
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"notifier": notifiers}, [])
        _finish(jobs, service)
        plugins = {check.id: check for check in service.report().checks}["host:plugins"]

    assert (plugins.status, plugins.guidance) == (CheckStatus.WARNING, "host-plugins")
    assert plugins.message == f"1 plugin could not be loaded: copy ({message})"


def test_plugin_on_an_older_contract_is_a_warning_that_says_it_still_works(
    tmp_path: Path,
) -> None:
    message = "still works, but uses contract version 1, which a later Solarr will not load"
    notifiers = FakeProviders(
        discovery_diagnostics=(
            _loaded("org.example.old"),
            PluginDiagnostic("old-dist", "org.example.old", "deprecated", message),
        )
    )
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"notifier": notifiers}, [])
        _finish(jobs, service)
        plugins = {check.id: check for check in service.report().checks}["host:plugins"]

    assert (plugins.status, plugins.guidance) == (CheckStatus.WARNING, None)
    assert plugins.message == f"org.example.old {message}; update it"
    assert "could not be loaded" not in plugins.message


def test_a_broken_plugin_beside_one_on_an_older_contract_keeps_the_reinstall_advice(
    tmp_path: Path,
) -> None:
    old = "still works, but uses contract version 1, which a later Solarr will not load"
    shadowed = "managed package copy ignored: Solarr already provides org.solarr.webhook"
    notifiers = FakeProviders(
        discovery_diagnostics=(
            _loaded("org.solarr.webhook"),
            _loaded("org.example.old"),
            PluginDiagnostic("copy", "org.solarr.webhook", "shadowed", shadowed),
            PluginDiagnostic("old-dist", "org.example.old", "deprecated", old),
        )
    )
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"notifier": notifiers}, [])
        _finish(jobs, service)
        plugins = {check.id: check for check in service.report().checks}["host:plugins"]

    assert (plugins.status, plugins.guidance) == (CheckStatus.WARNING, "host-plugins")
    assert plugins.message == (
        f"1 plugin could not be loaded: copy ({shadowed}); org.example.old {old}; update it"
    )


def test_unknown_until_checked_then_stale_after_the_threshold(tmp_path: Path) -> None:
    clock = Clock()
    indexers = FakeProviders()
    indexers.add("healthy", lambda: ProbeResult(True, "ok"))
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"indexer": indexers}, [], clock=clock)
        before = {check.id: check for check in service.report().checks}
        _finish(jobs, service)
        fresh = {check.id: check for check in service.report().checks}
        indexers.add("added", lambda: ProbeResult(True, "ok"))
        clock.value += service.stale_after + timedelta(seconds=1)
        later = {check.id: check for check in service.report().checks}

    assert before["indexer:healthy"].status is CheckStatus.UNKNOWN
    assert before["indexer:healthy"].checked_at is None
    assert (fresh["indexer:healthy"].status, fresh["indexer:healthy"].stale) == (
        CheckStatus.OK,
        False,
    )
    assert later["indexer:healthy"].stale is True
    assert later["indexer:healthy"].status is CheckStatus.OK
    assert later["indexer:added"].status is CheckStatus.UNKNOWN


def test_removed_components_drop_and_a_restart_keeps_the_latest_results(tmp_path: Path) -> None:
    indexers = FakeProviders()
    indexers.add("kept", lambda: ProbeResult(True, "ok"))
    indexers.add("removed", lambda: ProbeResult(False, "down"))
    with _jobs(tmp_path) as jobs:
        _finish(jobs, _service(jobs, tmp_path, {"indexer": indexers}, []))
    indexers.statuses = [status for status in indexers.statuses if status.instance.key == "kept"]

    with _jobs(tmp_path) as jobs:
        restarted = _service(jobs, tmp_path, {"indexer": indexers}, [])
        report = restarted.report()

    checks = {check.id: check for check in report.checks}
    assert "indexer:removed" not in checks
    assert checks["indexer:kept"].status is CheckStatus.OK
    assert checks["indexer:kept"].checked_at is not None
    assert report.checked_at is not None
    assert report.run is not None and report.run.state is JobState.COMPLETED


def test_a_second_request_joins_the_active_run(tmp_path: Path) -> None:
    indexers = FakeProviders()

    def slow() -> ProbeResult:
        sleep(0.2)
        return ProbeResult(True, "ok")

    indexers.add("slow", slow)
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"indexer": indexers}, [])
        first = service.run()
        second = service.run()
        assert first.id is not None
        jobs.poll(first.id, timeout=10)
        third = service.run()
        assert third.id is not None
        jobs.poll(third.id, timeout=10)

    assert second.id == first.id
    assert third.id != first.id


def test_health_problems_are_written_to_the_diagnostic_log(tmp_path: Path) -> None:
    log = DiagnosticLog(Redactor(lambda: (SECRET,)))
    log.attach(logging.getLogger("solarr"))
    indexers = FakeProviders()
    indexers.add("refusing", lambda: ProbeResult(False, f"refused apikey={SECRET}"))
    try:
        with _jobs(tmp_path) as jobs:
            _finish(jobs, _service(jobs, tmp_path, {"indexer": indexers}, []))
    finally:
        log.detach()

    entries = log.page(component="system.diagnostics").items
    assert any(entry.level is EntryLevel.ERROR and "Refusing" in entry.message for entry in entries)
    assert any("health checks finished" in entry.message for entry in entries)
    assert all(SECRET not in entry.message for entry in entries)


def test_health_runs_log_transitions_and_count_distinct_faults(tmp_path: Path) -> None:
    """An unchanged fault is counted, not repeated; a restart is no transition."""

    log = DiagnosticLog(Redactor(lambda: (SECRET,)))
    log.attach(logging.getLogger("solarr"))
    answer = ProbeResult(False, "connection refused")
    indexers = FakeProviders()
    indexers.add("steady", lambda: ProbeResult(True, "ok"))
    # One Prowlarr indexer synced to two apps: one fault, two instances.
    for key in ("sonarr-12", "radarr-11"):
        indexers.add(key, lambda: answer, name="Torrent Downloads")

    def lines() -> list[tuple[EntryLevel, str]]:
        entries = reversed(log.page(component="system.diagnostics", page_size=100).items)
        return [(entry.level, entry.message) for entry in entries]

    def run_once() -> list[tuple[EntryLevel, str]]:
        before = len(lines())
        with _jobs(tmp_path) as jobs:
            _finish(jobs, _service(jobs, tmp_path, {"indexer": indexers}, []))
        return lines()[before:]

    try:
        first = run_once()
        unchanged = run_once()
        answer = ProbeResult(False, "timed out")
        changed = run_once()
        answer = ProbeResult(True, "indexer responded")
        recovered = run_once()
    finally:
        log.detach()

    assert first == [
        (
            EntryLevel.ERROR,
            (
                "provider check started failing for Torrent Downloads (sonarr-12, radarr-11): "
                "connection refused"
            ),
        ),
        (EntryLevel.INFO, "health checks finished: 6 checked, 1 with problems"),
    ]
    # Each run is a fresh host over the same database: the restored results
    # are the previous state, so a fault that outlived a restart stays quiet.
    assert unchanged == [(EntryLevel.INFO, "health checks finished: 6 checked, 1 with problems")]
    assert changed == [
        (
            EntryLevel.ERROR,
            (
                "provider check failure changed for Torrent Downloads (sonarr-12, radarr-11): "
                "timed out"
            ),
        ),
        (EntryLevel.INFO, "health checks finished: 6 checked, 1 with problems"),
    ]
    assert recovered == [
        (
            EntryLevel.INFO,
            (
                "provider check recovered for Torrent Downloads (sonarr-12, radarr-11): "
                "indexer responded"
            ),
        ),
        (EntryLevel.INFO, "health checks finished: 6 checked, 0 with problems"),
    ]


def _check(
    identifier: str, status: CheckStatus, message: str, guidance: str | None = None
) -> CheckResult:
    kind, key = identifier.split(":")
    category = CheckCategory.STORAGE if kind == "storage" else CheckCategory.PROVIDER
    return CheckResult(
        identifier,
        category,
        "Torrent Downloads" if kind == "indexer" else "/media/tv",
        kind,
        key,
        status,
        message,
        guidance,
        None,
        None,
    )


def test_an_instance_joining_a_fault_starts_it_and_a_filling_disk_stays_one_fault(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="solarr")
    refused = CheckStatus.ERROR, "connection refused", "provider-unreachable"
    before = {
        "indexer:sonarr-12": _check("indexer:sonarr-12", *refused),
        "indexer:radarr-11": _check("indexer:radarr-11", CheckStatus.OK, "ok"),
        "storage:tv": _check(
            "storage:tv", CheckStatus.WARNING, "Only 0.9 GiB free on /media/tv", "storage-space"
        ),
    }
    after = (
        _check("indexer:sonarr-12", *refused),
        _check("indexer:radarr-11", *refused),
        # Same name, its own fault: the key says which instance.
        _check("indexer:other-1", CheckStatus.ERROR, "timed out", "provider-timeout"),
        _check(
            "storage:tv", CheckStatus.WARNING, "Only 0.7 GiB free on /media/tv", "storage-space"
        ),
    )

    log_run(before, after)

    assert [entry.getMessage() for entry in caplog.records] == [
        "provider check started failing for Torrent Downloads (sonarr-12, radarr-11): "
        + "connection refused",
        "provider check started failing for Torrent Downloads (other-1): timed out",
        "health checks finished: 4 checked, 3 with problems",
    ]


def _poll_report(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    deadline = monotonic() + 20
    while True:
        report: dict[str, Any] = client.get("/api/v1/diagnostics/health", headers=headers).json()
        if report["running"] is False or monotonic() > deadline:
            return report
        sleep(0.05)


def test_http_health_run_and_entries_never_expose_credentials(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    library = tmp_path / "media"
    library.mkdir()

    with TestClient(app) as client:
        assert client.get("/api/v1/diagnostics/health").status_code == 401
        assert client.get("/api/v1/diagnostics/entries").status_code == 401
        created = client.post(
            "/api/v1/indexers",
            headers=headers,
            json={
                "key": "local",
                "name": "Local",
                "plugin_id": "org.solarr.torznab",
                "configuration": {
                    "url": "http://127.0.0.1:1",
                    "api_key": "top-secret-indexer-key",
                    "timeout": "0.5",
                },
            },
        )
        assert created.status_code == 200, created.text
        folder = client.post("/api/v1/root-folders", headers=headers, json={"path": str(library)})
        assert folder.status_code == 201, folder.text
        unknown = client.get("/api/v1/diagnostics/health", headers=headers).json()
        started = client.post("/api/v1/diagnostics/health", headers=headers)
        report = _poll_report(client, headers)
        entries = client.get(
            "/api/v1/diagnostics/entries", headers=headers, params={"level": "error"}
        )
        oversized = client.get(
            "/api/v1/diagnostics/entries", headers=headers, params={"page_size": 101}
        )
        bad_level = client.get(
            "/api/v1/diagnostics/entries", headers=headers, params={"level": "debug"}
        )

    unknown_checks = {check["id"]: check for check in unknown["checks"]}
    assert unknown_checks["indexer:local"]["status"] == "unknown"
    assert unknown_checks["indexer:local"]["checked_at"] is None
    assert started.status_code == 202
    checks = {check["id"]: check for check in report["checks"]}
    indexer = checks["indexer:local"]
    assert indexer["status"] == "error"
    assert indexer["guidance"] in {"provider-unreachable", "provider-timeout"}
    assert indexer["component"] == "Local" and indexer["kind"] == "indexer"
    assert isinstance(indexer["checked_at"], str) and indexer["checked_at"].endswith("Z")
    assert checks[f"storage:{library}"]["status"] in {"ok", "warning"}
    assert checks["host:database"]["status"] == "ok"
    assert report["stale_after_seconds"] == 12 * 60 * 60
    assert entries.status_code == 200
    page = entries.json()
    assert page["total"] >= 1 and page["capacity"] == 1000
    assert "system.diagnostics" in page["components"]
    assert all(item["level"] == "error" for item in page["items"])
    assert oversized.status_code == 422 and bad_level.status_code == 422
    for body in (report, page):
        assert "top-secret-indexer-key" not in str(body)
        assert "api-secret" not in str(body)


def test_redactor_covers_unencoded_userinfo_and_unquoted_pairs_and_fails_closed() -> None:
    reads = {"fail": False}

    def secrets() -> tuple[str, ...]:
        if reads["fail"]:
            raise RuntimeError("database is locked")
        return ("plain-secret-value",)

    redact = Redactor(secrets)
    assert "ss@" not in redact("http://user:p@ss@host/api")
    assert redact("token: tok-1, api_key: 'k-2'") == f"token: {REMOVED}, api_key: '{REMOVED}'"
    assert redact("x plain-secret-value") == f"x {REMOVED}"
    reads["fail"] = True
    assert redact("x plain-secret-value") == f"x {REMOVED}"


def test_a_failed_run_message_is_redacted_and_a_later_failure_is_reported(
    tmp_path: Path,
) -> None:
    def broken_folders() -> list[Folder]:
        raise RuntimeError(f"cannot read root folders with apikey={SECRET}")

    indexers = FakeProviders()
    with _jobs(tmp_path) as jobs:
        _finish(jobs, _service(jobs, tmp_path, {"indexer": indexers}, []))
        failing = DiagnosticsService(
            jobs,
            {"indexer": indexers},
            broken_folders,
            lambda: None,
            tmp_path,
            Redactor(lambda: (SECRET,)),
        )
        job = failing.run()
        assert job.id is not None
        failed = jobs.poll(job.id, timeout=10)

    assert failed.state is JobState.FAILED
    assert SECRET not in failed.message and REMOVED in failed.message
    with _jobs(tmp_path) as jobs:
        report = _service(jobs, tmp_path, {"indexer": indexers}, []).report()
    assert report.run is not None and report.run.state is JobState.FAILED
    assert report.checked_at is not None


def test_an_uninstalled_plugins_values_are_secrets_only_when_they_could_be(
    tmp_path: Path,
) -> None:
    """Integration review L1: ``1``, ``true`` or ``torrent`` are not credentials."""

    database = tmp_path / "library.db"
    migrate(database)
    store = PluginInstanceStore(create_library_engine(database), kind=INDEXER_KIND)
    kept = {
        "api_key": "abcdefgh12345",
        "url": "http://tracker.invalid/feed",
        "long_number": "123456789012345",
        "short_password": "hunter22",
    }
    ordinary = {
        "enabled": "true",
        "flag": "False",
        "count": "1",
        "port": "8080",
        "ratio": "1.5",
        "protocol": "torrent",
    }
    store.add(PluginInstance(None, "gone", "Gone", "org.example.uninstalled", 1, kept | ordinary))
    service = IndexerService(
        discover_indexers(()), store, WriteCoordinator(), channel=InProcessPluginChannel()
    )

    secrets = set(service.secret_values())

    assert secrets == set(kept.values())
    redact = Redactor(service.secret_values)
    assert (
        redact("protocol torrent count 1 enabled true") == "protocol torrent count 1 enabled true"
    )
    assert redact("key abcdefgh12345") == f"key {REMOVED}"


def test_redactor_rereads_secrets_only_when_the_generation_changes() -> None:
    """Integration review L2: one read per configuration write, not per record."""

    stored = ["first-secret-value"]
    reads: list[int] = []
    generation = [0]

    def secrets() -> tuple[str, ...]:
        reads.append(1)
        return tuple(stored)

    redact = Redactor(secrets, lambda: generation[0])
    for _ in range(5):
        assert redact("x first-secret-value") == f"x {REMOVED}"
    assert len(reads) == 1

    # A newly saved secret is redacted on the very next call after the write.
    stored.append("second-secret-value")
    generation[0] += 1
    assert redact("y second-secret-value") == f"y {REMOVED}"
    assert len(reads) == 2

    # A write the generation cannot see (another process) is picked up by age.
    aged = Redactor(secrets, lambda: 0, max_age=0.0)
    aged("a")
    aged("b")
    assert len(reads) == 4


def test_a_secret_saved_at_runtime_is_redacted_from_the_next_captured_record(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    secret = "fresh-indexer-key-0042"
    target = logging.getLogger("solarr.test_runtime_secret")

    with TestClient(app) as client:
        # Captured once before the save, so the redactor holds a cached set.
        target.warning("before the save")
        created = client.post(
            "/api/v1/indexers",
            headers=headers,
            json={
                "key": "local",
                "name": "Local",
                "plugin_id": "org.solarr.torznab",
                "configuration": {"url": "http://127.0.0.1:1", "api_key": secret},
            },
        )
        assert created.status_code == 200, created.text
        target.warning("indexer answered with value %s inline", secret)
        entries = client.get(
            "/api/v1/diagnostics/entries", headers=headers, params={"level": "warning"}
        ).json()

    messages = [item["message"] for item in entries["items"]]
    assert any("indexer answered with value" in message for message in messages)
    assert all(secret not in message for message in messages)


def test_disk_space_lists_each_filesystem_once_with_the_locations_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    films = tmp_path / "films"
    shows = tmp_path / "shows"
    hung = tmp_path / "hung"
    for folder in (films, shows, hung):
        folder.mkdir()
    real_usage = _diagnostics_checks.shutil.disk_usage
    hung_reads: list[float] = []

    def usage(path: str | Path) -> Any:
        if Path(path) == hung:
            hung_reads.append(monotonic())
            sleep(5)
        return real_usage(path)

    monkeypatch.setattr(_diagnostics_checks.shutil, "disk_usage", usage)
    folders = [
        Folder("films", str(films)),
        Folder("gone", str(tmp_path / "unmounted")),
        Folder("shows", str(shows)),
        Folder("hung", str(hung)),
    ]
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {}, folders)
        started = monotonic()
        disks = service.disk_space()
        elapsed = monotonic() - started
        again = service.disk_space()

    assert elapsed < 3, "a hung mount must not hold the read past its deadline"
    # The data directory and two folders share tmp_path's filesystem: one row,
    # as Sonarr lists one row per mount, naming every configured location on it.
    shared, gone, stuck = disks
    assert [(location.kind, location.key, location.path) for location in shared.locations] == [
        (DiskLocationKind.DATA_DIRECTORY, None, str(tmp_path)),
        (DiskLocationKind.ROOT_FOLDER, "films", str(films)),
        (DiskLocationKind.ROOT_FOLDER, "shows", str(shows)),
    ]
    assert shared.total_bytes is not None and shared.free_bytes is not None
    assert 0 <= shared.free_bytes <= shared.total_bytes
    # An unreadable location is its own row with no figures, never a guess.
    assert [location.key for location in gone.locations] == ["gone"]
    assert (gone.free_bytes, gone.total_bytes) == (None, None)
    assert [location.key for location in stuck.locations] == ["hung"]
    assert (stuck.free_bytes, stuck.total_bytes) == (None, None)
    # A page polling a dead mount must not pile up one stuck thread per read.
    assert len(hung_reads) == 1
    assert again[-1].locations == stuck.locations and again[-1].free_bytes is None


def test_concurrent_disk_space_reads_share_one_read_per_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    films = tmp_path / "films"
    films.mkdir()
    real_usage = _diagnostics_checks.shutil.disk_usage
    calls: list[str] = []
    calls_lock = Lock()

    def slow_usage(path: str | Path) -> Any:
        with calls_lock:
            calls.append(str(path))
        sleep(0.2)
        return real_usage(path)

    monkeypatch.setattr(_diagnostics_checks.shutil, "disk_usage", slow_usage)
    # A root folder at the data directory's own path is one read, not two.
    folders = [Folder("films", str(films)), Folder("here", str(tmp_path))]
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {}, folders)
        answers: list[tuple[DiskSpace, ...]] = []
        viewers = [Thread(target=lambda: answers.append(service.disk_space())) for _ in range(2)]
        for viewer in viewers:
            viewer.start()
        for viewer in viewers:
            viewer.join(30)

    assert len(answers) == 2
    for disks in answers:
        # Two viewers at once both see healthy locations as read, not stuck.
        (disk,) = disks
        assert [location.key for location in disk.locations] == [None, "films", "here"]
        assert disk.free_bytes is not None
    assert sorted(calls) == sorted([str(tmp_path), str(films)])


def test_a_path_the_host_cannot_stat_answers_at_once_as_unreadable(tmp_path: Path) -> None:
    folders = [Folder("bad", "/tmp/nul\0byte")]
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {}, folders)
        service._local_timeout = 5.0
        started = monotonic()
        disks = service.disk_space()
        elapsed = monotonic() - started
        # Finished reads are not kept, so the table of reads stays bounded.
        kept = dict(service._disk_reads)

    assert elapsed < 4, "a refused path must not wait out the deadline"
    assert [location.key for location in disks[-1].locations] == ["bad"]
    assert disks[-1].free_bytes is None
    assert all(not read.done.is_set() for read in kept.values())


def test_disk_space_gives_each_filesystem_its_own_row_in_first_seen_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    films = tmp_path / "films"
    usb = tmp_path / "usb"
    shows = tmp_path / "shows"
    for folder in (films, usb, shows):
        folder.mkdir()
    real_stat = _diagnostics_checks.os.stat

    @dataclass(frozen=True)
    class OtherDevice:
        st_dev: int

    def stat(path: Any, *args: Any, **kwargs: Any) -> Any:
        if Path(path) == usb:
            return OtherDevice(real_stat(path).st_dev + 1)
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(_diagnostics_checks.os, "stat", stat)
    folders = [Folder("films", str(films)), Folder("usb", str(usb)), Folder("shows", str(shows))]
    with _jobs(tmp_path) as jobs:
        disks = _service(jobs, tmp_path, {}, folders).disk_space()

    assert [[location.key for location in disk.locations] for disk in disks] == [
        [None, "films", "shows"],
        ["usb"],
    ]
    assert all(disk.free_bytes is not None for disk in disks)


def test_http_host_status_states_version_start_data_directory_and_disks(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    library = tmp_path / "media"
    library.mkdir()

    with TestClient(app) as client:
        refused = client.get("/api/v1/diagnostics/status")
        folder = client.post("/api/v1/root-folders", headers=headers, json={"path": str(library)})
        assert folder.status_code == 201, folder.text
        (tmp_path / "unmounted").mkdir()
        gone = client.post(
            "/api/v1/root-folders",
            headers=headers,
            json={"path": str(tmp_path / "unmounted")},
        )
        assert gone.status_code == 201, gone.text
        (tmp_path / "unmounted").rmdir()
        answer = client.get("/api/v1/diagnostics/status", headers=headers)

    assert refused.status_code == 401
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["version"] == solarr.__version__
    assert body["data_directory"] == str(tmp_path)
    assert isinstance(body["started_at"], str) and body["started_at"].endswith("Z")
    assert body["python_version"] and body["sqlite_version"]
    # Uptime is the host's own count, so a browser clock cannot skew it.
    assert isinstance(body["uptime_seconds"], int) and 0 <= body["uptime_seconds"] < 60
    disk, unread = body["disks"]
    assert unread == {
        "locations": [
            {
                "kind": "root-folder",
                "key": str(tmp_path / "unmounted"),
                "path": str(tmp_path / "unmounted"),
            }
        ],
        "free_bytes": None,
        "total_bytes": None,
    }
    assert disk["locations"] == [
        {"kind": "data-directory", "key": None, "path": str(tmp_path)},
        {"kind": "root-folder", "key": str(library), "path": str(library)},
    ]
    assert 0 <= disk["free_bytes"] <= disk["total_bytes"]
    assert "api-secret" not in answer.text


@pytest.mark.parametrize("race", [False, True])
def test_starting_plugin_is_unknown_without_provider_failure(tmp_path: Path, race: bool) -> None:
    from solarr.plugins.channel import PluginStarting

    providers = FakeProviders()
    calls: list[str] = []

    def starting() -> ProbeResult:
        calls.append("probe")
        raise PluginStarting("plugin worker restarting")

    providers.add("pending", starting, status="available" if race else "starting")
    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"indexer": providers}, [])
        _finish(jobs, service)
        result = next(check for check in service.report().checks if check.id == "indexer:pending")
    assert result.status is CheckStatus.UNKNOWN
    assert result.guidance is None
    assert calls == (["probe"] if race else [])
