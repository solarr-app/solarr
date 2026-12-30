"""A plugin's settings conversion, run in a child of its own (ADR-0082)."""

from __future__ import annotations

import errno
import json
import logging
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import replace
from importlib.metadata import EntryPoint
from pathlib import Path
from time import monotonic
from typing import Any, override

import pytest

from solarr.api.plugin_instances.routes import _instance_payload
from solarr.host import WriteCoordinator
from solarr.plugins import discovery as plugin_discovery
from solarr.plugins import registry
from solarr.plugins.channel import Factory, Generation, InProcessPluginChannel
from solarr.plugins.configuration_upgrade import _redacted
from solarr.plugins.discovery import (
    FactoryReference,
    InspectedPlugin,
    UpgradeFailed,
    importable_name,
    inspect_entry_point,
    run_upgrade,
)
from solarr.plugins.indexers import IndexerService
from solarr.plugins.managed.installer import provided
from solarr.plugins.registry import ConfigurationError, PluginRegistry
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import INDEXER_KIND, ConfigurationUpgrade
from tests import configuration_upgrade_plugin as fixture

FIXTURE = "tests.configuration_upgrade_plugin"


def upgrade(name: str, path: str | None = None) -> FactoryReference:
    return FactoryReference(FIXTURE, name, path)


def test_inspection_names_the_conversion() -> None:
    inspected = inspect_entry_point(f"{FIXTURE}:definition", "IndexerDefinition")

    assert isinstance(inspected, InspectedPlugin)
    assert inspected.manifest.plugin_id == "example.upgrade"
    assert inspected.factory == FactoryReference(FIXTURE, "_factory")
    assert inspected.upgrade == FactoryReference(FIXTURE, "rename")


def test_a_definition_without_a_conversion_has_none() -> None:
    inspected = inspect_entry_point(f"{FIXTURE}:without_upgrade", "IndexerDefinition")

    assert inspected.upgrade is None


def test_a_lambda_conversion_is_refused_at_inspection() -> None:
    with pytest.raises(subprocess.CalledProcessError) as raised:
        inspect_entry_point(f"{FIXTURE}:lambda_upgrade", "IndexerDefinition")

    assert "settings conversion must be importable" in str(raised.value.stderr)


@pytest.mark.parametrize(
    ("definition", "what"),
    [("bound_upgrade", "settings conversion"), ("bound_factory", "factory")],
)
def test_a_method_bound_to_an_object_is_refused_at_inspection(definition: str, what: str) -> None:
    with pytest.raises(subprocess.CalledProcessError) as raised:
        inspect_entry_point(f"{FIXTURE}:{definition}", "IndexerDefinition")

    assert f"plugin {what} must be importable" in str(raised.value.stderr)


def test_a_classmethod_conversion_is_named_and_runs() -> None:
    inspected = inspect_entry_point(f"{FIXTURE}:class_upgrade", "IndexerDefinition")

    assert inspected.upgrade == FactoryReference(FIXTURE, "Versions.convert")
    assert run_upgrade(inspected.upgrade, 1, {"a": "b"}) == {"by": "Versions", "a": "b"}


def test_a_bound_method_has_no_importable_name() -> None:
    with pytest.raises(TypeError, match="must be importable"):
        importable_name(fixture.Converter().convert, "settings conversion")


def test_the_converted_settings_come_back() -> None:
    converted = run_upgrade(upgrade("rename"), 1, {"url": "http://indexer", "token": "s3cret"})

    assert converted == {"address": "http://indexer", "token": "s3cret", "from": "1"}


@pytest.mark.parametrize("managed", [False, True], ids=["built-in", "managed"])
def test_a_hang_fails_within_the_deadline(tmp_path: Path, managed: bool) -> None:
    if managed:
        (tmp_path / "stalled_plugin.py").write_text(
            "import time\n\ndef convert(version, configuration):\n    time.sleep(60)\n"
        )
        reference = FactoryReference("stalled_plugin", "convert", str(tmp_path))
    else:
        # A built-in has no folder, and takes the same path.
        reference = upgrade("hang")
    started = monotonic()

    with pytest.raises(UpgradeFailed, match="did not finish within"):
        run_upgrade(reference, 1, {"url": "x"}, timeout=1.0)

    assert monotonic() - started < 3


def test_a_managed_conversion_runs_from_its_folder(tmp_path: Path) -> None:
    (tmp_path / "folder_plugin.py").write_text(
        "def convert(version, configuration):\n"
        "    return {'converted': configuration['name'].upper()}\n"
    )
    reference = FactoryReference("folder_plugin", "convert", str(tmp_path))

    assert run_upgrade(reference, 1, {"name": "abc"}) == {"converted": "ABC"}
    assert "folder_plugin" not in sys.modules


def test_an_answer_larger_than_a_pipe_arrives() -> None:
    assert run_upgrade(upgrade("large"), 1, {}) == {"blob": "x" * (512 * 1024)}


def test_settings_larger_than_a_pipe_reach_the_conversion() -> None:
    settings = {"url": "y" * (512 * 1024)}

    assert run_upgrade(upgrade("rename"), 1, settings)["address"] == settings["url"]


def test_an_answer_over_one_mebibyte_is_refused() -> None:
    with pytest.raises(UpgradeFailed, match="1 MiB"):
        run_upgrade(upgrade("oversized"), 1, {})


def test_a_value_that_is_not_text_is_refused() -> None:
    with pytest.raises(UpgradeFailed, match="text"):
        run_upgrade(upgrade("not_text"), 1, {})


def test_a_failing_conversion_says_why() -> None:
    with pytest.raises(UpgradeFailed, match="ValueError: cannot read version 0 settings"):
        run_upgrade(upgrade("refuse"), 0, {})


def test_a_missing_conversion_fails() -> None:
    with pytest.raises(UpgradeFailed):
        run_upgrade(upgrade("absent"), 1, {})


def test_output_on_stdout_leaves_the_answer_alone() -> None:
    assert run_upgrade(upgrade("noisy"), 1, {"kept": "value"}) == {"kept": "value"}


def test_no_setting_is_in_the_childs_command_line_or_environment() -> None:
    secret = "never-seen-outside-stdin"

    seen = run_upgrade(upgrade("exposure"), 1, {"token": secret, "key": "token-key"})

    assert "solarr.plugins.discovery" in seen["command"]
    for value in (secret, "token-key"):
        assert value not in seen["command"]
        assert value not in seen["environment"]


def test_the_registry_names_an_in_host_definitions_conversion() -> None:
    indexers = registry.discover_indexers(
        candidates=[
            EntryPoint(name=name, value=f"{FIXTURE}:{name}", group="solarr.indexers")
            for name in ("definition", "without_upgrade")
        ]
    )

    reference = indexers.upgrade("example.upgrade")
    assert reference == FactoryReference(FIXTURE, "rename")
    assert reference is not None
    assert run_upgrade(reference, 1, {"url": "u"}) == {"address": "u", "from": "1"}
    assert indexers.upgrade("example.plain") is None
    with pytest.raises(LookupError):
        indexers.upgrade("example.absent")


def test_a_registry_built_from_definitions_names_their_conversions() -> None:
    indexers = PluginRegistry(
        {"example.upgrade": fixture.definition, "example.plain": fixture.without_upgrade}, ()
    )

    assert indexers.upgrade("example.upgrade") == FactoryReference(FIXTURE, "rename")
    assert indexers.upgrade("example.plain") is None


def test_an_os_error_while_exchanging_is_an_upgrade_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Broken:
        def __init__(self) -> None:
            raise OSError("no selector")

    monkeypatch.setattr(plugin_discovery.selectors, "DefaultSelector", Broken)

    with pytest.raises(UpgradeFailed, match="no selector"):
        run_upgrade(upgrade("rename"), 1, {"url": "u"})


def test_a_built_in_without_a_conversion_has_none() -> None:
    indexers = registry.discover_indexers(
        candidates=[
            EntryPoint(
                name="torznab", value="solarr.builtins.torznab:definition", group="solarr.indexers"
            )
        ]
    )

    assert indexers.upgrade("org.solarr.torznab") is None


def test_the_registry_keeps_an_inspected_conversion(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = EntryPoint(name="outside", value="outside.plugin:definition", group="solarr.indexers")
    inspected = inspect_entry_point(f"{FIXTURE}:definition", "IndexerDefinition")

    def inspect(value: str, definition_name: str, *, path: str | None = None) -> Any:
        assert value == entry.value
        return inspected

    def only_outside(*, group: str) -> tuple[EntryPoint, ...]:
        return (entry,) if group == "solarr.indexers" else ()

    registry._installed_failures.cache_clear()
    monkeypatch.setattr(registry, "entry_points", only_outside)
    monkeypatch.setattr(registry, "inspect_entry_point", inspect)
    try:
        indexers = registry.discover_indexers()
    finally:
        registry._installed_failures.cache_clear()

    reference = FactoryReference(FIXTURE, "rename")
    assert indexers.upgrade("example.upgrade") == reference
    # The definition it keeps says the same.
    assert indexers._definitions["example.upgrade"].upgrade_configuration == reference


def write_site(site: Path, *definitions: str) -> None:
    """A hand-made install folder whose package provides ``definitions`` as indexers."""
    info = site / "example_upgrade-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: example-upgrade\nVersion: 1.0\n")
    (info / "entry_points.txt").write_text(
        "[solarr.indexers]\n" + "".join(f"{name} = {FIXTURE}:{name}\n" for name in definitions)
    )


def test_an_install_reports_whether_each_plugin_converts(tmp_path: Path) -> None:
    write_site(tmp_path, "definition", "without_upgrade")

    converts = {item.manifest.plugin_id: item.converts for item in provided(tmp_path)}

    assert converts == {"example.upgrade": True, "example.plain": False}


# -- converting and restoring stored settings at start ------------------------

V1 = {"url": "http://indexer.example", "token": "TOKEN-SECRET-0123456789"}
V2 = {"address": "http://indexer.example", "key": "TOKEN-SECRET-0123456789"}
UPGRADES = "solarr.plugins.configuration_upgrade.run_upgrade"


class _Starting(InProcessPluginChannel):
    """Starts saved connections on threads of their own, as the real channel does."""

    asynchronous_startup = True


def _store(tmp_path: Path) -> PluginInstanceStore:
    database = tmp_path / "library.db"
    migrate(database)
    return PluginInstanceStore(create_library_engine(database), kind=INDEXER_KIND)


def _add(
    store: PluginInstanceStore,
    key: str = "main",
    *,
    enabled: bool = True,
    version: int = 1,
    configuration: Mapping[str, str] = V1,
) -> PluginInstance:
    return store.add(
        PluginInstance(
            None, key, key.title(), fixture.SETTINGS_PLUGIN, version, configuration, enabled
        )
    )


def _registry(version: int, upgrade: ConfigurationUpgrade | None = None) -> PluginRegistry[Any]:
    definition = fixture.settings_definition(version, upgrade)
    return PluginRegistry({fixture.SETTINGS_PLUGIN: definition}, ())


def _service(
    registry: PluginRegistry[Any],
    store: PluginInstanceStore,
    channel: InProcessPluginChannel | None = None,
) -> IndexerService:
    return IndexerService(
        registry, store, WriteCoordinator(), channel=channel or InProcessPluginChannel()
    )


def _database(tmp_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(tmp_path / "library.db")


def _rows(tmp_path: Path) -> list[tuple[object, ...]]:
    with closing(_database(tmp_path)) as connection:
        return connection.execute("SELECT * FROM plugin_instances ORDER BY id").fetchall()


def _kept_rows(tmp_path: Path) -> list[tuple[object, ...]]:
    with closing(_database(tmp_path)) as connection:
        return connection.execute(
            "SELECT instance_id, plugin_id, config_schema_version, configuration_json"
            " FROM plugin_configuration_history ORDER BY id"
        ).fetchall()


def test_stored_settings_convert_enabled_and_disabled_and_only_enabled_start(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    _add(store, "on")
    _add(store, "off", enabled=False)

    service = _service(_registry(2, fixture.to_address), store)

    for key in ("on", "off"):
        stored = store.get(key)
        assert (stored.config_schema_version, dict(stored.configuration)) == (2, V2)
        assert store.kept(key, fixture.SETTINGS_PLUGIN, 1) == V1
    assert service.get("on").status == "available"
    assert service.get("off").status == "disabled"
    assert service.get("on").configuration == {**V2, "key": "********"}


def test_a_rolled_back_plugin_gets_its_kept_settings_back(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)
    _service(_registry(2, fixture.to_address), store)

    service = _service(_registry(1), store)

    stored = store.get("main")
    assert (stored.config_schema_version, dict(stored.configuration)) == (1, V1)
    assert service.get("main").status == "available"


def test_without_a_kept_copy_newer_settings_stay_unchanged_and_unavailable(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    _add(store, version=2, configuration=V2)
    before = _rows(tmp_path)

    status = _service(_registry(1), store).get("main")

    assert _rows(tmp_path) == before
    assert status.status == "unavailable"
    assert status.message.endswith("enter its settings again")
    assert set(status.configuration.values()) == {"********"}


@pytest.mark.parametrize(
    "upgrade",
    [None, fixture.refuse, fixture.incomplete],
    ids=["no function", "raising function", "invalid result"],
)
@pytest.mark.parametrize("enabled", [True, False], ids=["enabled", "disabled"])
def test_a_failed_conversion_leaves_the_row_alone(
    tmp_path: Path, upgrade: ConfigurationUpgrade | None, enabled: bool
) -> None:
    store = _store(tmp_path)
    _add(store, enabled=enabled)
    before = _rows(tmp_path)

    status = _service(_registry(2, upgrade), store).get("main")

    assert _rows(tmp_path) == before
    assert _kept_rows(tmp_path) == []
    assert status.status == "unavailable"
    assert status.message.endswith("enter its settings again")


def test_a_conversion_error_quoting_a_secret_shows_it_nowhere(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    store = _store(tmp_path)
    _add(store, "on")
    _add(store, "off", enabled=False)

    service = _service(_registry(2, fixture.leak), store)
    statuses = service.list()

    assert [status.status for status in statuses] == ["unavailable", "unavailable"]
    assert all("ValueError" in status.message for status in statuses)
    shown = json.dumps([[status.message, dict(status.configuration)] for status in statuses])
    assert V1["token"] not in shown
    assert V1["token"] not in caplog.text
    assert "enter its settings again" in caplog.text


def test_a_conversion_error_is_redacted_in_api_responses(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)
    service = _service(_registry(2, fixture.leak), store)

    payload = json.dumps(_instance_payload(service.get("main"), service.manifests))

    assert V1["token"] not in payload
    assert "enter its settings again" in payload


def test_converting_again_keeps_one_copy_of_the_old_version_the_latest(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)
    _service(_registry(2, fixture.to_address), store)
    _service(_registry(1), store)
    edited = {**V1, "url": "http://edited.example"}
    store.replace(replace(store.get("main"), configuration=edited))

    _service(_registry(2, fixture.to_address), store)

    assert store.kept("main", fixture.SETTINGS_PLUGIN, 1) == edited
    assert [row[2] for row in _kept_rows(tmp_path)].count(1) == 1


def test_removing_a_connection_removes_its_kept_copies(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)
    service = _service(_registry(2, fixture.to_address), store)

    service.remove("main")

    assert _kept_rows(tmp_path) == []
    _add(store, version=2, configuration=V2)
    assert store.kept("main", fixture.SETTINGS_PLUGIN, 1) is None


def test_switching_a_connection_to_another_plugin_removes_its_kept_copies(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    _add(store)
    _service(_registry(2, fixture.to_address), store)

    store.replace(replace(store.get("main"), plugin_id="example.other", config_schema_version=1))

    assert _kept_rows(tmp_path) == []
    assert store.kept("main", "example.other", 1) is None
    assert store.kept("main", fixture.SETTINGS_PLUGIN, 1) is None


class _Gate:
    """A settings conversion that waits until the test lets it finish."""

    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def __call__(
        self,
        upgrade: FactoryReference,
        from_version: int,
        configuration: Mapping[str, str],
        timeout: float = 15.0,
    ) -> dict[str, str]:
        self.calls += 1
        self.entered.set()
        assert self.release.wait(10)
        return run_upgrade(upgrade, from_version, configuration, timeout)


EDITED = {"address": "http://edited.example", "key": "EDITED-SECRET-0123456789"}


def _edit(service: IndexerService) -> None:
    current = service.get("main").instance
    service.replace(replace(current, config_schema_version=2, configuration=EDITED))


def _delete(service: IndexerService) -> None:
    service.remove("main")


def _delete_and_add(service: IndexerService) -> None:
    service.remove("main")
    service.add(PluginInstance(None, "main", "Main", fixture.SETTINGS_PLUGIN, 2, EDITED))


@pytest.mark.parametrize(
    ("change", "left"),
    [(_edit, EDITED), (_delete, None), (_delete_and_add, EDITED)],
    ids=["edit", "delete", "delete and add"],
)
@pytest.mark.parametrize("enabled", [True, False], ids=["enabled", "disabled"])
@pytest.mark.parametrize(
    "upgrade", [fixture.to_address, fixture.refuse], ids=["converting", "failing"]
)
def test_a_change_saved_while_converting_wins(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[IndexerService], None],
    left: dict[str, str] | None,
    enabled: bool,
    upgrade: ConfigurationUpgrade,
) -> None:
    gate = _Gate()
    monkeypatch.setattr(UPGRADES, gate)
    store = _store(tmp_path)
    _add(store, enabled=enabled)
    service = _service(_registry(2, upgrade), store, _Starting())
    try:
        assert gate.entered.wait(10)
        change(service)
    finally:
        gate.release.set()
        service.join_startup()

    if left is None:
        with pytest.raises(LookupError):
            store.get("main")
    else:
        stored = store.get("main")
        assert (stored.config_schema_version, dict(stored.configuration)) == (2, left)
        assert service.get("main").status != "unavailable"
    # An edit to version 2 keeps the version 1 settings it replaced, as a conversion would.
    kept = [(row[2], json.loads(str(row[3]))) for row in _kept_rows(tmp_path)]
    assert kept == ([(1, V1)] if change is _edit else [])


def test_settings_are_masked_while_they_are_converted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = _Gate()
    monkeypatch.setattr(UPGRADES, gate)
    store = _store(tmp_path)
    _add(store)
    service = _service(_registry(2, fixture.to_address), store, _Starting())
    try:
        assert gate.entered.wait(10)
        status = service.get("main")
    finally:
        gate.release.set()
        service.join_startup()

    # Version 2 calls the secret ``key``, so it can no longer say ``token`` is one.
    assert status.configuration == {"url": "********", "token": "********"}
    assert V1["token"] not in status.message
    assert service.get("main").status == "available"


class _FailingOnce(_Starting):
    """A worker that fails to start the first time only."""

    def __init__(self) -> None:
        super().__init__()
        self.activations = 0

    @override
    def activate(
        self, generation: Generation, factory: Factory, configuration: Mapping[str, str], kind: str
    ) -> None:
        self.activations += 1
        if self.activations == 1:
            raise RuntimeError("worker crashed")
        super().activate(generation, factory, configuration, kind)


def test_a_retried_first_activation_converts_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = _Gate()
    gate.release.set()
    monkeypatch.setattr(UPGRADES, gate)
    store = _store(tmp_path)
    _add(store)
    channel = _FailingOnce()

    service = _service(_registry(2, fixture.to_address), store, channel)
    service.join_startup()

    assert (gate.calls, channel.activations) == (1, 2)
    assert service.get("main").status == "available"


def test_settings_changed_elsewhere_while_converting_say_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = _Gate()
    monkeypatch.setattr(UPGRADES, gate)
    store = _store(tmp_path)
    _add(store)
    service = _service(_registry(2, fixture.to_address), store, _Starting())
    try:
        assert gate.entered.wait(10)
        # Another process writes the row; this one's own edits are not involved.
        store.replace(replace(store.get("main"), configuration={**V1, "url": "http://other"}))
    finally:
        gate.release.set()
        service.join_startup()

    status = service.get("main")
    assert status.status == "unavailable"
    assert status.message.endswith("restart Solarr or enter its settings again")


def test_a_restore_keeps_no_copy_of_the_newer_settings(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)
    _service(_registry(2, fixture.to_address), store)  # update 1 -> 2
    _service(_registry(1), store)  # roll back
    edited = {**V1, "url": "http://edited.example"}
    store.replace(replace(store.get("main"), configuration=edited))
    _service(_registry(3, fixture.to_address), store)  # update 1 -> 3

    status = _service(_registry(2), store).get("main")  # roll back to 2

    # No version 2 copy is left from the first rollback to bring stale settings back.
    stored = store.get("main")
    assert (stored.config_schema_version, dict(stored.configuration)) == (
        3,
        {"address": "http://edited.example", "key": V1["token"]},
    )
    assert store.kept("main", fixture.SETTINGS_PLUGIN, 2) is None
    assert status.status == "unavailable"
    assert status.message.endswith("enter its settings again")


def test_a_restore_drops_copies_newer_than_the_restored_settings(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)
    _service(_registry(2, fixture.to_address), store)

    _service(_registry(1), store)

    assert [row[2] for row in _kept_rows(tmp_path)] == [1]


def test_enabling_a_connection_whose_conversion_failed_is_refused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store, enabled=False)
    channel = _Recording()
    service = _service(_registry(2, fixture.refuse), store, channel)
    before = service.get("main")

    with pytest.raises(ConfigurationError):
        service.replace(replace(before.instance, enabled=True))
    with pytest.raises(ValueError):
        service.replace(
            replace(before.instance, enabled=True, config_schema_version=2),
            retain_secret_fields=("key",),
        )

    assert channel.configurations == []
    after = service.get("main")
    assert (after.status, after.message) == ("unavailable", before.message)
    assert after.message.endswith("enter its settings again")
    assert dict(store.get("main").configuration) == V1


class _Recording(InProcessPluginChannel):
    """Remembers every settings mapping a worker was started with."""

    def __init__(self) -> None:
        super().__init__()
        self.configurations: list[dict[str, str]] = []

    @override
    def activate(
        self, generation: Generation, factory: Factory, configuration: Mapping[str, str], kind: str
    ) -> None:
        self.configurations.append(dict(configuration))
        super().activate(generation, factory, configuration, kind)


# -- review fixes: copies kept by saves, unreadable copies, failures that are not refusals --


def test_a_save_that_moves_to_another_version_keeps_the_latest_settings(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)  # version 1: V1
    _service(_registry(2, fixture.to_address), store)  # update 1 -> 2
    _service(_registry(1), store)  # roll back: V1 again
    edited = {**V1, "url": "http://edited.example"}
    store.replace(replace(store.get("main"), configuration=edited))
    _service(_registry(2, fixture.refuse), store)  # an update whose conversion fails
    assert store.get("main").config_schema_version == 1
    entered = {"address": "http://entered.example", "key": "ENTERED-SECRET-0123456789"}
    # The person enters version 2 settings by hand.
    store.replace(replace(store.get("main"), config_schema_version=2, configuration=entered))

    _service(_registry(1), store)  # roll back again

    stored = store.get("main")
    assert (stored.config_schema_version, dict(stored.configuration)) == (1, edited)


def test_a_save_that_lowers_the_version_drops_newer_copies(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _add(store)
    _service(_registry(2, fixture.to_address), store)  # update 1 -> 2
    store.replace(replace(store.get("main"), config_schema_version=3, configuration=V2))
    assert store.kept("main", fixture.SETTINGS_PLUGIN, 2) == V2

    store.replace(replace(store.get("main"), config_schema_version=1, configuration=V1))

    # A version 2 or 3 copy predates this save and would bring stale settings back.
    assert [row[2] for row in _kept_rows(tmp_path)] == [1]


def test_short_values_are_left_in_a_conversion_message_and_long_ones_removed() -> None:
    settings = {"timeout": "5", "flag": "true", "token": V1["token"]}

    text = _redacted(f"within 15 s, flag true, token {V1['token']}", settings)

    assert text == "within 15 s, flag true, token ********"


def _malformed_copy(tmp_path: Path, stored: str) -> None:
    with closing(_database(tmp_path)) as connection, connection:
        connection.execute(
            "UPDATE plugin_configuration_history SET configuration_json = ?", (stored,)
        )


@pytest.mark.parametrize(
    "stored", ["[]", '{"url": 1}', "not json"], ids=["not a mapping", "not text", "not JSON"]
)
@pytest.mark.parametrize("channel", [InProcessPluginChannel, _Starting], ids=["sync", "async"])
def test_an_unreadable_kept_copy_leaves_the_connection_unavailable(
    tmp_path: Path, stored: str, channel: type[InProcessPluginChannel]
) -> None:
    store = _store(tmp_path)
    _add(store)
    _service(_registry(2, fixture.to_address), store)
    _malformed_copy(tmp_path, stored)
    before = _rows(tmp_path)

    service = _service(_registry(1), store, channel())
    service.join_startup()

    status = service.get("main")
    assert _rows(tmp_path) == before
    assert status.status == "unavailable"
    assert status.message.endswith("enter its settings again")


@pytest.mark.parametrize("channel", [InProcessPluginChannel, _Starting], ids=["sync", "async"])
def test_a_conversion_that_cannot_open_a_pipe_leaves_the_connection_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, channel: type[InProcessPluginChannel]
) -> None:
    def no_pipe() -> tuple[int, int]:
        raise OSError(errno.EMFILE, "Too many open files")

    store = _store(tmp_path)
    _add(store)
    before = _rows(tmp_path)
    monkeypatch.setattr(plugin_discovery.os, "pipe", no_pipe)

    service = _service(_registry(2, fixture.to_address), store, channel())
    service.join_startup()

    status = service.get("main")
    assert _rows(tmp_path) == before
    assert status.status == "unavailable"
    assert status.message.endswith("enter its settings again")
    assert V1["token"] not in status.message


@pytest.mark.parametrize("channel", [InProcessPluginChannel, _Starting], ids=["sync", "async"])
def test_an_unexpected_failure_while_converting_does_not_stop_the_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, channel: type[InProcessPluginChannel]
) -> None:
    def broken(*_arguments: object, **_options: object) -> dict[str, str]:
        raise RuntimeError(f"broke on {V1['token']}")

    store = _store(tmp_path)
    _add(store)
    before = _rows(tmp_path)
    monkeypatch.setattr(UPGRADES, broken)

    service = _service(_registry(2, fixture.to_address), store, channel())
    service.join_startup()

    status = service.get("main")
    assert _rows(tmp_path) == before
    assert status.status == "unavailable"
    assert status.message.endswith("enter its settings again")
    assert V1["token"] not in status.message
