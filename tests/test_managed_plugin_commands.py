"""The ``solarr plugin add``, ``installed``, ``update``, ``rollback`` and ``remove`` commands."""

from __future__ import annotations

import io
import json
import os
import shutil
import signal
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import cast, override

import pytest

from solarr import cli
from solarr.plugins.channel import (
    ChannelLimits,
    Generation,
    PluginUnavailable,
    ProcessPluginChannel,
)
from solarr.plugins.managed.commands import _explained
from solarr.plugins.managed.compatibility import stranded
from solarr.plugins.managed.installer import ProvidedPlugin
from solarr.plugins.managed.records import (
    LIST_NAME,
    ManagedPlugin,
    locked,
    read_list,
    site,
    write_list,
)
from solarr.plugins.managed.startup import PreparedFolders, prepare
from solarr.plugins.registry import discover_notifiers
from solarr_cli import CliUsageError
from solarr_plugin_api import NOTIFIER_KIND, ConfigField, PluginManifest, ProbeResult
from tests.conftest import run_cli
from tests.managed_plugin_sources import (
    OTHER_PYTHON,
    dependency_wheel,
    git_repository,
    install_by_hand,
    lock_text,
    offline_environment,
    write_plugin,
)

TRUST = "A plugin can read and change everything Solarr can. Install only code you trust."


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "plugins"


@pytest.fixture
def environment(tmp_path: Path, root: Path) -> dict[str, str]:
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    return {**offline_environment(tmp_path, wheels), "SOLARR_PLUGINS_DIR": str(root)}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return write_plugin(tmp_path, name="my-plugin", version="1.0.1", plugin_id="test.mine")


def tree(root: Path) -> dict[str, bytes | None]:
    """Every path under `root`, with the contents of each file."""
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


def add(project: Path | str, environment: dict[str, str], *flags: str) -> tuple[int, str, str]:
    result = run_cli("plugin", "add", str(project), *flags, environment=environment)
    return result.returncode, result.stdout, result.stderr


def update(environment: dict[str, str], *arguments: str) -> tuple[int, str, str]:
    result = run_cli("plugin", "update", *arguments, environment=environment)
    return result.returncode, result.stdout, result.stderr


def rollback(environment: dict[str, str], name: str) -> tuple[int, str, str]:
    result = run_cli("plugin", "rollback", name, environment=environment)
    return result.returncode, result.stdout, result.stderr


def rewrite(
    project: Path,
    *,
    version: str,
    plugin_id: str = "test.mine",
    also: tuple[str, ...] = (),
    settings_version: int = 1,
    fields: str = "()",
    body: str | None = None,
    converts: bool = False,
) -> None:
    """Replace ``project``'s plugin with another version, keeping its git history."""
    shutil.rmtree(project / "src")
    write_plugin(
        project.parent,
        name=project.name,
        version=version,
        plugin_id=plugin_id,
        also=also,
        settings_version=settings_version,
        fields=fields,
        body=body,
        converts=converts,
    )


@pytest.fixture
def released(project: Path, environment: dict[str, str]) -> tuple[str, dict[str, str]]:
    """``project`` published from git with release v1.0.1, and the environment that reaches it."""
    environment.update(git_repository(project, ["v1.0.1"]))
    return "https://plugins.test/my-plugin", environment


def test_add_installs_and_installed_lists_it(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    status, out, err = add(project, environment, "--yes")

    assert status == 0, err
    record = read_list(root)["my-plugin"].current
    assert json.loads(out) == {
        "name": "my-plugin",
        "version": "1.0.1",
        "identity": record.identity,
        "source": str(project),
        "ref": None,
        "provides": [{"kind": "notifier", "plugin_id": "test.mine", "display_name": "my-plugin"}],
        "restart_required": True,
    }
    assert "Restart Solarr" in err
    listed = run_cli("plugin", "installed", environment=environment)
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout) == [
        {
            "name": "my-plugin",
            "version": "1.0.1",
            "identity": record.identity,
            "source": str(project),
            "ref": None,
            "path": str(site(root, record)),
            "previous": None,
            "provides": [
                {"kind": "notifier", "plugin_id": "test.mine", "display_name": "my-plugin"}
            ],
        }
    ]


def test_notice_states_source_version_commit_and_trust(
    project: Path, root: Path, environment: dict[str, str], tmp_path: Path
) -> None:
    marker = tmp_path / "built"
    backend = project / "build_backend.py"
    backend.write_text(
        backend.read_text().replace(
            "    project = tomllib",
            f"    Path({str(marker)!r}).write_text('built')\n    project = tomllib",
        )
    )

    status, _, err = add(project, environment, "--yes")

    assert status == 0, err
    assert marker.exists()
    assert TRUST in err
    assert str(project) in err
    assert "unreleased" in err
    assert "sha256:" in err


def test_declining_the_question_builds_nothing(
    project: Path,
    root: Path,
    environment: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    marker = tmp_path / "built"
    backend = project / "build_backend.py"
    backend.write_text(
        backend.read_text().replace(
            "    project = tomllib",
            f"    Path({str(marker)!r}).write_text('built')\n    project = tomllib",
        )
    )

    asked: list[bool] = []

    class Terminal(io.StringIO):
        @override
        def isatty(self) -> bool:
            return True

        @override
        def readline(self, size: int = -1, /) -> str:
            with locked(root):  # a person who is thinking must not hold up other commands
                asked.append(True)
            return super().readline(size)

    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(sys, "stdin", Terminal("n\n"))

    status = cli.main(["plugin", "add", str(project)])

    seen = capsys.readouterr()
    assert status == 1
    assert TRUST in seen.err
    assert "Install it?" in seen.err
    assert asked == [True]
    assert not marker.exists()
    assert read_list(root) == {}


def test_without_a_terminal_and_without_yes_nothing_is_installed(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    status, out, err = add(project, environment)

    assert (status, out) == (1, "")
    assert "error: confirm with --yes" in err
    assert read_list(root) == {}


def test_adding_the_same_source_again_is_refused_pointing_at_update(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    before = (root / "plugins.json").read_text()

    status, out, err = add(project, environment, "--yes")

    assert (status, out) == (1, "")
    assert "my-plugin 1.0.1 is already installed from that source" in err
    assert "solarr plugin update my-plugin" in err
    assert "Traceback" not in err
    assert (root / "plugins.json").read_text() == before


def test_adding_an_installed_name_from_another_source_replaces_it_and_keeps_the_old_one(
    tmp_path: Path, project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    old = read_list(root)["my-plugin"].current
    other = write_plugin(
        tmp_path / "other", name="my-plugin", version="2.0.0", plugin_id="test.mine"
    )

    status, out, err = add(other, environment, "--yes")

    assert status == 0, err
    answer = json.loads(out)
    assert (answer["version"], answer["source"]) == ("2.0.0", str(other))
    assert answer["previous"] == {"version": "1.0.1", "identity": old.identity}
    assert f"Replaces my-plugin 1.0.1 from {project}" in err
    plugin = read_list(root)["my-plugin"]
    assert (plugin.current.source, plugin.previous) == (str(other), old)


def test_a_replacement_whose_old_folder_is_missing_says_it_was_not_checked(
    tmp_path: Path, project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    shutil.rmtree(root / read_list(root)["my-plugin"].current.folder)
    other = write_plugin(
        tmp_path / "other", name="my-plugin", version="2.0.0", plugin_id="test.other"
    )

    status, _, err = add(other, environment, "--yes")

    assert status == 0, err
    assert "saved connections were not checked" in err


def test_changing_a_pin_is_announced_as_an_update_before_asking(
    project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(f"{address}@v1.0.1", environment, "--yes")[0] == 0
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])

    status, _, err = add(address, environment)

    assert status == 1
    assert "confirm with --yes" in err
    status, _, err = add(address, environment, "--yes")
    assert status == 0, err
    assert err.index(f"Replaces my-plugin 1.0.1 from {address}") < err.index(TRUST)
    assert "Version: 1.0.1 -> v1.1.0" in err
    assert read_list(root)["my-plugin"].current.ref is None


def test_updating_every_plugin_states_the_trust_line_once(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    projects = [
        write_plugin(tmp_path / name, name=name, plugin_id=f"test.{name}")
        for name in ("one", "two")
    ]
    for project in projects:
        assert add(project, environment, "--yes")[0] == 0
        rewrite(project, version="1.0.1", plugin_id=f"test.{project.name}")

    status, _, err = update(environment, "--yes")

    assert status == 0, err
    assert err.count(TRUST) == 1
    assert "Plugin: one" in err and "Plugin: two" in err


def test_adding_an_installed_name_passes_the_update_checks(
    tmp_path: Path, project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    before = read_list(root)
    other = write_plugin(
        tmp_path / "other", name="my-plugin", version="2.0.0", plugin_id="test.other"
    )

    status, out, err = add(other, environment, "--yes")

    assert (status, out) == (1, "")
    assert "test.mine is no longer provided" in err
    assert "--force" in err
    assert read_list(root) == before
    forced = add(other, environment, "--yes", "--force")
    assert forced[0] == 0, forced[2]
    assert "test.mine is no longer provided" in forced[2]
    assert read_list(root)["my-plugin"].previous == before["my-plugin"].current


def test_a_plugin_id_taken_by_another_plugin_is_refused(
    tmp_path: Path, project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    other = write_plugin(tmp_path / "again", name="second", plugin_id="test.mine")

    status, _, err = add(other, environment, "--yes")

    assert status == 1
    assert "test.mine is already provided by managed plugin my-plugin" in err
    assert set(read_list(root)) == {"my-plugin"}


def test_a_built_in_plugin_id_is_refused(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    other = write_plugin(tmp_path, name="clash", plugin_id="org.solarr.webhook")

    status, _, err = add(other, environment, "--yes")

    assert status == 1
    assert "org.solarr.webhook is already provided by Solarr" in err
    assert read_list(root) == {}


def test_remove_drops_the_entry_and_keeps_the_folder(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    record = read_list(root)["my-plugin"].current

    result = run_cli("plugin", "remove", "my-plugin", environment=environment)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "name": "my-plugin",
        "removed": True,
        "restart_required": True,
    }
    assert "saved connections" in result.stderr.lower()
    assert read_list(root) == {}
    assert site(root, record).is_dir()
    again = run_cli("plugin", "remove", "my-plugin", environment=environment)
    assert again.returncode == 1
    assert "my-plugin is not installed" in again.stderr


def test_a_missing_folder_is_reported_with_the_way_out(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    record = read_list(root)["my-plugin"].current
    shutil.rmtree(root / record.folder)

    listed = run_cli("plugin", "installed", environment=environment)
    again = run_cli("plugin", "add", str(project), "--yes", environment=environment)

    [entry] = cast(list[dict[str, object]], json.loads(listed.stdout))
    assert entry["provides"] == []
    assert "solarr plugin update my-plugin" in str(entry["problem"])
    assert again.returncode == 1
    assert "solarr plugin update my-plugin" in again.stderr
    assert "folder is missing" in again.stderr


def test_update_rebuilds_a_missing_folder(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    plugin = read_list(root)["my-plugin"]
    shutil.rmtree(root / plugin.current.folder)

    status, out, err = update(environment, "my-plugin")

    assert status == 0, err
    assert json.loads(out)["status"] == "rebuilt"
    assert read_list(root)["my-plugin"] == plugin
    assert site(root, plugin.current).is_dir()


def test_removing_from_a_missing_plugin_folder_creates_nothing(
    root: Path, environment: dict[str, str]
) -> None:
    result = run_cli("plugin", "remove", "my-plugin", environment=environment)

    assert result.returncode == 1
    assert "my-plugin is not installed" in result.stderr
    assert not root.exists()


@pytest.mark.parametrize("action", ["add", "check", "installed", "remove", "rollback", "update"])
def test_a_relative_plugin_folder_is_refused_naming_the_variable(
    action: str, environment: dict[str, str]
) -> None:
    extra = {
        "add": ["/nowhere", "--yes"],
        "check": [],
        "installed": [],
        "remove": ["x"],
        "rollback": ["x"],
        "update": [],
    }[action]

    result = run_cli(
        "plugin", action, *extra, environment={**environment, "SOLARR_PLUGINS_DIR": "plugins"}
    )

    assert result.returncode == 1
    assert "SOLARR_PLUGINS_DIR must be an absolute path" in result.stderr
    assert "Traceback" not in result.stderr


def test_serve_refuses_a_relative_plugin_folder(
    tmp_path: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def started(*_: object, **__: object) -> None:
        raise AssertionError("the host started")

    monkeypatch.setattr("solarr.api.app.create_app", started)

    result = run_cli(
        "--database",
        str(tmp_path / "library.db"),
        "serve",
        environment={**environment, "SOLARR_PLUGINS_DIR": "plugins"},
    )

    assert result.returncode == 1
    assert "SOLARR_PLUGINS_DIR must be an absolute path" in result.stderr


@pytest.mark.parametrize("action", ["add", "check", "installed", "remove", "rollback", "update"])
def test_without_the_plugin_folder_variable_the_command_names_it(action: str) -> None:
    environment = {
        name: value for name, value in os.environ.items() if name != "SOLARR_PLUGINS_DIR"
    }
    extra = {
        "add": ["/nowhere", "--yes"],
        "check": [],
        "installed": [],
        "remove": ["x"],
        "rollback": ["x"],
        "update": [],
    }[action]

    result = run_cli("plugin", action, *extra, environment=environment)

    assert result.returncode == 1
    assert "SOLARR_PLUGINS_DIR" in result.stderr


@pytest.mark.parametrize("flags", [["--server", "http://127.0.0.1:1"], ["--database", "x.db"]])
@pytest.mark.parametrize("action", [["installed"], ["update"], ["rollback", "x"]])
def test_managed_plugin_commands_run_only_where_solarr_runs(
    flags: list[str], action: list[str], environment: dict[str, str]
) -> None:
    result = run_cli(*flags, "plugin", *action, environment=environment)

    assert result.returncode == 1
    assert "runs where Solarr runs" in result.stderr
    assert "add, installed, update, rollback, remove and check" in result.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_an_unwritable_folder_names_the_folder_and_the_user(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    root.mkdir()
    root.chmod(0o500)
    try:
        status, out, err = add(project, environment, "--yes")
    finally:
        root.chmod(0o700)

    assert (status, out) == (1, "")
    assert str(root) in err
    assert f"uid {os.getuid()}" in err
    assert "Traceback" not in err


def test_plugin_with_only_a_kind_still_reaches_the_server(
    environment: dict[str, str],
) -> None:
    result = run_cli(
        "--server",
        "http://127.0.0.1:1",
        "plugin",
        "--kind",
        "notifier",
        environment={**environment, "SOLARR_API_KEY": "key"},
    )

    assert result.returncode == 1
    assert "SOLARR_PLUGINS_DIR" not in result.stderr
    assert "runs where Solarr runs" not in result.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
def test_an_unreadable_source_file_is_not_called_a_write_failure(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    secret = project / "src" / "secret.txt"
    secret.write_text("x")
    secret.chmod(0)
    try:
        status, _, err = add(project, environment, "--yes")
    finally:
        secret.chmod(0o600)

    assert status == 1
    assert "secret.txt" in err
    assert "cannot write" not in err
    assert "Traceback" not in err


def test_a_permission_error_outside_the_plugin_folder_names_that_file(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    outside = tmp_path / "source" / "file"
    with pytest.raises(CliUsageError) as raised, _explained(root):
        raise PermissionError(13, "Permission denied", str(outside))
    assert str(raised.value).startswith(f"cannot read {outside}")
    assert "uid" not in str(raised.value)
    with pytest.raises(CliUsageError) as raised, _explained(root):
        raise PermissionError(13, "Permission denied", str(root / "x" / ".lock"))
    assert str(raised.value).startswith(f"cannot write to {root}")


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
def test_an_unreadable_folder_is_one_entry_s_problem_not_a_failed_listing(
    tmp_path: Path, project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    other = write_plugin(tmp_path / "again", name="second", plugin_id="test.second")
    assert add(other, environment, "--yes")[0] == 0
    folder = root / read_list(root)["my-plugin"].current.folder
    folder.chmod(0)
    try:
        listed = run_cli("plugin", "installed", environment=environment)
    finally:
        folder.chmod(0o700)

    assert listed.returncode == 0, listed.stderr
    entries = {item["name"]: item for item in json.loads(listed.stdout)}
    assert entries["my-plugin"]["provides"] == []
    assert "cannot be read" in entries["my-plugin"]["problem"]
    assert "problem" not in entries["second"]


def test_kind_with_an_action_is_refused(environment: dict[str, str]) -> None:
    result = run_cli("plugin", "--kind", "notifier", "installed", environment=environment)

    assert result.returncode == 1
    assert "--kind" in result.stderr
    assert "Traceback" not in result.stderr


def test_update_moves_to_the_new_tag_and_keeps_the_old_install_as_previous(
    project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(address, environment, "--yes")[0] == 0
    old = read_list(root)["my-plugin"].current
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])

    status, out, err = update(environment, "my-plugin", "--yes")

    assert status == 0, err
    answer = json.loads(out)
    assert (answer["name"], answer["status"], answer["version"]) == (
        "my-plugin",
        "updated",
        "1.1.0",
    )
    assert answer["previous"] == {"version": "1.0.1", "identity": old.identity}
    assert "Restart Solarr" in err
    plugin = read_list(root)["my-plugin"]
    assert (plugin.current.version, plugin.previous) == ("1.1.0", old)
    assert site(root, old).is_dir()
    assert site(root, plugin.current).is_dir()


def test_update_all_carries_on_past_a_failure_and_exits_1(
    tmp_path: Path, project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(address, environment, "--yes")[0] == 0
    gone = write_plugin(tmp_path / "gone", name="gone", plugin_id="test.gone")
    assert add(gone, environment, "--yes")[0] == 0
    shutil.rmtree(gone)
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])

    status, out, err = update(environment, "--yes")

    assert status == 1
    answers = {item["name"]: item for item in json.loads(out)}
    assert answers["my-plugin"]["status"] == "updated"
    assert answers["gone"]["status"] == "failed"
    assert str(gone) in answers["gone"]["error"]
    assert "1 of 2" in err
    assert read_list(root)["my-plugin"].current.version == "1.1.0"


def test_unchanged_and_pinned_plugins_are_left_alone(
    tmp_path: Path, project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(f"{address}@v1.0.1", environment, "--yes")[0] == 0
    local = write_plugin(tmp_path / "local", name="local", plugin_id="test.local")
    assert add(local, environment, "--yes")[0] == 0
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])
    before = tree(root)

    status, out, err = update(environment)  # nothing to confirm

    assert status == 0, err
    answers = {item["name"]: item for item in json.loads(out)}
    assert answers["my-plugin"]["status"] == "pinned"
    assert answers["my-plugin"]["ref"] == "v1.0.1"
    assert answers["local"]["status"] == "unchanged"
    assert tree(root) == before


def test_dry_run_reports_both_versions_and_writes_nothing(
    project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(address, environment, "--yes")[0] == 0
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])
    before = tree(root)

    status, out, err = update(environment, "my-plugin", "--dry-run")

    assert status == 0, err
    answer = json.loads(out)
    assert answer["status"] == "available"
    assert answer["version"] == "1.0.1"
    assert answer["available"]["tag"] == "v1.1.0"
    assert tree(root) == before


def test_an_edited_local_folder_updates_to_a_new_folder(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    old = read_list(root)["my-plugin"].current
    rewrite(project, version="1.0.1", body='def probe_message():\n    return "edited"\n')

    status, out, err = update(environment, "my-plugin", "--yes")

    assert status == 0, err
    assert json.loads(out)["status"] == "updated"
    plugin = read_list(root)["my-plugin"]
    assert plugin.current.version == old.version
    assert plugin.current.identity != old.identity
    assert plugin.current.folder != old.folder
    assert plugin.previous == old


def test_an_update_that_changes_something_asks_first(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    before = read_list(root)
    rewrite(project, version="1.0.2")

    status, out, err = update(environment, "my-plugin")

    assert (status, out) == (1, "")
    assert "confirm with --yes" in err
    assert read_list(root) == before


def test_declining_an_update_changes_nothing(
    project: Path,
    root: Path,
    environment: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    rewrite(project, version="1.0.2")
    before = tree(root)

    class Terminal(io.StringIO):
        @override
        def isatty(self) -> bool:
            return True

    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(sys, "stdin", Terminal("n\n"))

    status = cli.main(["plugin", "update", "my-plugin"])

    seen = capsys.readouterr()
    assert status == 1
    assert "Version: 1.0.1 -> unreleased" in seen.err
    assert "Update? [y/N]" in seen.err
    assert "nothing was updated" in seen.err
    assert tree(root) == before


def test_an_update_that_drops_a_plugin_id_is_refused_without_force(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(
        tmp_path / "two", name="two-ids", plugin_id="test.first", also=("test.second",)
    )
    assert add(project, environment, "--yes")[0] == 0
    before = read_list(root)
    rewrite(project, version="2.0.0", plugin_id="test.first")

    status, out, err = update(environment, "two-ids", "--yes")

    assert (status, out) == (1, "")
    assert "test.second is no longer provided" in err
    assert "--force" in err
    assert read_list(root) == before

    status, out, err = update(environment, "two-ids", "--yes", "--force")

    assert status == 0, err
    assert "test.second is no longer provided" in err
    assert read_list(root)["two-ids"].current.version == "2.0.0"


def test_a_lowered_settings_version_is_refused_pointing_at_rollback(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path, name="my-plugin", plugin_id="test.mine", settings_version=2)
    assert add(project, environment, "--yes")[0] == 0
    before = read_list(root)
    rewrite(project, version="1.0.1", settings_version=1)

    status, _, err = update(environment, "my-plugin", "--yes")

    assert status == 1
    assert "lowers its settings version from 2 to 1" in err
    assert "solarr plugin rollback" in err
    assert read_list(root) == before


def test_a_worker_restarted_after_an_update_still_runs_the_old_version(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    rewrite(project, version="1.0.1", body='def probe_message():\n    return "old"\n')
    assert add(project, environment, "--yes")[0] == 0
    folder = site(root, read_list(root)["my-plugin"].current)
    factory = discover_notifiers(folders=[folder]).factory("test.mine", 1)
    channel = ProcessPluginChannel(ChannelLimits(backoff=0.01))
    generation = Generation("test.mine")
    try:
        channel.activate(generation, factory, {}, "notifier")
        assert channel.call(generation, "probe") == ProbeResult(True, "old")
        rewrite(project, version="1.0.2", body='def probe_message():\n    return "new"\n')
        assert update(environment, "my-plugin", "--yes")[0] == 0
        (killed,) = channel.worker_process_ids
        os.kill(killed, signal.SIGKILL)

        after = None
        deadline = time.monotonic() + 15
        while after is None and time.monotonic() < deadline:
            try:
                after = channel.call(generation, "probe")
            except PluginUnavailable:
                time.sleep(0.02)

        assert after == ProbeResult(True, "old")
        assert channel.worker_process_ids != (killed,)
    finally:
        channel.shutdown()


def test_rollback_swaps_current_and_previous_and_twice_returns_to_the_start(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    rewrite(project, version="1.0.2")
    assert update(environment, "my-plugin", "--yes")[0] == 0
    start = read_list(root)["my-plugin"]
    assert start.previous is not None

    status, out, err = rollback(environment, "my-plugin")

    assert status == 0, err
    assert json.loads(out) == {
        "name": "my-plugin",
        "version": "1.0.1",
        "identity": start.previous.identity,
        "source": str(project),
        "ref": None,
        "previous": {"version": "1.0.2", "identity": start.current.identity},
        "restart_required": True,
    }
    assert "Restart Solarr" in err
    assert "lost" not in err  # the settings version is the same
    assert read_list(root)["my-plugin"] == replace(
        start, current=start.previous, previous=start.current
    )

    status, _, err = rollback(environment, "My_Plugin")

    assert status == 0, err
    assert read_list(root)["my-plugin"] == start


def test_rollback_after_a_switch_to_a_local_folder_restores_the_git_source_and_pin(
    tmp_path: Path, project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(f"{address}@v1.0.1", environment, "--yes")[0] == 0
    pinned = read_list(root)["my-plugin"].current
    local = write_plugin(
        tmp_path / "local", name="my-plugin", version="2.0.0", plugin_id="test.mine"
    )
    assert add(local, environment, "--yes")[0] == 0

    status, out, err = rollback(environment, "my-plugin")

    assert status == 0, err
    assert (json.loads(out)["source"], json.loads(out)["ref"]) == (address, "v1.0.1")
    assert read_list(root)["my-plugin"].current == pinned
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])

    status, out, err = update(environment, "my-plugin", "--yes")

    assert status == 0, err
    answer = json.loads(out)
    assert (answer["status"], answer["source"], answer["ref"]) == ("pinned", address, "v1.0.1")
    assert read_list(root)["my-plugin"].current == pinned


def test_rollback_without_a_previous_version_exits_1(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    before = (root / "plugins.json").read_text()

    status, out, err = rollback(environment, "my-plugin")

    assert (status, out) == (1, "")
    assert "my-plugin has no previous version to roll back to" in err
    assert "Traceback" not in err
    assert (root / "plugins.json").read_text() == before


def test_rollback_of_a_plugin_that_is_not_installed_exits_1(
    root: Path, environment: dict[str, str]
) -> None:
    status, out, err = rollback(environment, "my-plugin")

    assert (status, out) == (1, "")
    assert "my-plugin is not installed" in err
    assert not root.exists()


def test_rollback_to_a_missing_folder_changes_nothing(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    rewrite(project, version="1.0.2")
    assert update(environment, "my-plugin", "--yes")[0] == 0
    previous = read_list(root)["my-plugin"].previous
    assert previous is not None
    shutil.rmtree(root / previous.folder)
    before = (root / "plugins.json").read_text()

    status, _, err = rollback(environment, "my-plugin")

    assert status == 1
    assert str(site(root, previous)) in err
    assert (root / "plugins.json").read_text() == before


def test_rollback_says_changes_since_the_update_are_lost_when_the_settings_version_differs(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    rewrite(project, version="2.0.0", settings_version=2, converts=True)
    assert update(environment, "my-plugin", "--yes")[0] == 0

    status, _, err = rollback(environment, "my-plugin")

    assert status == 0, err
    assert "test.mine goes back from settings version 2 to 1" in err
    assert "changes made to its connections since the update are lost" in err
    assert "a connection created after the update has no kept copy" in err
    assert "unavailable until its settings are entered again" in err

    status, _, err = rollback(environment, "my-plugin")  # forward again: converted afresh

    assert status == 0, err
    assert "lost" not in err


def test_rollback_from_an_unreadable_version_warns_that_changes_may_be_lost(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    rewrite(project, version="1.0.2")
    assert update(environment, "my-plugin", "--yes")[0] == 0
    shutil.rmtree(root / read_list(root)["my-plugin"].current.folder)

    status, _, err = rollback(environment, "my-plugin")

    assert status == 0, err
    assert "settings versions were not compared" in err
    assert "changes made to them since the update are lost" in err
    assert "a connection created after the update has no kept copy" in err


def test_rollback_to_damaged_definitions_still_completes_with_the_warning(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    rewrite(project, version="1.0.2")
    assert update(environment, "my-plugin", "--yes")[0] == 0
    start = read_list(root)["my-plugin"]
    assert start.previous is not None
    (entries,) = site(root, start.previous).glob("*.dist-info/entry_points.txt")
    entries.write_bytes(b"\xff\xfe")

    status, _, err = rollback(environment, "my-plugin")

    assert status == 0, err
    assert "Traceback" not in err
    assert "settings versions were not compared" in err
    assert read_list(root)["my-plugin"] == replace(
        start, current=start.previous, previous=start.current
    )


def test_rollback_warns_about_connections_the_older_version_cannot_serve(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path / "two", name="two-ids", plugin_id="test.first")
    assert add(project, environment, "--yes")[0] == 0
    rewrite(project, version="2.0.0", plugin_id="test.first", also=("test.second",))
    assert update(environment, "two-ids", "--yes")[0] == 0

    status, _, err = rollback(environment, "two-ids")

    assert status == 0, err
    assert "test.second is no longer provided" in err
    assert read_list(root)["two-ids"].current.version == "1.0.0"


def provides(
    plugin_id: str = "test.mine",
    *,
    version: int = 1,
    fields: tuple[ConfigField, ...] = (),
    converts: bool = False,
) -> ProvidedPlugin:
    manifest = PluginManifest(plugin_id, 1, "1.0", version, frozenset(), fields, kind=NOTIFIER_KIND)
    return ProvidedPlugin("solarr.notifiers", manifest, converts)


URL = ConfigField("url")
TOKEN = ConfigField("token", secret=True)


@pytest.mark.parametrize(
    ("new", "reason"),
    [
        (provides(version=2, fields=(URL, TOKEN)), "raises its settings version from 1 to 2"),
        (provides(fields=(URL,)), "drops the setting 'token'"),
        (provides(fields=(URL, TOKEN, ConfigField("port"))), "needs a new setting 'port'"),
        (provides(fields=(URL, ConfigField("token"))), "no longer keeps 'token' secret"),
        (provides("test.other", fields=(URL, TOKEN)), "test.mine is no longer provided"),
        (provides(fields=(ConfigField("url", required=False), TOKEN)), None),
    ],
)
def test_stranded_names_each_change_that_would_stop_connections(
    new: ProvidedPlugin, reason: str | None
) -> None:
    old = [provides(fields=(URL, TOKEN))]

    found = stranded(old, [new])

    if reason is None:
        assert found == ()
    else:
        assert len(found) == 1
        assert reason in found[0]


def test_stranded_accepts_a_raised_version_with_a_conversion_and_new_optional_fields() -> None:
    old = [provides(fields=(URL,))]

    assert stranded(old, [provides(version=2, fields=(TOKEN,), converts=True)]) == ()
    assert stranded(old, [provides(fields=(URL, ConfigField("port", required=False)))]) == ()


def test_stranded_refuses_a_lowered_settings_version_and_points_at_rollback() -> None:
    [reason] = stranded([provides(version=2)], [provides(version=1)])

    assert "lowers its settings version from 2 to 1" in reason
    assert "solarr plugin rollback" in reason


def test_update_rebuilds_a_missing_folder_at_its_recorded_version_not_a_newer_one(
    project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(address, environment, "--yes")[0] == 0
    plugin = read_list(root)["my-plugin"]
    shutil.rmtree(root / plugin.current.folder)
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])

    status, out, err = update(environment, "my-plugin")  # a rebuild asks nothing

    assert status == 0, err
    answer = json.loads(out)
    assert (answer["status"], answer["version"]) == ("rebuilt", "1.0.1")
    assert read_list(root)["my-plugin"] == plugin
    assert site(root, plugin.current).is_dir()

    status, out, err = update(environment, "my-plugin", "--yes")  # the newer one next

    assert status == 0, err
    assert (json.loads(out)["status"], json.loads(out)["version"]) == ("updated", "1.1.0")


def test_update_rebuilds_a_pinned_git_plugin_s_missing_folder(
    project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(f"{address}@v1.0.1", environment, "--yes")[0] == 0
    plugin = read_list(root)["my-plugin"]
    shutil.rmtree(root / plugin.current.folder)

    status, out, err = update(environment, "my-plugin")

    assert status == 0, err
    answer = json.loads(out)
    assert (answer["status"], answer["version"], answer["ref"]) == ("rebuilt", "1.0.1", "v1.0.1")
    assert read_list(root)["my-plugin"] == plugin
    assert site(root, plugin.current).is_dir()


def test_a_damaged_install_folder_is_named_with_the_way_out(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    plugin = read_list(root)["my-plugin"]
    shutil.rmtree(site(root, plugin.current))  # the folder stays, its packages go

    status, out, err = update(environment, "my-plugin")

    assert (status, out) == (1, "")
    assert f"the install folder {root / plugin.current.folder} is damaged" in err
    assert "move it out of the plugin folder" in err
    assert read_list(root)["my-plugin"] == plugin


def test_update_all_carries_on_past_a_refusal_made_under_the_lock(
    tmp_path: Path, project: Path, root: Path, released: tuple[str, dict[str, str]]
) -> None:
    address, environment = released
    assert add(address, environment, "--yes")[0] == 0
    two = write_plugin(
        tmp_path / "two", name="two-ids", plugin_id="test.first", also=("test.second",)
    )
    assert add(two, environment, "--yes")[0] == 0
    refused = read_list(root)["two-ids"]
    rewrite(two, version="2.0.0", plugin_id="test.first")
    rewrite(project, version="1.1.0")
    git_repository(project, ["v1.1.0"])

    status, out, err = update(environment, "--yes")

    assert status == 1
    answers = {item["name"]: item for item in json.loads(out)}
    assert answers["my-plugin"]["status"] == "updated"
    assert answers["two-ids"]["status"] == "failed"
    assert "test.second is no longer provided" in answers["two-ids"]["error"]
    assert "1 of 2" in err
    assert read_list(root)["my-plugin"].current.version == "1.1.0"
    assert read_list(root)["two-ids"] == refused


def test_a_missing_folder_of_an_edited_local_plugin_is_replaced_by_an_update(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    old = read_list(root)["my-plugin"].current
    shutil.rmtree(root / old.folder)
    rewrite(project, version="1.0.2")

    status, out, err = update(environment, "my-plugin", "--yes")

    assert status == 0, err
    assert (json.loads(out)["status"], json.loads(out)["version"]) == ("updated", "1.0.2")
    assert "were not checked against the new version" in err
    assert read_list(root)["my-plugin"].previous == old


def check(environment: dict[str, str]) -> tuple[int, object, str]:
    result = run_cli("plugin", "check", environment=environment)
    return result.returncode, json.loads(result.stdout or "null"), result.stderr


def test_check_reports_each_plugin_that_loads(
    project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    before = tree(root)

    status, out, err = check(environment)

    assert status == 0, err
    assert out == [{"name": "my-plugin", "ok": True, "reason": None}]
    assert {key: value for key, value in tree(root).items() if key != ".lock"} == {
        key: value for key, value in before.items() if key != ".lock"
    }


def test_check_fails_naming_plugins_solarr_now_provides_and_ids_two_plugins_share(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    sources = tmp_path / "sources"
    plugins = {
        name: install_by_hand(
            root, write_plugin(sources, name=name, plugin_id=plugin_id), environment
        )
        for name, plugin_id in (
            ("fine", "test.fine"),
            ("hidden", "org.solarr.webhook"),
            ("first", "test.twice"),
            ("second", "test.twice"),
        )
    }
    write_list(root, {name: ManagedPlugin(name, install) for name, install in plugins.items()})
    before = (root / LIST_NAME).read_bytes()

    status, out, err = check(environment)

    assert status == 1, err
    results = {item["name"]: item for item in cast(list[dict[str, object]], out)}
    assert set(results) == set(plugins)
    assert results["fine"] == {"name": "fine", "ok": True, "reason": None}
    assert results["hidden"]["ok"] is False
    assert "Solarr now provides org.solarr.webhook" in str(results["hidden"]["reason"])
    assert results["first"]["ok"] is False
    assert "test.twice is also provided by second" in str(results["first"]["reason"])
    assert "test.twice is also provided by first" in str(results["second"]["reason"])
    assert (root / LIST_NAME).read_bytes() == before


def test_check_builds_a_needed_sibling_that_the_next_start_uses_without_building(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    wheels = tmp_path / "wheels"
    old_wheel = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True, python=OTHER_PYTHON)
    dependency_wheel(wheels, "fast-dep", "1.0", compiled=True)
    project = write_plugin(
        tmp_path / "sources", name="fast", plugin_id="test.fast", requires=["fast-dep"]
    )
    old = install_by_hand(
        root,
        project,
        environment,
        python=OTHER_PYTHON,
        dependencies=[old_wheel],
        lock=lock_text(old_wheel),
    )
    write_list(root, {"fast": ManagedPlugin("fast", old)})
    before = (root / LIST_NAME).read_bytes()

    status, out, err = check(environment)

    assert status == 0, err
    assert out == [{"name": "fast", "ok": True, "reason": None}]
    assert (root / LIST_NAME).read_bytes() == before
    [sibling] = [
        folder for folder in (root / "fast").iterdir() if f"fast/{folder.name}" != old.folder
    ]

    def built(*_: object, **__: object) -> None:
        raise AssertionError("the start built the plugin again")

    monkeypatch.setattr("solarr.plugins.managed.startup.rebuild", built)
    prepared = prepare(root, environment=environment)

    assert prepared == PreparedFolders((sibling / "site",), ())
    assert read_list(root)["fast"].current.folder == f"fast/{sibling.name}"
    assert (root / old.folder).is_dir()


def test_check_refuses_to_build_a_plugin_id_another_plugin_provides(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    wheels = tmp_path / "wheels"
    old_wheel = dependency_wheel(wheels, "fast-dep", "1.0", compiled=True, python=OTHER_PYTHON)
    dependency_wheel(wheels, "fast-dep", "1.0", compiled=True)
    sources = tmp_path / "sources"
    project = write_plugin(sources, name="fast", plugin_id="test.shared", requires=["fast-dep"])
    old = install_by_hand(
        root,
        project,
        environment,
        python=OTHER_PYTHON,
        dependencies=[old_wheel],
        lock=lock_text(old_wheel),
    )
    other = install_by_hand(
        root, write_plugin(sources, name="other", plugin_id="test.shared"), environment
    )
    write_list(root, {"fast": ManagedPlugin("fast", old), "other": ManagedPlugin("other", other)})

    def built() -> set[str]:  # loading a plugin may write __pycache__
        return {key for key in tree(root) if key != ".lock" and "__pycache__" not in key}

    before = built()

    status, out, err = check(environment)

    assert status == 1, err
    results = {item["name"]: item for item in cast(list[dict[str, object]], out)}
    assert results["other"] == {"name": "other", "ok": True, "reason": None}
    assert results["fast"]["ok"] is False
    assert "test.shared is already provided by managed plugin other" in str(
        results["fast"]["reason"]
    )
    assert built() == before  # nothing for the next start to pick up


def test_rebuilding_a_missing_folder_refuses_an_id_another_plugin_took_meanwhile(
    tmp_path: Path, project: Path, root: Path, environment: dict[str, str]
) -> None:
    assert add(project, environment, "--yes")[0] == 0
    mine = read_list(root)["my-plugin"]
    shutil.rmtree(root / mine.current.folder)
    other = write_plugin(tmp_path / "other", name="other-plugin", plugin_id="test.mine")
    assert add(other, environment, "--yes")[0] == 0  # the missing folder provides nothing
    before = (root / LIST_NAME).read_bytes()

    status, _, err = update(environment, "my-plugin")

    assert status == 1
    assert "test.mine is already provided by managed plugin other-plugin" in err
    assert (root / LIST_NAME).read_bytes() == before

    prepared = prepare(root, environment=environment)

    assert prepared.folders == (site(root, read_list(root)["other-plugin"].current),)
    [problem] = prepared.problems
    assert problem.source == "my-plugin"
    assert "test.mine is already provided by managed plugin other-plugin" in problem.message
