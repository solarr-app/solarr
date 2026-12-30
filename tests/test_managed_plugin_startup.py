"""Starting the host with managed plugins: pruning, problems and unavailable connections."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from collections.abc import Iterator
from dataclasses import replace
from functools import partial
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.managed import installer, sources
from solarr.plugins.managed.records import (
    LIST_NAME,
    LOCK_NAME,
    Install,
    ManagedPlugin,
    read_list,
    site,
    write_list,
)
from solarr.plugins.managed.startup import PreparedFolders, prepare
from solarr.plugins.notifications import NotifierService
from solarr.plugins.registry import discover_notifiers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import NOTIFIER_KIND
from tests.conftest import run_cli
from tests.managed_plugin_sources import (
    OTHER_PYTHON,
    THIS_PYTHON,
    dependency_wheel,
    git_repository,
    install_by_hand,
    lock_text,
    offline_environment,
    retag,
    write_plugin,
)

KEY = "api-secret"
HEADERS = {"X-Api-Key": KEY}
SECRET = "kept-secret-value-123"


def record(name: str, version: str = "1.0.0", digest: str = "0123456789abcdef") -> Install:
    return Install(
        source=f"/sources/{name}",
        ref=None,
        version=version,
        identity="sha256:" + "0" * 64,
        folder=f"{name}/{version}-{digest}",
        python="cp312",
        platform="linux-x86_64",
        compiled=False,
        lock="",
    )


def built(root: Path, sources: Path, *, name: str, plugin_id: str) -> Install:
    """A real install of a throwaway notifier, at the folder its record names."""

    install = record(name)
    project = write_plugin(sources, name=name, plugin_id=plugin_id)
    subprocess.run(
        ["uv", "pip", "install", "--quiet", "--offline", "--no-deps"]
        + ["--python", sys.executable, "--target", str(site(root, install)), str(project)],
        check=True,
    )
    return install


def tree(root: Path) -> dict[str, bytes | None]:
    """Every path under `root`, with the contents of each file."""

    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
        if path.name != LOCK_NAME  # taking the lock may create it
    }


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "plugins"
    folder.mkdir()
    return folder


@pytest.fixture
def leftovers(root: Path) -> Iterator[tuple[Path, ...]]:
    """A listed plugin with current and previous installs, beside what no list names."""

    current, previous = record("kept", "2.0.0"), record("kept", "1.0.0")
    for install in (current, previous):
        site(root, install).mkdir(parents=True)
    write_list(root, {"kept": ManagedPlugin("kept", current, previous)})
    stale = root / "kept" / "0.9.0-fedcba9876543210"
    removed = root / "gone" / "1.0.0-0123456789abcdef"
    staging = root / ".staging-a1b2c3"
    for folder in (stale / "site", removed / "site", staging / "source"):
        folder.mkdir(parents=True)
    for folder in (stale, removed):
        (folder / "install.json").write_text("{}\n")  # every published install has one
    yield stale, removed, staging


def poll_health(client: TestClient) -> dict[str, Any]:
    assert client.post("/api/v1/diagnostics/health", headers=HEADERS).status_code == 202
    deadline = monotonic() + 20
    while True:
        report: dict[str, Any] = client.get("/api/v1/diagnostics/health", headers=HEADERS).json()
        if report["running"] is False or monotonic() > deadline:
            return {check["id"]: check for check in report["checks"]}
        sleep(0.05)


def test_a_listed_plugin_is_available_in_the_host(tmp_path: Path, root: Path) -> None:
    install = built(root, tmp_path / "sources", name="listed", plugin_id="test.listed")
    write_list(root, {"listed": ManagedPlugin("listed", install)})
    with TestClient(create_app(tmp_path / "library.db", KEY, plugins_dir=root)) as client:
        listed = client.get("/api/v1/plugins", headers=HEADERS, params={"kind": "notifier"})
        checks = poll_health(client)

    assert listed.status_code == 200
    assert {"test.listed", "org.solarr.webhook"} <= {item["plugin_id"] for item in listed.json()}
    assert checks["host:plugins"]["status"] == "ok"


def test_unlisted_folders_and_staging_leftovers_are_removed(
    root: Path, leftovers: tuple[Path, ...]
) -> None:
    unrelated = root / "notes" / "src"
    unrelated.mkdir(parents=True)

    prepared = prepare(root, environment={})

    assert prepared.folders == (site(root, record("kept", "2.0.0")),)
    assert prepared.problems == ()
    assert not any(folder.exists() for folder in leftovers)
    assert not (root / "gone").exists()
    assert site(root, record("kept", "1.0.0")).is_dir()
    assert unrelated.is_dir()  # not an install folder, so not Solarr's to remove


def test_a_folder_without_an_install_record_is_never_removed(
    root: Path, leftovers: tuple[Path, ...]
) -> None:
    # Shaped like an install, as a folder that is not Solarr's could be by chance.
    foreign = root / "photos" / "2024-0123456789abcdef"
    (foreign / "site").mkdir(parents=True)
    (foreign / "holiday.jpg").write_bytes(b"jpeg")

    prepare(root, environment={})

    assert (foreign / "holiday.jpg").read_bytes() == b"jpeg"
    assert not any(folder.exists() for folder in leftovers)


def test_nothing_is_removed_while_another_process_holds_the_lock(
    root: Path, leftovers: tuple[Path, ...]
) -> None:
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import sys; from pathlib import Path\n"
                "from solarr.plugins.managed.records import locked\n"
                "with locked(Path(sys.argv[1])):\n    print('held', flush=True); sys.stdin.read()"
            ),
            str(root),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline() == "held\n"
        before = tree(root)

        prepared = prepare(root, environment={})

        assert tree(root) == before
    finally:
        holder.communicate("")
    assert prepared.folders == (site(root, record("kept", "2.0.0")),)
    assert prepared.problems == ()
    assert all(folder.exists() for folder in leftovers)


def test_a_damaged_list_starts_the_host_with_managed_plugins_off(
    tmp_path: Path, root: Path, leftovers: tuple[Path, ...]
) -> None:
    (root / LIST_NAME).write_text("{not json")
    before = tree(root)
    with TestClient(create_app(tmp_path / "library.db", KEY, plugins_dir=root)) as client:
        listed = client.get("/api/v1/plugins", headers=HEADERS, params={"kind": "notifier"})
        checks = poll_health(client)

    assert "org.solarr.webhook" in {item["plugin_id"] for item in listed.json()}
    plugins = checks["host:plugins"]
    assert (plugins["status"], plugins["guidance"]) == ("warning", "host-plugins")
    assert str(root / LIST_NAME) in plugins["message"]
    assert "managed plugins are off" in plugins["message"]
    assert tree(root) == before


def test_a_failure_to_prepare_starts_the_host_without_managed_plugins(
    tmp_path: Path, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_root: Path | None, *, environment: object) -> None:
        raise RuntimeError("unexpected")

    monkeypatch.setattr("solarr.api.services.prepare_managed_plugins", fail)
    with TestClient(create_app(tmp_path / "library.db", KEY, plugins_dir=root)) as client:
        listed = client.get("/api/v1/plugins", headers=HEADERS, params={"kind": "notifier"})
        checks = poll_health(client)

    assert "org.solarr.webhook" in {item["plugin_id"] for item in listed.json()}
    assert checks["host:plugins"]["status"] == "warning"
    assert "managed plugins could not be prepared" in checks["host:plugins"]["message"]


def test_a_missing_folder_is_a_problem_that_names_the_commands(root: Path) -> None:
    write_list(root, {"lost": ManagedPlugin("lost", record("lost"))})

    prepared = prepare(root, environment={})

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert (problem.source, problem.status) == ("lost", "broken")
    assert str(site(root, record("lost"))) in problem.message
    assert "`solarr plugin update lost` to rebuild it" in problem.message


def test_without_a_plugin_folder_nothing_is_prepared() -> None:
    prepared = prepare(None, environment={})

    assert (prepared.folders, prepared.problems) == ((), ())


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes to any folder")
@pytest.mark.parametrize("lock", ["absent", "present"])
def test_an_unwritable_plugin_folder_is_a_problem_not_a_failed_start(
    root: Path, leftovers: tuple[Path, ...], lock: str
) -> None:
    if lock == "absent":
        (root / LOCK_NAME).unlink(missing_ok=True)
    else:
        (root / LOCK_NAME).touch()
    root.chmod(0o500)
    try:
        prepared = prepare(root, environment={})
    finally:
        root.chmod(0o700)

    assert prepared.folders == (site(root, record("kept", "2.0.0")),)
    [problem] = prepared.problems
    assert problem.source == str(root)
    assert f"give uid {os.getuid()}" in problem.message
    assert "unused plugin folders are not removed" in problem.message
    assert all(folder.exists() for folder in leftovers)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any folder")
def test_an_unreadable_plugin_folder_is_one_problem(root: Path) -> None:
    write_list(root, {"kept": ManagedPlugin("kept", record("kept"))})
    root.chmod(0)
    try:
        prepared = prepare(root, environment={})
    finally:
        root.chmod(0o700)

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == str(root)
    assert f"give uid {os.getuid()}" in problem.message
    assert "managed plugins are off" in problem.message


def test_a_plugin_folder_that_is_a_file_is_stated_plainly(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    root.write_text("not a folder")

    prepared = prepare(root, environment={})

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == str(root)
    assert "is not a folder" in problem.message
    assert "uid" not in problem.message
    assert root.read_text() == "not a folder"


def test_the_host_ignores_the_environment_and_uses_the_folder_it_is_given(
    tmp_path: Path, root: Path, leftovers: tuple[Path, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOLARR_PLUGINS_DIR", str(root))

    with TestClient(create_app(tmp_path / "library.db", KEY)) as client:
        assert client.get("/api/v1/health", headers=HEADERS).status_code == 200

    assert all(folder.exists() for folder in leftovers)


def store_connections(database: Path, plugin_id: str, version: int = 1) -> None:
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=NOTIFIER_KIND)
    for key in ("on", "off"):
        store.add(
            PluginInstance(
                None,
                key,
                key.title(),
                plugin_id,
                version,
                {"token": SECRET, "port": "8080"},
                enabled=key == "on",
            )
        )
    engine.dispose()


def test_a_removed_plugins_connections_are_listed_as_unavailable_and_masked(
    tmp_path: Path, root: Path
) -> None:
    database = tmp_path / "library.db"
    store_connections(database, "test.removed")
    write_list(root, {})
    with TestClient(create_app(database, KEY, plugins_dir=root)) as client:
        listed = client.get("/api/v1/notifiers", headers=HEADERS)

    assert listed.status_code == 200, listed.text
    statuses = {item["key"]: item for item in listed.json()}
    assert set(statuses) == {"on", "off"}
    for item in statuses.values():
        assert item["status"] == "unavailable"
        assert item["configuration"] == {"token": "********", "port": "********"}
    assert SECRET not in listed.text


def test_settings_of_another_version_are_masked_and_treated_as_secret(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    store_connections(database, "org.solarr.webhook", version=99)
    engine = create_library_engine(database)
    service = NotifierService(
        discover_notifiers(),
        PluginInstanceStore(engine, kind=NOTIFIER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    try:
        statuses = {item.instance.key: item for item in service.list()}

        assert {key: item.status for key, item in statuses.items()} == {
            "on": "unavailable",
            "off": "unavailable",
        }
        assert all(
            item.configuration == {"token": "********", "port": "********"}
            for item in statuses.values()
        )
        assert "version" in statuses["off"].message
        assert SECRET in service.secret_values()
    finally:
        service.shutdown()
        engine.dispose()


def test_a_disabled_connection_of_a_present_plugin_still_lists_as_disabled(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=NOTIFIER_KIND)
    service = NotifierService(
        discover_notifiers(), store, WriteCoordinator(), channel=InProcessPluginChannel()
    )
    configuration = {"url": "http://127.0.0.1:1/hook", "surface": "sonarr", "secret": SECRET}
    instance = PluginInstance(None, "web", "Web", "org.solarr.webhook", 1, configuration)
    try:
        service.add(replace(instance, enabled=False))

        status = service.get("web")
        assert status.status == "disabled"
        assert status.configuration == {**configuration, "secret": "********"}
    finally:
        service.shutdown()
        engine.dispose()


def wait_for_version(database: Path, key: str, version: int) -> PluginInstance:
    """``key``'s stored connection once its settings are ``version``, converted at start."""

    engine = create_library_engine(database)
    try:
        store = PluginInstanceStore(engine, kind=NOTIFIER_KIND)
        deadline = monotonic() + 20
        while (instance := store.get(key)).config_schema_version != version:
            assert monotonic() < deadline, (
                f"settings stayed version {instance.config_schema_version}"
            )
            sleep(0.05)
        return instance
    finally:
        engine.dispose()


def test_a_rollback_brings_back_the_settings_from_before_the_update(
    tmp_path: Path, root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    environment = {**offline_environment(tmp_path, wheels), "SOLARR_PLUGINS_DIR": str(root)}
    fields = '(ConfigField("token", secret=True), ConfigField("room"))'
    project = write_plugin(
        tmp_path / "sources", name="kept-plugin", plugin_id="test.kept", fields=fields
    )
    assert run_cli("plugin", "add", str(project), "--yes", environment=environment).returncode == 0
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    saved = {"token": SECRET, "room": "first-room-value"}
    PluginInstanceStore(engine, kind=NOTIFIER_KIND).add(
        PluginInstance(None, "main", "Main", "test.kept", 1, saved)
    )
    engine.dispose()
    shutil.rmtree(project / "src")
    write_plugin(
        project.parent,
        name="kept-plugin",
        version="2.0.0",
        plugin_id="test.kept",
        settings_version=2,
        fields=fields,
        converts=True,
    )
    updated = run_cli("plugin", "update", "kept-plugin", "--yes", environment=environment)
    assert updated.returncode == 0, updated.stderr

    with TestClient(create_app(database, KEY, plugins_dir=root)) as client:
        wait_for_version(database, "main", 2)
        edited = client.put(
            "/api/v1/notifiers/main",
            headers=HEADERS,
            json={
                "key": "main",
                "name": "Main",
                "plugin_id": "test.kept",
                "config_schema_version": 2,
                "configuration": {"token": "edited-secret-value", "room": "edited-room-value"},
            },
        )
        assert edited.status_code == 200, edited.text
    rolled_back = run_cli("plugin", "rollback", "kept-plugin", environment=environment)
    assert rolled_back.returncode == 0, rolled_back.stderr
    assert "changes made to its connections since the update are lost" in rolled_back.stderr
    caplog.clear()

    with TestClient(create_app(database, KEY, plugins_dir=root)):
        restored = wait_for_version(database, "main", 1)

    assert restored.configuration == saved
    assert "'Main': restored its version 1 settings" in caplog.text
    assert "changes made to it since then are lost" in caplog.text
    for value in (SECRET, "first-room-value", "edited-secret-value", "edited-room-value"):
        assert value not in caplog.text


# Rebuilding for a new version of Solarr. Each install below is made as `plugin add`
# would have made it under another Python, so this one plays the upgraded Solarr.


@pytest.fixture
def wheels(tmp_path: Path) -> Path:
    folder = tmp_path / "wheels"
    folder.mkdir()
    return folder


@pytest.fixture
def environment(tmp_path: Path, wheels: Path) -> dict[str, str]:
    return offline_environment(tmp_path, wheels)


def add(project: Path | str, root: Path, environment: dict[str, str]) -> ManagedPlugin:
    """`plugin add` on this Python; the listed plugin."""

    result = run_cli(
        "plugin",
        "add",
        str(project),
        "--yes",
        environment={**environment, "SOLARR_PLUGINS_DIR": str(root)},
    )
    assert result.returncode == 0, result.stderr
    [plugin] = read_list(root).values()
    return plugin


def mark_compiled(install_folder: Path, python: str) -> None:
    """Tag the plugin's own installed package, and only it, as compiled for ``python``."""

    platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
    plugin = install_folder.parent.name.replace("-", "_")
    for wheel in (install_folder / "site").glob(f"{plugin}-*.dist-info/WHEEL"):
        text = wheel.read_text()
        wheel.write_text(re.sub(r"Tag: .*", f"Tag: {python}-{python}-{platform}", text))


def test_a_pure_install_for_another_python_is_used_as_it_is(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path / "sources", name="pure", plugin_id="test.pure")
    install = install_by_hand(root, project, environment, python=OTHER_PYTHON)
    write_list(root, {"pure": ManagedPlugin("pure", install)})
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared == PreparedFolders((site(root, install),), ())
    assert tree(root) == before


def test_a_pure_install_is_rebuilt_when_the_new_python_needs_another_dependency(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    dependency_wheel(wheels, "extra-dep", "1.0")
    here = f"{sys.version_info.major}.{sys.version_info.minor}"
    project = write_plugin(
        tmp_path / "sources",
        name="marked",
        plugin_id="test.marked",
        requires=[f"extra-dep; python_version >= '{here}'"],
    )
    # Installed where the marker left the dependency out.
    old = install_by_hand(root, project, environment, python=OTHER_PYTHON)
    write_list(root, {"marked": ManagedPlugin("marked", old)})

    prepared = prepare(root, environment=environment)

    new = read_list(root)["marked"].current
    assert prepared == PreparedFolders((site(root, new),), ())
    assert (new.python, new.identity, new.version) == (THIS_PYTHON, old.identity, "1.0.0")
    assert new.folder != old.folder
    assert (root / old.folder).is_dir()
    assert "extra-dep==1.0" in new.lock
    assert (site(root, new) / "extra_dep.py").is_file()


def test_a_compiled_install_is_rebuilt_beside_the_old_folder_from_its_kept_wheel(
    tmp_path: Path,
    root: Path,
    wheels: Path,
    environment: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="solarr.plugins.managed")
    old_wheel = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True, python=OTHER_PYTHON)
    dependency_wheel(wheels, "fast-dep", "1.0", compiled=True)
    dependency_wheel(wheels, "fast-dep", "1.1", compiled=True)  # newer, but the lock says 1.0
    project = write_plugin(
        tmp_path / "sources", name="fast", plugin_id="test.fast", requires=["fast-dep"]
    )
    recorded = lock_text(old_wheel)
    old = install_by_hand(
        root, project, environment, python=OTHER_PYTHON, dependencies=[old_wheel], lock=recorded
    )
    write_list(root, {"fast": ManagedPlugin("fast", old)})
    shutil.rmtree(project)  # the wheel kept in the old folder is enough

    prepared = prepare(root, environment=environment)

    plugin = read_list(root)["fast"]
    new = plugin.current
    assert prepared == PreparedFolders((site(root, new),), ())
    assert plugin.previous is None
    assert (new.python, new.compiled, new.identity) == (THIS_PYTHON, True, old.identity)
    assert (root / old.folder).is_dir()  # still there for the Python it was built for
    assert "fast-dep==1.0" in new.lock
    [recorded_hash] = re.findall(r"--hash=\S+", recorded)
    assert recorded_hash in new.lock
    assert "fast-dep 1.0 gets a new file for this Python" in caplog.text
    assert (site(root, new) / "fast_dep.py").read_text().startswith("VERSION = '1.0'")


@pytest.mark.parametrize("source", ["present", "gone"])
def test_a_plugin_wheel_built_for_another_python_needs_the_plugins_source(
    tmp_path: Path, root: Path, environment: dict[str, str], source: str
) -> None:
    project = write_plugin(tmp_path / "sources", name="native", plugin_id="test.native")
    old = install_by_hand(root, project, environment, python=OTHER_PYTHON)
    [kept] = (root / old.folder / "wheel").glob("*.whl")
    retag(kept, OTHER_PYTHON)
    mark_compiled(root / old.folder, OTHER_PYTHON)
    write_list(root, {"native": ManagedPlugin("native", old)})
    if source == "gone":
        shutil.rmtree(project)

    prepared = prepare(root, environment=environment)

    if source == "present":
        new = read_list(root)["native"].current
        assert prepared == PreparedFolders((site(root, new),), ())
        assert new.python == THIS_PYTHON
        [wheel] = (root / new.folder / "wheel").glob("*.whl")
        assert wheel.name.endswith("-py3-none-any.whl")
    else:
        assert prepared.folders == ()
        [problem] = prepared.problems
        assert (problem.source, problem.status) == ("native", "broken")
        assert "its source is needed" in problem.message
        assert str(project) in problem.message
        assert read_list(root)["native"].current == old


def test_a_missing_folder_is_rebuilt_from_the_recorded_commit(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path / "sources", name="tracked", plugin_id="test.tracked")
    environment |= git_repository(project, ["v1.0.0"])
    plugin = add("https://plugins.test/tracked", root, environment)
    shutil.rmtree(root / plugin.current.folder)
    shutil.rmtree(project / "src")
    write_plugin(project.parent, name="tracked", version="2.0.0", plugin_id="test.tracked")
    git_repository(project, ["v2.0.0"])  # a newer release, which a rebuild leaves alone

    prepared = prepare(root, environment=environment)

    assert read_list(root)["tracked"] == plugin
    assert prepared == PreparedFolders((site(root, plugin.current),), ())
    assert (site(root, plugin.current) / "tracked-1.0.0.dist-info").is_dir()


def test_a_local_source_whose_contents_changed_is_a_problem_not_a_rebuild(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path / "sources", name="local", plugin_id="test.local")
    plugin = add(project, root, environment)
    shutil.rmtree(root / plugin.current.folder)
    with (project / "src" / "local.py").open("a") as module:
        module.write("# edited\n")
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == "local"
    assert f"{project} no longer has the contents it was installed from" in problem.message
    assert "`solarr plugin update local`" in problem.message
    assert tree(root) == before


def test_on_a_new_python_a_locked_version_without_a_fitting_wheel_is_resolved_again(
    tmp_path: Path,
    root: Path,
    wheels: Path,
    environment: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="solarr.plugins.managed")
    kept = dependency_wheel(wheels, "kept-dep", "1.0")
    dependency_wheel(wheels, "kept-dep", "1.1")
    stale = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True, python=OTHER_PYTHON)
    dependency_wheel(wheels, "fast-dep", "1.1", compiled=True)
    project = write_plugin(
        tmp_path / "sources",
        name="mixed",
        plugin_id="test.mixed",
        requires=["kept-dep", "fast-dep"],
    )
    old = install_by_hand(
        root,
        project,
        environment,
        python=OTHER_PYTHON,
        dependencies=[kept, stale],
        lock=lock_text(kept, stale),
    )
    write_list(root, {"mixed": ManagedPlugin("mixed", old)})

    prepared = prepare(root, environment=environment)

    new = read_list(root)["mixed"].current
    assert prepared == PreparedFolders((site(root, new),), ())
    assert "kept-dep==1.0" in new.lock
    assert "fast-dep==1.1" in new.lock
    assert "fast-dep 1.0 -> 1.1" in caplog.text
    assert "kept-dep 1.0" not in caplog.text


def test_a_changed_hash_is_a_problem_never_a_fresh_resolution(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    dependency_wheel(wheels, "dep", "1.0")
    project = write_plugin(
        tmp_path / "sources", name="pinned", plugin_id="test.pinned", requires=["dep"]
    )
    plugin = add(project, root, environment)
    shutil.rmtree(root / plugin.current.folder)
    dependency_wheel(wheels, "dep", "1.0", marker="CHANGED = True\n")  # same name, new contents
    dependency_wheel(wheels, "dep", "1.1")  # what resolving afresh would pick
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == "pinned"
    assert "hash" in problem.message.replace(str(root), "").lower()
    assert tree(root) == before


def test_an_unreachable_index_is_a_problem_never_a_fresh_resolution(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    stale = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True, python=OTHER_PYTHON)
    project = write_plugin(
        tmp_path / "sources", name="fast", plugin_id="test.fast", requires=["fast-dep"]
    )
    old = install_by_hand(
        root, project, environment, python=OTHER_PYTHON, dependencies=[stale], lock=lock_text(stale)
    )
    write_list(root, {"fast": ManagedPlugin("fast", old)})
    shutil.rmtree(wheels)  # the only index is gone
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == "fast"
    assert "dependencies cannot be resolved" in problem.message
    assert "`solarr plugin check`" in problem.message
    assert tree(root) == before


_HANGING_BUILD = """
import os
import time

_build_wheel = build_wheel


def build_wheel(*arguments, **keywords):
    if os.environ.get("TEST_HANG_BUILD"):
        time.sleep(600)
    return _build_wheel(*arguments, **keywords)
"""


def test_a_hanging_rebuild_ends_at_the_limit_and_the_host_starts_without_the_plugin(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = write_plugin(tmp_path / "sources", name="slow", plugin_id="test.slow")
    with (project / "build_backend.py").open("a") as backend:
        backend.write(_HANGING_BUILD)
    plugin = add(project, root, environment)
    shutil.rmtree(root / plugin.current.folder)
    hanging = {**environment, "TEST_HANG_BUILD": "1"}

    started = monotonic()
    prepared = prepare(root, environment=hanging, budget=2)
    elapsed = monotonic() - started

    assert elapsed < 4, f"prepare took {elapsed:.1f} s"
    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == "slow"
    assert "took longer than 2 s" in problem.message
    assert "`solarr plugin update slow`" in problem.message

    database = tmp_path / "library.db"
    store_connections(database, "test.slow")
    for name in ("UV_CONFIG_FILE", "TEST_HANG_BUILD"):
        monkeypatch.setenv(name, hanging[name])
    monkeypatch.setattr("solarr.api.services.prepare_managed_plugins", partial(prepare, budget=1))
    with TestClient(create_app(database, KEY, plugins_dir=root)) as client:
        checks = poll_health(client)
        listed = client.get("/api/v1/notifiers", headers=HEADERS)

    plugins = checks["host:plugins"]
    assert plugins["status"] == "warning"
    assert "slow" in plugins["message"]
    assert "solarr plugin update slow" in plugins["message"]
    assert {item["status"] for item in listed.json()} == {"unavailable"}
    engine = create_library_engine(database)
    try:
        stored = PluginInstanceStore(engine, kind=NOTIFIER_KIND).get("on")
    finally:
        engine.dispose()
    assert stored.configuration == {"token": SECRET, "port": "8080"}


def test_a_shared_package_outside_a_plugins_range_is_a_problem_naming_it(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(
        tmp_path / "sources", name="strict", plugin_id="test.strict", requires=["pydantic<1"]
    )
    # Installed when Solarr had an older pydantic.
    install = install_by_hand(root, project, environment)
    write_list(root, {"strict": ManagedPlugin("strict", install)})
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == "strict"
    assert "pydantic<1 (Solarr has" in problem.message
    assert "`solarr plugin update strict`" in problem.message
    assert tree(root) == before


def test_pruning_keeps_builds_for_other_pythons_and_removes_replaced_ones(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path / "sources", name="kept", plugin_id="test.kept")
    current = install_by_hand(root, project, environment)
    other = install_by_hand(root, project, environment, python=OTHER_PYTHON)
    replaced = install_by_hand(root, project, environment, lock="# an earlier build\n")
    write_list(root, {"kept": ManagedPlugin("kept", current)})

    prepared = prepare(root, environment=environment)

    assert prepared == PreparedFolders((site(root, current),), ())
    assert (root / other.folder).is_dir()
    assert not (root / replaced.folder).exists()


def test_on_a_new_python_a_pure_package_installs_only_its_recorded_file(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    kept = dependency_wheel(wheels, "kept-dep", "1.0")
    project = write_plugin(
        tmp_path / "sources", name="mixed", plugin_id="test.mixed", requires=["kept-dep"]
    )
    old = install_by_hand(
        root, project, environment, python=OTHER_PYTHON, dependencies=[kept], lock=lock_text(kept)
    )
    mark_compiled(root / old.folder, OTHER_PYTHON)  # so that it must be rebuilt
    write_list(root, {"mixed": ManagedPlugin("mixed", old)})
    # Another file of the same version, which uv would prefer on this Python.
    dependency_wheel(wheels, "kept-dep", "1.0", compiled=True, marker="TAMPERED = True\n")
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared.folders == ()
    [problem] = prepared.problems
    # Only the recorded file may be installed: uv's hash check refuses the other.
    assert "kept-dep" in problem.message
    assert "hash" in problem.message.replace(str(root), "").lower()
    assert tree(root) == before


def test_a_start_refuses_a_built_folder_whose_plugin_id_another_plugin_provides(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    old_wheel = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True, python=OTHER_PYTHON)
    new_wheel = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True)
    sources_folder = tmp_path / "sources"
    project = write_plugin(
        sources_folder, name="fast", plugin_id="test.shared", requires=["fast-dep"]
    )
    old = install_by_hand(
        root,
        project,
        environment,
        python=OTHER_PYTHON,
        dependencies=[old_wheel],
        lock=lock_text(old_wheel),
    )
    # As an older `plugin check` built it, without asking which IDs others provide.
    built_here = install_by_hand(
        root, project, environment, dependencies=[new_wheel], lock=lock_text(new_wheel)
    )
    other = install_by_hand(
        root, write_plugin(sources_folder, name="other", plugin_id="test.shared"), environment
    )
    write_list(root, {"fast": ManagedPlugin("fast", old), "other": ManagedPlugin("other", other)})

    prepared = prepare(root, environment=environment)

    assert prepared.folders == (site(root, other),)
    [problem] = prepared.problems
    assert (problem.source, problem.status) == ("fast", "broken")
    assert "test.shared is already provided by managed plugin other" in problem.message
    assert read_list(root)["fast"].current == old
    assert built_here.python == THIS_PYTHON


def test_a_starts_rebuild_is_in_the_log_files(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = write_plugin(tmp_path / "sources", name="lost", plugin_id="test.lost")
    plugin = add(project, root, environment)
    shutil.rmtree(root / plugin.current.folder)
    monkeypatch.setenv("UV_CONFIG_FILE", environment["UV_CONFIG_FILE"])
    logs = tmp_path / "logs"

    with TestClient(
        create_app(tmp_path / "library.db", KEY, plugins_dir=root, log_directory=logs)
    ) as client:
        entries = client.get("/api/v1/diagnostics/entries", headers=HEADERS)

    assert (root / plugin.current.folder).is_dir()
    written = (logs / "solarr.txt").read_text(encoding="utf-8")
    assert "rebuilding managed plugin lost 1.0.0 for this Python" in written
    assert "rebuilding managed plugin lost 1.0.0" in entries.text
    assert logging.getLogger("solarr").propagate
    assert logging.getLogger("solarr").handlers == []


@pytest.mark.parametrize("folder", ["kept", "missing", "no-site", "no-record"])
def test_on_a_new_python_a_changed_pure_file_is_refused(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str], folder: str
) -> None:
    kept = dependency_wheel(wheels, "kept-dep", "1.0")
    project = write_plugin(
        tmp_path / "sources", name="pinned", plugin_id="test.pinned", requires=["kept-dep"]
    )
    old = install_by_hand(
        root, project, environment, python=OTHER_PYTHON, dependencies=[kept], lock=lock_text(kept)
    )
    mark_compiled(root / old.folder, OTHER_PYTHON)
    write_list(root, {"pinned": ManagedPlugin("pinned", old)})
    if folder == "missing":
        shutil.rmtree(root / old.folder)
    elif folder == "no-site":
        shutil.rmtree(root / old.folder / "site")
    elif folder == "no-record":  # which file kept-dep was installed from cannot be read
        [installed] = (root / old.folder / "site").glob("kept_dep-*.dist-info")
        shutil.rmtree(installed)
    dependency_wheel(wheels, "kept-dep", "1.0", marker="TAMPERED = True\n")  # same name
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared.folders == ()
    [problem] = prepared.problems
    # Only the recorded file may be installed: uv's hash check refuses the other.
    assert "kept-dep" in problem.message
    assert "hash" in problem.message.replace(str(root), "").lower()
    assert tree(root) == before


@pytest.mark.parametrize("folder", ["missing", "no-site"])
def test_on_a_new_python_a_compiled_install_without_its_folder_is_a_problem(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str], folder: str
) -> None:
    stale = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True, python=OTHER_PYTHON)
    dependency_wheel(wheels, "fast-dep", "1.0", compiled=True)
    project = write_plugin(
        tmp_path / "sources", name="fast", plugin_id="test.fast", requires=["fast-dep"]
    )
    old = install_by_hand(
        root, project, environment, python=OTHER_PYTHON, dependencies=[stale], lock=lock_text(stale)
    )
    write_list(root, {"fast": ManagedPlugin("fast", old)})
    shutil.rmtree(root / old.folder if folder == "missing" else root / old.folder / "site")
    before = tree(root)

    prepared = prepare(root, environment=environment)

    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == "fast"
    assert "compiled" in problem.message.replace(str(root), "")
    assert "remove it and add it again" in problem.message
    assert "plugin update" not in problem.message
    assert tree(root) == before


def test_hashing_a_local_source_ends_by_the_budget(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = write_plugin(tmp_path / "sources", name="local", plugin_id="test.local")
    plugin = add(project, root, environment)
    shutil.rmtree(root / plugin.current.folder)
    content = sources._content

    def slow(*arguments: Any) -> tuple[bytes, bytes]:
        sleep(1.0)
        return content(*arguments)

    monkeypatch.setattr(sources, "_content", slow)

    started = monotonic()
    prepared = prepare(root, environment=environment, budget=1)
    elapsed = monotonic() - started

    assert elapsed < 1.8, f"prepare took {elapsed:.1f} s"
    assert prepared.folders == ()
    [problem] = prepared.problems
    assert problem.source == "local"


def test_a_start_reads_each_other_plugins_definitions_once(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    sources_folder = tmp_path / "sources"
    plugins = {}
    for name in ("fine", "lost-one", "lost-two"):
        project = write_plugin(sources_folder, name=name, plugin_id=f"test.{name}")
        plugins[name] = ManagedPlugin(name, install_by_hand(root, project, environment))
    write_list(root, plugins)
    for name in ("lost-one", "lost-two"):
        shutil.rmtree(root / plugins[name].current.folder)
    inspected: list[Path] = []
    real = installer.provided

    def counted(folder: Path, **keywords: Any) -> Any:
        if root in folder.parents and ".staging-" not in str(folder):
            inspected.append(folder)
        return real(folder, **keywords)

    monkeypatch.setattr(installer, "provided", counted)

    prepared = prepare(root, environment=environment)

    assert prepared.problems == ()
    assert len(prepared.folders) == 3
    assert len(inspected) == len(set(inspected)), inspected


def test_reading_other_plugins_definitions_counts_against_the_budget(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    sources_folder = tmp_path / "sources"
    plugins = {}
    for name in ("fine", "lost"):
        project = write_plugin(sources_folder, name=name, plugin_id=f"test.{name}")
        plugins[name] = ManagedPlugin(name, install_by_hand(root, project, environment))
    write_list(root, plugins)
    shutil.rmtree(root / plugins["lost"].current.folder)
    real = installer.provided

    def slow(folder: Path, **keywords: Any) -> Any:
        sleep(1.2)
        return real(folder, **keywords)

    monkeypatch.setattr(installer, "provided", slow)

    prepared = prepare(root, environment=environment, budget=1)

    [problem] = prepared.problems
    assert problem.source == "lost"
    assert "the time for rebuilding plugins at start ran out" in problem.message
