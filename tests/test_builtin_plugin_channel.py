"""Built-ins run on host threads, bounded by their callers' deadlines.

Every built-in is one of Solarr's HTTP adapters, whose requests stop at the
active deadline, so it needs no worker process to be bounded. A plugin from
another distribution still gets ADR-0067's worker.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator, Mapping
from importlib.metadata import EntryPoint
from pathlib import Path
from threading import Event
from threading import enumerate as enumerate_threads
from time import monotonic, sleep
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.builtins import _http, qbittorrent, torznab, tvmaze
from solarr.builtins._http import deadline_budget, remaining_timeout
from solarr.compat import webhook
from solarr.plugins import channel as plugin_channel
from solarr.plugins import registry
from solarr.plugins.channel import (
    ChannelLimits,
    Generation,
    HostPluginChannel,
    PluginStarting,
    ThreadPluginChannel,
)
from solarr.plugins.registry import ActivationError, ConfigurationError
from solarr_plugin_api import (
    DownloadRequest,
    IndexerQuery,
    MetadataKind,
    MetadataQuery,
    Release,
    ReleaseFetchError,
)
from tests.channel_plugins import factory as external_factory

LIMITS = ChannelLimits(activation=3, call=0.4, probe=0.4, grace=1.0, shutdown=0.2)
#: Slack for a loaded machine past the deadline or grace. Every stall below
#: lasts 30 seconds (the adapters' own timeouts, the stalled lookup), so a
#: regression still fails by a wide margin.
SLACK = 3.0


@pytest.fixture
def channel() -> Iterator[ThreadPluginChannel]:
    value = ThreadPluginChannel(LIMITS)
    yield value
    value.shutdown()


def _call_threads(instance: str) -> list[str]:
    return [
        thread.name
        for thread in enumerate_threads()
        if thread.name == f"solarr-plugin-{instance}" and thread.is_alive()
    ]


def _released_within(instance: str, seconds: float) -> bool:
    until = monotonic() + seconds
    while monotonic() < until:
        if not _call_threads(instance):
            return True
        sleep(0.01)
    return not _call_threads(instance)


def _search(channel: ThreadPluginChannel, generation: Generation) -> float:
    started = monotonic()
    with pytest.raises(TimeoutError):
        channel.call(generation, "search", (IndexerQuery("arrival"),), timeout=LIMITS.call)
    return monotonic() - started


def test_a_built_in_client_says_when_the_release_and_not_the_client_failed(
    channel: ThreadPluginChannel,
) -> None:
    generation = Generation("client")
    # Nothing listens on the discard port, so the client itself is down too.
    configuration = {"url": "http://127.0.0.1:9", "username": "a", "password": "b"}
    channel.activate(generation, qbittorrent.definition.factory, configuration, "download client")

    def add(url: str) -> None:
        release = Release("Example", url, protocol="torrent")
        channel.call(generation, "add", (DownloadRequest(release),), timeout=3)

    with pytest.raises(ReleaseFetchError):
        add("magnet:?dn=NoHash")
    with pytest.raises(ActivationError):
        add(f"magnet:?xt=urn:btih:{'0' * 40}")


def test_a_provider_that_accepts_and_never_answers_times_out_and_frees_its_thread(
    channel: ThreadPluginChannel, silent_port: int
) -> None:
    generation = Generation("silent")
    configuration = {"url": f"http://127.0.0.1:{silent_port}", "api_key": "x", "timeout": "30"}
    channel.activate(generation, torznab.definition.factory, configuration, "indexer")

    waited = _search(channel, generation)

    assert waited < LIMITS.call + SLACK
    assert _released_within("silent", LIMITS.grace + SLACK)
    assert channel.failures(generation) == 0


def test_a_built_in_with_a_long_timeout_of_its_own_still_stops_at_the_deadline(
    channel: ThreadPluginChannel, silent_port: int
) -> None:
    """A metadata provider bounds each socket read by its configured timeout
    only; the call deadline bounds the whole call, and frees its thread."""

    generation = Generation("metadata")
    configuration = {"base_url": f"http://127.0.0.1:{silent_port}", "timeout": "30"}
    channel.activate(generation, tvmaze.definition.factory, configuration, "metadata provider")
    started = monotonic()

    with pytest.raises(TimeoutError):
        channel.call(generation, "search", (MetadataQuery(MetadataKind.SERIES, "arrival"),))

    assert monotonic() - started < LIMITS.call + SLACK
    assert _released_within("metadata", LIMITS.grace + SLACK)


def test_a_name_lookup_that_never_answers_times_out_and_frees_the_call_thread(
    channel: ThreadPluginChannel, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer = Event()

    def stalled_lookup(*arguments: object) -> object:
        answer.wait(30)
        raise socket.gaierror("lookup released by the test")

    monkeypatch.setattr(_http, "getaddrinfo", stalled_lookup)
    generation = Generation("dns")
    configuration = {"url": "http://indexer.invalid:9117", "api_key": "x", "timeout": "30"}
    channel.activate(generation, torznab.definition.factory, configuration, "indexer")
    try:
        waited = _search(channel, generation)

        assert waited < LIMITS.call + SLACK
        # The lookup itself holds a resolver thread; the call's thread is free.
        assert _released_within("dns", LIMITS.grace + SLACK)
    finally:
        answer.set()


def test_an_adapters_own_budget_never_outlasts_the_callers_deadline() -> None:
    with deadline_budget(0.2), deadline_budget(60):
        assert remaining_timeout(60) <= 0.2


def test_a_built_in_fails_and_refuses_as_a_worker_would(channel: ThreadPluginChannel) -> None:
    with pytest.raises(ConfigurationError):
        channel.activate(Generation("bad"), torznab.definition.factory, {"url": "x"}, "indexer")

    generation = Generation("closed")
    configuration = {"url": "http://127.0.0.1:1", "api_key": "x", "timeout": "1"}
    channel.activate(generation, torznab.definition.factory, configuration, "indexer")
    with pytest.raises(ActivationError, match="^URLError: "):
        channel.call(generation, "search", (IndexerQuery("arrival"),), timeout=2)
    assert channel.status(generation) == ("available", "adapter available")

    channel.release(generation)
    assert channel.status(generation)[0] == "unavailable"


def test_a_built_in_whose_activation_is_pending_reads_as_starting(
    channel: ThreadPluginChannel,
) -> None:
    entered, proceed = Event(), Event()

    def slow_factory(configuration: Mapping[str, str]) -> object:
        entered.set()
        proceed.wait(5)
        return torznab.definition.factory(configuration)

    slow_factory.__module__ = "solarr.builtins.slow"
    generation = Generation("slow")
    configuration = {"url": "http://127.0.0.1:1", "api_key": "x"}
    activation = plugin_channel.Thread(
        target=channel.activate, args=(generation, slow_factory, configuration, "indexer")
    )
    activation.start()
    assert entered.wait(30)

    assert channel.status(generation) == ("starting", "plugin instance starting")
    with pytest.raises(PluginStarting):
        channel.call(generation, "minimum_seeders")
    proceed.set()
    activation.join(30)
    assert channel.status(generation)[0] == "available"


def test_a_built_in_released_while_starting_is_discarded_when_it_starts(
    channel: ThreadPluginChannel,
) -> None:
    entered, proceed = Event(), Event()
    raised: list[BaseException] = []

    def slow_factory(configuration: Mapping[str, str]) -> object:
        entered.set()
        proceed.wait(5)
        return torznab.definition.factory(configuration)

    slow_factory.__module__ = "solarr.builtins.slow"
    generation = Generation("removed")

    def activate() -> None:
        try:
            channel.activate(
                generation, slow_factory, {"url": "http://127.0.0.1:1", "api_key": "x"}, "indexer"
            )
        except BaseException as error:  # noqa: BLE001 -- recorded for the assertion
            raised.append(error)

    activation = plugin_channel.Thread(target=activate)
    activation.start()
    assert entered.wait(30)

    channel.release(generation)
    proceed.set()
    activation.join(30)

    assert [type(error) for error in raised] == [plugin_channel.PluginUnavailable]
    assert channel.status(generation) == ("unavailable", "plugin generation released")
    with pytest.raises(plugin_channel.PluginUnavailable):
        channel.call(generation, "minimum_seeders")


def test_a_host_that_never_resolves_holds_one_lookup_and_others_still_resolve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = Event()
    asked: list[str] = []
    real_lookup = _http.getaddrinfo

    def lookup(host: str, *arguments: Any) -> Any:
        asked.append(host)
        if host == "stalled.invalid":
            answer.wait(30)
            raise socket.gaierror("released by the test")
        return real_lookup(host, *arguments)

    monkeypatch.setattr(_http, "getaddrinfo", lookup)
    try:
        for _ in range(12):
            with deadline_budget(0.05), pytest.raises(TimeoutError):
                _http._bounded_connection(("stalled.invalid", 80), 30)
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
            with deadline_budget(5), _http._bounded_connection(("localhost", port), 5):
                pass

        assert asked.count("stalled.invalid") == 1
        assert "localhost" in asked
    finally:
        answer.set()


def test_an_out_of_tree_plugin_still_gets_a_worker(tmp_path: Path) -> None:
    del tmp_path
    host = HostPluginChannel(ChannelLimits(activation=10))
    try:
        builtin, external = Generation("builtin"), Generation("external")
        host.activate(
            builtin,
            torznab.definition.factory,
            {"url": "http://127.0.0.1:1", "api_key": "x"},
            "indexer",
        )
        assert host.worker_process_ids == ()

        host.activate(external, external_factory, {}, "metadata provider")

        assert len(host.worker_process_ids) == 1
        assert host.call(external, "probe").message == "1"  # ty: ignore[missing-attribute]
        assert host.status(builtin)[0] == host.status(external)[0] == "available"
    finally:
        host.shutdown()


def test_a_host_with_only_built_ins_starts_no_workers_or_discovery_interpreters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inspected: list[object] = []

    def refuse(*arguments: Any, **keywords: Any) -> Any:
        inspected.append(arguments)
        raise AssertionError("no plugin worker or discovery interpreter may start")

    registry._installed_failures.cache_clear()
    monkeypatch.setattr(registry, "inspect_entry_point", refuse)
    monkeypatch.setattr(plugin_channel.ProcessPluginChannel, "__init__", refuse)
    builtins = tuple(
        entry
        for entry in registry.entry_points(group=registry.INDEXER_ENTRY_POINT_GROUP)
        if entry.module.startswith("solarr.")
    )

    def only_built_in_indexers(*, group: str) -> tuple[EntryPoint, ...]:
        return builtins if group == registry.INDEXER_ENTRY_POINT_GROUP else ()

    monkeypatch.setattr(registry, "entry_points", only_built_in_indexers)
    try:
        with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
            created = client.post(
                "/api/v1/indexers",
                headers={"X-Api-Key": "api-secret"},
                json={
                    "key": "local",
                    "name": "Local",
                    "plugin_id": "org.solarr.torznab",
                    "configuration": {"url": "http://127.0.0.1:1", "api_key": "x"},
                },
            )
            channel = client.app.state.runtime.indexers.channel  # ty: ignore[missing-attribute]

            assert created.status_code == 200, created.text
            assert created.json()["status"] == "available"
            assert isinstance(channel, HostPluginChannel)
            assert channel.worker_process_ids == ()
            assert inspected == []
    finally:
        registry._installed_failures.cache_clear()


def test_beside_an_outside_plugin_only_the_outside_one_is_inspected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    indexers = registry.INDEXER_ENTRY_POINT_GROUP
    installed = tuple(
        EntryPoint(name=name, value=value, group=indexers)
        for name, value in (
            ("torznab", "solarr.builtins.torznab:definition"),
            ("extra", "solarr_extra.indexer:definition"),
        )
    )
    inspected: list[str] = []

    def inspect(value: str, definition_name: str, *, path: str | None = None) -> Any:
        assert path is None
        inspected.append(value)
        raise ValueError("not installed")

    registry._installed_failures.cache_clear()

    def installed_indexers(*, group: str) -> tuple[EntryPoint, ...]:
        return installed if group == indexers else ()

    monkeypatch.setattr(registry, "entry_points", installed_indexers)
    monkeypatch.setattr(registry, "inspect_entry_point", inspect)
    try:
        discovered = registry.discover_indexers()
    finally:
        registry._installed_failures.cache_clear()

    assert inspected == ["solarr_extra.indexer:definition"]
    assert [manifest.plugin_id for manifest in discovered.manifests] == ["org.solarr.torznab"]


def test_a_discovered_reference_runs_in_a_worker_whatever_its_module() -> None:
    """Only a factory the host imported itself is a built-in: an outside
    wheel's modules under ``solarr.`` still come back from inspection as a
    reference, and a reference gets a worker."""

    assert plugin_channel.is_builtin_factory(torznab.definition.factory)
    assert not plugin_channel.is_builtin_factory(
        plugin_channel.FactoryReference("solarr.extra", "factory")
    )
    assert not plugin_channel.is_builtin_factory(external_factory)
    # The webhook speaks upstream payloads, so it lives in ``compat`` and cannot
    # share the built-ins' deadline transport: it keeps a worker.
    assert not plugin_channel.is_builtin_factory(webhook.definition.factory)


def test_a_burst_of_lookups_waits_for_a_free_slot_instead_of_failing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stalled = {f"stalled-{index}.invalid": Event() for index in range(_http._LOOKUP_THREADS)}
    real_lookup = _http.getaddrinfo

    def lookup(host: str, *arguments: Any) -> Any:
        if host in stalled:
            stalled[host].wait(30)
            raise socket.gaierror("released by the test")
        return real_lookup(host, *arguments)

    monkeypatch.setattr(_http, "getaddrinfo", lookup)
    try:
        for host in stalled:
            with deadline_budget(0.05), pytest.raises(TimeoutError):
                _http._bounded_connection((host, 80), 30)
        # Every slot is held; one frees while the next lookup waits.
        plugin_channel.Thread(
            target=lambda: (sleep(0.2), stalled["stalled-0.invalid"].set()), daemon=True
        ).start()
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
            with deadline_budget(5), _http._bounded_connection(("localhost", port), 5):
                pass
    finally:
        for answer in stalled.values():
            answer.set()
