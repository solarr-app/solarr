"""Plugins loaded from their own folders (ADR-0082)."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import cast

import pytest

from solarr.plugins.channel import (
    ChannelLimits,
    Generation,
    PluginUnavailable,
    ProcessPluginChannel,
)
from solarr.plugins.discovery import FactoryReference
from solarr.plugins.registry import HostPlugins, discover_notifiers
from solarr_plugin_api import ProbeResult
from tests.managed_plugin_sources import write_plugin

SHARED_DEPENDENCY_BODY = """\
import shared_dep


def probe_message():
    return shared_dep.VERSION
"""


def install(root: Path, *, name: str, plugin_id: str, body: str | None = None) -> Path:
    """Build a plugin and install it into a folder of its own, as ``site``."""

    project = write_plugin(root / "sources", name=name, plugin_id=plugin_id, body=body)
    site = root / name / "site"
    subprocess.run(
        ["uv", "pip", "install", "--quiet", "--offline", "--no-deps"]
        + ["--python", sys.executable, "--target", str(site), str(project)],
        check=True,
    )
    return site


def probe_messages(plugins: HostPlugins) -> dict[str, str]:
    """What each managed notifier's probe says, by plugin ID."""

    messages: dict[str, str] = {}
    try:
        for manifest in plugins.notifiers.manifests:
            factory = plugins.notifiers.factory(manifest.plugin_id, 1)
            if not isinstance(factory, FactoryReference) or factory.path is None:
                continue
            generation = Generation(manifest.plugin_id)
            plugins.channel.activate(generation, factory, {}, "notifier")
            answer = cast(ProbeResult, plugins.channel.call(generation, "probe"))
            messages[manifest.plugin_id] = answer.message
    finally:
        plugins.channel.shutdown()
    return messages


def test_two_folders_use_different_versions_of_one_dependency(tmp_path: Path) -> None:
    one = install(tmp_path, name="one", plugin_id="one", body=SHARED_DEPENDENCY_BODY)
    two = install(tmp_path, name="two", plugin_id="two", body=SHARED_DEPENDENCY_BODY)
    (one / "shared_dep.py").write_text('VERSION = "1"\n')
    (two / "shared_dep.py").write_text('VERSION = "2"\n')

    assert probe_messages(HostPlugins.installed([one, two])) == {"one": "1", "two": "2"}


def test_managed_module_is_never_imported_in_the_host(tmp_path: Path) -> None:
    folder = install(tmp_path, name="solarr-managed-probe", plugin_id="org.example.probe")
    path = list(sys.path)

    plugins = HostPlugins.installed([folder])
    factory = plugins.notifiers.factory("org.example.probe", 1)

    assert "solarr_managed_probe" not in sys.modules
    assert sys.path == path
    with pytest.raises(RuntimeError, match="own process"):
        factory({})
    assert "solarr_managed_probe" not in sys.modules


def test_worker_restart_keeps_its_folder(tmp_path: Path) -> None:
    folder = install(tmp_path, name="one", plugin_id="one", body=SHARED_DEPENDENCY_BODY)
    (folder / "shared_dep.py").write_text('VERSION = "1"\n')
    factory = discover_notifiers(folders=[folder]).factory("one", 1)
    channel = ProcessPluginChannel(ChannelLimits(backoff=0.01))
    generation = Generation("one")
    try:
        channel.activate(generation, factory, {}, "notifier")
        before = channel.call(generation, "probe")
        (killed,) = channel.worker_process_ids
        os.kill(killed, signal.SIGKILL)

        after = None
        deadline = time.monotonic() + 15
        while after is None and time.monotonic() < deadline:
            try:
                after = channel.call(generation, "probe")
            except PluginUnavailable:
                time.sleep(0.02)

        assert after == before == ProbeResult(True, "1")
        assert channel.worker_process_ids != (killed,)
    finally:
        channel.shutdown()


def test_builtin_wins_over_managed(tmp_path: Path) -> None:
    folder = install(tmp_path, name="webhook-copy", plugin_id="org.solarr.webhook")

    notifiers = discover_notifiers(folders=[folder])

    assert notifiers.manifest("org.solarr.webhook").display_name == "Webhook"
    ignored = [item for item in notifiers.diagnostics if item.source == "webhook-copy"]
    assert [item.status for item in ignored] == ["shadowed"]
    assert ignored[0].message == (
        "managed package webhook-copy ignored: Solarr already provides org.solarr.webhook"
    )


def test_managed_wins_over_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    environment = install(tmp_path, name="in-environment", plugin_id="org.example.both")
    managed = install(tmp_path, name="managed", plugin_id="org.example.both")
    monkeypatch.syspath_prepend(str(environment))
    monkeypatch.setenv("PYTHONPATH", str(environment), prepend=os.pathsep)

    notifiers = discover_notifiers(folders=[managed])

    assert notifiers.manifest("org.example.both").display_name == "managed"
    statuses = {
        item.source: item.status
        for item in notifiers.diagnostics
        if item.plugin_id == "org.example.both"
    }
    assert statuses == {"in-environment": "shadowed", "managed": "available"}


def test_two_managed_copies_are_both_quarantined(tmp_path: Path) -> None:
    folders = [
        install(tmp_path, name=name, plugin_id="org.example.twice") for name in ("first", "second")
    ]

    notifiers = discover_notifiers(folders=folders)

    statuses = {
        item.source: item.status
        for item in notifiers.diagnostics
        if item.plugin_id == "org.example.twice"
    }
    assert statuses == {"first": "duplicate", "second": "duplicate"}
    with pytest.raises(LookupError):
        notifiers.manifest("org.example.twice")


def test_an_unreadable_folder_is_reported_without_stopping_discovery(tmp_path: Path) -> None:
    damaged = tmp_path / "damaged"
    (damaged / "broken-1.0.0.dist-info").mkdir(parents=True)
    (damaged / "broken-1.0.0.dist-info" / "entry_points.txt").write_bytes(b"\xff\xfe")
    working = install(tmp_path, name="working", plugin_id="org.example.working")

    notifiers = discover_notifiers(folders=[damaged, tmp_path / "missing", working])

    assert notifiers.manifest("org.example.working").display_name == "working"
    assert [item.source for item in notifiers.diagnostics if item.status == "broken"] == [
        str(damaged)
    ]


def test_broken_managed_plugins_with_one_entry_point_name_are_each_reported(
    tmp_path: Path,
) -> None:
    folders = []
    for name in ("first", "second"):
        folder = install(
            tmp_path, name=name, plugin_id=f"org.example.{name}", body='raise RuntimeError("no")\n'
        )
        (entries,) = folder.glob("*.dist-info/entry_points.txt")
        entries.write_text(entries.read_text().replace(f"{name} = ", "shared = "))
        folders.append(folder)

    notifiers = discover_notifiers(folders=folders)

    broken = [item.source for item in notifiers.diagnostics if item.status == "broken"]
    assert broken == ["first", "second"]
