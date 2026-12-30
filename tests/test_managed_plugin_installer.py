"""Installing a fetched plugin into its own folder with uv."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import sysconfig
import tarfile
from collections.abc import Mapping
from dataclasses import asdict
from importlib.metadata import (
    Distribution,
    PathDistribution,
    distributions,
    packages_distributions,
    version,
)
from pathlib import Path
from time import monotonic
from typing import cast, override

import pytest
from packaging.utils import canonicalize_name

from solarr.plugins.managed import installer
from solarr.plugins.managed.installer import (
    SHARED_PACKAGES,
    InstallError,
    Prepared,
    install,
    provided,
    relock,
    unmet_requirements,
)
from solarr.plugins.managed.records import ManagedPlugin, read_list, site, write_list
from solarr.plugins.managed.sources import SourceError, parse_source, select
from tests.managed_plugin_sources import (
    dependency_wheel,
    git_repository,
    lock_text,
    offline_environment,
    run_git,
    write_plugin,
)

CONTRACT = "solarr-plugin-api @ git+https://plugins.test/solarr#subdirectory=packages/plugin-api"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A plugin folder that already holds something an install must not touch."""
    root = tmp_path / "plugins"
    write_list(root, {})
    return root


@pytest.fixture
def wheels(tmp_path: Path) -> Path:
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    return wheels


@pytest.fixture
def environment(tmp_path: Path, wheels: Path) -> dict[str, str]:
    """uv finds packages in ``wheels`` and nowhere else."""
    return offline_environment(tmp_path, wheels)


def install_from(
    root: Path,
    address: Path | str,
    environment: Mapping[str, str],
    *,
    taken: Mapping[str, str] | None = None,
    lock: str | None = None,
) -> Prepared:
    source = parse_source(str(address))
    selected = select(source, environment)
    return install(root, source, selected, environment=environment, taken=taken or {}, lock=lock)


def contents(folder: Path) -> dict[str, bytes | None]:
    return {
        str(path.relative_to(folder)): path.read_bytes() if path.is_file() else None
        for path in folder.rglob("*")
    }


def installed_names(folder: Path) -> set[str]:
    return {canonicalize_name(item.name) for item in distributions(path=[str(folder)])}


def source_archive(directory: Path, name: str) -> Path:
    archive = directory / f"{name}-1.0.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for path, text in {
            "PKG-INFO": f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n",
            "pyproject.toml": f'[project]\nname = "{name}"\nversion = "1.0"\n',
        }.items():
            member = tarfile.TarInfo(f"{name}-1.0/{path}")
            member.size = len(text)
            tar.addfile(member, io.BytesIO(text.encode()))
    return archive


# Installing


def test_plugin_and_dependency_are_installed(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    dependency_wheel(wheels, "greeting", "1.2")
    project = write_plugin(
        tmp_path,
        name="my-plugin",
        version="1.0.1",
        plugin_id="test.mine",
        requires=["greeting>=1"],
        body="from greeting import VERSION\n\ndef probe_message():\n    return VERSION\n",
    )

    prepared = install_from(root, project, environment)

    assert prepared.name == "my-plugin"
    assert [(item.group, item.manifest.plugin_id) for item in prepared.provides] == [
        ("solarr.notifiers", "test.mine")
    ]
    record = prepared.install
    assert (record.source, record.ref, record.version) == (str(project), None, "1.0.1")
    assert record.identity == select(parse_source(str(project)), {}).identity
    assert record.python == f"cp{sys.version_info.major}{sys.version_info.minor}"
    assert record.platform == sysconfig.get_platform()
    assert not record.compiled
    assert record.lock.startswith("greeting==1.2")
    assert "--hash=sha256:" in record.lock
    assert str(tmp_path) not in record.lock

    folder = root / record.folder
    assert folder.parent == root / "my-plugin"
    assert installed_names(site(root, record)) == {"my-plugin", "greeting"}
    assert [path.name for path in (folder / "wheel").iterdir()] == [
        "my_plugin-1.0.1-py3-none-any.whl"
    ]
    assert json.loads((folder / "install.json").read_text()) == asdict(record)
    assert {path.name for path in folder.iterdir()} == {"site", "wheel", "install.json"}
    assert {path.name for path in root.iterdir()} == {"plugins.json", "my-plugin"}
    assert provided(site(root, record)) == prepared.provides


def test_git_source_is_recorded_without_its_ref(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    repository = tmp_path / "example"
    write_plugin(repository / "plugins", name="inner", plugin_id="test.inner")
    environment |= git_repository(repository, ["v1.0.0"])
    # A git hook sets these for the repository it runs in.
    environment |= {"GIT_DIR": str(tmp_path / "elsewhere"), "GIT_WORK_TREE": str(tmp_path)}

    address = "https://plugins.test/example@v1.0.0#subdirectory=plugins/inner"
    record = install_from(root, address, environment).install

    assert record.source == "https://plugins.test/example#subdirectory=plugins/inner"
    assert record.ref == "v1.0.0"
    assert record.identity == run_git(repository, "rev-parse", "v1.0.0")


def test_shared_packages_are_never_installed(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    dependency_wheel(wheels, "helper", "1.0", requires=["solarr-plugin-api", "pydantic>=2"])
    project = write_plugin(
        tmp_path, name="example", plugin_id="test.example", requires=[CONTRACT, "helper"]
    )

    record = install_from(root, project, environment).install

    assert installed_names(site(root, record)) == {"example", "helper"}
    assert unmet_requirements(site(root, record)) == ()


def test_inactive_requirements_are_ignored(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(
        tmp_path,
        name="example",
        plugin_id="test.example",
        requires=["absent; python_version < '3'", "solarr; extra == 'host'"],
    )
    assert install_from(root, project, environment).install.lock == ""


@pytest.mark.parametrize("compiled", [False, True])
def test_compiled_follows_the_wheel_tags(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str], compiled: bool
) -> None:
    dependency_wheel(wheels, "speedup", "1.0", compiled=compiled)
    project = write_plugin(tmp_path, name="example", plugin_id="test.example", requires=["speedup"])
    assert install_from(root, project, environment).install.compiled is compiled


def test_same_install_is_reused_and_another_lock_gets_its_own_folder(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str]
) -> None:
    dependency_wheel(wheels, "greeting", "1.0")
    project = write_plugin(
        tmp_path, name="example", plugin_id="test.example", requires=["greeting"]
    )
    first = install_from(root, project, environment)
    before = contents(root)

    assert install_from(root, project, environment) == first
    assert contents(root) == before

    dependency_wheel(wheels, "greeting", "2.0")
    # The recorded lock decides, not what is newest now.
    assert install_from(root, project, environment, lock=first.install.lock) == first
    assert contents(root) == before

    second = install_from(root, project, environment)
    assert second.install.lock.startswith("greeting==2.0")
    assert second.install.folder != first.install.folder
    after = contents(root)
    assert {path: after[path] for path in before} == before


# Refusing


@pytest.mark.parametrize(
    ("requires", "message"),
    [
        (["solarr"], r"solarr \(.*itself"),
        (["pydantic>=99"], rf"pydantic>=99 \(Solarr has {version('pydantic')}\)"),
        (["wants-pydantic"], rf"pydantic>=99 \(Solarr has {version('pydantic')}\)"),
        (["wants-solarr"], r"solarr \(.*itself"),
        # Solarr's pydantic stands in for the package, not for what its extra adds.
        (["pydantic[email]"], "email-validator"),
        (["only-source"], "no ready-made wheel.*only-source"),
        (["absent"], "absent"),
        # Refused before anything is resolved, or the absent package would be named.
        (["absent", "solarr"], r"solarr \(.*itself"),
        (["absent", "pydantic>=99"], r"pydantic>=99 \(Solarr has"),
        (["not a requirement"], "unreadable requirement"),
    ],
)
def test_unacceptable_dependency_is_refused(
    tmp_path: Path,
    root: Path,
    wheels: Path,
    environment: dict[str, str],
    requires: list[str],
    message: str,
) -> None:
    dependency_wheel(wheels, "wants-pydantic", "1.0", requires=["pydantic>=99"])
    dependency_wheel(wheels, "wants-solarr", "1.0", requires=["solarr"])
    source_archive(wheels, "only-source")
    project = write_plugin(tmp_path, name="example", plugin_id="test.example", requires=requires)
    before = contents(root)

    with pytest.raises(InstallError, match=f"(?s){message}"):
        install_from(root, project, environment)

    assert contents(root) == before


def test_dependency_addressed_as_a_source_archive_is_refused(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    archive = source_archive(tmp_path, "direct")
    project = write_plugin(
        tmp_path,
        name="example",
        plugin_id="test.example",
        requires=[f"direct @ {archive.as_uri()}"],
    )
    before = contents(root)
    with pytest.raises(InstallError, match="no ready-made wheel"):
        install_from(root, project, environment)
    assert contents(root) == before


@pytest.mark.parametrize(
    ("file", "old", "new", "message"),
    [
        ("pyproject.toml", "solarr.notifiers", "other.group", "no Solarr plugin"),
        (
            "src/example.py",
            "class Adapter",
            "import absent\n\nclass Adapter",
            "example.*No module named 'absent'",
        ),
        (
            "src/example.py",
            "class Adapter",
            "raise ValueError('x' * 5000 + 'end\\nmore')\n\nclass Adapter",
            "ValueError: x{100,400}$",
        ),
        ("src/example.py", "\n        1,\n", "\n        99,\n", "contract version 99"),
        ("build_backend.py", "def build_wheel", "def no_build_wheel", "could not be built"),
    ],
)
def test_unusable_plugin_is_refused(
    tmp_path: Path,
    root: Path,
    environment: dict[str, str],
    file: str,
    old: str,
    new: str,
    message: str,
) -> None:
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")
    text = (project / file).read_text()
    assert old in text
    (project / file).write_text(text.replace(old, new, 1))
    before = contents(root)

    with pytest.raises(InstallError, match=message):
        install_from(root, project, environment)

    assert contents(root) == before


def test_definition_that_never_loads_is_refused_as_slow(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(installer, "_INSPECTION_SECONDS", 1.0)
    body = "import time\n\ntime.sleep(60)\n"
    project = write_plugin(tmp_path, name="example", plugin_id="test.example", body=body)
    before = contents(root)
    with pytest.raises(InstallError, match="example.*did not load within 1 s"):
        install_from(root, project, environment)
    assert contents(root) == before


def test_loading_the_definitions_ends_by_the_install_time_limit(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    body = "import time\n\ntime.sleep(60)\n"
    project = write_plugin(tmp_path, name="example", plugin_id="test.example", body=body)
    source = parse_source(str(project))

    started = monotonic()
    with pytest.raises(InstallError, match="did not load within"):
        install(
            root, source, select(source, environment), environment=environment, taken={}, timeout=4
        )
    elapsed = monotonic() - started

    assert elapsed < 6, f"the install took {elapsed:.1f} s"


def test_taken_plugin_id_is_refused(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")
    before = contents(root)
    with pytest.raises(InstallError, match="test.example.*other-plugin"):
        install_from(root, project, environment, taken={"test.example": "other-plugin"})
    assert contents(root) == before


def test_plugin_on_the_previous_contract_is_installed(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(installer, "CONTRACT_VERSION", 2)
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")

    prepared = install_from(root, project, environment)

    assert [item.manifest.contract_version for item in prepared.provides] == [1]


def test_plugin_on_a_newer_contract_names_the_versions_supported(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(installer, "CONTRACT_VERSION", 3)
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")
    with pytest.raises(InstallError, match="contract version 1; this Solarr supports 2 and 3$"):
        install_from(root, project, environment)


def test_plugin_id_provided_twice_is_refused(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")
    entry = 'example = "example:definition"\n'
    text = (project / "pyproject.toml").read_text()
    assert entry in text
    (project / "pyproject.toml").write_text(text.replace(entry, f"{entry}again-{entry}"))
    with pytest.raises(InstallError, match="test.example.*twice"):
        install_from(root, project, environment)


@pytest.mark.parametrize("requires", [[], ["colorsys"]])
def test_module_hiding_the_standard_library_is_refused(
    tmp_path: Path, root: Path, wheels: Path, environment: dict[str, str], requires: list[str]
) -> None:
    dependency_wheel(wheels, "colorsys", "1.0")
    name = "example" if requires else "json"
    project = write_plugin(tmp_path, name=name, plugin_id="test.example", requires=requires)
    before = contents(root)
    with pytest.raises(
        InstallError, match=f"{requires[0] if requires else name}.*standard library"
    ):
        install_from(root, project, environment)
    assert contents(root) == before


def test_failed_fetch_leaves_nothing(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")
    environment |= git_repository(project, [])
    before = contents(root)
    with pytest.raises(SourceError):
        install_from(root, f"https://plugins.test/example@{'0' * 40}", environment)
    assert contents(root) == before


def test_missing_uv_is_named(tmp_path: Path, root: Path, environment: dict[str, str]) -> None:
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")
    before = contents(root)
    with pytest.raises(InstallError, match="^uv was not found; "):
        install_from(root, project, {**environment, "PATH": str(tmp_path)})
    assert contents(root) == before


def test_time_limit_stops_the_install(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    project = write_plugin(tmp_path, name="example", plugin_id="test.example")
    with (project / "build_backend.py").open("a") as handle:
        handle.write("\nimport time\ntime.sleep(60)\n")
    source = parse_source(str(project))
    before = contents(root)
    with pytest.raises(InstallError, match="longer than 1 s"):
        install(root, source, select(source, {}), environment=environment, taken={}, timeout=1.0)
    assert contents(root) == before


# Publishing


def test_failure_after_the_rename_leaves_the_list_as_it_was(
    tmp_path: Path, root: Path, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    first = install_from(
        root, write_plugin(tmp_path, name="first", plugin_id="test.first"), environment
    )
    write_list(root, {"first": ManagedPlugin("first", first.install)})
    listed = read_list(root)
    sync = installer.sync_path

    def fail_once_renamed(path: Path) -> None:
        if path == root / "second":
            raise OSError("disk failure")
        sync(path)

    monkeypatch.setattr(installer, "sync_path", fail_once_renamed)
    project = write_plugin(tmp_path, name="second", plugin_id="test.second")
    with pytest.raises(OSError, match="disk failure"):
        install_from(root, project, environment)

    assert read_list(root) == listed
    [published] = (root / "second").iterdir()
    assert (published / "install.json").is_file()
    assert not list(root.glob(".staging-*"))

    synced: list[Path] = []

    def record(path: Path) -> None:
        synced.append(path)
        sync(path)

    # The failed sync may have left the rename in memory only: the retry repeats it.
    monkeypatch.setattr(installer, "sync_path", record)
    again = install_from(root, project, environment)
    assert root / again.install.folder == published
    assert synced == [root / "second", root]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("version", "1.0/../../../escaped"),
        ("version", "../escaped"),
        ("version", " 1.0"),
        ("name", "../escaped"),
    ],
)
def test_a_name_or_version_that_is_not_one_is_refused_before_any_folder_is_made(
    tmp_path: Path,
    root: Path,
    environment: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    project = write_plugin(tmp_path, name="sneaky", plugin_id="test.sneaky")
    found = installer.distributions

    class Forged(PathDistribution):
        @property
        @override
        def name(self) -> str:
            return value if field == "name" else super().name

        @property
        @override
        def version(self) -> str:
            return value if field == "version" else super().version

    def forged(*, path: list[str]) -> list[Distribution]:
        if path[0].endswith(".whl"):
            [real] = found(path=path)
            return [Forged(cast(PathDistribution, real)._path)]
        return list(found(path=path))

    monkeypatch.setattr(installer, "distributions", forged)
    before = contents(tmp_path)

    with pytest.raises(InstallError, match=f"not a valid {field}"):
        install_from(root, project, environment)

    assert contents(tmp_path) == before


# Shared packages


def test_shared_packages_cover_what_the_worker_loads(tmp_path: Path) -> None:
    """A worker started from the `solarr` command holds only shared packages and Solarr."""
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    (plugin / "probe_plugin.py").write_text(
        "import json\n"
        "import sys\n"
        "LOADED = sorted(sys.modules)\n"
        "def factory(configuration):\n"
        "    with open(configuration['out'], 'w') as file:\n"
        "        json.dump(LOADED, file)\n"
        "    return object()\n"
    )
    # Like the console script: run by path, importing the CLI at the top.
    command = tmp_path / "solarr"
    command.write_text(
        "import sys\n"
        "from solarr_cli import main\n"
        "from solarr.plugins.channel import Generation, ProcessPluginChannel\n"
        "from solarr.plugins.discovery import FactoryReference\n"
        "if __name__ == '__main__':\n"
        "    channel = ProcessPluginChannel()\n"
        "    try:\n"
        "        reference = FactoryReference('probe_plugin', 'factory', sys.argv[1])\n"
        "        channel.activate(Generation('probe'), reference, {'out': sys.argv[2]}, 'notifier')\n"
        "    finally:\n"
        "        channel.shutdown()\n"
    )
    out = tmp_path / "loaded.json"
    subprocess.run(
        [sys.executable, str(command), str(plugin), str(out)],
        check=True,
        cwd=tmp_path,
        timeout=60,
    )
    loaded = cast(list[str], json.loads(out.read_text()))
    modules = (
        {
            name.partition(".")[0]
            for name in loaded
            # The plugin's own module, the platform's generated stdlib configuration
            # and the startup hooks `site` imports when the interpreter has them.
            if name not in ("__main__", "__mp_main__", "probe_plugin")
            and name.partition(".")[0] not in ("sitecustomize", "usercustomize")
            and not name.startswith("_sysconfigdata_")
        }
        - sys.stdlib_module_names
        - set(sys.builtin_module_names)
    )
    assert "pydantic" in modules
    owners = packages_distributions()
    loaded_from: dict[str, str] = {}
    for module in modules:
        # Workspace packages are editable installs, which list no modules.
        for owner in owners.get(module) or [module]:
            loaded_from[module] = canonicalize_name(owner)
    assert {
        module: owner
        for module, owner in loaded_from.items()
        if owner not in SHARED_PACKAGES | {"solarr"}
    } == {}


def test_relock_refuses_a_kept_version_served_with_a_file_not_recorded(
    wheels: Path, environment: dict[str, str]
) -> None:
    recorded = dependency_wheel(wheels, "dep", "1.0")
    dependency_wheel(wheels, "dep", "1.0", compiled=True, marker="TAMPERED = True\n")

    old = lock_text(recorded)

    # Its recorded file fits this Python, so only that file may be installed.
    assert relock(old, ["dep"], environment=environment, fitting=["dep"]) == old


def offering(monkeypatch: pytest.MonkeyPatch, lock: str) -> None:
    """Make uv offer exactly ``lock``, as an index that lists every file of a version does."""

    def compiled(*_: object) -> str:
        return lock

    monkeypatch.setattr(installer._Uv, "_compile", compiled)


def test_relock_takes_a_new_file_listed_beside_a_recorded_one_that_does_not_fit(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str]
) -> None:
    # A PEP 503 index lists every file of the version: the cp311 one recorded and
    # a cp312 one published since.
    offering(monkeypatch, "dep==1.0 \\\n    --hash=sha256:aaa \\\n    --hash=sha256:bbb\n")

    lock = relock(
        "dep==1.0 \\\n    --hash=sha256:aaa\n", ["dep"], environment=environment, fitting=()
    )

    assert lock == "dep==1.0 \\\n    --hash=sha256:aaa \\\n    --hash=sha256:bbb\n"


def test_relock_lists_only_the_recorded_files_of_a_package_whose_recorded_file_fits(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str]
) -> None:
    offering(monkeypatch, "dep==1.0 \\\n    --hash=sha256:aaa \\\n    --hash=sha256:ccc\n")

    lock = relock(
        "dep==1.0 \\\n    --hash=sha256:aaa\n", ["dep"], environment=environment, fitting=["dep"]
    )

    assert lock == "dep==1.0 \\\n    --hash=sha256:aaa\n"


def test_relock_refuses_a_file_not_recorded_offered_beside_a_recorded_one(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str]
) -> None:
    # Without `fitting`, which recorded files fit this Python is not known.
    offering(monkeypatch, "dep==1.0 \\\n    --hash=sha256:aaa \\\n    --hash=sha256:bbb\n")

    with pytest.raises(InstallError, match="dep 1.0"):
        relock("dep==1.0 \\\n    --hash=sha256:aaa\n", ["dep"], environment=environment)


def test_relock_accepts_a_new_file_for_this_python_when_no_recorded_one_fits(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str]
) -> None:
    offering(monkeypatch, "dep==1.0 \\\n    --hash=sha256:bbb\n")

    lock = relock("dep==1.0 \\\n    --hash=sha256:aaa\n", ["dep"], environment=environment)

    assert lock == "dep==1.0 \\\n    --hash=sha256:aaa \\\n    --hash=sha256:bbb\n"


def test_each_definition_loads_within_what_is_left_of_the_install_time(
    tmp_path: Path, root: Path, environment: dict[str, str]
) -> None:
    # Two definitions in one slow module: each loads in a child of its own.
    body = "import time\n\ntime.sleep(2.5)\n\ndef probe_message():\n    return 'ready'\n"
    project = write_plugin(
        tmp_path, name="example", plugin_id="test.example", body=body, also=["test.second"]
    )
    source = parse_source(str(project))

    started = monotonic()
    with pytest.raises(InstallError, match="did not load within"):
        install(
            root, source, select(source, environment), environment=environment, taken={}, timeout=4
        )
    elapsed = monotonic() - started

    assert elapsed < 5, f"the install took {elapsed:.1f} s"
