"""Indexer failure back-off: upstream's escalation, skipping and health check (ADR-0059)."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast, override

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.media import LibraryTarget, MediaItem
from solarr.plugins.channel import PluginCallInterrupted, PluginUnavailable, ScriptedCall
from solarr.plugins.provider_status import (
    ESCALATION_BACKOFF,
    BackoffState,
    ProviderStatusService,
    backoff_state,
)
from solarr.queue import AcquisitionState
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.provider_status import ProviderStatus, ProviderStatusStore
from solarr.system.diagnostics import CheckStatus
from solarr_plugin_api import INDEXER_KIND, IndexerQuery

from .test_acquisition import Pipeline, Seams, _build_pipeline
from .test_diagnostics import _jobs, _service
from .test_rss_sync import EPISODE_TWO, MOVIE, build
from .test_storage import _migrate_to

STARTED = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
FILM = LibraryTarget("movie", "blade-runner")


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, by: timedelta) -> None:
        self.now += by


def _store(tmp_path: Path) -> ProviderStatusStore:
    database = tmp_path / "status.db"
    migrate(database)
    return ProviderStatusStore(create_library_engine(database), kind=INDEXER_KIND)


def _backoff(store: ProviderStatusStore, clock: Clock) -> ProviderStatusService:
    return ProviderStatusService(store, kind_label="indexer", now=clock, started=STARTED)


def _until(service: ProviderStatusService, key: str) -> timedelta | None:
    status = service.get(key)
    return None if status.disabled_until is None else status.disabled_until - service.now()


def test_failures_escalate_through_upstream_periods_and_cap_at_a_day(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    service = _backoff(_store(tmp_path), clock)

    periods: list[int] = []
    for _ in range(len(ESCALATION_BACKOFF) + 1):
        service.record_failure("slow", lambda: "Slow")
        until = _until(service, "slow")
        assert until is not None
        periods.append(int(until.total_seconds()))
        clock.advance(timedelta(seconds=1))

    # EscalationBackOff.Periods from level 1: the first failure disables for a
    # minute, each later one for the next period, never past 24 hours.
    assert periods == [60, 300, 900, 1800, 3600, 10800, 21600, 43200, 86400, 86400, 86400]
    status = service.get("slow")
    assert status.escalation_level == len(ESCALATION_BACKOFF) - 1
    assert status.initial_failure == STARTED + timedelta(hours=1)
    assert status.most_recent_failure == clock.now - timedelta(seconds=1)


def test_a_success_lowers_the_level_by_one_and_lifts_the_disable(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    service = _backoff(_store(tmp_path), clock)
    for _ in range(3):
        service.record_failure("slow", lambda: "Slow")
    assert service.blocked(["slow", "fine"]).keys() == {"slow"}

    service.record_success("slow", lambda: "Slow")

    status = service.get("slow")
    assert (status.escalation_level, status.disabled_until) == (2, None)
    assert service.blocked(["slow"]) == {}
    # The next failure resumes from the remaining level, as upstream does.
    service.record_failure("slow", lambda: "Slow")
    assert _until(service, "slow") == timedelta(seconds=ESCALATION_BACKOFF[3])
    service.record_success("slow", lambda: "Slow")
    service.record_success("slow", lambda: "Slow")
    service.record_success("slow", lambda: "Slow")
    assert service.get("slow").escalation_level == 0
    service.record_success("slow", lambda: "Slow")
    assert service.get("slow").escalation_level == 0


def test_the_back_off_lapses_without_a_success(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    service = _backoff(_store(tmp_path), clock)
    service.record_failure("slow", lambda: "Slow")

    clock.advance(timedelta(seconds=59))
    assert service.blocked(["slow"]).keys() == {"slow"}
    clock.advance(timedelta(seconds=1))
    assert service.blocked(["slow"]) == {}


def test_an_expired_disable_is_asked_again_but_is_still_the_same_outage(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The boundary of the expired state, pinned at ``disabled_until``."""

    clock = Clock(STARTED + timedelta(hours=1))
    service = _backoff(_store(tmp_path), clock)
    assert backoff_state(service.get("slow"), clock.now) is BackoffState.HEALTHY
    service.record_failure("slow", lambda: "Slow")
    disabled_until = service.get("slow").disabled_until
    assert disabled_until is not None

    clock.now = disabled_until - timedelta(microseconds=1)
    assert backoff_state(service.get("slow"), clock.now) is BackoffState.DISABLED
    assert service.blocked(["slow"]).keys() == {"slow"}
    clock.now = disabled_until
    assert backoff_state(service.get("slow"), clock.now) is BackoffState.EXPIRED
    assert service.blocked(["slow"]) == {}

    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="solarr.plugins.provider_status"):
        service.record_failure("slow", lambda: "Slow")

    assert service.get("slow").escalation_level == 2
    # A continued outage: no second "is failing" warning.
    assert [record.levelno for record in caplog.records] == [logging.DEBUG]
    service.record_success("slow", lambda: "Slow")
    assert backoff_state(service.get("slow"), clock.now) is BackoffState.FAILING


def test_failures_in_the_startup_grace_do_not_escalate_past_five_minutes(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(minutes=1))
    store = _store(tmp_path)
    service = _backoff(store, clock)

    for _ in range(4):
        service.record_failure("slow", lambda: "Slow")
    assert service.get("slow").escalation_level == 1
    assert _until(service, "slow") == timedelta(seconds=60)

    # A status escalated before a restart is capped at five minutes while the
    # new process is in its grace period.
    store.save(ProviderStatus("old", 7, STARTED - timedelta(days=1), None, None))
    restarted = _backoff(store, clock)
    restarted.record_failure("old", lambda: "Old")
    assert restarted.get("old").escalation_level == 7
    assert _until(restarted, "old") == timedelta(seconds=300)

    clock.advance(timedelta(minutes=15))
    restarted.record_failure("slow", lambda: "Slow")
    assert restarted.get("slow").escalation_level == 2


def test_the_status_survives_a_restart_and_a_removed_indexer_forgets_it(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    store = _store(tmp_path)
    first = _backoff(store, clock)
    for _ in range(3):
        first.record_failure("slow", lambda: "Slow")

    second = _backoff(store, clock)

    assert second.get("slow") == first.get("slow")
    assert second.blocked(["slow"]).keys() == {"slow"}
    second.forget("slow")
    assert _backoff(store, clock).get("slow") == ProviderStatus("slow")


def test_only_the_outage_and_the_recovery_reach_the_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    service = _backoff(_store(tmp_path), clock)

    with caplog.at_level(logging.INFO, logger="solarr.plugins.provider_status"):
        for _ in range(5):
            service.record_failure("slow", lambda: "Tokyo Toshokan")
        service.record_success("slow", lambda: "Tokyo Toshokan")
        service.record_success("slow", lambda: "Tokyo Toshokan")

    assert [(record.levelname, record.getMessage()) for record in caplog.records] == [
        (
            "WARNING",
            "indexer 'Tokyo Toshokan' is failing and is skipped until 2026-10-01T13:01:00+00:00",
        ),
        (
            "INFO",
            "indexer 'Tokyo Toshokan' answers again after failures since 2026-10-01T13:00:00+00:00",
        ),
    ]


# -- search, RSS and the sweep's outage rule ---------------------------------


class _LockableStatus(ProviderStatusStore):
    """A status table whose writes can start failing, as a locked database's do."""

    locked = False

    @override
    def save(self, status: ProviderStatus) -> None:
        if self.locked:
            raise OperationalError("UPDATE provider_status", {}, Exception("database is locked"))
        super().save(status)


def _library_status(tmp_path: Path) -> ProviderStatusStore:
    """The status table of the database the host under test opens."""

    database = tmp_path / "library.db"
    migrate(database)
    return ProviderStatusStore(create_library_engine(database), kind=INDEXER_KIND)


def _backed_off_pipeline(
    tmp_path: Path,
    clock: Clock,
    *,
    catalog: str = "",
    extra_indexers: Sequence[tuple[str, str]] = (),
) -> tuple[Pipeline, ProviderStatusService]:
    backoff = _backoff(_library_status(tmp_path), clock)
    pipeline = _build_pipeline(
        tmp_path,
        catalog=catalog,
        extra_indexers=extra_indexers,
        seams=Seams(indexer_status=backoff),
    )
    return pipeline, backoff


def test_a_failing_indexer_is_backed_off_and_skipped_by_the_next_search(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(tmp_path, clock, extra_indexers=[("flaky", "broken")])

    pipeline.service.candidates(FILM, ("default",))
    assert backoff.get("flaky").escalation_level == 1
    assert backoff.get("controlled") == ProviderStatus("controlled")

    record = pipeline.service.start(FILM, ("default",))

    # Not asked again while backed off: its level did not rise.
    assert backoff.get("flaky").escalation_level == 1
    assert record.state is AcquisitionState.GRABBED
    assert record.indexer == "controlled"
    clock.advance(timedelta(minutes=1))
    pipeline.service.candidates(FILM, ("default",))
    assert backoff.get("flaky").escalation_level == 2


@pytest.mark.parametrize(("remaining", "level"), [(300.0, 1), (5.0, 0)])
def test_a_timeout_counts_only_when_the_indexer_had_its_own_budget(
    tmp_path: Path, remaining: float, level: int
) -> None:
    """A search cut short by its operation's deadline is no indexer failure."""

    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(tmp_path, clock, extra_indexers=[("flaky", "broken")])

    pipeline.service.run_automatic(FILM, ("default",), operation_guard=lambda: remaining)

    assert backoff.get("flaky").escalation_level == level


@pytest.mark.parametrize("later_query_times_out", [False, True])
def test_one_outcome_per_indexer_and_a_spent_shared_budget_is_no_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, later_query_times_out: bool
) -> None:
    """Upstream records once per FetchReleases; an indexer that answered is not failing."""

    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(
        tmp_path, clock, extra_indexers=[("flaky", "qualities")]
    )
    for _ in range(3):
        backoff.record_failure("flaky", lambda: "Flaky")
    clock.advance(timedelta(hours=1))
    module = pipeline.modules["movie"]

    def two_queries(items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        return (IndexerQuery("Blade Runner 1982"), IndexerQuery("Blade Runner"))

    monkeypatch.setattr(module, "search_queries", two_queries)
    calls: list[str] = []

    def second_query_times_out(call: ScriptedCall) -> object:
        query = cast(IndexerQuery, call.arguments[0])
        if call.generation.instance == "flaky":
            calls.append(query.query)
            if later_query_times_out and len(calls) == 2:
                raise TimeoutError("budget spent")
        return call.proceed()

    pipeline.channel.scripts[("*", "search")] = second_query_times_out

    candidates = pipeline.service.candidates(FILM, ("default",))

    assert calls == ["Blade Runner 1982", "Blade Runner"]
    assert any(candidate.indexer == "flaky" for candidate in candidates)
    status = backoff.get("flaky")
    assert (status.escalation_level, status.disabled_until) == (2, None)


@pytest.mark.parametrize(
    "unavailable",
    [
        PluginUnavailable("plugin generation released"),
        PluginUnavailable("plugin channel stopped"),
        PluginCallInterrupted("plugin worker stopped during the call"),
    ],
    ids=["released", "stopped", "interrupted"],
)
def test_a_worker_the_host_stopped_is_no_indexer_failure(
    tmp_path: Path, unavailable: PluginUnavailable
) -> None:
    """Only the provider's own failures back an indexer off."""

    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(
        tmp_path, clock, extra_indexers=[("flaky", "qualities")]
    )

    def host_stopped(call: ScriptedCall) -> object:
        if call.generation.instance == "flaky":
            raise unavailable
        return call.proceed()

    pipeline.channel.scripts[("*", "search")] = host_stopped

    candidates = pipeline.service.candidates(FILM, ("default",))

    assert backoff.get("flaky") == ProviderStatus("flaky")
    # The other indexer still answered the search.
    assert any(candidate.indexer == "controlled" for candidate in candidates)


def test_a_removed_indexer_stays_forgotten_until_it_is_added_again(tmp_path: Path) -> None:
    """A search in flight at removal reports after ``forget``."""

    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(
        tmp_path, clock, extra_indexers=[("flaky", "qualities")]
    )
    instance = pipeline.indexers.get("flaky").instance
    backoff.record_failure("flaky", lambda: "Flaky")

    pipeline.indexers.remove("flaky")
    # The in-flight search's outcome arrives after the removal.
    backoff.record_failure("flaky", lambda: "Flaky")

    assert backoff.get("flaky") == ProviderStatus("flaky")
    assert _backoff(_library_status(tmp_path), clock).get("flaky") == ProviderStatus("flaky")
    pipeline.indexers.add(replace(instance, id=None))
    backoff.record_failure("flaky", lambda: "Flaky")
    assert backoff.get("flaky").escalation_level == 1


def test_a_back_off_that_cannot_be_saved_never_fails_the_search(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    database = tmp_path / "library.db"
    migrate(database)
    store = _LockableStatus(create_library_engine(database), kind=INDEXER_KIND)
    backoff = _backoff(store, clock)
    pipeline = _build_pipeline(
        tmp_path, extra_indexers=[("flaky", "broken")], seams=Seams(indexer_status=backoff)
    )
    backoff.record_failure("controlled", lambda: "Controlled")
    clock.advance(timedelta(minutes=5))

    store.locked = True
    with caplog.at_level(logging.WARNING, logger="solarr.plugins.provider_status"):
        record = pipeline.service.start(FILM, ("default",))

    assert record.state is AcquisitionState.GRABBED
    assert record.indexer == "controlled"
    assert backoff.get("controlled").escalation_level == 0
    assert backoff.get("flaky").escalation_level == 1
    assert sorted(
        r.getMessage().split(":")[0] for r in caplog.records if "was not saved" in r.getMessage()
    ) == [
        "indexer back-off for 'controlled' was not saved",
        "indexer back-off for 'flaky' was not saved",
    ]
    store.locked = False
    backoff.record_failure("flaky", lambda: "Flaky")
    assert _backoff(store, clock).get("flaky").escalation_level == 2


def test_every_eligible_indexer_backed_off_is_an_outage(tmp_path: Path) -> None:
    """The sweep halts on this message (ADR-0055); a backed-off indexer still counts."""

    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(tmp_path, clock, extra_indexers=[("flaky", "broken")])
    backoff.record_failure("controlled", lambda: "Controlled")
    backoff.record_failure("flaky", lambda: "Flaky")

    record = pipeline.service.start(FILM, ("default",))

    assert record.state is AcquisitionState.FAILED
    assert record.message == (
        "all eligible indexers unavailable: "
        "Controlled (backed off until 2026-10-01T13:01:00+00:00), "
        "Flaky (backed off until 2026-10-01T13:01:00+00:00)"
    )
    assert backoff.get("controlled").escalation_level == 1


def test_one_indexer_backed_off_is_no_outage(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(
        tmp_path, clock, catalog="broken", extra_indexers=[("flaky", "qualities")]
    )
    backoff.record_failure("controlled", lambda: "Controlled")

    record = pipeline.service.start(FILM, ("default",))

    assert record.state is AcquisitionState.GRABBED
    assert record.indexer == "flaky"


def test_a_refused_search_counts_the_backed_off_indexers_and_the_debug_log_names_them(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(
        tmp_path,
        clock,
        catalog="titles:Wrong.Film.1982.1080p.BluRay.x264-GRP",
        extra_indexers=[("flaky", "broken")],
    )
    backoff.record_failure("flaky", lambda: "Flaky")

    with caplog.at_level(logging.DEBUG, logger="solarr.acquisition"):
        record = pipeline.service.start(FILM, ("default",))

    assert record.message == ("1 release found, none accepted; 1 of 2 indexers unavailable")
    assert (
        "indexers unavailable for Blade Runner 1982: "
        "Flaky (backed off until 2026-10-01T13:01:00+00:00)"
    ) in [entry.getMessage() for entry in caplog.records if entry.levelno == logging.DEBUG]


def test_an_answer_after_the_back_off_lapses_counts_as_recovery(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(tmp_path, clock)
    backoff.record_failure("controlled", lambda: "Controlled")
    backoff.record_failure("controlled", lambda: "Controlled")
    clock.advance(timedelta(minutes=5))

    record = pipeline.service.start(FILM, ("default",))

    assert record.state is AcquisitionState.GRABBED
    status = backoff.get("controlled")
    assert (status.escalation_level, status.disabled_until) == (1, None)


def test_rss_sync_skips_a_backed_off_feed_and_backs_off_a_failing_one(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    backoff = _backoff(_library_status(tmp_path), clock)
    host = build(
        tmp_path,
        {"skipped": MOVIE, "broken": "broken", "feed": EPISODE_TWO},
        indexer_status=backoff,
    )
    backoff.record_failure("skipped", lambda: "Skipped")

    summary = host.sync.run()

    assert summary.startswith("read 1 release from 1 of 3 indexers (1 backed off after failures)")
    assert [title for _, _, title, _ in host.grabbed()] == [EPISODE_TWO]
    assert backoff.get("skipped").escalation_level == 1
    assert backoff.get("broken").escalation_level == 1
    assert backoff.blocked(["skipped", "broken", "feed"]).keys() == {"skipped", "broken"}


def test_rss_sync_does_not_back_off_a_feed_whose_worker_the_host_stopped(
    tmp_path: Path,
) -> None:
    """For the feed read: a released worker is no failing feed."""

    clock = Clock(STARTED + timedelta(hours=1))
    backoff = _backoff(_library_status(tmp_path), clock)
    host = build(tmp_path, {"released": MOVIE, "feed": EPISODE_TWO}, indexer_status=backoff)

    def host_released(call: ScriptedCall) -> object:
        if call.generation.instance == "released":
            raise PluginUnavailable("plugin generation released")
        return call.proceed()

    host.channel.scripts[("*", "recent")] = host_released

    host.sync.run()

    assert backoff.get("released") == ProviderStatus("released")
    assert [title for _, _, title, _ in host.grabbed()] == [EPISODE_TWO]


# -- health check and native surface -----------------------------------------


@pytest.mark.parametrize(
    ("enabled", "backed_off", "status", "message"),
    [
        (3, (), CheckStatus.OK, "No indexer is backed off after failures"),
        (
            3,
            ("Tokyo Toshokan", "Torrenttip"),
            CheckStatus.WARNING,
            "Indexers unavailable due to failures: Tokyo Toshokan, Torrenttip",
        ),
        (2, ("One", "Two"), CheckStatus.ERROR, "All indexers are unavailable due to failures"),
    ],
)
def test_the_health_check_reports_some_or_all_indexers_unavailable(
    tmp_path: Path,
    enabled: int,
    backed_off: tuple[str, ...],
    status: CheckStatus,
    message: str,
) -> None:
    service = _service(
        _jobs(tmp_path), tmp_path, {}, [], indexer_backoff=lambda: (enabled, backed_off, False)
    )

    checks = {check.id: check for check in service.report().checks}

    check = checks["host:indexer-status"]
    assert (check.status, check.message) == (status, message)
    assert check.checked_at is not None


def test_the_health_check_names_an_indexer_for_as_long_as_it_is_backed_off(
    tmp_path: Path,
) -> None:
    """A deliberate departure from upstream's six-hour cutoff (ADR-0059)."""

    clock = Clock(STARTED + timedelta(days=2))
    store = _library_status(tmp_path)
    # Failing for seven hours and still backed off: upstream would stop naming it.
    store.save(
        ProviderStatus(
            "old", 9, clock.now - timedelta(hours=7), clock.now, clock.now + timedelta(hours=20)
        )
    )
    backoff = _backoff(store, clock)
    pipeline = _build_pipeline(
        tmp_path,
        extra_indexers=[("flaky", "broken"), ("old", "qualities")],
        seams=Seams(indexer_status=backoff),
    )
    backoff.record_failure("flaky", lambda: "Flaky")

    assert pipeline.indexers.unavailable_after_failures() == (3, ("Flaky", "Old"), False)
    clock.advance(timedelta(minutes=1))
    assert pipeline.indexers.unavailable_after_failures() == (3, ("Old",), False)
    clock.advance(timedelta(hours=20))
    assert pipeline.indexers.unavailable_after_failures() == (3, (), False)


PROWLARR = "http://127.0.0.1:1/private-prowlarr"
SYNC_KEY = "sync-secret-1234"


def _sync(client: TestClient, surface: str, name: str, url: str) -> str:
    """One indexer as Prowlarr sends it; the forced save skips the connection test."""

    created = client.post(
        f"/{surface}/api/v3/indexer?forceSave=true",
        headers={"X-Api-Key": "api-secret"},
        json={
            "name": f"{name} (Prowlarr)",
            "implementation": "Torznab",
            "configContract": "TorznabSettings",
            "enableRss": True,
            "enableAutomaticSearch": True,
            "enableInteractiveSearch": True,
            "fields": [
                {"name": "baseUrl", "value": url},
                {"name": "apiPath", "value": "/api"},
                {"name": "apiKey", "value": SYNC_KEY},
            ],
        },
    )
    assert created.status_code == 201, created.text
    return f"{surface}:indexer:{created.json()['id']}"


@pytest.mark.parametrize(
    ("synced", "guidance"),
    [
        pytest.param(
            [("sonarr", "One", f"{PROWLARR}/1/"), ("sonarr", "Two", f"{PROWLARR}/2/")],
            "indexers-shared-source",
            id="two behind one Prowlarr",
        ),
        pytest.param(
            [("sonarr", "One", f"{PROWLARR}/1/"), ("radarr", "Two", f"{PROWLARR}/2/")],
            "indexers-shared-source",
            id="two behind one Prowlarr, one per surface",
        ),
        pytest.param(
            [("sonarr", "One", f"{PROWLARR}/1/"), ("radarr", "One", f"{PROWLARR}/1/")],
            "provider-unreachable",
            id="one synced to both surfaces",
        ),
        pytest.param(
            [("sonarr", "One", f"{PROWLARR}/1/"), ("sonarr", "Two", "http://127.0.0.1:2/2/")],
            "provider-unreachable",
            id="two behind different Prowlarrs",
        ),
        pytest.param(
            [("sonarr", "One", f"{PROWLARR}/one/"), ("sonarr", "Two", f"{PROWLARR}/two/")],
            "provider-unreachable",
            id="two on one site that is no Prowlarr",
        ),
        pytest.param(
            [("sonarr", "One", f"{PROWLARR}/1/")], "provider-unreachable", id="one failing"
        ),
    ],
)
def test_the_health_check_says_when_failing_indexers_share_the_application_that_synced_them(
    tmp_path: Path, synced: list[tuple[str, str, str]], guidance: str
) -> None:
    headers = {"X-Api-Key": "api-secret"}
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        # Healthy, so a lone failure cannot count it.
        _sync(client, "sonarr", "Healthy", f"{PROWLARR}/9/")
        keys = [_sync(client, *indexer) for indexer in synced]
        runtime: Runtime = app.state.runtime
        for key in keys:
            runtime.indexers.record_failure(key)
        health = client.get("/api/v1/diagnostics/health", headers=headers)

    check = next(c for c in health.json()["checks"] if c["id"] == "host:indexer-status")
    names = ", ".join(f"{name} (Prowlarr)" for _, name, _ in synced)
    assert (check["status"], check["message"], check["guidance"]) == (
        "warning",
        f"Indexers unavailable due to failures: {names}",
        guidance,
    )
    assert "private-prowlarr" not in health.text
    assert SYNC_KEY not in health.text


def test_every_indexer_failing_behind_one_prowlarr_is_an_error_with_the_same_hint(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        runtime: Runtime = app.state.runtime
        for number, name in enumerate(("One", "Two"), start=1):
            key = _sync(client, "sonarr", name, f"{PROWLARR}/{number}/")
            runtime.indexers.record_failure(key)
        health = client.get("/api/v1/diagnostics/health", headers={"X-Api-Key": "api-secret"})

    check = next(c for c in health.json()["checks"] if c["id"] == "host:indexer-status")
    assert (check["status"], check["message"], check["guidance"]) == (
        "error",
        "All indexers are unavailable due to failures",
        "indexers-shared-source",
    )


def test_indexers_entered_by_hand_are_not_taken_for_synced_ones(tmp_path: Path) -> None:
    headers = {"X-Api-Key": "api-secret"}
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        for number, key in enumerate(("one", "two"), start=1):
            created = client.post(
                "/api/v1/indexers",
                headers=headers,
                json={
                    "key": key,
                    "name": key.title(),
                    "plugin_id": "org.solarr.torznab",
                    "configuration": {"url": f"{PROWLARR}/{number}", "api_key": "k"},
                },
            )
            assert created.status_code == 200, created.text
            runtime: Runtime = app.state.runtime
            runtime.indexers.record_failure(key)
        health = client.get("/api/v1/diagnostics/health", headers=headers).json()

    check = next(c for c in health["checks"] if c["id"] == "host:indexer-status")
    assert (check["message"], check["guidance"]) == (
        "All indexers are unavailable due to failures",
        "provider-unreachable",
    )


def test_a_backed_off_indexer_is_listed_reported_and_survives_a_restart(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    headers = {"X-Api-Key": "api-secret"}
    for name in ("one", "two"):
        app = create_app(database, "api-secret")
        with TestClient(app) as client:
            if name == "one":
                for key in ("one", "two"):
                    created = client.post(
                        "/api/v1/indexers",
                        headers=headers,
                        json={
                            "key": key,
                            "name": key.title(),
                            "plugin_id": "org.solarr.torznab",
                            "configuration": {"url": "http://127.0.0.1:1", "api_key": "k"},
                        },
                    )
                    assert created.status_code == 200, created.text
                runtime: Runtime = app.state.runtime
                runtime.indexers.record_failure("one")
            assert client.get("/api/v1/indexer-status").status_code == 401
            listed = client.get("/api/v1/indexer-status", headers=headers).json()
            health = client.get("/api/v1/diagnostics/health", headers=headers).json()
            assert [(entry["key"], entry["name"], entry["disabled"]) for entry in listed] == [
                ("one", "One", True)
            ]
            assert listed[0]["escalation_level"] == 1
            assert listed[0]["disabled_until"] is not None
            check = next(c for c in health["checks"] if c["id"] == "host:indexer-status")
            assert (check["status"], check["message"]) == (
                "warning",
                "Indexers unavailable due to failures: One",
            )

    app = create_app(database, "api-secret")
    with TestClient(app) as client:
        assert client.delete("/api/v1/indexers/one", headers=headers).status_code == 200
        assert client.get("/api/v1/indexer-status", headers=headers).json() == []


def test_a_successful_test_of_a_saved_indexer_lowers_its_back_off(tmp_path: Path) -> None:
    clock = Clock(STARTED + timedelta(hours=1))
    pipeline, backoff = _backed_off_pipeline(tmp_path, clock)
    backoff.record_failure("controlled", lambda: "Controlled")
    saved = pipeline.indexers.get("controlled").instance

    result = pipeline.indexers.test(
        saved.plugin_id,
        saved.config_schema_version,
        dict(saved.configuration),
        instance_key="controlled",
    )

    assert result.ok
    assert backoff.get("controlled").escalation_level == 0
    assert backoff.blocked(["controlled"]) == {}


# -- migration ---------------------------------------------------------------


def test_the_status_table_is_added_beside_existing_instances(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _migrate_to(database, "0029_monitor_new_items")

    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO plugin_instances (instance_key, kind, name, plugin_id,"
            " config_schema_version, configuration_json, enabled)"
            " VALUES ('one', 'indexer', 'One', 'org.solarr.torznab', 1, '{}', 1)"
        )

    migrate(database)

    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT count(*) FROM plugin_instances").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM provider_status").fetchone() == (0,)
    store = ProviderStatusStore(create_library_engine(database), kind=INDEXER_KIND)
    assert store.all() == {}
