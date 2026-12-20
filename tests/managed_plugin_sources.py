"""Throwaway plugin projects, git repositories and wheels for the managed-plugin tests.

Each project carries its own build backend, so building one needs no package
index.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import sysconfig
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from zipfile import ZipFile

from packaging.utils import parse_wheel_filename

from solarr.managed_plugins.records import Install, folder_name
from solarr.managed_plugins.sources import parse_source, select

THIS_PYTHON = f"cp{sys.version_info.major}{sys.version_info.minor}"
#: A Python version other than the one running the tests.
OTHER_PYTHON = "cp311" if THIS_PYTHON != "cp311" else "cp313"

_BACKEND = '''\
"""A build backend for one pure-Python project, using only the standard library."""

import tomllib
from pathlib import Path
from zipfile import ZipFile


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    project = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    stem = f"{project['name'].replace('-', '_')}-{project['version']}"
    info = f"{stem}.dist-info"
    metadata = ["Metadata-Version: 2.1", f"Name: {project['name']}"]
    metadata.append(f"Version: {project['version']}")
    metadata += [f"Requires-Dist: {item}" for item in project["dependencies"]]
    entry_points = []
    for group, entries in project["entry-points"].items():
        entry_points.append(f"[{group}]")
        entry_points += [f"{name} = {value}" for name, value in entries.items()]
    files = {path.name: path.read_text() for path in Path("src").glob("*.py")}
    files[f"{info}/METADATA"] = "\\n".join(metadata) + "\\n"
    files[f"{info}/WHEEL"] = (
        "Wheel-Version: 1.0\\nGenerator: test\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n"
    )
    files[f"{info}/entry_points.txt"] = "\\n".join(entry_points) + "\\n"
    record = "".join(f"{name},,\\n" for name in [*files, f"{info}/RECORD"])
    files[f"{info}/RECORD"] = record
    wheel = f"{stem}-py3-none-any.whl"
    with ZipFile(Path(wheel_directory) / wheel, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return wheel
'''

_PROBE_BODY = """\
def probe_message():
    return "ready"
"""

_NOTIFIER = """\
from solarr_plugin_api import (
    NOTIFIER_KIND,
    ConfigField,
    NotifierDefinition,
    PluginManifest,
    ProbeResult,
)

{body}

class Adapter:
    def __init__(self, configuration):
        pass

    def probe(self):
        return ProbeResult(True, probe_message())

    def notify(self, event):
        pass


def convert(from_version, configuration, /):
    return dict(configuration)
"""

_DEFINITION = """
{variable} = NotifierDefinition(
    PluginManifest(
        {plugin_id!r},
        1,
        {version!r},
        {settings_version},
        frozenset({{"probe"}}),
        {fields},
        kind=NOTIFIER_KIND,
        display_name={name!r},
    ),
    Adapter,
    upgrade_configuration={upgrade},
)
"""


def write_plugin(
    root: Path,
    *,
    name: str,
    version: str = "1.0.0",
    plugin_id: str,
    requires: Sequence[str] = (),
    body: str | None = None,
    also: Sequence[str] = (),
    settings_version: int = 1,
    fields: str = "()",
    converts: bool = False,
) -> Path:
    """Write a notifier project under ``root`` and return its folder.

    Its one module is ``name`` with underscores and its entry point is ``name``.
    ``body`` is module source placed before the notifier; it defines
    ``probe_message()``, the text the notifier's probe answers with. Each
    plugin ID in ``also`` is one more notifier, with entry point ``name-N``.
    ``fields`` is the source of the settings fields, a tuple of ``ConfigField``;
    ``converts`` declares a settings conversion.
    """

    project = root / name
    module = name.replace("-", "_")
    (project / "src").mkdir(parents=True)
    (project / "build_backend.py").write_text(_BACKEND)
    definitions = [("definition", plugin_id)]
    definitions += [(f"definition_{number}", item) for number, item in enumerate(also, 1)]
    source = _NOTIFIER.format(body=_PROBE_BODY if body is None else body)
    for variable, identifier in definitions:
        source += _DEFINITION.format(
            variable=variable,
            plugin_id=identifier,
            version=version,
            settings_version=settings_version,
            fields=fields,
            name=name,
            upgrade="convert" if converts else "None",
        )
    (project / "src" / f"{module}.py").write_text(source)
    extra = "".join(
        f'{name}-{number} = "{module}:definition_{number}"\n' for number in range(1, len(also) + 1)
    )
    dependencies = ", ".join(f'"{item}"' for item in requires)
    (project / "pyproject.toml").write_text(f"""\
[project]
name = "{name}"
version = "{version}"
requires-python = ">=3.12"
dependencies = [{dependencies}]

[project.entry-points."solarr.notifiers"]
{name} = "{module}:definition"
{extra}
[build-system]
requires = []
build-backend = "build_backend"
backend-path = ["."]
""")
    return project


def dependency_wheel(
    directory: Path,
    name: str,
    version: str,
    *,
    compiled: bool = False,
    requires: Sequence[str] = (),
    python: str | None = None,
    marker: str = "",
) -> Path:
    """Write a wheel with one module, which holds its own ``VERSION``.

    ``compiled`` only tags it for this Python and processor, or for ``python``
    (``"cp311"``); nothing is compiled. ``marker`` is one more line in the module,
    so that two wheels of one version can differ.
    """

    module = name.replace("-", "_")
    python = python or THIS_PYTHON
    platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
    tag = f"{python}-{python}-{platform}" if compiled else "py3-none-any"
    info = f"{module}-{version}.dist-info"
    metadata = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    metadata += [f"Requires-Dist: {item}" for item in requires]
    files = {
        f"{module}.py": f"VERSION = {version!r}\n{marker}",
        f"{info}/METADATA": "\n".join(metadata) + "\n",
        f"{info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: test\n"
            f"Root-Is-Purelib: {str(not compiled).lower()}\nTag: {tag}\n"
        ),
    }
    files[f"{info}/RECORD"] = "".join(f"{path},,\n" for path in [*files, f"{info}/RECORD"])
    directory.mkdir(parents=True, exist_ok=True)
    wheel = directory / f"{module}-{version}-{tag}.whl"
    with ZipFile(wheel, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return wheel


def offline_environment(directory: Path, wheels: Path) -> dict[str, str]:
    """An environment in which uv finds packages in ``wheels`` and nowhere else."""
    # uv reads no UV_NO_INDEX variable; only a setting or a flag turns the index off.
    configuration = directory / "uv.toml"
    configuration.write_text(f"no-index = true\nfind-links = [{json.dumps(str(wheels))}]\n")
    return {**os.environ, "UV_CONFIG_FILE": str(configuration)}


def run_git(project: Path, *arguments: str) -> str:
    """Run git in ``project``, untouched by the machine's configuration or a calling hook."""

    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.test")
    return subprocess.run(
        ["git", *identity, *arguments],
        cwd=project,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def git_repository(project: Path, tags: Sequence[str]) -> dict[str, str]:
    """Commit ``project`` on ``main`` and return the environment that serves it.

    Each tag gets a commit of its own, in order, and one untagged commit follows,
    so the default branch is never at a release. Call it again after an edit to
    publish more tags. With the returned variables git finds the repository at
    ``https://plugins.test/<folder name>``.
    """

    if not (project / ".git").exists():
        run_git(project, "init", "--quiet", "--initial-branch=main")
    run_git(project, "add", "--all")
    for tag in tags:
        run_git(project, "commit", "--quiet", "--allow-empty", f"--message=Release {tag}")
        run_git(project, "tag", tag)
    run_git(project, "commit", "--quiet", "--allow-empty", "--message=Continue")
    return git_address(f"https://plugins.test/{project.name}", project.as_uri())


def git_address(address: str, target: str) -> dict[str, str]:
    """Variables that make git, with no other configuration, read ``address`` from ``target``."""

    return {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{target}.insteadOf",
        "GIT_CONFIG_VALUE_0": address,
    }


def lock_text(*wheels: Path) -> str:
    """The lock `uv pip compile --generate-hashes` writes for exactly these wheels."""

    hashes: dict[str, list[str]] = {}
    for wheel in wheels:
        name, version, _, _ = parse_wheel_filename(wheel.name)
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        hashes.setdefault(f"{name}=={version}", []).append(f"    --hash=sha256:{digest}")
    return "".join(
        " \\\n".join([pin, *sorted(items)]) + "\n" for pin, items in sorted(hashes.items())
    )


def install_by_hand(
    root: Path,
    project: Path,
    environment: Mapping[str, str],
    *,
    python: str = THIS_PYTHON,
    dependencies: Sequence[Path] = (),
    lock: str = "",
    version: str = "1.0.0",
) -> Install:
    """Publish an install of ``project`` as ``plugin add`` would have on ``python``.

    The plugin's wheel is kept in the folder and every wheel is unpacked into
    ``site``, so it can be made for a Python other than this one.
    """

    identity = select(parse_source(str(project)), {}).identity
    platform = sysconfig.get_platform()
    folder = f"{project.name}/{folder_name(version, identity, python, platform, lock)}"
    target = root / folder
    subprocess.run(
        ["uv", "build", "--wheel", "--no-create-gitignore", "--python", sys.executable]
        + ["--out-dir", str(target / "wheel"), str(project)],
        env=dict(environment),
        check=True,
        capture_output=True,
    )
    for wheel in [*(target / "wheel").glob("*.whl"), *dependencies]:
        with ZipFile(wheel) as archive:
            archive.extractall(target / "site")
    record = Install(
        source=str(project),
        ref=None,
        version=version,
        identity=identity,
        folder=folder,
        python=python,
        platform=platform,
        compiled=any(not item.name.endswith("-none-any.whl") for item in dependencies),
        lock=lock,
    )
    (target / "install.json").write_text(json.dumps(asdict(record), indent=2) + "\n")
    return record


def retag(wheel: Path, python: str) -> Path:
    """Replace ``wheel`` with a copy tagged as compiled for ``python`` on this processor."""

    platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
    tag = f"{python}-{python}-{platform}"
    name, version, _, _ = parse_wheel_filename(wheel.name)
    copy = wheel.with_name(f"{str(name).replace('-', '_')}-{version}-{tag}.whl")
    with ZipFile(wheel) as source, ZipFile(copy, "w") as target:
        for item in source.namelist():
            data = source.read(item)
            if item.endswith(".dist-info/WHEEL"):
                data = re.sub(rb"Tag: .*", f"Tag: {tag}".encode(), data)
            target.writestr(item, data)
    wheel.unlink()
    return copy
