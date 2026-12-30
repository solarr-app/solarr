"""Native API mapping for durable automatic-search lifecycle outcomes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from solarr.acquisition.search_operations import (
    SearchBusyError,
    SearchOperation,
    SearchOutcome,
    SearchPhase,
    SearchTerminalError,
)
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord
from solarr.system.jobs import JobState

HEADERS = {"X-Api-Key": "api-secret"}


def _operation(identifier: str, outcome: SearchOutcome) -> SearchOperation:
    now = datetime.now(UTC)
    timed_out = outcome is SearchOutcome.TIMEOUT
    return SearchOperation(
        identifier,
        1,
        LibraryTarget("movie", "arrival"),
        ("default",),
        "",
        JobState.FAILED if timed_out else JobState.CANCELLED,
        SearchPhase.TIMED_OUT if timed_out else SearchPhase.CANCELLED,
        2,
        now - timedelta(seconds=2),
        now - timedelta(seconds=1),
        now,
        now,
        outcome is SearchOutcome.CANCELLED,
        "search deadline exceeded" if timed_out else "search cancelled",
        outcome,
    )


def _runtime(app: FastAPI) -> Runtime:
    runtime = app.state.runtime
    assert isinstance(runtime, Runtime)
    return runtime


# These tests own how routes map a search outcome to HTTP, so they stub the public
# service method that raises it. test_search_operation_recovery.py owns a search
# ending in those typed errors.
def test_retry_maps_typed_search_lifecycle_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        runtime = _runtime(app)

        def busy(_identifier: str, _category: str = "") -> NoReturn:
            raise SearchBusyError(("search-blocking-a", "search-blocking-b"))

        monkeypatch.setattr(runtime.acquisitions, "retry", busy)
        blocked = client.post("/api/v1/acquisitions/42/retry", headers=HEADERS)

        def timed_out(_identifier: str, _category: str = "") -> NoReturn:
            raise SearchTerminalError(_operation("search-timeout", SearchOutcome.TIMEOUT))

        monkeypatch.setattr(runtime.acquisitions, "retry", timed_out)
        timeout = client.post("/api/v1/acquisitions/42/retry", headers=HEADERS)

        def cancelled(_identifier: str, _category: str = "") -> NoReturn:
            raise SearchTerminalError(_operation("search-cancelled", SearchOutcome.CANCELLED))

        monkeypatch.setattr(runtime.acquisitions, "retry", cancelled)
        cancellation = client.post("/api/v1/acquisitions/42/retry", headers=HEADERS)

    assert blocked.status_code == 409
    assert blocked.json()["detail"] == {
        "code": "search_busy",
        "operations": ["search-blocking-a", "search-blocking-b"],
    }
    assert timeout.status_code == 504
    assert timeout.json()["detail"] == {"code": "timeout", "operation": "search-timeout"}
    assert cancellation.status_code == 409
    assert cancellation.json()["detail"] == {
        "code": "cancelled",
        "operation": "search-cancelled",
    }


def test_upgrade_sweep_maps_typed_search_lifecycle_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        runtime = _runtime(app)

        def busy(_target: LibraryTarget | None = None, _category: str = "") -> NoReturn:
            raise SearchBusyError(("search-upgrade-blocker",))

        monkeypatch.setattr(runtime.upgrades, "run", busy)
        blocked = client.post("/api/v1/upgrades", headers=HEADERS)

        def timed_out(_target: LibraryTarget | None = None, _category: str = "") -> NoReturn:
            raise SearchTerminalError(_operation("search-upgrade-timeout", SearchOutcome.TIMEOUT))

        monkeypatch.setattr(runtime.upgrades, "run", timed_out)
        timeout = client.post("/api/v1/upgrades", headers=HEADERS)

        def cancelled(_target: LibraryTarget | None = None, _category: str = "") -> NoReturn:
            raise SearchTerminalError(
                _operation("search-upgrade-cancelled", SearchOutcome.CANCELLED)
            )

        monkeypatch.setattr(runtime.upgrades, "run", cancelled)
        cancellation = client.post("/api/v1/upgrades", headers=HEADERS)

    assert blocked.status_code == 409
    assert blocked.json()["detail"] == {
        "code": "search_busy",
        "operations": ["search-upgrade-blocker"],
    }
    assert timeout.status_code == 504
    assert timeout.json()["detail"] == {
        "code": "timeout",
        "operation": "search-upgrade-timeout",
    }
    assert cancellation.status_code == 409
    assert cancellation.json()["detail"] == {
        "code": "cancelled",
        "operation": "search-upgrade-cancelled",
    }


def test_upgrade_sweep_keeps_work_started_before_a_later_busy_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        for key in ("arrival", "blade-runner"):
            response = client.post(
                "/api/v1/movies",
                headers=HEADERS,
                json={
                    "key": key,
                    "title": key.replace("-", " ").title(),
                    "year": 1982,
                    "editions": [{"key": "default", "is_default": True}],
                },
            )
            assert response.status_code == 200

        runtime = _runtime(app)
        completed: list[AcquisitionRecord] = []

        def start(
            target: LibraryTarget, items: tuple[str, ...], category: str = ""
        ) -> AcquisitionRecord:
            if completed:
                raise SearchBusyError(("search-later-busy",))
            record = runtime.acquisitions.run_automatic(target, items, category).record
            completed.append(record)
            return record

        monkeypatch.setattr(runtime.acquisitions, "start", start)
        blocked = client.post("/api/v1/upgrades", headers=HEADERS)
        queue = client.get("/api/v1/acquisitions", headers=HEADERS)

    assert blocked.status_code == 409
    assert blocked.json()["detail"] == {
        "code": "search_busy",
        "operations": ["search-later-busy"],
    }
    assert len(completed) == 1
    assert [row["id"] for row in queue.json()] == [completed[0].id]
