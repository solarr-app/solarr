"""Every formerly unbounded path runs through a real supervised worker."""

from __future__ import annotations

from collections.abc import Callable, Generator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep
from typing import cast

import pytest

from solarr.host import WriteCoordinator
from solarr.plugins.channel import ChannelLimits, ProcessPluginChannel
from solarr.plugins.indexers import IndexerService
from solarr.plugins.media_servers import MediaServerService
from solarr.plugins.metadata import MetadataProviderService
from solarr.plugins.notifications import NotifierService
from solarr.plugins.registry import ActivationError, PluginRegistry
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    INDEXER_KIND,
    MEDIA_SERVER_KIND,
    METADATA_PROVIDER_KIND,
    NOTIFIER_KIND,
    ConfigField,
    Indexer,
    IndexerDefinition,
    IndexerQuery,
    MediaServer,
    MediaServerDefinition,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProvider,
    MetadataProviderDefinition,
    MetadataQuery,
    NotificationEvent,
    Notifier,
    NotifierDefinition,
    PluginManifest,
)
from tests.channel_plugins import factory

# Well inside the fixture's 3-second activation: waiting on a stalled factory takes
# at least that long, while a loaded machine can stretch ordinary work past 100 ms.
WITHIN_ACTIVATION = 1.0


@pytest.fixture
def channel() -> Generator[ProcessPluginChannel]:
    value = ProcessPluginChannel(
        ChannelLimits(activation=3, call=0.08, probe=0.08, snapshot=0.08, grace=0.15, shutdown=0.1)
    )
    yield value
    value.shutdown()


def _manifest(kind: str) -> PluginManifest:
    return PluginManifest(
        "test.plugin",
        1,
        "1",
        1,
        frozenset({"probe", "lookup", "search", "movie", "tmdb", "notify", "activity"}),
        tuple(
            ConfigField(name, required=False)
            for name in ("calls", "activation", "notify", "record", "entered", "wait_for")
        ),
        kind=kind,
    )


def _store(path: Path, kind: str) -> PluginInstanceStore:
    database = path / "library.db"
    migrate(database)
    return PluginInstanceStore(create_library_engine(database), kind=kind)


def _instance(**config: str) -> PluginInstance:
    return PluginInstance(None, "test", "Test", "test.plugin", 1, config)


def _metadata(
    path: Path, channel: ProcessPluginChannel, writes: WriteCoordinator | None = None
) -> MetadataProviderService:
    definition = MetadataProviderDefinition(
        _manifest(METADATA_PROVIDER_KIND),
        cast(Callable[[Mapping[str, str]], MetadataProvider], factory),
    )
    return MetadataProviderService(
        PluginRegistry({"test.plugin": definition}, ()),
        _store(path, METADATA_PROVIDER_KIND),
        writes or WriteCoordinator(),
        channel=channel,
    )


@pytest.mark.parametrize("operation", ["lookup", "discover", "probe", "test"])
def test_metadata_and_probes_answer_within_deadline(
    tmp_path: Path, channel: ProcessPluginChannel, operation: str
) -> None:
    service = _metadata(tmp_path, channel)
    service.add(_instance(calls="stall"))
    started = monotonic()
    if operation in {"lookup", "discover"}:
        with pytest.raises(ActivationError, match="TimeoutError"):
            if operation == "lookup":
                service.resolve(MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "1")))
            else:
                service.discover(MetadataQuery(MetadataKind.MOVIE, "Movie"))
    elif operation == "probe":
        assert not service.probe("test").ok
    else:
        assert not service.test("test.plugin", 1, {"calls": "stall"}).ok
    assert monotonic() - started < 5


def test_stalled_notifier_does_not_starve_another(
    tmp_path: Path, channel: ProcessPluginChannel
) -> None:
    definition = NotifierDefinition(
        _manifest(NOTIFIER_KIND), cast(Callable[[Mapping[str, str]], Notifier], factory)
    )
    service = NotifierService(
        PluginRegistry({"test.plugin": definition}, ()),
        _store(tmp_path, NOTIFIER_KIND),
        WriteCoordinator(),
        channel=channel,
    )
    service.add(_instance(notify="stall"))
    receipt = tmp_path / "delivered"
    service.add(replace(_instance(record=str(receipt)), key="healthy", name="Healthy"))
    service.dispatch(NotificationEvent("download.imported", datetime.now(UTC), None))
    try:
        # The plugin creates the file before writing it, and its worker may take
        # up to the 3 s activation limit to start under load; the stalled
        # notifier sleeps 60 s, so 10 s still proves it does not starve this one.
        until = monotonic() + 30
        while _read(receipt) != "delivered" and monotonic() < until:
            sleep(0.01)
        assert _read(receipt) == "delivered"
    finally:
        service.shutdown()


def _read(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def test_media_server_scan_answers_within_deadline(
    tmp_path: Path, channel: ProcessPluginChannel
) -> None:
    definition = MediaServerDefinition(
        _manifest(MEDIA_SERVER_KIND), cast(Callable[[Mapping[str, str]], MediaServer], factory)
    )
    service = MediaServerService(
        PluginRegistry({"test.plugin": definition}, ()),
        _store(tmp_path, MEDIA_SERVER_KIND),
        WriteCoordinator(),
        channel=channel,
    )
    service.add(_instance())
    started = monotonic()
    with pytest.raises(RuntimeError, match="snapshot failed"):
        service.snapshot("test")
    assert monotonic() - started < 5


def test_stalled_activation_leaves_writes_available_and_saves_no_row(
    tmp_path: Path, channel: ProcessPluginChannel
) -> None:
    writes = WriteCoordinator()
    service = _metadata(tmp_path, channel, writes)
    entered = tmp_path / "entered"
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(service.add, _instance(activation="stall", entered=str(entered)))
        until = monotonic() + 30
        while not entered.exists() and not future.done() and monotonic() < until:
            sleep(0.01)
        assert entered.exists()
        started = monotonic()
        assert writes.run(lambda: "other write") == "other write"
        assert monotonic() - started < WITHIN_ACTIVATION
        with pytest.raises(ActivationError):
            future.result(timeout=30)
    assert service.list() == ()


def test_manual_search_does_not_leave_an_abandoned_host_plugin_thread(
    tmp_path: Path, channel: ProcessPluginChannel
) -> None:
    definition = IndexerDefinition(
        _manifest(INDEXER_KIND), cast(Callable[[Mapping[str, str]], Indexer], factory)
    )
    service = IndexerService(
        PluginRegistry({"test.plugin": definition}, ()),
        _store(tmp_path, INDEXER_KIND),
        WriteCoordinator(),
        channel=channel,
    )
    service.add(_instance(calls="stall"))
    started = monotonic()
    with pytest.raises(TimeoutError):
        service.search("test", IndexerQuery("Movie"))
    assert monotonic() - started < 5


def test_startup_does_not_wait_for_a_stalled_factory(
    tmp_path: Path, channel: ProcessPluginChannel
) -> None:
    store = _store(tmp_path, METADATA_PROVIDER_KIND)
    store.add(_instance(activation="stall"))
    started = monotonic()
    service = _metadata(tmp_path, channel)
    assert monotonic() - started < WITHIN_ACTIVATION
    assert service.get("test").status == "starting"


@pytest.mark.parametrize("operation", ["provision", "update"])
def test_compatibility_activation_does_not_hold_host_write_lock(
    tmp_path: Path, channel: ProcessPluginChannel, operation: str
) -> None:
    from solarr.plugins.provisioning import IndexerProvisioning, IndexerRequest, ProvisioningError
    from solarr.storage.compat import CompatibilityIndexerStore

    writes = WriteCoordinator()
    definition = IndexerDefinition(
        _manifest(INDEXER_KIND), cast(Callable[[Mapping[str, str]], Indexer], factory)
    )
    service = IndexerService(
        PluginRegistry({"test.plugin": definition}, ()),
        _store(tmp_path, INDEXER_KIND),
        writes,
        channel=channel,
    )
    resources = CompatibilityIndexerStore(
        create_library_engine(tmp_path / "library.db"), surface="radarr"
    )
    provisioner = IndexerProvisioning(service, resources, writes, surface="radarr")
    request = IndexerRequest("Test", "test.plugin", {}, "{}")
    if operation == "update":
        provisioner.provision(request, validate=False)
    entered = tmp_path / "entered"
    stalled = replace(request, configuration={"activation": "stall", "entered": str(entered)})
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = (
            pool.submit(provisioner.provision, stalled, validate=False)
            if operation == "provision"
            else pool.submit(provisioner.update, 1, stalled, validate=False)
        )
        until = monotonic() + 30
        while not entered.exists() and not future.done() and monotonic() < until:
            sleep(0.01)
        assert entered.exists()
        started = monotonic()
        assert writes.run(lambda: "other write") == "other write"
        assert monotonic() - started < WITHIN_ACTIVATION
        with pytest.raises(ProvisioningError):
            future.result(timeout=30)
    assert len(service.list()) == (1 if operation == "update" else 0)
    assert len(resources.list()) == (1 if operation == "update" else 0)


@pytest.mark.parametrize("winner", ["save", "delete"])
def test_newer_generation_wins_while_factory_is_activating(
    tmp_path: Path, channel: ProcessPluginChannel, winner: str
) -> None:
    from solarr.plugins.lifecycle import InstanceConflict

    service = _metadata(tmp_path, channel)
    service.add(_instance())
    entered, release = tmp_path / "entered", tmp_path / "release"
    candidate = _instance(entered=str(entered), wait_for=str(release))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(service.replace, candidate)
        until = monotonic() + 30
        while not entered.exists() and monotonic() < until:
            sleep(0.01)
        assert entered.exists()
        if winner == "save":
            service.replace(replace(_instance(), name="Winner"))
        else:
            service.remove("test")
        release.touch()
        with pytest.raises(InstanceConflict):
            future.result(timeout=30)
    assert [view.instance.name for view in service.list()] == (
        ["Winner"] if winner == "save" else []
    )
