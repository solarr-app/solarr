"""Stalled download handling: the stall clock and its opt-in auto-fail (ADR-0064)."""

from __future__ import annotations

# Starlette's TestClient delegates to HTTPX methods whose signatures expose
# Any/Unknown through the library stubs; assertions below validate the payloads.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
import logging
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from itertools import count
from pathlib import Path
from typing import cast, override

import pytest
from fastapi.testclient import TestClient

from solarr.acquisition.blocklist import BlockOutcome
from solarr.acquisition.monitor import AcquisitionMonitor
from solarr.acquisition.stalled_downloads import (
    StallClock,
    StalledDownloadConfiguration,
    StalledDownloads,
    StalledDownloadSettings,
)
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus, DownloadTelemetry

from .conftest import pipeline_plugins

HANDLE = DownloadHandle("transfer")
HEADERS = {"X-Api-Key": "api-secret"}


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, minutes: float) -> None:
        self.now += minutes * 60


class MemorySettings:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value


class RecordingBlocklist:
    def __init__(self) -> None:
        self.calls: list[tuple[tuple[str, ...], dict[str, object]]] = []

    def block_acquisitions(
        self,
        acquisition_ids: Sequence[str],
        *,
        reason: str = "",
        remove: bool = False,
        delete_data: bool = False,
        search: bool = False,
        category: str = "",
    ) -> tuple[BlockOutcome, ...]:
        self.calls.append(
            (
                tuple(acquisition_ids),
                {
                    "reason": reason,
                    "remove": remove,
                    "delete_data": delete_data,
                    "search": search,
                    "category": category,
                },
            )
        )
        return tuple(BlockOutcome(acquisition_id) for acquisition_id in acquisition_ids)

    def failed(self) -> list[str]:
        return [ids[0] for ids, _ in self.calls]


class Transfers:
    """Which entries are still the transfer the clock watched."""

    def __init__(self) -> None:
        self.changed: set[str] = set()
        self.held: list[tuple[str, str, str]] = []

    @contextmanager
    def transfer_held(self, acquisition_id: str, client: str, handle: str) -> Generator[bool]:
        self.held.append((acquisition_id, client, handle))
        yield acquisition_id not in self.changed


def _record(
    identifier: str, client: str = "client", handle: str | None = None
) -> AcquisitionRecord:
    return AcquisitionRecord(
        identifier,
        LibraryTarget("movie", f"movie-{identifier}"),
        ("default",),
        AcquisitionState.GRABBED,
        f"Movie {identifier}",
        "transfer is downloading",
        download_client=client,
        handle=handle or f"hash-{identifier}",
    )


A = _record("a")


def _status(
    state: DownloadState = DownloadState.DOWNLOADING,
    *,
    remaining: int | None = None,
    progress: float | None = None,
    stalled: bool = False,
) -> DownloadStatus:
    telemetry = (
        None
        if remaining is None and progress is None
        else DownloadTelemetry(progress=progress, remaining_bytes=remaining)
    )
    return DownloadStatus(HANDLE, state, telemetry=telemetry, stalled=stalled)


# -- the stall clock -----------------------------------------------------------------


def test_a_flagged_stall_with_no_bytes_moving_keeps_the_clock_from_the_first_poll() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    assert stalls.stalled_for("a") is None
    stalls.observe(A, _status(remaining=500, stalled=True))
    clock.advance(30)
    stalls.observe(A, _status(remaining=500, stalled=True))
    clock.advance(30)

    assert stalls.stalled_for("a") == 3_600


def test_byte_progress_beats_the_stalled_flag() -> None:
    """qBittorrent's stalledDL is a zero rate at that instant, not a dead torrent."""

    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(remaining=500, stalled=True))
    clock.advance(30)
    stalls.observe(A, _status(remaining=400, stalled=True))
    clock.advance(30)
    stalls.observe(A, _status(progress=0.6, remaining=300, stalled=True))

    assert stalls.stalled_for("a") == 0


def test_byte_progress_restarts_the_clock_and_its_absence_keeps_it() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(remaining=500, progress=0.5))
    clock.advance(20)
    stalls.observe(A, _status(remaining=500, progress=0.5))
    clock.advance(20)
    assert stalls.stalled_for("a") == 2_400

    stalls.observe(A, _status(remaining=499, progress=0.5))
    clock.advance(5)
    assert stalls.stalled_for("a") == 300


def test_a_queued_transfer_runs_the_clock_only_while_flagged() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(DownloadState.QUEUED, stalled=True))
    clock.advance(20)
    stalls.observe(A, _status(DownloadState.QUEUED, stalled=True))
    assert stalls.stalled_for("a") == 1_200

    stalls.observe(A, _status(DownloadState.QUEUED, remaining=500))
    clock.advance(20)
    stalls.observe(A, _status(DownloadState.QUEUED, remaining=500))
    assert stalls.stalled_for("a") == 0


def test_without_byte_counts_progress_decides() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(progress=0.25))
    clock.advance(20)
    stalls.observe(A, _status(progress=0.25))
    clock.advance(20)
    assert stalls.stalled_for("a") == 2_400

    stalls.observe(A, _status(progress=0.26))
    assert stalls.stalled_for("a") == 0


def test_a_transfer_with_nothing_measurable_is_never_stalled_by_the_byte_rule() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status())
    clock.advance(20)
    stalls.observe(A, _status())

    assert stalls.stalled_for("a") == 0


def test_a_status_error_restarts_the_clock() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(remaining=500, stalled=True))
    clock.advance(50)
    stalls.observe(A, TimeoutError("no answer"))
    clock.advance(10)

    assert stalls.stalled_for("a") == 600


def test_the_flag_counts_only_on_a_queued_or_downloading_transfer() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(DownloadState.COMPLETED, remaining=0, stalled=True))
    clock.advance(20)
    stalls.observe(A, _status(DownloadState.COMPLETED, remaining=0, stalled=True))

    assert stalls.stalled_for("a") == 0


def test_resolved_metadata_starting_to_download_gets_the_whole_timeout() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(DownloadState.QUEUED, stalled=True))
    clock.advance(50)
    stalls.observe(A, _status(DownloadState.DOWNLOADING, remaining=500, stalled=True))
    assert stalls.stalled_for("a") == 0

    clock.advance(50)
    stalls.observe(A, _status(DownloadState.DOWNLOADING, remaining=500, stalled=True))
    assert stalls.stalled_for("a") == 3_000
    # The flag clearing is a transition too, even with no byte count moving.
    stalls.observe(A, _status(DownloadState.DOWNLOADING, remaining=500))
    assert stalls.stalled_for("a") == 0


def test_a_regrabbed_transfer_starts_its_own_clock() -> None:
    clock = Clock()
    stalls = StallClock(clock)

    stalls.observe(A, _status(stalled=True))
    clock.advance(50)
    stalls.observe(_record("a", handle="another-hash"), _status(stalled=True))

    assert stalls.stalled_for("a") == 0


def test_retain_forgets_every_other_transfer() -> None:
    clock = Clock()
    stalls = StallClock(clock)
    stalls.observe(A, _status(stalled=True))
    stalls.observe(_record("b"), _status(stalled=True))

    stalls.retain(("a",))

    assert stalls.stalled_for("a") == 0
    assert stalls.stalled_for("b") is None


# -- settings ------------------------------------------------------------------------


def test_settings_default_off_at_an_hour_and_validate_their_range() -> None:
    values = MemorySettings()
    settings = StalledDownloadSettings(values)

    assert settings.current() == StalledDownloadConfiguration(False, 60)
    with pytest.raises(ValueError, match="between 15 and 1440"):
        settings.update(StalledDownloadConfiguration(True, 14))
    with pytest.raises(ValueError, match="between 15 and 1440"):
        settings.update(StalledDownloadConfiguration(True, 1441))
    settings.update(StalledDownloadConfiguration(True, 15))

    assert StalledDownloadSettings(values).current() == StalledDownloadConfiguration(True, 15)
    assert values.values == {
        "stalled_downloads.enabled": "true",
        "stalled_downloads.timeout_minutes": "15",
    }


def test_an_unreadable_saved_timeout_reads_as_the_default() -> None:
    for saved in ("soon", "5", "100000"):
        values = MemorySettings()
        values.set("stalled_downloads.enabled", "true")
        values.set("stalled_downloads.timeout_minutes", saved)
        assert StalledDownloadSettings(values).current() == StalledDownloadConfiguration(True, 60)


# -- the monitor's auto-fail ---------------------------------------------------------


class ObservedAcquisitions:
    """Grabbed transfers whose polls feed the stall clock, as the service does."""

    def __init__(
        self,
        stalls: StalledDownloads,
        observed: dict[AcquisitionRecord, Callable[[], DownloadStatus]],
    ) -> None:
        self.stalls = stalls
        self.observed = observed

    def live(self) -> tuple[AcquisitionRecord, ...]:
        return tuple(self.observed)

    def import_completed(self, acquisition_id: str) -> AcquisitionRecord:
        record = next(record for record in self.observed if record.id == acquisition_id)
        self.stalls.observe(record, self.observed[record]())
        return record


class Harness:
    def __init__(
        self,
        observed: dict[AcquisitionRecord, Callable[[], DownloadStatus]],
        *,
        enabled: bool = True,
        timeout: int = 30,
        searched: Callable[[str], bool] = lambda _acquisition_id: True,
    ) -> None:
        self.clock = Clock()
        self.blocklist = RecordingBlocklist()
        self.transfers = Transfers()
        self.settings = StalledDownloadSettings(MemorySettings())
        self.settings.update(StalledDownloadConfiguration(enabled, timeout))
        self.stalls = StalledDownloads(
            self.settings,
            self.blocklist,
            self.transfers,
            StallClock(self.clock),
            searched=searched,
        )
        acquisitions = ObservedAcquisitions(self.stalls, observed)
        self.monitor = AcquisitionMonitor(acquisitions, acquisitions, stalls=self.stalls)

    def passes(self, minutes: float, every: float = 1) -> None:
        """Reconcile once now and then every ``every`` minutes for ``minutes``."""

        self.monitor.reconcile()
        elapsed = 0.0
        while elapsed < minutes:
            self.clock.advance(every)
            elapsed += every
            self.monitor.reconcile()


def _dead() -> DownloadStatus:
    return _status(remaining=500, stalled=True)


def _moving() -> Callable[[], DownloadStatus]:
    remaining = count(10_000, -1)
    return lambda: _status(remaining=next(remaining))


def test_a_download_stalled_past_the_timeout_is_failed_removed_and_searched(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Stalled among progressing transfers on its client: a dead torrent, not an outage.
    harness = Harness({A: _dead, _record("moving"): _moving()})

    harness.passes(29)
    assert harness.blocklist.calls == []

    with caplog.at_level(logging.WARNING, logger="solarr.acquisition.stalled_downloads"):
        harness.passes(1)

    reason = "Stalled: no progress for 30 minutes"
    assert harness.blocklist.calls == [
        (
            ("a",),
            {
                "reason": reason,
                "remove": True,
                "delete_data": True,
                "search": True,
                "category": "",
            },
        )
    ]
    assert harness.transfers.held == [("a", "client", "hash-a")]
    assert [record.getMessage() for record in caplog.records] == [
        f"download stalled for Movie a: {reason}"
    ]


def test_a_stalled_download_nothing_is_searched_for_is_failed_and_said(
    caplog: pytest.LogCaptureFixture,
) -> None:
    harness = Harness({A: _dead, _record("moving"): _moving()}, searched=lambda _id: False)

    with caplog.at_level(logging.INFO, logger="solarr.acquisition.stalled_downloads"):
        harness.passes(30)

    ((failed, asked),) = harness.blocklist.calls
    assert (failed, asked["remove"], asked["search"]) == (("a",), True, False)
    assert [(record.levelno, record.getMessage()) for record in caplog.records][1:] == [
        (logging.INFO, "no replacement is searched for Movie a: its media kind is turned off")
    ]


def test_a_stalled_download_is_only_displayed_while_the_setting_is_off() -> None:
    harness = Harness({A: _dead}, enabled=False)

    harness.passes(24 * 60, every=60)

    assert harness.blocklist.calls == []


def test_turning_the_setting_on_measures_from_the_next_poll() -> None:
    harness = Harness({A: _dead}, enabled=False)
    harness.passes(120, every=10)

    harness.settings.update(StalledDownloadConfiguration(True, 30))
    harness.passes(29)
    assert harness.blocklist.calls == []

    harness.passes(1)
    assert harness.blocklist.failed() == ["a"]


def test_every_transfer_on_a_client_stalled_holds_auto_fail_as_an_outage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    lone = _record("lone", client="other")
    revives: list[bool] = []

    def b() -> DownloadStatus:
        return next(moving) if revives else _dead()

    moving = iter(_status(remaining=value) for value in count(400, -1))
    harness = Harness({A: _dead, _record("b"): b, lone: _dead})

    with caplog.at_level(logging.WARNING, logger="solarr.acquisition.stalled_downloads"):
        harness.passes(45)

    # The lone stalled transfer on another client is still failed.
    assert harness.blocklist.failed() == ["lone"]
    outage = [record.getMessage() for record in caplog.records if "outage" in record.getMessage()]
    assert outage == [
        (
            "every download on client client is stalled; holding stalled download handling"
            " while a connectivity outage is suspected"
        )
    ]
    # Held, not forgotten: the clock still measures the whole stall.
    assert harness.stalls.clock.stalled_for("a") == 45 * 60

    revives.append(True)
    harness.passes(1)

    assert harness.blocklist.failed() == ["lone", "a"]


def test_two_stalls_beside_a_progressing_transfer_on_their_client_still_fail() -> None:
    harness = Harness({A: _dead, _record("b"): _dead, _record("moving"): _moving()})

    harness.passes(30)

    assert harness.blocklist.failed() == ["a", "b"]


def test_an_entry_no_longer_the_watched_transfer_is_not_failed() -> None:
    harness = Harness({A: _dead})
    harness.transfers.changed.add("a")

    harness.passes(30)

    assert harness.transfers.held == [("a", "client", "hash-a")]
    assert harness.blocklist.calls == []


def test_an_incomplete_failure_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    class Busy(RecordingBlocklist):
        @override
        def block_acquisitions(
            self,
            acquisition_ids: Sequence[str],
            *,
            reason: str = "",
            remove: bool = False,
            delete_data: bool = False,
            search: bool = False,
            category: str = "",
        ) -> tuple[BlockOutcome, ...]:
            super().block_acquisitions(
                acquisition_ids,
                reason=reason,
                remove=remove,
                delete_data=delete_data,
                search=search,
                category=category,
            )
            return (BlockOutcome(acquisition_ids[0], search_error="search is busy"),)

    clock = Clock()
    settings = StalledDownloadSettings(MemorySettings())
    settings.update(StalledDownloadConfiguration(True, 15))
    stalls = StalledDownloads(settings, Busy(), Transfers(), StallClock(clock))
    stalls.observe(A, _dead())
    clock.advance(15)

    with caplog.at_level(logging.WARNING, logger="solarr.acquisition.stalled_downloads"):
        stalls.settle({"a": "Movie a"})

    assert caplog.records[-1].getMessage() == (
        "could not fully fail stalled download Movie a: search is busy"
    )
    # Failed once: its clock is gone, so the next pass does not repeat it.
    assert stalls.clock.stalled_for("a") is None


# -- the host ------------------------------------------------------------------------


def test_the_native_api_reads_and_saves_stalled_download_settings(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        before = client.get("/api/v1/settings/stalled-downloads", headers=HEADERS)
        saved = client.put(
            "/api/v1/settings/stalled-downloads",
            headers=HEADERS,
            json={"enabled": True, "timeout_minutes": 120},
        )
        reread = client.get("/api/v1/settings/stalled-downloads", headers=HEADERS)
        refused = client.put(
            "/api/v1/settings/stalled-downloads",
            headers=HEADERS,
            json={"enabled": True, "timeout_minutes": 10},
        )
        runtime = cast(Runtime, app.state.runtime)
        current = runtime.stalled_download_settings.current()

    assert before.status_code == 200
    assert before.json() == {"enabled": False, "timeout_minutes": 60}
    assert saved.status_code == 200
    assert saved.json() == {"enabled": True, "timeout_minutes": 120}
    assert reread.json() == {"enabled": True, "timeout_minutes": 120}
    assert refused.status_code == 422
    assert current == StalledDownloadConfiguration(True, 120)


def test_a_host_fails_blocklists_and_replaces_a_download_stalled_past_the_timeout(
    tmp_path: Path,
) -> None:
    """The real wiring: client poll, stall clock, settings, blocklist, removal, search."""

    clock = Clock()
    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    downloads = tmp_path / "downloads"
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        library_root=library,
        plugins=pipeline_plugins(),
        stall_clock=clock,
    )
    with TestClient(app) as client:
        for path, body in (
            ("/api/v1/quality-profiles", {"key": "hd", "name": "HD", "groups": [["bluray-1080p"]]}),
            ("/api/v1/root-folders", {"path": str(library)}),
            (
                "/api/v1/metadata-providers",
                {
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": dict[str, object](),
                },
            ),
            (
                "/api/v1/indexers",
                {
                    "key": "indexer",
                    "name": "Controlled indexer",
                    "plugin_id": "example.pipeline.indexer",
                    "configuration": {
                        "endpoint": "http://controlled.invalid",
                        "protocol": "torrent",
                    },
                },
            ),
            (
                "/api/v1/download-clients",
                {
                    "key": "client",
                    "name": "Client",
                    "plugin_id": "example.pipeline.client",
                    "configuration": {"directory": str(downloads)},
                },
            ),
        ):
            response = client.post(path, headers=HEADERS, json=body)
            assert response.status_code in {200, 201}, response.text
        added = client.post(
            "/api/v1/library",
            headers=HEADERS,
            json={
                "kind": "movie",
                "namespace": "tmdb",
                "id": "78",
                "profile": "hd",
                "root_folder": str(library),
            },
        )
        assert added.status_code == 201, added.text
        target = added.json()["target"]
        items = [
            row["key"]
            for row in client.get(f"/api/v1/library/{target}", headers=HEADERS).json()["items"]
        ]
        grabbed = client.post(
            "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": items}
        ).json()
        assert grabbed["state"] == "grabbed"
        runtime = cast(Runtime, app.state.runtime)
        handle = runtime.acquisitions.get(grabbed["id"]).handle
        payload = next(downloads.glob("*.mkv"))
        (downloads / f"{handle}.stalled").write_text("The download is stalled with no connections")
        assert (
            client.put(
                "/api/v1/settings/stalled-downloads",
                headers=HEADERS,
                json={"enabled": True, "timeout_minutes": 15},
            ).status_code
            == 200
        )

        searches = client.get(
            "/api/v1/search-operations", headers=HEADERS, params={"target": target}
        ).json()
        monitor = runtime.acquisition_monitor
        monitor.reconcile()
        clock.advance(14)
        monitor.reconcile()
        assert [row["id"] for row in client.get("/api/v1/queue", headers=HEADERS).json()["items"]]
        clock.advance(1)
        monitor.reconcile()

        queue = client.get("/api/v1/queue", headers=HEADERS).json()["items"]
        entries = client.get("/api/v1/blocklist", headers=HEADERS).json()["items"]
        operations = client.get(
            "/api/v1/search-operations", headers=HEADERS, params={"target": target}
        ).json()

    assert grabbed["id"] not in [row["id"] for row in queue]
    assert [(entry["acquisition"], entry["reason"]) for entry in entries] == [
        (grabbed["id"], "Stalled: no progress for 15 minutes")
    ]
    assert not payload.exists()
    # The replacement search: one operation more than before, for the same items.
    assert len(operations) == len(searches) + 1
    assert operations[0]["id"] not in {operation["id"] for operation in searches}
    assert operations[0]["items"] == items
