from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any, override

import pytest
from sqlalchemy import Engine, event

from solarr.host import WriteCoordinator
from solarr.plugins import registry as registry_module
from solarr.plugins.channel import Factory, Generation, InProcessPluginChannel
from solarr.plugins.indexers import IndexerService
from solarr.plugins.registry import (
    CONTRACT_VERSION,
    ActivationError,
    ConfigurationError,
    contract_support,
    discover_indexers,
)
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.tags import TagStore
from solarr_plugin_api import INDEXER_KIND, ConfigField, IndexerQuery
from tests import fake_indexer_plugin


def _entry(name: str, value: str) -> EntryPoint:
    return EntryPoint(name=name, value=value, group="solarr.indexers")


def _annotate_fake_destination(monkeypatch: pytest.MonkeyPatch, *, optional: bool = False) -> None:
    manifest = fake_indexer_plugin.definition.manifest
    monkeypatch.setattr(
        fake_indexer_plugin,
        "definition",
        replace(
            fake_indexer_plugin.definition,
            manifest=replace(
                manifest,
                configuration=(
                    ConfigField("endpoint", required=not optional),
                    ConfigField("token", secret=True, destination_fields=("endpoint",)),
                ),
            ),
        ),
    )


def test_duplicate_incompatible_and_malformed_definitions_are_quarantined() -> None:
    registry = discover_indexers(
        (
            _entry("fake-one", "tests.fake_indexer_plugin:definition"),
            _entry("fake-two", "tests.fake_indexer_plugin:definition"),
            _entry("future", "tests.fake_indexer_plugin:incompatible"),
            _entry("malformed", "tests.fake_indexer_plugin:malformed"),
            _entry("missing", "tests.does_not_exist:definition"),
        )
    )

    assert registry.manifests == ()
    assert {item.status for item in registry.diagnostics} == {
        "broken",
        "duplicate",
        "incompatible",
    }


@pytest.mark.parametrize(
    ("version", "current", "support"),
    [
        (2, 2, "current"),
        (1, 2, "deprecated"),
        (3, 2, "unsupported"),
        (0, 2, "unsupported"),
        (1, 1, "current"),
        (0, 1, "unsupported"),
        (2, 1, "unsupported"),
    ],
)
def test_contract_support_accepts_the_current_version_and_the_one_before(
    version: int, current: int, support: str
) -> None:
    assert contract_support(version, current) == support


def test_contract_support_defaults_to_this_hosts_version() -> None:
    assert CONTRACT_VERSION == 1
    assert contract_support(1) == "current"
    assert contract_support(2) == "unsupported"


def test_plugin_on_the_previous_contract_loads_with_a_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(registry_module, "CONTRACT_VERSION", 2)

    registry = discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),))

    plugin_id = fake_indexer_plugin.definition.manifest.plugin_id
    assert [manifest.plugin_id for manifest in registry.manifests] == [plugin_id]
    deprecated = [item for item in registry.diagnostics if item.status == "deprecated"]
    assert [(item.source, item.plugin_id) for item in deprecated] == [("fake", plugin_id)]
    assert "contract version 1" in deprecated[0].message


def test_configuration_and_activation_failures_are_deterministic_and_secret_safe() -> None:
    registry = discover_indexers((_entry("broken", "tests.fake_indexer_plugin:broken_activation"),))

    with pytest.raises(ConfigurationError, match="missing configuration field: token"):
        registry.activate("example.broken", 1, {})
    with pytest.raises(ConfigurationError, match="configuration-schema"):
        registry.activate("example.broken", 2, {"token": "top-secret"})
    with pytest.raises(ActivationError, match="example.broken") as caught:
        registry.activate("example.broken", 1, {"token": "top-secret"})

    assert "top-secret" not in str(caught.value)


def test_missing_incompatible_and_broken_code_preserve_redacted_instances(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    registry = discover_indexers((_entry("broken", "tests.fake_indexer_plugin:broken_activation"),))
    for key, plugin_id, schema in (
        ("missing", "example.missing", 1),
        ("incompatible", "example.broken", 2),
        ("broken", "example.broken", 1),
    ):
        store.add(
            PluginInstance(
                None,
                key,
                key.title(),
                plugin_id,
                schema,
                {"token": "top-secret"},
            )
        )
    service = IndexerService(registry, store, WriteCoordinator(), channel=InProcessPluginChannel())

    statuses = service.list()

    assert [item.status for item in statuses] == ["unavailable"] * 3
    assert all(item.configuration == {"token": "********"} for item in statuses)
    assert "top-secret" not in repr(statuses)
    assert len(store.list()) == 3
    engine.dispose()


def test_saved_plugins_retry_transient_startup_failure_and_skip_disabled(tmp_path: Path) -> None:
    class StartupChannel(InProcessPluginChannel):
        asynchronous_startup = True

        def __init__(self) -> None:
            super().__init__()
            self.attempts: list[str] = []

        @override
        def activate(
            self,
            generation: Generation,
            factory: Factory,
            configuration: Mapping[str, str],
            kind: str,
        ) -> None:
            self.attempts.append(generation.instance)
            if self.attempts == ["enabled"]:
                raise TimeoutError
            super().activate(generation, factory, configuration, kind)

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    registry = discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),))
    for key in ("enabled", "disabled"):
        store.add(
            PluginInstance(
                None,
                key,
                key,
                "example.external.fake",
                1,
                {"endpoint": "http://127.0.0.1:1", "token": "test-only"},
                enabled=key == "enabled",
            )
        )
    channel = StartupChannel()
    service = IndexerService(registry, store, WriteCoordinator(), channel=channel)
    try:
        deadline = monotonic() + 30
        while service.get("enabled").status == "starting" and monotonic() < deadline:
            sleep(0.02)
        assert service.get("enabled").status == "available"
        assert service.get("disabled").status == "disabled"
        assert channel.attempts == ["enabled", "enabled"]
    finally:
        service.shutdown()
        engine.dispose()


def test_shutdown_cancels_saved_plugin_startup_backoff(tmp_path: Path) -> None:
    class FailingStartupChannel(InProcessPluginChannel):
        asynchronous_startup = True

        def __init__(self) -> None:
            super().__init__()
            self.started = Event()
            self.attempts = 0

        @override
        def activate(
            self,
            generation: Generation,
            factory: Factory,
            configuration: Mapping[str, str],
            kind: str,
        ) -> None:
            self.attempts += 1
            self.started.set()
            raise TimeoutError

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    store.add(
        PluginInstance(
            None,
            "enabled",
            "enabled",
            "example.external.fake",
            1,
            {"endpoint": "http://127.0.0.1:1", "token": "test-only"},
        )
    )
    channel = FailingStartupChannel()
    service = IndexerService(
        discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),)),
        store,
        WriteCoordinator(),
        channel=channel,
    )
    try:
        assert channel.started.wait(30)
        service.shutdown()
        assert channel.attempts == 1
    finally:
        service.shutdown()
        engine.dispose()


def test_indexer_eligibility_has_fixed_database_read_cost(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    service = IndexerService(
        discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),)),
        store,
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    tag = TagStore(engine).add("Private")

    def add_instances(start: int, stop: int) -> None:
        for index in range(start, stop):
            service.add(
                PluginInstance(
                    None,
                    f"fake-{index}",
                    f"Fake {index}",
                    "example.external.fake",
                    1,
                    {"endpoint": f"http://fake-{index}.invalid", "token": "secret"},
                    tag_ids=(tag.id,),
                )
            )

    statements: list[str] = []

    def record(*args: Any) -> None:
        statements.append(str(args[2]))

    add_instances(0, 5)
    event.listen(Engine, "before_cursor_execute", record)
    try:
        small, small_capable = service.capable_selection(
            frozenset({"search"}), target_tag_ids=frozenset({tag.id})
        )
        small_cost = len(statements)
        statements.clear()
    finally:
        event.remove(Engine, "before_cursor_execute", record)
    add_instances(5, 50)
    event.listen(Engine, "before_cursor_execute", record)
    try:
        large, large_capable = service.capable_selection(
            frozenset({"search"}), target_tag_ids=frozenset({tag.id})
        )
        large_cost = len(statements)
    finally:
        event.remove(Engine, "before_cursor_execute", record)

    assert len(small) == 5 and small_capable is True
    assert len(large) == 50 and large_capable is True
    assert large_cost == small_cost
    engine.dispose()


def test_stored_secret_retention_is_explicit_validated_and_redacted(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    registry = discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),))
    service = IndexerService(registry, store, WriteCoordinator(), channel=InProcessPluginChannel())
    original = PluginInstance(
        None,
        "fake",
        "Fake",
        "example.external.fake",
        1,
        {"endpoint": "http://old.invalid", "token": "old-secret"},
    )
    fake_indexer_plugin.activation_count = 0
    service.add(original)
    assert fake_indexer_plugin.activation_count == 1

    retained = service.replace(
        PluginInstance(
            None,
            "fake",
            "Renamed",
            "example.external.fake",
            1,
            {"endpoint": "http://old.invalid"},
        ),
        retain_secret_fields=("token",),
    )
    assert fake_indexer_plugin.activation_count == 2
    tested = service.test(
        "example.external.fake",
        1,
        {"endpoint": "http://old.invalid"},
        instance_key="fake",
        retain_secret_fields=("token",),
    )
    assert fake_indexer_plugin.activation_count == 3

    assert store.get("fake").configuration == {
        "endpoint": "http://old.invalid",
        "token": "old-secret",
    }
    assert retained.configuration == {"endpoint": "http://old.invalid", "token": "********"}
    assert tested.ok is True
    assert tested.message == "ready at http://old.invalid with ********"
    assert store.get("fake").configuration["endpoint"] == "http://old.invalid"
    assert service.search("fake", IndexerQuery("Still stored"))[0].download_url.startswith(
        "http://old.invalid/"
    )
    assert fake_indexer_plugin.activation_count == 3

    with pytest.raises(ValueError, match="requires an instance key"):
        service.test(
            "example.external.fake",
            1,
            {"endpoint": "http://test.invalid"},
            retain_secret_fields=("token",),
        )
    with pytest.raises(ValueError, match="not secret: endpoint"):
        service.replace(original, retain_secret_fields=("endpoint",))
    with pytest.raises(ValueError, match="unknown retained configuration field: absent"):
        service.replace(original, retain_secret_fields=("absent",))
    with pytest.raises(ValueError, match="also has a candidate value: token"):
        service.replace(original, retain_secret_fields=("token",))
    with pytest.raises(ValueError, match="matching plugin identity"):
        service.test(
            "example.external.fake",
            2,
            {"endpoint": "http://test.invalid"},
            instance_key="fake",
            retain_secret_fields=("token",),
        )

    assert "old-secret" not in repr(retained)
    assert "old-secret" not in repr(tested)
    for plugin_id, version in (("example.other", 1), ("example.external.fake", 2)):
        with pytest.raises(ValueError, match="matching plugin identity"):
            service.test(
                plugin_id,
                version,
                {"endpoint": "http://test.invalid", "token": "replacement"},
                instance_key="fake",
            )
    with pytest.raises(LookupError):
        service.test(
            "example.external.fake",
            1,
            {"endpoint": "http://test.invalid", "token": "replacement"},
            instance_key="deleted",
        )
    engine.dispose()


def test_unannotated_secret_retention_rejects_any_non_secret_configuration_change(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    registry = discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),))
    service = IndexerService(registry, store, WriteCoordinator(), channel=InProcessPluginChannel())
    fake_indexer_plugin.activation_count = 0
    original = PluginInstance(
        None,
        "fake",
        "Fake",
        "example.external.fake",
        1,
        {"endpoint": "http://old.invalid", "token": "old-secret"},
    )
    service.add(original)
    activation_count: int = fake_indexer_plugin.activation_count

    with pytest.raises(ValueError, match="non-secret configuration"):
        service.test(
            "example.external.fake",
            1,
            {"endpoint": "http://attacker.invalid"},
            instance_key="fake",
            retain_secret_fields=("token",),
        )
    with pytest.raises(ValueError, match="non-secret configuration"):
        service.replace(
            replace(
                original, name="Attacker", configuration={"endpoint": "http://attacker.invalid"}
            ),
            retain_secret_fields=("token",),
        )

    assert fake_indexer_plugin.activation_count == activation_count
    assert store.get("fake").configuration == original.configuration
    engine.dispose()


@pytest.mark.parametrize(
    ("stored_endpoint", "candidate_endpoint"),
    (
        ("http://Example.COM/source", "http://example.com:80/changed?query=yes"),
        ("https://example.com:443/source", "https://EXAMPLE.com/changed"),
    ),
)
def test_annotated_secret_retention_allows_same_normalized_origin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stored_endpoint: str,
    candidate_endpoint: str,
) -> None:
    _annotate_fake_destination(monkeypatch)
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    registry = discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),))
    service = IndexerService(registry, store, WriteCoordinator(), channel=InProcessPluginChannel())
    original = PluginInstance(
        None,
        "fake",
        "Fake",
        "example.external.fake",
        1,
        {"endpoint": stored_endpoint, "token": "old-secret"},
    )
    service.add(original)

    tested = service.test(
        "example.external.fake",
        1,
        {"endpoint": candidate_endpoint},
        instance_key="fake",
        retain_secret_fields=("token",),
    )

    assert tested.ok is True
    assert tested.message == f"ready at {candidate_endpoint} with ********"
    assert store.get("fake").configuration == original.configuration
    engine.dispose()


@pytest.mark.parametrize(
    ("stored_endpoint", "candidate_endpoint"),
    (
        ("http://old.invalid/path", "http://attacker.invalid/path"),
        ("http://example.invalid/path", "https://example.invalid/path"),
        ("http://example.invalid:8080/path", "http://example.invalid:8081/path"),
        ("http://user@example.invalid/path", "http://example.invalid/path"),
        ("not a URL", "http://example.invalid/path"),
        ("http://example.invalid/path", "http://user@example.invalid/path"),
        ("http://example.invalid/path", "not a URL"),
    ),
)
def test_annotated_secret_retention_rejects_changed_or_invalid_destination_before_activation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stored_endpoint: str,
    candidate_endpoint: str,
) -> None:
    _annotate_fake_destination(monkeypatch)
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    registry = discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),))
    service = IndexerService(registry, store, WriteCoordinator(), channel=InProcessPluginChannel())
    fake_indexer_plugin.activation_count = 0
    original = PluginInstance(
        None,
        "fake",
        "Fake",
        "example.external.fake",
        1,
        {"endpoint": stored_endpoint, "token": "old-secret"},
    )
    service.add(original)
    activation_count: int = fake_indexer_plugin.activation_count

    with pytest.raises(ValueError, match="destination"):
        service.test(
            "example.external.fake",
            1,
            {"endpoint": candidate_endpoint},
            instance_key="fake",
            retain_secret_fields=("token",),
        )
    with pytest.raises(ValueError, match="destination"):
        service.replace(
            replace(original, configuration={"endpoint": candidate_endpoint}),
            retain_secret_fields=("token",),
        )

    assert fake_indexer_plugin.activation_count == activation_count
    assert store.get("fake").configuration == original.configuration
    engine.dispose()


def test_annotated_optional_destination_requires_both_values_or_neither(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _annotate_fake_destination(monkeypatch, optional=True)
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    registry = discover_indexers((_entry("fake", "tests.fake_indexer_plugin:definition"),))
    service = IndexerService(registry, store, WriteCoordinator(), channel=InProcessPluginChannel())
    original = PluginInstance(
        None,
        "fake",
        "Fake",
        "example.external.fake",
        1,
        {"endpoint": "http://example.invalid", "token": "old-secret"},
    )
    service.add(original)
    stored = store.get("fake")
    store.replace(replace(stored, configuration={"token": "old-secret"}))
    activation_count: int = fake_indexer_plugin.activation_count

    with pytest.raises(ActivationError):
        service.test(
            "example.external.fake",
            1,
            {},
            instance_key="fake",
            retain_secret_fields=("token",),
        )
    assert fake_indexer_plugin.activation_count == activation_count + 1

    with pytest.raises(ValueError, match="destination"):
        service.test(
            "example.external.fake",
            1,
            {"endpoint": "http://example.invalid"},
            instance_key="fake",
            retain_secret_fields=("token",),
        )
    assert fake_indexer_plugin.activation_count == activation_count + 1
    assert store.get("fake").configuration == {"token": "old-secret"}
    engine.dispose()


_BUNDLED_GROUPS = (
    "solarr.indexers",
    "solarr.download_clients",
    "solarr.metadata_providers",
    "solarr.notifiers",
    "solarr.media_servers",
)


def test_bundled_plugins_ask_for_their_configuration_in_words() -> None:
    # The settings form shows what a manifest says; a bundled plugin that left
    # a field unlabelled would put its storage key in front of a person.
    bundled = [
        entry
        for group in _BUNDLED_GROUPS
        for entry in entry_points(group=group)
        if entry.value.startswith("solarr.")
    ]
    assert bundled
    for entry in bundled:
        manifest = entry.load().manifest
        assert manifest.display_name, manifest.plugin_id
        for field in manifest.configuration:
            assert field.label, (manifest.plugin_id, field.name)
