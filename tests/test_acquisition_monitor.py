from __future__ import annotations

import logging
from threading import Event, Thread
from typing import override

import pytest

from solarr.acquisition_monitor import AcquisitionMonitor, ClientReachability
from solarr.media import LibraryTarget
from solarr.plugins.registry import ActivationError
from solarr.queue import AcquisitionRecord, AcquisitionState


def _record(
    identifier: str, state: AcquisitionState = AcquisitionState.GRABBED
) -> AcquisitionRecord:
    return AcquisitionRecord(
        identifier,
        LibraryTarget("movie", f"movie-{identifier}"),
        ("default",),
        state,
        f"Movie {identifier}",
        "transfer started",
    )


class RecordingAcquisitions:
    def __init__(self, *records: AcquisitionRecord, broken: str | None = None) -> None:
        self.records = records
        self.broken = broken
        self.imported: list[str] = []
        self.called = Event()

    def live(self) -> tuple[AcquisitionRecord, ...]:
        return self.records

    def import_completed(self, acquisition_id: str) -> AcquisitionRecord:
        self.imported.append(acquisition_id)
        self.called.set()
        if acquisition_id == self.broken:
            raise RuntimeError("one transfer is broken")
        return next(record for record in self.records if record.id == acquisition_id)


def test_monitor_reconciles_only_grabbed_acquisitions_and_isolates_failures() -> None:
    acquisitions = RecordingAcquisitions(
        _record("1"),
        _record("2"),
        _record("3", AcquisitionState.IMPORTED),
        broken="1",
    )

    AcquisitionMonitor(acquisitions, acquisitions).reconcile()

    assert acquisitions.imported == ["1", "2"]


def test_monitor_reconciles_immediately_and_stops_cleanly() -> None:
    acquisitions = RecordingAcquisitions(_record("1"))
    monitor = AcquisitionMonitor(acquisitions, acquisitions, interval=60)

    monitor.start()
    assert acquisitions.called.wait(30)
    monitor.shutdown()

    assert acquisitions.imported == ["1"]


def test_shutdown_drains_only_the_current_client_call() -> None:
    release = Event()

    class SlowAcquisitions(RecordingAcquisitions):
        @override
        def import_completed(self, acquisition_id: str) -> AcquisitionRecord:
            result = super().import_completed(acquisition_id)
            assert release.wait(30)
            return result

    acquisitions = SlowAcquisitions(_record("1"), _record("2"))
    monitor = AcquisitionMonitor(acquisitions, acquisitions)
    monitor.start()
    assert acquisitions.called.wait(30)
    stopping = Thread(target=monitor.shutdown)
    stopping.start()
    try:
        assert monitor._stopped.wait(30)
    finally:
        release.set()
        stopping.join(30)
    assert not stopping.is_alive()
    assert acquisitions.imported == ["1"]


def test_a_client_outage_is_logged_once_and_its_recovery_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A client that stops answering is one warning, not one a minute."""

    reachability = ClientReachability({"qbit": "qBittorrent", "sab": "SABnzbd"}.__getitem__)
    refused = ActivationError(
        "download client 'qBittorrent' status failed: URLError: refused for http://h/api?k=v"
    )

    def poll(*outcomes: tuple[str, Exception | None]) -> None:
        for client, error in outcomes:
            reachability.observe(client, error)
        reachability.settle()

    with caplog.at_level(logging.INFO, logger="solarr.acquisition_monitor"):
        poll(("qbit", refused), ("qbit", refused), ("sab", None))
        poll(("qbit", refused))  # still down: nothing new
        poll()  # no transfers polled: state kept
        poll(("sab", TimeoutError("external call deadline exceeded")))
        poll(("qbit", refused), ("qbit", None))  # one transfer answered: up
        poll(("sab", None))

    assert [(record.levelname, record.getMessage()) for record in caplog.records] == [
        (
            "WARNING",
            (
                "download client 'qBittorrent' status checks are failing:"
                " URLError: refused for (url)"
            ),
        ),
        ("WARNING", "download client 'SABnzbd' status checks are failing: no answer in time"),
        ("INFO", "download client 'qBittorrent' status checks recovered"),
        ("INFO", "download client 'SABnzbd' status checks recovered"),
    ]


def test_the_monitor_settles_client_reachability_each_pass() -> None:
    settled: list[int] = []

    class Counting(ClientReachability):
        @override
        def settle(self) -> None:
            settled.append(1)

    acquisitions = RecordingAcquisitions(_record("1"))
    AcquisitionMonitor(acquisitions, acquisitions, reachability=Counting()).reconcile()

    assert settled == [1]
