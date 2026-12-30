"""A settled acquisition keeps its rejections for 30 days."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from solarr.acquisition.rejection_retention import (
    REJECTION_RETENTION,
    REJECTION_RETENTION_TASK,
    RejectionRetention,
)
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState, RejectedRelease
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.schema import AcquisitionHistoryRow
from solarr.system.scheduler import StopSignal
from solarr_plugin_api import Release

SHOW = LibraryTarget("tv", "show")
_REFUSED = (
    RejectedRelease("Show.S01E01.CAM", "indexer", "quality CAM is not wanted"),
    RejectedRelease("Show.S01E01.720p", "indexer", "below the cutoff"),
)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    yield engine
    engine.dispose()


def _acquisition(
    store: AcquisitionStore, name: str, state: AcquisitionState = AcquisitionState.GRABBED
) -> AcquisitionRecord:
    record = store.add(
        AcquisitionRecord(
            "",
            SHOW,
            ("s01e01",),
            AcquisitionState.GRABBED,
            "query",
            "transfer started",
            release=Release(name, f"https://indexer.invalid/{name}", protocol="torrent"),
            rejections=_REFUSED,
        ),
        None,
    )
    if state is not AcquisitionState.GRABBED:
        record = store.update(replace(record, state=state, message=state.value))
    return record


def _refused(store: AcquisitionStore, record: AcquisitionRecord) -> int:
    return len(store.get(record.id)[0].rejections)


def test_only_settled_acquisitions_lose_their_rejections_once_settled_long_enough(
    engine: Engine,
) -> None:
    store = AcquisitionStore(engine)
    imported = _acquisition(store, "a", AcquisitionState.IMPORTED)
    failed = _acquisition(store, "b", AcquisitionState.FAILED)
    downloading = _acquisition(store, "c")
    now = datetime.now(UTC)

    # Settled just now: a cutoff in the past keeps everything.
    assert store.prune_rejections(now - timedelta(minutes=1), 100) == 0
    assert _refused(store, imported) == 2

    assert store.prune_rejections(now + timedelta(minutes=1), 100) == 2

    assert (_refused(store, imported), _refused(store, failed)) == (0, 0)
    # A live acquisition keeps its rejections however old it is.
    assert _refused(store, downloading) == 2
    # The rest of the record stays.
    assert store.get(imported.id)[0].state is AcquisitionState.IMPORTED


def test_an_acquisition_settled_before_history_carried_instants_counts_as_old(
    engine: Engine,
) -> None:
    store = AcquisitionStore(engine)
    legacy = _acquisition(store, "a", AcquisitionState.IMPORTED)
    recent = _acquisition(store, "b", AcquisitionState.IMPORTED)
    with engine.begin() as connection:
        connection.execute(
            update(AcquisitionHistoryRow)
            .where(AcquisitionHistoryRow.acquisition_id == int(legacy.id))
            .values(recorded=None)
        )

    assert store.prune_rejections(datetime.now(UTC) - REJECTION_RETENTION, 100) == 1

    assert (_refused(store, legacy), _refused(store, recent)) == (0, 2)


def test_a_pass_forgets_in_batches_and_reports_how_many(engine: Engine) -> None:
    store = AcquisitionStore(engine)
    settled = [_acquisition(store, f"r{index}", AcquisitionState.FAILED) for index in range(3)]

    assert store.prune_rejections(datetime.now(UTC) + timedelta(minutes=1), 2) == 2
    assert sum(_refused(store, record) for record in settled) == 2

    retention = RejectionRetention(
        store,
        WriteCoordinator(),
        clock=lambda: datetime.now(UTC) + REJECTION_RETENTION + timedelta(minutes=1),
    )
    summary = retention.run_scheduled(StopSignal(threading.Event()))

    assert summary.startswith("forgot the refused releases of 1 download settled before ")
    assert sum(_refused(store, record) for record in settled) == 0


def test_the_list_route_leaves_rejections_to_each_acquisitions_own_read(tmp_path: Path) -> None:
    headers = {"X-Api-Key": "api-secret"}
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        runtime = app.state.runtime
        assert isinstance(runtime, Runtime)
        store = AcquisitionStore(create_library_engine(tmp_path / "library.db"))
        record = _acquisition(store, "a", AcquisitionState.FAILED)

        listed = client.get("/api/v1/acquisitions", headers=headers).json()
        own = client.get(f"/api/v1/acquisitions/{record.id}", headers=headers).json()
        runtime.scheduler.run_due()
        last = runtime.scheduler.last_run(REJECTION_RETENTION_TASK)

    assert [row["id"] for row in listed] == [record.id]
    assert "rejections" not in listed[0]
    assert [row["reason"] for row in own["rejections"]] == [
        "quality CAM is not wanted",
        "below the cutoff",
    ]
    # Registered on the host scheduler; just failed, the acquisition keeps them.
    assert last is not None
    assert last.summary.startswith("forgot the refused releases of 0 downloads")
