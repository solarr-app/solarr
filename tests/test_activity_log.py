"""The diagnostic log records what the host did, at INFO (ADR-0049).

Each event source is driven on its own and read back through the same
redacting ring buffer the System page reads, so a line that never reaches
the log, or reaches it unredacted, fails here.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import override

import pytest
from fastapi.testclient import TestClient

from solarr import __version__
from solarr.acquisition.monitor import AcquisitionMonitor
from solarr.api.app import create_app
from solarr.events import (
    AcquisitionGrabbed,
    EventBus,
    ImportCompleted,
    TargetAdded,
    TargetMonitoringChanged,
    TargetRemoved,
)
from solarr.host import WriteCoordinator
from solarr.library.activity import ActivityLog
from solarr.log_text import REMOVED
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TargetPresentation,
    TvRecord,
)
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.jobs import JobStore
from solarr.system.diagnostics import DiagnosticEntry, DiagnosticLog, EntryLevel, Redactor
from solarr.system.jobs import Job, JobService, JobState
from solarr_plugin_api import Release

from .conftest import presented

SECRET = "sk-9f8e7d6c5b4a"
MOVIE = LibraryTarget("movie", "arrival")
SERIES = LibraryTarget("tv", "show-name")
NAMES: dict[LibraryTarget, TargetPresentation] = {
    MOVIE: presented(MOVIE, "Arrival", {"default": "Default"}),
    SERIES: presented(SERIES, "Show Name", {"s01e01": "S01E01", "s01e02": "S01E02"}),
}


@pytest.fixture
def log() -> Iterator[DiagnosticLog]:
    captured = DiagnosticLog(Redactor(lambda: (SECRET,)))
    captured.attach(logging.getLogger("solarr"))
    try:
        yield captured
    finally:
        captured.detach()


def _entries(log: DiagnosticLog, component: str) -> list[DiagnosticEntry]:
    return list(reversed(log.page(component=component, page_size=100).items))


def _messages(log: DiagnosticLog, component: str) -> list[str]:
    return [entry.message for entry in _entries(log, component)]


def _acquisition(
    target: LibraryTarget,
    item_keys: tuple[str, ...],
    state: AcquisitionState = AcquisitionState.GRABBED,
    title: str = "Arrival.2016.1080p.BluRay-GRP",
) -> AcquisitionRecord:
    return AcquisitionRecord(
        "7",
        target,
        item_keys,
        state,
        "Arrival 2016",
        "transfer started",
        release=Release(title, f"http://indexer.invalid/get?apikey={SECRET}", protocol="torrent"),
        indexer="controlled",
        download_client="client",
    )


def _activity(events: EventBus) -> ActivityLog:
    activity = ActivityLog(events, NAMES.get)
    activity.attach()
    return activity


def test_grabs_and_imports_are_logged_with_their_release_and_target(log: DiagnosticLog) -> None:
    events = EventBus()
    activity = _activity(events)
    try:
        events.publish(AcquisitionGrabbed(_acquisition(MOVIE, ("default",))))
        events.publish(
            ImportCompleted(
                _acquisition(
                    SERIES,
                    ("s01e02",),
                    AcquisitionState.IMPORTED,
                    "Show.Name.S01E02.720p.HDTV-GRP",
                ),
                is_upgrade=True,
            )
        )
    finally:
        activity.detach()

    assert _messages(log, "library.activity") == [
        "grabbed Arrival.2016.1080p.BluRay-GRP for Arrival (indexer controlled, client client)",
        "imported an upgrade Show.Name.S01E02.720p.HDTV-GRP for Show Name S01E02",
    ]
    assert all(entry.level is EntryLevel.INFO for entry in _entries(log, "library.activity"))


def test_a_grab_names_its_indexer_and_client_as_configured(log: DiagnosticLog) -> None:
    """The grab line uses the names a person gave the instances."""

    events = EventBus()
    names = {"controlled": "NZBgeek"}
    activity = ActivityLog(
        events,
        NAMES.get,
        indexer_name=lambda key: names[key],
        client_name=lambda key: {"client": "qBittorrent"}[key],
    )
    activity.attach()
    try:
        events.publish(AcquisitionGrabbed(_acquisition(MOVIE, ("default",))))
        names.clear()  # a removed indexer is named by its key
        events.publish(AcquisitionGrabbed(_acquisition(MOVIE, ("default",))))
    finally:
        activity.detach()

    assert _messages(log, "library.activity") == [
        "grabbed Arrival.2016.1080p.BluRay-GRP for Arrival (indexer NZBgeek, client qBittorrent)",
        (
            "grabbed Arrival.2016.1080p.BluRay-GRP for Arrival"
            " (indexer controlled, client qBittorrent)"
        ),
    ]


def test_library_additions_removals_and_monitoring_changes_are_logged(
    log: DiagnosticLog,
) -> None:
    events = EventBus()
    activity = _activity(events)
    record = MovieRecord(
        MOVIE, "Arrival", (), 2016, (MovieEdition(MediaItem(MOVIE, "default"), is_default=True),)
    )
    try:
        events.publish(TargetAdded(record))
        events.publish(TargetMonitoringChanged(SERIES))
        # A removed target can no longer be named from the library, so the
        # event carries the title it had.
        events.publish(TargetRemoved(MOVIE, "Arrival"))
        events.publish(TargetRemoved(LibraryTarget("movie", "gone")))
    finally:
        activity.detach()

    assert _messages(log, "library.activity") == [
        "added Arrival to the library",
        "monitoring changed for Show Name",
        "removed Arrival from the library",
        "removed movie/gone from the library",
    ]


def test_a_detached_activity_log_records_nothing(log: DiagnosticLog) -> None:
    events = EventBus()
    _activity(events).detach()

    events.publish(TargetMonitoringChanged(SERIES))

    assert _messages(log, "library.activity") == []


def test_activity_text_is_redacted_at_capture(log: DiagnosticLog) -> None:
    events = EventBus()
    activity = _activity(events)
    try:
        events.publish(
            AcquisitionGrabbed(_acquisition(MOVIE, ("default",), title=f"Arrival {SECRET}"))
        )
    finally:
        activity.detach()

    (message,) = _messages(log, "library.activity")
    assert SECRET not in message and REMOVED in message


def _record(identifier: str) -> AcquisitionRecord:
    return AcquisitionRecord(
        identifier,
        LibraryTarget("movie", f"movie-{identifier}"),
        ("default",),
        AcquisitionState.GRABBED,
        f"Movie {identifier}",
        "transfer started",
    )


class SettlingAcquisitions:
    """One grabbed transfer per outcome, each settling as that outcome says."""

    def __init__(self, *outcomes: AcquisitionState) -> None:
        self.records = tuple(_record(str(index)) for index in range(len(outcomes)))
        self.outcomes = dict(zip((record.id for record in self.records), outcomes, strict=True))

    def live(self) -> tuple[AcquisitionRecord, ...]:
        return self.records

    def import_completed(self, acquisition_id: str) -> AcquisitionRecord:
        record = next(record for record in self.records if record.id == acquisition_id)
        state = self.outcomes[acquisition_id]
        return AcquisitionRecord(
            record.id,
            record.target,
            record.item_keys,
            state,
            record.query,
            "download failed on the client" if state is AcquisitionState.FAILED else "",
        )


def test_a_download_check_that_settled_transfers_logs_its_counts(log: DiagnosticLog) -> None:
    acquisitions = SettlingAcquisitions(
        AcquisitionState.IMPORTED, AcquisitionState.FAILED, AcquisitionState.GRABBED
    )
    AcquisitionMonitor(acquisitions, acquisitions).reconcile()

    entries = _entries(log, "acquisition.monitor")
    assert [(entry.level, entry.message) for entry in entries] == [
        (EntryLevel.WARNING, "download failed for Movie 1: download failed on the client"),
        (
            EntryLevel.INFO,
            "download check: 3 transfers checked, 1 imported, 1 failed, 1 still downloading",
        ),
    ]


def test_a_download_check_that_settled_nothing_stays_quiet(log: DiagnosticLog) -> None:
    # Every minute, forever: an unchanged pass would bury everything else.
    acquisitions = SettlingAcquisitions(AcquisitionState.GRABBED)
    AcquisitionMonitor(acquisitions, acquisitions).reconcile()

    assert _messages(log, "acquisition_monitor") == []


def _jobs(tmp_path: Path) -> JobService:
    database = tmp_path / "library.db"
    migrate(database)
    return JobService(JobStore(create_library_engine(database)), WriteCoordinator())


def test_jobs_log_their_start_finish_and_failure(tmp_path: Path, log: DiagnosticLog) -> None:
    def fail() -> dict[str, object]:
        raise RuntimeError("the index is locked")

    with _jobs(tmp_path) as jobs:
        done = jobs.submit("library.refresh", {}, dict)
        failed = jobs.submit("library.scan", {}, fail)
        assert done.id is not None and failed.id is not None
        assert jobs.poll(done.id, timeout=10).state is JobState.COMPLETED
        assert jobs.poll(failed.id, timeout=10).state is JobState.FAILED

    lines = [(entry.level, entry.message) for entry in _entries(log, "system.jobs")]
    assert lines[0] == (EntryLevel.INFO, f"job {done.id} (library.refresh) started")
    assert lines[1][0] is EntryLevel.INFO
    assert lines[1][1].startswith(f"job {done.id} (library.refresh) finished in ")
    assert lines[2:] == [
        (EntryLevel.INFO, f"job {failed.id} (library.scan) started"),
        (EntryLevel.WARNING, f"job {failed.id} (library.scan) failed: the index is locked"),
    ]


def test_a_job_that_crashes_is_an_error_naming_its_exception(
    tmp_path: Path, log: DiagnosticLog
) -> None:
    """A host bug is not a refusal, and ``'foo'`` alone says nothing."""

    def crash() -> dict[str, object]:
        return {"value": {}["foo"]}

    with _jobs(tmp_path) as jobs:
        crashed = jobs.submit("library.scan", {"target": "movie/arrival"}, crash)
        assert crashed.id is not None
        stored = jobs.poll(crashed.id, timeout=10)

    assert stored.state is JobState.FAILED
    assert stored.message == "KeyError: 'foo'"
    assert [(entry.level, entry.message) for entry in _entries(log, "system.jobs")][-1] == (
        EntryLevel.ERROR,
        f"job {crashed.id} (library.scan) for movie/arrival failed unexpectedly (KeyError: 'foo')",
    )


def test_an_unhandled_request_error_reaches_the_log(tmp_path: Path, log: DiagnosticLog) -> None:
    """The 500 a person saw has an entry, without the query string."""

    app = create_app(tmp_path / "library.db", "api-secret")

    def boom() -> None:
        raise TypeError("unsupported operand")

    app.add_api_route("/api/v1/boom", boom, methods=["POST"])
    with TestClient(app, raise_server_exceptions=False) as client:
        answer = client.post(f"/api/v1/boom?apikey={SECRET}x")

    assert answer.status_code == 500
    assert answer.text == "Internal Server Error"
    assert [
        (entry.level, entry.message)
        for entry in _entries(log, "api")
        if entry.level is EntryLevel.ERROR
    ] == [
        (EntryLevel.ERROR, "POST /api/v1/boom failed unexpectedly (TypeError: unsupported operand)")
    ]


def test_startup_logs_what_came_up(tmp_path: Path, log: DiagnosticLog) -> None:
    """A restart is visible, with each plugin kind's running count."""

    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")):
        pass

    started, *rest = [entry.message for entry in _entries(log, "api")]
    assert started == (
        f"Solarr {__version__} started with data in {tmp_path}; indexer 0 running;"
        " download-client 0 running; metadata-provider 0 running; media-server 0 running;"
        " notifier 0 running"
    )
    # A host with no account yet also hands out its setup code (ADR-0066).
    assert [message.split(".")[0] for message in rest] == ["No administrator yet"]


def test_search_jobs_log_only_their_failure(tmp_path: Path, log: DiagnosticLog) -> None:
    # A search logs its own outcome; a sweep runs one per item.
    database = tmp_path / "library.db"
    migrate(database)
    store = JobStore(create_library_engine(database))

    def fail() -> dict[str, object]:
        raise RuntimeError("download dispatch status is unknown")

    with JobService(store, WriteCoordinator()) as jobs:
        done = store.add(Job(None, "search", {}, JobState.QUEUED, datetime.now(UTC)))
        failed = store.add(
            Job(None, "search", {"target": "tv/show"}, JobState.QUEUED, datetime.now(UTC))
        )
        assert done.id is not None and failed.id is not None
        jobs.schedule_stored(done.id, dict, lane="search")
        jobs.schedule_stored(failed.id, fail, lane="search")
        assert jobs.poll(done.id, timeout=10).state is JobState.COMPLETED
        assert jobs.poll(failed.id, timeout=10).state is JobState.FAILED

    assert [(entry.level, entry.message) for entry in _entries(log, "system.jobs")] == [
        (
            EntryLevel.WARNING,
            # The target stays in the log although refusals shown to people drop it.
            f"job {failed.id} (search) for tv/show failed: download dispatch status is unknown",
        )
    ]


def test_a_restart_logs_the_jobs_it_interrupted(tmp_path: Path, log: DiagnosticLog) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = JobStore(create_library_engine(database))
    left = store.add(Job(None, "library.scan", {}, JobState.RUNNING, datetime.now(UTC)))

    JobService(store, WriteCoordinator()).shutdown()

    assert [(entry.level, entry.message) for entry in _entries(log, "system.jobs")] == [
        (EntryLevel.WARNING, f"job {left.id} (library.scan) interrupted by host restart")
    ]


@pytest.mark.usefixtures("any_root_folder")
def test_the_host_wires_activity_logging_to_its_event_bus(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    series: dict[str, object] = {
        "key": "show-name",
        "title": "Show Name",
        "details": {
            "path": "/media/tv/show",
            "root_folder": "/media/tv",
            "added": "2026-08-22T13:13:10Z",
        },
        "episodes": [
            {"key": "s01e01", "season": 1, "number": 1},
            {"key": "s01e02", "season": 1, "number": 2},
        ],
    }
    with TestClient(app) as client:
        client.post("/api/v1/root-folders", headers=headers, json={"path": "/media/tv"})
        # The native create records each episode's monitoring inside its
        # write, one event per episode: one line, before the addition.
        assert client.post("/api/v1/series", headers=headers, json=series).status_code == 200
        assert client.delete("/api/v1/library/tv/show-name", headers=headers).status_code == 200
        entries = client.get(
            "/api/v1/diagnostics/entries", headers=headers, params={"component": "library.activity"}
        ).json()["items"]

    assert [entry["message"] for entry in reversed(entries)] == [
        "monitoring changed for Show Name",
        "added Show Name to the library",
        "removed Show Name from the library",
    ]


def test_a_series_pack_names_only_its_title(log: DiagnosticLog) -> None:
    events = EventBus()
    activity = _activity(events)
    record = TvRecord(SERIES, "Show Name", (), (EpisodeRecord(MediaItem(SERIES, "s01e01"), 1, 1),))
    try:
        events.publish(TargetAdded(record))
        events.publish(AcquisitionGrabbed(_acquisition(SERIES, ("s01e01", "s01e02"))))
    finally:
        activity.detach()

    assert _messages(log, "library.activity") == [
        "added Show Name to the library",
        "grabbed Arrival.2016.1080p.BluRay-GRP for Show Name (indexer controlled, client client)",
    ]


def test_a_burst_of_monitoring_events_for_one_target_is_one_line(log: DiagnosticLog) -> None:
    events = EventBus()
    now = [100.0]
    activity = ActivityLog(events, NAMES.get, clock=lambda: now[0])
    activity.attach()
    try:
        for _ in range(3):
            events.publish(TargetMonitoringChanged(SERIES))
        events.publish(TargetMonitoringChanged(MOVIE))
        now[0] += 5
        events.publish(TargetMonitoringChanged(MOVIE))
    finally:
        activity.detach()

    assert _messages(log, "library.activity") == [
        "monitoring changed for Show Name",
        "monitoring changed for Arrival",
        "monitoring changed for Arrival",
    ]


def test_interleaved_monitoring_bursts_of_two_targets_are_one_line_each(
    log: DiagnosticLog,
) -> None:
    events = EventBus()
    now = [100.0]
    activity = ActivityLog(events, NAMES.get, clock=lambda: now[0])
    activity.attach()
    try:
        for _ in range(2):
            events.publish(TargetMonitoringChanged(SERIES))
            events.publish(TargetMonitoringChanged(MOVIE))
            now[0] += 0.5
        # The window is fixed from each target's line, not renewed by repeats.
        now[0] = 102.2
        events.publish(TargetMonitoringChanged(SERIES))
    finally:
        activity.detach()

    assert _messages(log, "library.activity") == [
        "monitoring changed for Show Name",
        "monitoring changed for Arrival",
        "monitoring changed for Show Name",
    ]


def test_a_target_the_library_cannot_name_is_logged_by_its_key(log: DiagnosticLog) -> None:
    events = EventBus()

    def broken(_target: LibraryTarget) -> TargetPresentation | None:
        raise RuntimeError("library unavailable")

    activity = ActivityLog(events, broken)
    activity.attach()
    try:
        events.publish(TargetMonitoringChanged(SERIES))
    finally:
        activity.detach()

    assert _messages(log, "library.activity") == ["monitoring changed for tv/show-name"]


LINK = "https://tracker.invalid/announce?torrent_pass=5f1c2e9aa11bb22c"


def test_a_download_failure_never_logs_a_link_the_client_echoed(log: DiagnosticLog) -> None:
    class Echoing(SettlingAcquisitions):
        @override
        def import_completed(self, acquisition_id: str) -> AcquisitionRecord:
            failed = super().import_completed(acquisition_id)
            return AcquisitionRecord(
                failed.id,
                failed.target,
                failed.item_keys,
                failed.state,
                failed.query,
                f"tracker refused {LINK}",
            )

    acquisitions = Echoing(AcquisitionState.FAILED)
    AcquisitionMonitor(acquisitions, acquisitions).reconcile()

    (failure, _summary) = _messages(log, "acquisition.monitor")
    assert failure == "download failed for Movie 0: tracker refused (url)"


def test_a_job_failure_never_logs_a_link_its_error_echoed(
    tmp_path: Path, log: DiagnosticLog
) -> None:
    def fail() -> dict[str, object]:
        raise RuntimeError(f"client refused {LINK}")

    with _jobs(tmp_path) as jobs:
        failed = jobs.submit("library.scan", {}, fail)
        assert failed.id is not None
        assert jobs.poll(failed.id, timeout=10).state is JobState.FAILED

    assert (
        _messages(log, "system.jobs")[-1]
        == f"job {failed.id} (library.scan) failed: client refused (url)"
    )


def test_a_job_cancelled_while_it_ran_logs_its_cancellation(
    tmp_path: Path, log: DiagnosticLog
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = JobStore(create_library_engine(database))
    ready = Event()
    submitted: list[Job] = []

    def cancelled_midway() -> dict[str, object]:
        assert ready.wait(30)
        current = store.get(submitted[0].id or "")
        store.update(
            Job(
                current.id,
                current.kind,
                current.request,
                JobState.CANCELLED,
                current.created,
                current.started,
                datetime.now(UTC),
            )
        )
        return {}

    with JobService(store, WriteCoordinator()) as jobs:
        submitted.append(jobs.submit("library.scan", {}, cancelled_midway))
        ready.set()
        job_id = submitted[0].id
        assert job_id is not None
        assert jobs.poll(job_id, timeout=10).state is JobState.CANCELLED

    assert [(entry.level, entry.message) for entry in _entries(log, "system.jobs")] == [
        (EntryLevel.INFO, f"job {job_id} (library.scan) started"),
        (EntryLevel.INFO, f"job {job_id} (library.scan) cancelled"),
    ]
