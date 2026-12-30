from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast, override

from solarr.builtins._qbittorrent import QbittorrentClient
from solarr.builtins._sabnzbd import SabnzbdClient
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.registry import PluginRegistry
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    DownloadClient,
    DownloadClientDefinition,
    DownloadHandle,
    DownloadState,
    DownloadStatus,
    PluginManifest,
)


class _QbittorrentTelemetryClient(QbittorrentClient):
    def __init__(self, info: Mapping[str, object], *, details_fail: bool = False) -> None:
        self._info = info
        self._details_fail = details_fail
        self.paths: list[str] = []

    @override
    def _request(
        self,
        method: str,
        path: str,
        data: bytes | None = None,
        content_type: str | None = None,
    ) -> bytes:
        del method, data, content_type
        self.paths.append(path)
        if path.startswith("/api/v2/torrents/info"):
            return json.dumps([self._info]).encode()
        if self._details_fail:
            raise RuntimeError("optional detail unavailable")
        if path.startswith("/api/v2/torrents/files"):
            return json.dumps(
                [{"name": "Show/episode.mkv"}, {"name": "Show/subtitle.srt"}]
            ).encode()
        if path.startswith("/api/v2/torrents/trackers"):
            return json.dumps(
                [
                    {"url": "https://user:password@tracker.example/announce?passkey=secret"},
                    {"url": "udp://tracker.example:6969/announce"},
                    {"url": "https://second.example/secret-passkey/announce"},
                    {"url": "** [DHT] **"},
                ]
            ).encode()
        raise AssertionError(path)


class _SabnzbdTelemetryClient(SabnzbdClient):
    def __init__(
        self,
        *,
        queue: list[dict[str, object]] | None = None,
        history: list[dict[str, object]] | None = None,
        files: list[dict[str, object]] | None = None,
        file_error: bool = False,
    ) -> None:
        self._queue = queue or []
        self._history = history or []
        self._files = files or []
        self._file_error = file_error
        self.modes: list[str] = []

    @override
    def _call(self, parameters: Mapping[str, str]) -> Mapping[str, object]:
        mode = parameters["mode"]
        self.modes.append(mode)
        if mode == "queue":
            return {"queue": {"speed": "12.5 M", "slots": self._queue}}
        if mode == "history":
            return {"history": {"slots": self._history}}
        if mode == "get_files":
            if self._file_error:
                raise RuntimeError("optional file detail unavailable")
            return {"files": self._files}
        raise AssertionError(parameters)


def test_qbittorrent_reports_transfer_detail_without_leaking_tracker_secrets() -> None:
    client = _QbittorrentTelemetryClient(
        {
            "state": "downloading",
            "name": "Example.Release",
            "progress": 0.25,
            "size": 4_000,
            "total_size": 8_000,
            "amount_left": 3_000,
            "dlspeed": 500,
            "upspeed": 25,
            "eta": 6,
            "num_seeds": 7,
            "num_leechs": 2,
            "ratio": 0.125,
            "tracker": "https://summary-secret@summary.example/announce?passkey=hidden",
        }
    )

    handle = DownloadHandle("torrent-hash")
    summary = client.status(handle)

    assert summary.telemetry is not None
    assert summary.telemetry.tracker_hosts == ("summary.example",)
    assert summary.telemetry.file_names == ()
    assert len(client.paths) == 1

    status = client.inspect(handle)

    assert status.state is DownloadState.DOWNLOADING
    assert status.telemetry is not None
    assert status.telemetry.name == "Example.Release"
    assert status.telemetry.progress == 0.25
    assert status.telemetry.total_bytes == 4_000
    assert status.telemetry.remaining_bytes == 3_000
    assert status.telemetry.download_speed == 500
    assert status.telemetry.upload_speed == 25
    assert status.telemetry.eta_seconds == 6
    assert status.telemetry.seeds == 7
    assert status.telemetry.peers == 2
    assert status.telemetry.ratio == 0.125
    assert status.telemetry.file_names == ("Show/episode.mkv", "Show/subtitle.srt")
    assert status.telemetry.tracker_hosts == ("tracker.example", "second.example")
    assert "secret" not in repr(status.telemetry.tracker_hosts)
    assert len(client.paths) == 4


def test_qbittorrent_optional_detail_failure_keeps_sanitized_main_telemetry() -> None:
    client = _QbittorrentTelemetryClient(
        {
            "state": "downloading",
            "name": "Example.Release",
            "progress": float("nan"),
            "total_size": -1,
            "amount_left": "unknown",
            "dlspeed": -1,
            "upspeed": float("inf"),
            "eta": 8_640_000,
            "num_seeds": -1,
            "num_leechs": -1,
            "ratio": -1,
        },
        details_fail=True,
    )

    status = client.inspect(DownloadHandle("torrent-hash"))

    assert status.state is DownloadState.DOWNLOADING
    assert status.telemetry is not None
    assert status.telemetry.name == "Example.Release"
    assert status.telemetry.progress is None
    assert status.telemetry.total_bytes is None
    assert status.telemetry.remaining_bytes is None
    assert status.telemetry.download_speed is None
    assert status.telemetry.upload_speed is None
    assert status.telemetry.eta_seconds is None
    assert status.telemetry.seeds is None
    assert status.telemetry.peers is None
    assert status.telemetry.ratio is None
    assert status.telemetry.file_names == ()
    assert status.telemetry.tracker_hosts == ()


class _StatusOnlyClient:
    def __init__(self) -> None:
        self.calls: list[DownloadHandle] = []

    def status(self, handle: DownloadHandle) -> DownloadStatus:
        self.calls.append(handle)
        return DownloadStatus(handle, DownloadState.DOWNLOADING)


class _InspectableClient(_StatusOnlyClient):
    def __init__(self) -> None:
        super().__init__()
        self.inspections: list[DownloadHandle] = []

    def inspect(self, handle: DownloadHandle) -> DownloadStatus:
        self.inspections.append(handle)
        return DownloadStatus(handle, DownloadState.QUEUED)


def _download_service(path: Path, adapter: object, key: str) -> DownloadClientService:
    path.mkdir()
    database = path / "library.db"
    migrate(database)
    definition = DownloadClientDefinition(
        PluginManifest(
            "test.client", 1, "1", 1, frozenset({"download"}), (), kind=DOWNLOAD_CLIENT_KIND
        ),
        lambda _: cast(DownloadClient, adapter),
    )
    service = DownloadClientService(
        PluginRegistry({"test.client": definition}, ()),
        PluginInstanceStore(create_library_engine(database), kind=DOWNLOAD_CLIENT_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    service.add(PluginInstance(None, key, key, "test.client", 1, {}))
    return service


def test_download_service_requests_optional_inspection_only_for_details(tmp_path: Path) -> None:
    legacy = _StatusOnlyClient()
    legacy_handle = DownloadHandle("old-plugin-transfer")
    legacy_status = _download_service(tmp_path / "legacy", legacy, "old-plugin").download_status(
        "old-plugin", legacy_handle, details=True
    )

    assert legacy_status.state is DownloadState.DOWNLOADING
    assert legacy.calls == [legacy_handle]

    adapter = _InspectableClient()
    service = _download_service(tmp_path / "inspectable", adapter, "client")
    handle = DownloadHandle("inspectable-transfer")

    summary = service.download_status("client", handle)
    details = service.download_status("client", handle, details=True)

    assert summary.state is DownloadState.DOWNLOADING
    assert details.state is DownloadState.QUEUED
    assert adapter.calls == [handle]
    assert adapter.inspections == [handle]


def test_sabnzbd_reports_job_telemetry_without_assigning_global_queue_speed() -> None:
    client = _SabnzbdTelemetryClient(
        queue=[
            {
                "nzo_id": "job-id",
                "status": "Downloading",
                "filename": "Example.Release",
                "percentage": "25.5",
                "mb": "4",
                "mbleft": "3",
                "timeleft": "1:02:03",
            }
        ]
    )

    status = client.status(DownloadHandle("job-id"))

    assert status.state is DownloadState.DOWNLOADING
    assert status.telemetry is not None
    assert status.telemetry.name == "Example.Release"
    assert status.telemetry.progress == 0.255
    assert status.telemetry.total_bytes == 4 * 1024 * 1024
    assert status.telemetry.remaining_bytes == 3 * 1024 * 1024
    assert status.telemetry.eta_seconds == 3723
    assert status.telemetry.download_speed is None
    assert status.telemetry.upload_speed is None


def test_sabnzbd_discards_invalid_numeric_telemetry() -> None:
    client = _SabnzbdTelemetryClient(
        queue=[
            {
                "nzo_id": "job-id",
                "status": "Downloading",
                "percentage": "nan",
                "mb": "-1",
                "mbleft": "unknown",
                "timeleft": "-1:02:03",
            }
        ]
    )

    status = client.status(DownloadHandle("job-id"))

    assert status.telemetry is not None
    assert status.telemetry.progress is None
    assert status.telemetry.total_bytes is None
    assert status.telemetry.remaining_bytes is None
    assert status.telemetry.eta_seconds is None


def test_sabnzbd_active_filenames_are_loaded_only_for_inspection() -> None:
    slot: dict[str, object] = {
        "nzo_id": "job-id",
        "status": "Downloading",
        "filename": "Example.Release",
    }
    client = _SabnzbdTelemetryClient(
        queue=[slot],
        files=[{"filename": "Example.Release.mkv"}, {"filename": "Example.Release.srt"}],
    )

    summary = client.status(DownloadHandle("job-id"))
    inspected = client.inspect(DownloadHandle("job-id"))

    assert summary.telemetry is not None
    assert summary.telemetry.file_names == ()
    assert inspected.telemetry is not None
    assert inspected.telemetry.file_names == ("Example.Release.mkv", "Example.Release.srt")
    assert client.modes == ["queue", "queue", "get_files"]

    failing = _SabnzbdTelemetryClient(
        queue=[
            {
                "nzo_id": "job-id",
                "status": "Downloading",
                "filename": "Example.Release",
                "percentage": "25",
            }
        ],
        file_error=True,
    )
    preserved = failing.inspect(DownloadHandle("job-id"))

    assert preserved.state is DownloadState.DOWNLOADING
    assert preserved.telemetry is not None
    assert preserved.telemetry.name == "Example.Release"
    assert preserved.telemetry.progress == 0.25
    assert preserved.telemetry.file_names == ()


def test_sabnzbd_paused_zero_eta_is_unknown_while_bytes_remain() -> None:
    client = _SabnzbdTelemetryClient(
        queue=[
            {
                "nzo_id": "job-id",
                "status": "Paused",
                "mbleft": "2",
                "timeleft": "0:00:00",
            }
        ]
    )

    status = client.status(DownloadHandle("job-id"))

    assert status.telemetry is not None
    assert status.telemetry.remaining_bytes == 2 * 1024 * 1024
    assert status.telemetry.eta_seconds is None


def test_sabnzbd_completed_inspection_reuses_imported_file_names(tmp_path: Path) -> None:
    payload = tmp_path / "complete" / "Example.Release.mkv"
    payload.parent.mkdir()
    payload.write_bytes(b"media")
    client = _SabnzbdTelemetryClient(
        history=[
            {
                "nzo_id": "job-id",
                "status": "Completed",
                "storage": str(payload),
            }
        ]
    )

    status = client.inspect(DownloadHandle("job-id"))

    assert status.telemetry is not None
    assert status.telemetry.file_names == ("Example.Release.mkv",)
    assert client.modes == ["queue", "history"]


def test_qbittorrent_reports_a_transfer_without_sources_as_stalled() -> None:
    """ADR-0064: upstream's stalledDL and metaDL wording, as a contract flag."""

    def observed(state: str) -> DownloadStatus:
        client = _QbittorrentTelemetryClient(
            {"state": state, "progress": 0.5, "size": 100, "amount_left": 50}
        )
        return client.status(DownloadHandle("torrent-hash"))

    stalled = observed("stalledDL")
    metadata = observed("metaDL")
    forced = observed("forcedMetaDL")
    moving = observed("downloading")

    assert (stalled.state, stalled.stalled, stalled.message) == (
        DownloadState.DOWNLOADING,
        True,
        "The download is stalled with no connections",
    )
    assert stalled.telemetry is not None
    assert stalled.telemetry.remaining_bytes == 50
    for resolving in (metadata, forced):
        assert (resolving.state, resolving.stalled, resolving.message) == (
            DownloadState.QUEUED,
            True,
            "qBittorrent is downloading metadata",
        )
    assert (moving.state, moving.stalled) == (DownloadState.DOWNLOADING, False)
