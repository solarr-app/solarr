from __future__ import annotations

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from solarr.api.acquisitions.models import DownloadTelemetryResponse
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.media import LibraryTarget
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine
from solarr_plugin_api import (
    DownloadHandle,
    DownloadState,
    DownloadStatus,
    DownloadTelemetry,
)
from tests.conftest import pipeline_plugins

HEADERS = {"X-Api-Key": "api-secret"}


def _record(
    state: AcquisitionState = AcquisitionState.GRABBED,
    *,
    client: str | None = "client",
    handle: str | None = "transfer",
) -> AcquisitionRecord:
    return AcquisitionRecord(
        "",
        LibraryTarget("movie", "arrival"),
        ("default",),
        state,
        "Arrival",
        "transfer started",
        download_client=client,
        handle=handle,
    )


_DOWNLOADING = DownloadStatus(DownloadHandle("transfer"), DownloadState.DOWNLOADING)


@dataclass
class _Host:
    client: TestClient
    channel: ScriptedPluginChannel
    acquisition: str
    #: Each read the client was asked for: its method, instance and handle.
    reads: list[tuple[str, str, object]] = field(default_factory=list)

    @property
    def runtime(self) -> Runtime:
        return cast(Runtime, cast(FastAPI, self.client.app).state.runtime)


@contextmanager
def _host(
    tmp_path: Path,
    record: AcquisitionRecord,
    status: DownloadStatus = _DOWNLOADING,
    error: Exception | None = None,
) -> Generator[_Host]:
    """A real host holding ``record``, whose download client answers ``status``."""

    channel = ScriptedPluginChannel()
    database = tmp_path / "library.db"
    plugins = replace(pipeline_plugins(), channel=channel)
    with TestClient(create_app(database, "api-secret", plugins=plugins)) as client:
        added = client.post(
            "/api/v1/download-clients",
            headers=HEADERS,
            json={
                "key": "client",
                "name": "Client",
                "plugin_id": "example.pipeline.client",
                "configuration": {"directory": str(tmp_path / "downloads")},
            },
        )
        assert added.status_code in {200, 201}, added.text
        # It reads the client too; stopped, every read counted below is the route's.
        cast(Runtime, cast(FastAPI, client.app).state.runtime).acquisition_monitor.shutdown()
        engine = create_library_engine(database)
        stored = AcquisitionStore(engine).add(record, None)
        engine.dispose()
        host = _Host(client, channel, stored.id)

        def read(call: ScriptedCall) -> DownloadStatus:
            host.reads.append((call.method, call.generation.instance, call.arguments[0]))
            if error is not None:
                raise error
            return status

        channel.scripts[("client", "status")] = read
        channel.scripts[("client", "inspect")] = read
        yield host


def _telemetry() -> DownloadTelemetry:
    return DownloadTelemetry(
        name="Arrival.2016.1080p",
        progress=0.625,
        total_bytes=8_000,
        remaining_bytes=3_000,
        download_speed=500,
        upload_speed=25,
        eta_seconds=6,
        seeds=12,
        peers=4,
        ratio=1.25,
        tracker_hosts=("tracker.example",),
        file_names=("Arrival.2016.1080p.mkv", "Arrival.2016.1080p.srt"),
    )


def test_live_download_status_is_authenticated_and_exposes_telemetry(tmp_path: Path) -> None:
    status = DownloadStatus(
        DownloadHandle("transfer"),
        DownloadState.DOWNLOADING,
        "downloading",
        telemetry=_telemetry(),
        stalled=True,
    )

    with _host(tmp_path, _record(), status) as host:
        url = f"/api/v1/acquisitions/{host.acquisition}/download"
        unauthenticated = host.client.get(url)
        response = host.client.get(f"{url}?details=true", headers=HEADERS)
        operation = host.client.get("/openapi.json", headers=HEADERS).json()["paths"][
            "/api/v1/acquisitions/{acquisition_id}/download"
        ]["get"]

    assert unauthenticated.status_code == 401
    assert response.status_code == 200
    assert response.json() == {
        "available": True,
        "state": "downloading",
        "message": "downloading",
        "stalled": True,
        "seed_goal_met": None,
        "telemetry": {
            "name": "Arrival.2016.1080p",
            "progress": 0.625,
            "total_bytes": 8_000,
            "remaining_bytes": 3_000,
            "download_speed": 500,
            "upload_speed": 25,
            "eta_seconds": 6,
            "seeds": 12,
            "peers": 4,
            "ratio": 1.25,
            "tracker_hosts": ["tracker.example"],
            "file_names": ["Arrival.2016.1080p.mkv", "Arrival.2016.1080p.srt"],
        },
    }
    assert host.reads == [("inspect", "client", DownloadHandle("transfer"))]
    assert operation["operationId"] == "readDownload"


@pytest.mark.parametrize("state", (AcquisitionState.IMPORTED, AcquisitionState.FAILED))
def test_a_settled_entry_still_bound_to_its_transfer_is_read(
    tmp_path: Path, state: AcquisitionState
) -> None:
    # So removing it with its data can warn while it seeds (ADR-0071).
    with _host(tmp_path, _record(state)) as host:
        response = host.client.get(
            f"/api/v1/acquisitions/{host.acquisition}/download", headers=HEADERS
        )

    assert response.json()["available"] is True
    assert host.reads == [("status", "client", DownloadHandle("transfer"))]


@pytest.mark.parametrize(
    ("client_key", "handle"),
    [(None, "transfer"), ("client", None)],
)
def test_detached_download_status_does_not_poll_the_adapter(
    tmp_path: Path, client_key: str | None, handle: str | None
) -> None:
    with _host(tmp_path, _record(client=client_key, handle=handle)) as host:
        response = host.client.get(
            f"/api/v1/acquisitions/{host.acquisition}/download", headers=HEADERS
        )

    assert response.json()["available"] is False
    assert host.reads == []


def test_download_adapter_errors_are_contained_without_leaking_details(tmp_path: Path) -> None:
    error = RuntimeError("password=secret-token at private.example")

    with _host(tmp_path, _record(), error=error) as host:
        response = host.client.get(
            f"/api/v1/acquisitions/{host.acquisition}/download", headers=HEADERS
        )

    assert response.status_code == 200
    assert response.json() == {
        "available": False,
        "state": None,
        "message": "download status is unavailable",
        "stalled": False,
        "seed_goal_met": None,
        "telemetry": None,
    }
    assert "secret-token" not in response.text
    assert "private.example" not in response.text
    assert host.reads == [("status", "client", DownloadHandle("transfer"))]


def test_unknown_acquisition_download_status_is_not_found(tmp_path: Path) -> None:
    with _host(tmp_path, _record()) as host:
        response = host.client.get("/api/v1/acquisitions/404/download", headers=HEADERS)

    assert response.status_code == 404
    assert host.reads == []


def test_live_status_reloads_durable_state_after_waiting_for_removal(tmp_path: Path) -> None:
    entered = Event()
    release = Event()

    def blocked_removal(call: ScriptedCall) -> None:
        del call
        entered.set()
        assert release.wait(30), "test removal was not released"

    with _host(tmp_path, _record()) as host:
        host.channel.scripts[("client", "remove")] = blocked_removal
        service = host.runtime.acquisitions
        with ThreadPoolExecutor(max_workers=2) as executor:
            removal = executor.submit(host.runtime.acquisition_removal.remove, host.acquisition)
            assert entered.wait(30)

            status_read = executor.submit(service.download_status, host.acquisition)
            assert not status_read.done()

            release.set()
            assert removal.result(timeout=30).record.id == host.acquisition
            with pytest.raises(LookupError):
                status_read.result(timeout=30)

    assert host.reads == []


@pytest.mark.parametrize(
    ("field", "value"),
    [("progress", float("nan")), ("progress", 1.01), ("ratio", float("inf"))],
)
def test_download_telemetry_rejects_non_finite_or_out_of_range_values(
    field: str, value: float
) -> None:
    values: dict[str, object] = {
        "name": None,
        "progress": 0.5,
        "total_bytes": None,
        "remaining_bytes": None,
        "download_speed": None,
        "upload_speed": None,
        "eta_seconds": None,
        "seeds": None,
        "peers": None,
        "ratio": 0.0,
        "tracker_hosts": [],
        "file_names": [],
    }
    values[field] = value

    with pytest.raises(ValidationError):
        DownloadTelemetryResponse.model_validate(values)
