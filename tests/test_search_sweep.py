"""The periodic missing and cutoff search sweep and its scheduler (ADR-0055)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.acquisition.contract import AcquirableModule
from solarr.acquisition.search_operations import (
    SearchBusyError,
    SearchOperation,
    SearchOutcome,
    SearchPhase,
    SearchTerminalError,
)
from solarr.acquisition.search_sweep import (
    SEARCH_SWEEP_TASK,
    SearchSweep,
    SearchSweepSettings,
    SweepConfiguration,
    backoff_after,
)
from solarr.acquisition.upgrades import UpgradeCandidate
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.files.records import ItemFile
from solarr.media import LibraryTarget, MediaItem
from solarr.media.presentation import ItemPresentation, TargetPresentation
from solarr.queue import AcquisitionRecord, AcquisitionState, SearchFailure
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.scheduled_tasks import ScheduledTaskStore, SearchSweepStore
from solarr.system.jobs import JobState
from solarr.system.scheduler import ScheduledTask, StopSignal, TaskScheduler
from solarr_plugin_api import Release

SHOW = LibraryTarget("tv", "show")
FILM = LibraryTarget("movie", "film")
NOW = datetime(2026, 10, 11, 12, tzinfo=UTC)
TODAY = NOW.date()


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    database = tmp_path / "library.db"
    migrate(database)
    return create_library_engine(database)


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, by: timedelta) -> None:
        self.now += by


@dataclass
class FakeModule:
    """A presentable module whose items carry the given dates."""

    owner: str
    targets: dict[LibraryTarget, dict[str, date | None]]

    def presentations(self) -> tuple[TargetPresentation, ...]:
        return tuple(self.presentation(target) for target in self.targets)

    def presentation(self, target: LibraryTarget) -> TargetPresentation:
        return TargetPresentation(
            target,
            self.owner,
            target.key,
            target.key,
            None,
            tuple(
                ItemPresentation(MediaItem(target, key), key, (index,), dated)
                for index, (key, dated) in enumerate(self.targets[target].items())
            ),
        )


@dataclass
class FakeUnmet:
    items: list[tuple[LibraryTarget, str]]
    #: Items whose present file a profile without upgrades keeps.
    kept: set[str] = field(default_factory=set[str])

    def searchable(self) -> tuple[UpgradeCandidate, ...]:
        return tuple(
            UpgradeCandidate(target, key, "any", None, "no file is present")
            if key not in self.kept
            else UpgradeCandidate(
                target,
                key,
                "locked",
                ItemFile(None, target, key, f"/{key}.mkv", "sdtv"),
                "the present SDTV file is not allowed by the profile and ranks below the cutoff",
                upgradable=False,
            )
            for target, key in self.items
        )


@dataclass
class FakeAcquisitions:
    """Records each search; ``answers`` decides an item's outcome."""

    answers: dict[str, Callable[[LibraryTarget, str], AcquisitionRecord]] = field(
        default_factory=dict
    )
    grabbed: list[AcquisitionRecord] = field(default_factory=list)
    searched: list[tuple[LibraryTarget, str, bool]] = field(default_factory=list)

    def start(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
    ) -> AcquisitionRecord:
        (key,) = item_keys
        self.searched.append((target, key, quiet))
        answer = self.answers.get(key, nothing_found)
        record = answer(target, key)
        if record.state is AcquisitionState.GRABBED:
            self.grabbed.append(record)
        return record

    def live(self) -> tuple[AcquisitionRecord, ...]:
        return tuple(self.grabbed)


def nothing_found(target: LibraryTarget, key: str) -> AcquisitionRecord:
    return AcquisitionRecord(
        "1",
        target,
        (key,),
        AcquisitionState.FAILED,
        key,
        "1 release found, none accepted",
        search_failure=SearchFailure.NOTHING_ACCEPTED,
    )


def grab(target: LibraryTarget, key: str) -> AcquisitionRecord:
    return AcquisitionRecord("2", target, (key,), AcquisitionState.GRABBED, key, "transfer started")


def outage(target: LibraryTarget, key: str) -> AcquisitionRecord:
    return AcquisitionRecord(
        "3",
        target,
        (key,),
        AcquisitionState.FAILED,
        key,
        # Display text only: the sweep halts on the failure code.
        "all eligible indexers unavailable: indexer",
        search_failure=SearchFailure.INDEXERS_UNAVAILABLE,
    )


def busy(target: LibraryTarget, key: str) -> AcquisitionRecord:
    raise SearchBusyError(("9",))


def refused(target: LibraryTarget, key: str) -> AcquisitionRecord:
    return AcquisitionRecord(
        "4",
        target,
        (key,),
        AcquisitionState.FAILED,
        key,
        "download client 'qbit' unavailable: connection refused",
        release=Release("Show.S01E01.1080p", "https://x.invalid/1", protocol="torrent"),
    )


def terminal(
    started: datetime | None,
    phase: SearchPhase = SearchPhase.SEARCHING,
    outcome: SearchOutcome = SearchOutcome.FAILED,
) -> Callable[[LibraryTarget, str], AcquisitionRecord]:
    """A search that ended without a record, having started or not."""

    def answer(target: LibraryTarget, key: str) -> AcquisitionRecord:
        raise SearchTerminalError(
            SearchOperation(
                "op",
                1,
                target,
                (key,),
                "",
                JobState.FAILED,
                phase,
                1,
                NOW,
                started,
                NOW,
                NOW,
                False,
                "search deadline passed",
                outcome,
            )
        )

    return answer


@dataclass
class Sweep:
    sweep: SearchSweep
    store: SearchSweepStore
    settings: SearchSweepSettings
    unmet: FakeUnmet
    acquisitions: FakeAcquisitions
    clock: Clock
    module: FakeModule

    def searched(self) -> list[str]:
        keys = [key for _, key, _ in self.acquisitions.searched]
        self.acquisitions.searched.clear()
        return keys


def make_sweep(
    engine: Engine,
    dates: dict[LibraryTarget, dict[str, date | None]],
    *,
    budget: int = 25,
) -> Sweep:
    module = FakeModule("tv", dates)
    unmet = FakeUnmet([(target, key) for target, items in dates.items() for key in items])
    acquisitions = FakeAcquisitions()
    clock = Clock()
    store = SearchSweepStore(engine)
    settings = SearchSweepSettings(HostSettingsStore(engine))
    settings.update(SweepConfiguration(True, 6, budget))
    # The sweep reads only the presentation side the fake implements.
    by_owner: dict[str, FakeModule] = {"tv": module}
    for target in dates:
        by_owner.setdefault(
            target.owner,
            FakeModule(
                target.owner,
                {t: items for t, items in dates.items() if t.owner == target.owner},
            ),
        )
    modules = cast("tuple[AcquirableModule, ...]", tuple(by_owner.values()))
    sweep = SearchSweep(
        lambda: modules,
        unmet,
        acquisitions,
        store,
        settings,
        clock=clock,
    )
    return Sweep(sweep, store, settings, unmet, acquisitions, clock, module)


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def test_unaired_and_undated_items_of_a_dated_target_are_skipped(engine: Engine) -> None:
    sweep = make_sweep(
        engine,
        {
            SHOW: {"aired": day(-1), "today": day(0), "future": day(3), "tba": None},
            FILM: {"default": None},
        },
    )

    summary = sweep.sweep.run()

    # A target that dates nothing (a movie) is searched as a whole; in a
    # dated target an undated item is not yet announced.
    assert sorted(sweep.searched()) == ["aired", "default"]
    assert "3 not aired" in summary


def test_unmonitored_items_never_reach_the_sweep(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"wanted": day(-2), "unmonitored": day(-2)}})
    # Monitoring is UpgradeService.searchable's filter; the sweep
    # searches exactly what it returns.
    sweep.unmet.items.remove((SHOW, "unmonitored"))

    sweep.sweep.run()

    assert sweep.searched() == ["wanted"]


def test_a_file_a_profile_without_upgrades_keeps_is_not_searched(engine: Engine) -> None:
    """Wanted lists it, as upstream; no grab may replace it, so the sweep skips it."""

    sweep = make_sweep(engine, {SHOW: {"missing": day(-2), "kept": day(-2)}})
    sweep.unmet.kept.add("kept")

    sweep.sweep.run()

    assert sweep.searched() == ["missing"]


def test_searches_are_quiet_and_the_pass_logs_one_line(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2)}})
    sweep.acquisitions.answers["a"] = grab

    with caplog.at_level(logging.INFO, logger="solarr"):
        summary = sweep.sweep.run()

    assert all(quiet for _, _, quiet in sweep.acquisitions.searched)
    lines = [
        record for record in caplog.records if record.name == "solarr.acquisition.search_sweep"
    ]
    assert [record.getMessage() for record in lines] == [
        f"missing and cutoff search sweep {summary}"
    ]
    assert summary.startswith(
        "searched 2 of 2 due items: 1 grabbed, 0 with no releases returned, 1 with releases found but none accepted"
    )


def test_the_summary_tells_no_releases_from_releases_all_refused(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2), "c": day(-3), "d": day(-4)}})

    def empty(target: LibraryTarget, key: str) -> AcquisitionRecord:
        return replace(
            nothing_found(target, key),
            message="no indexer returned candidates",
            search_failure=SearchFailure.NO_CANDIDATES,
        )

    def unasked(target: LibraryTarget, key: str) -> AcquisitionRecord:
        return replace(
            nothing_found(target, key),
            message="no eligible indexers for target tags",
            search_failure=SearchFailure.NO_ELIGIBLE_INDEXERS,
        )

    sweep.acquisitions.answers = {"a": empty, "b": empty, "d": unasked}

    summary = sweep.sweep.run()

    assert summary.startswith(
        "searched 4 of 4 due items: 0 grabbed, 2 with no releases returned, "
        "1 with releases found but none accepted, 1 with no eligible indexer; 0 still due"
    )
    # Neither kind of empty answer is asked again before its wait.
    assert set(sweep.store.all()) == {(SHOW, key) for key in "abcd"}


def test_backoff_waits_one_three_seven_days_then_weekly(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"episode": day(-1)}})
    searched_on: list[int] = []
    for hour in range(0, 24 * 30, 6):
        sweep.clock.now = NOW + timedelta(hours=hour)
        sweep.sweep.run()
        if sweep.searched():
            searched_on.append(hour // 24)

    assert searched_on == [0, 1, 4, 11, 18, 25]
    assert [backoff_after(n).days for n in (1, 2, 3, 4, 9)] == [1, 3, 7, 7, 7]


def test_budget_bounds_a_pass_and_recent_items_go_first(engine: Engine) -> None:
    sweep = make_sweep(
        engine,
        {SHOW: {"old": day(-300), "recent": day(-1), "middle": day(-30)}, FILM: {"default": None}},
        budget=2,
    )

    first = sweep.sweep.run()
    first_searched = sweep.searched()
    sweep.clock.advance(timedelta(hours=6))
    sweep.sweep.run()
    second_searched = sweep.searched()

    assert first_searched == ["recent", "middle"]
    assert "2 still due" in first
    # Never-searched items come before those whose backoff has passed.
    assert second_searched == ["old", "default"]


def test_a_grab_clears_the_backoff_and_an_in_flight_item_is_not_searched(
    engine: Engine,
) -> None:
    sweep = make_sweep(engine, {SHOW: {"episode": day(-1)}})
    sweep.sweep.run()
    assert sweep.store.all()[(SHOW, "episode")].attempts == 1

    sweep.clock.advance(timedelta(days=1))
    sweep.acquisitions.answers["episode"] = grab
    sweep.sweep.run()
    assert sweep.store.all() == {}

    sweep.clock.advance(timedelta(days=1))
    sweep.searched()
    summary = sweep.sweep.run()
    assert sweep.searched() == []
    assert "1 downloading" in summary


def test_an_item_a_grab_of_the_same_pass_covered_is_not_searched_again(
    engine: Engine,
) -> None:
    """A multi-episode release grabbed for one item covers the next."""

    sweep = make_sweep(engine, {SHOW: {"e01": day(-2), "e02": day(-2), "e03": day(-1)}})

    def double(target: LibraryTarget, key: str) -> AcquisitionRecord:
        return AcquisitionRecord(
            "4", target, ("e01", "e02"), AcquisitionState.GRABBED, key, "transfer started"
        )

    sweep.acquisitions.answers["e01"] = double

    summary = sweep.sweep.run()

    assert sweep.searched() == ["e03", "e01"]
    assert summary.startswith(
        "searched 2 of 3 due items: 1 grabbed, 0 with no releases returned, 1 with releases found but none accepted, "
        "1 covered by an earlier grab; 0 still due"
    )


def test_a_new_air_date_restarts_the_backoff(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"episode": day(-1)}})
    sweep.sweep.run()
    sweep.clock.advance(timedelta(days=1))
    sweep.sweep.run()
    assert sweep.store.all()[(SHOW, "episode")].attempts == 2
    sweep.searched()

    sweep.module.targets[SHOW]["episode"] = day(-2)
    sweep.clock.advance(timedelta(hours=6))
    sweep.sweep.run()

    assert sweep.searched() == ["episode"]
    assert sweep.store.all()[(SHOW, "episode")].attempts == 1


def test_items_that_leave_the_sweep_lose_their_backoff(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"episode": day(-1)}})
    sweep.sweep.run()
    sweep.unmet.items.clear()

    sweep.sweep.run()

    assert sweep.store.all() == {}


def test_an_indexer_outage_halts_the_pass_without_spending_backoff(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2)}})
    sweep.acquisitions.answers["a"] = outage

    summary = sweep.sweep.run()

    assert sweep.searched() == ["a"]
    assert sweep.store.all() == {}
    assert summary.endswith("; no indexer answered")


def test_a_busy_item_is_skipped_without_counting_an_attempt(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2)}})
    sweep.acquisitions.answers["a"] = busy

    summary = sweep.sweep.run()

    assert set(sweep.store.all()) == {(SHOW, "b")}
    assert "1 skipped as busy" in summary


def test_a_search_that_failed_after_it_ran_backs_off(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"ran": day(-1), "cancelled": day(-2), "plugin": day(-3)}})

    def plugin_bug(target: LibraryTarget, key: str) -> AcquisitionRecord:
        raise TypeError("plugin returned the wrong shape")

    sweep.acquisitions.answers["ran"] = terminal(NOW)
    sweep.acquisitions.answers["cancelled"] = terminal(None)
    sweep.acquisitions.answers["plugin"] = plugin_bug

    summary = sweep.sweep.run()

    # A failure that repeats must not hold the front of every pass; one
    # cancelled before it ran asked nothing and keeps its place.
    assert set(sweep.store.all()) == {(SHOW, "ran"), (SHOW, "plugin")}
    assert "2 failed, 1 skipped as busy" in summary


def test_a_release_no_client_took_halts_the_pass_without_backoff(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2)}})

    sweep.acquisitions.answers["a"] = refused

    summary = sweep.sweep.run()

    assert sweep.searched() == ["a"]
    assert sweep.store.all() == {}
    assert summary.endswith(
        "; no download client took a release: "
        "download client 'qbit' unavailable: connection refused"
    )


def test_a_release_that_cannot_be_fetched_delays_only_its_own_item(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2), "c": day(-3)}})

    def unfetchable(target: LibraryTarget, key: str) -> AcquisitionRecord:
        return replace(
            refused(target, key),
            message="the release could not be fetched from its download link: HTTP 500",
            search_failure=SearchFailure.RELEASE_NOT_FETCHED,
        )

    sweep.acquisitions.answers = {"a": unfetchable, "b": grab}

    summary = sweep.sweep.run()

    assert sweep.searched() == ["a", "b", "c"]
    assert set(sweep.store.all()) == {(SHOW, "a"), (SHOW, "c")}
    assert (
        "1 grabbed, 0 with no releases returned, 1 with releases found but none accepted, 1 failed; 0 still due"
        in summary
    )
    # The next pass does not start at the same item again.
    sweep.sweep.run()
    assert sweep.searched() == []


def test_a_client_that_never_answers_halts_the_pass_after_one_item(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2)}})

    sweep.acquisitions.answers["a"] = terminal(NOW, SearchPhase.UNCERTAIN, SearchOutcome.UNCERTAIN)

    summary = sweep.sweep.run()

    assert sweep.searched() == ["a"]
    assert set(sweep.store.all()) == {(SHOW, "a")}
    assert summary.endswith("; a download client did not answer")
    # The next pass starts at the item behind it.
    sweep.sweep.run()
    assert sweep.searched() == ["b"]


def test_a_pass_cut_short_by_a_killed_process_reads_as_interrupted(engine: Engine) -> None:
    store = ScheduledTaskStore(engine)
    store.started("test.task", NOW)
    task = ScheduledTask("test.task", lambda: timedelta(hours=6), lambda: False, lambda _: "")

    scheduler = TaskScheduler(store, (task,), clock=Clock(NOW + timedelta(hours=1)))
    scheduler.start()
    scheduler.shutdown()

    last = store.get("test.task")
    assert last is not None
    assert (last.summary, last.finished) == (
        "interrupted by host restart",
        NOW + timedelta(hours=1),
    )


def test_a_host_with_scheduled_tasks_runs_a_pass_and_shuts_down(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret", scheduled_tasks=True)
    with TestClient(app) as client:
        headers = {"X-Api-Key": "api-secret"}
        deadline = monotonic() + 30
        status = client.get("/api/v1/settings/search-sweep", headers=headers).json()
        while status["last_finished"] is None and monotonic() < deadline:
            sleep(0.05)
            status = client.get("/api/v1/settings/search-sweep", headers=headers).json()

    # The thread started on its own, ran its first pass, and the lifespan's
    # exit returned with it stopped.
    assert status["running"] is True
    assert status["last_summary"].startswith("nothing was due a search; ")
    runtime = cast(Runtime, app.state.runtime)
    assert runtime.scheduler.running is False


def test_a_stop_signal_ends_the_pass_between_items(engine: Engine) -> None:
    sweep = make_sweep(engine, {SHOW: {"a": day(-1), "b": day(-2)}})
    event = Event()

    def stop_after_first(target: LibraryTarget, key: str) -> AcquisitionRecord:
        event.set()
        return nothing_found(target, key)

    sweep.acquisitions.answers["a"] = stop_after_first

    summary = sweep.sweep.run(StopSignal(event))

    assert sweep.searched() == ["a"]
    assert summary.endswith("; stopped by shutdown")


def test_settings_default_validate_and_persist(engine: Engine) -> None:
    settings = SearchSweepSettings(HostSettingsStore(engine))
    assert settings.current() == SweepConfiguration(True, 6, 25)

    with pytest.raises(ValueError, match="budget"):
        settings.update(SweepConfiguration(True, 6, 0))
    with pytest.raises(ValueError, match="interval"):
        settings.update(SweepConfiguration(True, 169, 25))
    settings.update(SweepConfiguration(False, 12, 40))

    assert SearchSweepSettings(HostSettingsStore(engine)).current() == SweepConfiguration(
        False, 12, 40
    )


def test_scheduler_runs_due_tasks_and_resumes_its_schedule_after_restart(
    engine: Engine,
) -> None:
    clock = Clock()
    runs: list[datetime] = []
    enabled = [True]

    def run(_: StopSignal) -> str:
        runs.append(clock())
        return "done"

    task = ScheduledTask("test.task", lambda: timedelta(hours=6), lambda: enabled[0], run)
    scheduler = TaskScheduler(ScheduledTaskStore(engine), (task,), clock=clock)

    scheduler.run_due()
    clock.advance(timedelta(hours=5))
    scheduler.run_due()
    assert runs == [NOW]

    # A new scheduler over the same store is a restart: the stored start
    # time, not process start, decides when the task is next due.
    restarted = TaskScheduler(ScheduledTaskStore(engine), (task,), clock=clock)
    restarted.run_due()
    assert runs == [NOW]
    clock.advance(timedelta(hours=1))
    restarted.run_due()
    assert runs == [NOW, NOW + timedelta(hours=6)]
    last = restarted.last_run("test.task")
    assert last is not None and last.summary == "done" and last.finished == clock()

    enabled[0] = False
    clock.advance(timedelta(days=2))
    restarted.run_due()
    assert len(runs) == 2
    assert restarted.next_due(task) is None


def test_a_failing_task_is_logged_and_waits_for_its_next_interval(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    clock = Clock()
    calls: list[int] = []

    def fail(_: StopSignal) -> str:
        calls.append(1)
        raise RuntimeError("boom")

    task = ScheduledTask("test.fail", lambda: timedelta(hours=1), lambda: True, fail)
    scheduler = TaskScheduler(ScheduledTaskStore(engine), (task,), clock=clock)

    with caplog.at_level(logging.ERROR, logger="solarr"):
        scheduler.run_due()
        scheduler.run_due()

    assert calls == [1]
    assert "scheduled task test.fail failed" in caplog.text
    last = scheduler.last_run("test.fail")
    assert last is not None and last.summary == "failed; see the log"


def test_the_native_api_reads_and_saves_the_sweep_settings(tmp_path: Path) -> None:
    headers = {"X-Api-Key": "api-secret"}
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        before = client.get("/api/v1/settings/search-sweep", headers=headers)
        saved = client.put(
            "/api/v1/settings/search-sweep",
            headers=headers,
            json={"enabled": False, "interval_hours": 12, "budget": 10},
        )
        refused = client.put(
            "/api/v1/settings/search-sweep",
            headers=headers,
            json={"enabled": True, "interval_hours": 0, "budget": 10},
        )

    assert before.status_code == 200
    assert before.json() == {
        "enabled": True,
        "interval_hours": 6,
        "budget": 25,
        "running": False,
        "last_started": None,
        "last_finished": None,
        "last_summary": "",
        "next_due": before.json()["next_due"],
    }
    assert before.json()["next_due"] is not None
    assert saved.status_code == 200
    assert saved.json()["enabled"] is False and saved.json()["next_due"] is None
    assert (saved.json()["interval_hours"], saved.json()["budget"]) == (12, 10)
    assert refused.status_code == 422


def test_a_host_sweep_searches_aired_missing_episodes_and_survives_restart(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """End to end over the real services: no indexer is configured, so each
    search finds nothing and the item backs off."""

    headers = {"X-Api-Key": "api-secret"}
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/series",
                headers=headers,
                json={
                    "key": "show",
                    "title": "Show",
                    "episodes": [
                        {"key": "s01e01", "season": 1, "number": 1, "air_date": "2020-01-01"},
                        {"key": "s01e02", "season": 1, "number": 2, "air_date": "2999-01-01"},
                    ],
                },
            ).status_code
            == 200
        )
        runtime = cast(Runtime, app.state.runtime)
        with caplog.at_level(logging.INFO, logger="solarr"):
            runtime.scheduler.run_due()
        status = client.get("/api/v1/settings/search-sweep", headers=headers).json()

    assert status["last_summary"].startswith("searched 1 of 1 due item")
    # The unaired episode is not wanted at all (Sonarr's Missing).
    assert "0 not aired" in status["last_summary"]
    # The search runs through the durable search operation, which keeps the
    # sweep's per-item line at DEBUG.
    assert not [
        record for record in caplog.records if record.getMessage().startswith("automatic search")
    ]
    assert [r.name for r in caplog.records if r.levelno >= logging.INFO].count(
        "solarr.acquisition.search_sweep"
    ) == 1
    engine = create_library_engine(database)
    assert set(SearchSweepStore(engine).all()) == {(LibraryTarget("tv", "show"), "s01e01")}

    restarted = create_app(database, "api-secret")
    with TestClient(restarted):
        runtime = cast(Runtime, restarted.state.runtime)
        last = runtime.scheduler.last_run(SEARCH_SWEEP_TASK)
        runtime.scheduler.run_due()
        assert runtime.scheduler.last_run(SEARCH_SWEEP_TASK) == last
