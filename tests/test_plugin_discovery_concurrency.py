"""Installed plugins are inspected concurrently, once each.

Each inspection is a child interpreter; run one after another, the bundled
plugins were most of a host's start.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from importlib.metadata import EntryPoint
from typing import Any

import pytest

from solarr.plugins import registry


@pytest.fixture
def fresh_inspection() -> Iterator[None]:
    registry._installed_failures.cache_clear()
    yield
    registry._installed_failures.cache_clear()


def test_installed_plugins_are_inspected_at_once_and_a_failure_once_per_discovery(
    monkeypatch: pytest.MonkeyPatch, fresh_inspection: None
) -> None:
    del fresh_inspection
    installed = {
        registry.INDEXER_ENTRY_POINT_GROUP: ("good.indexer:one", "good.indexer:two"),
        registry.DOWNLOAD_CLIENT_ENTRY_POINT_GROUP: ("broken.client:three",),
    }

    def entry_points(*, group: str) -> tuple[EntryPoint, ...]:
        return tuple(
            EntryPoint(name=value.rsplit(":", 1)[1], value=value, group=group)
            for value in installed.get(group, ())
        )

    lock = threading.Lock()
    running = 0
    peak = 0
    calls: list[tuple[str, str]] = []

    def inspect(value: str, definition_name: str, *, path: str | None = None) -> Any:
        assert path is None
        nonlocal running, peak
        with lock:
            calls.append((value, definition_name))
            running += 1
            peak = max(peak, running)
        time.sleep(0.1)
        with lock:
            running -= 1
        raise ValueError(f"cannot inspect {value}")

    monkeypatch.setattr(registry, "entry_points", entry_points)
    monkeypatch.setattr(registry, "inspect_entry_point", inspect)

    indexers = registry.discover_indexers()
    clients = registry.discover_download_clients()

    # All three ran together the first time any kind was discovered.
    assert peak == 3
    # A failure is remembered rather than inspected again by its kind.
    assert sorted(calls) == [
        ("broken.client:three", "DownloadClientDefinition"),
        ("good.indexer:one", "IndexerDefinition"),
        ("good.indexer:two", "IndexerDefinition"),
    ]
    assert [item.status for item in indexers.diagnostics] == ["broken", "broken"]
    assert [item.status for item in clients.diagnostics] == ["broken"]

    # The next discovery, a later host in the process, inspects them afresh,
    # so a timeout on a loaded machine is not remembered for good.
    calls.clear()
    again = registry.discover_indexers()
    assert sorted(calls) == [
        ("good.indexer:one", "IndexerDefinition"),
        ("good.indexer:two", "IndexerDefinition"),
    ]
    assert [item.status for item in again.diagnostics] == ["broken", "broken"]
