"""Install a plugin, with its own dependencies, into an immutable folder.

Everything happens in a staging folder inside the plugin folder, and uv is the
only installer. The finished folder is renamed into place after every check has
passed. Recording it in the list is the caller's job.
"""

import json
import logging
import os
import pkgutil
import re
import shutil
import subprocess
import sys
import sysconfig
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
from functools import cache
from importlib.metadata import Distribution, PackageNotFoundError, distribution, distributions
from pathlib import Path
from platform import python_version
from tempfile import TemporaryDirectory
from time import monotonic

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import Tag, parse_tag, sys_tags
from packaging.utils import InvalidWheelFilename, canonicalize_name, parse_wheel_filename
from packaging.version import InvalidVersion, Version

from solarr.plugins.discovery import describe, inspect_entry_point
from solarr.plugins.managed.records import (
    Install,
    ManagedPlugin,
    PluginListError,
    folder_name,
    read_install,
    site,
    sync_path,
)
from solarr.plugins.managed.sources import (
    Selected,
    Source,
    SourceError,
    fetch,
    parse_source,
    run_tool,
    select,
)
from solarr.plugins.registry import (
    CONTRACT_VERSION,
    INSTALLED_KINDS,
    contract_support,
    supported_contracts,
)
from solarr_plugin_api import PluginManifest

logger = logging.getLogger(__name__)

#: The CPython this Solarr runs on, as install records name it: "cp312".
PYTHON = f"cp{sys.version_info.major}{sys.version_info.minor}"
_INSPECTION_SECONDS = 15.0
_CONTRACT_PACKAGE = "solarr-plugin-api"
#: Solarr's worker has loaded its own copy of these before any plugin, so a
#: plugin's folder never holds them and its ranges are checked against Solarr's.
SHARED_PACKAGES: frozenset[str] = frozenset(
    {
        _CONTRACT_PACKAGE,
        "pydantic",
        "pydantic-core",
        "typing-extensions",
        "annotated-types",
        "typing-inspection",
    }
)
_HOST_PACKAGE = "solarr"
_NO_WHEEL = re.compile(
    r"has no (?:usable )?wheels|building (?:from source|source distributions) is disabled",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ProvidedPlugin:
    group: str
    manifest: PluginManifest
    #: Whether it declares a settings conversion.
    converts: bool


@dataclass(frozen=True, slots=True)
class Prepared:
    name: str
    install: Install
    provides: tuple[ProvidedPlugin, ...]


class InstallError(ValueError):
    """The plugin cannot be installed, or not with this version of Solarr."""


class CannotRebuild(InstallError):
    """The recorded install cannot be made again here; it must be restored or added again."""


class AlreadyListed(InstallError):
    """The built package has the name of a plugin the list already has."""

    def __init__(self, name: str) -> None:
        super().__init__(f"{name} is already installed")
        self.name = name


def install(
    root: Path,
    source: Source,
    selected: Selected,
    *,
    environment: Mapping[str, str],
    taken: Mapping[str, str],
    listed: Collection[str] = frozenset(),
    lock: str | None = None,
    timeout: float = 300.0,
) -> Prepared:
    """Install the selected version under `root`; the caller holds the plugin lock.

    `taken` maps a plugin ID to who provides it. A package named in `listed` is
    refused with AlreadyListed once it is built, before anything is downloaded
    or published. `lock` installs recorded
    dependencies instead of resolving them. An install that already exists is
    returned as it is. Raises SourceError, InstallError or, when the plugin
    folder cannot be written, OSError; the folder is then as it was, except that
    a finished install may remain, which no list names. Every step, fetching
    and loading the definitions included, ends by `timeout`.
    """
    deadline = monotonic() + timeout
    root = root.absolute()
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root, prefix=".staging-", ignore_cleanup_errors=True) as name:
        uv = _Uv(Path(name), environment, deadline, timeout)
        project = fetch(
            source, selected.identity, uv.staging / "source", environment, seconds=uv.remaining()
        )
        wheel = uv.build(project, uv.staging / "install" / "wheel")

        def locked(plugin: Distribution) -> str:
            return uv.resolve(_own_requirements(plugin)) if lock is None else lock

        return _complete(root, uv, wheel, source, selected.identity, locked, taken, listed)


def rebuild(
    root: Path,
    plugin: ManagedPlugin,
    *,
    environment: Mapping[str, str],
    timeout: float,
    taken: Mapping[str, str] | None = None,
) -> Install:
    """Install `plugin`'s current version again for this Python, beside its other folders.

    The caller holds the plugin lock and records the result. The plugin's wheel
    comes from its folder when it fits this Python, else from its source at the
    recorded commit or contents. On the Python and processor it was installed
    for, the recorded lock is used exactly; on another, it is relocked, and the
    log names each version that changed. `taken` maps a plugin ID to who
    provides it, as for `install`. Raises like `install`.
    """
    record = plugin.current
    deadline = monotonic() + timeout
    root = root.absolute()
    source = replace(parse_source(record.source), ref=record.ref)
    old = root / record.folder
    kept = sorted((old / "wheel").glob("*.whl")) if old.is_dir() else []
    same = (record.python, record.platform) == (PYTHON, sysconfig.get_platform())
    fitting = None if same else _fitting(old, record)
    with TemporaryDirectory(dir=root, prefix=".staging-", ignore_cleanup_errors=True) as name:
        uv = _Uv(Path(name), environment, deadline, timeout)
        destination = uv.staging / "install" / "wheel"
        if len(kept) == 1 and _wheel_fits(kept[0]):
            destination.mkdir(parents=True)
            wheel = Path(shutil.copy2(kept[0], destination))
        else:
            if not old.is_dir():
                why = "its folder is missing"
            elif kept:
                why = "the wheel kept in its folder is for another Python or processor"
            else:
                why = "its folder keeps no wheel"
            project = _fetch_recorded(source, record, uv, why)
            wheel = uv.build(project, destination)

        def locked(built: Distribution) -> str:
            if same:
                return record.lock
            wanted = [str(item) for item in _own_requirements(built)]
            return uv.relock(record.lock, wanted, fitting=fitting)

        prepared = _complete(
            root, uv, wheel, source, record.identity, locked, taken or {}, frozenset()
        )
    if prepared.name != plugin.name:
        raise InstallError(f"{source.address} now builds {prepared.name}, not {plugin.name}")
    folder = root / prepared.install.folder
    if (problem := fault(folder / "site")) is not None:
        raise InstallError(
            f"the install folder {folder} is damaged ({problem.reason});"
            " move it out of the plugin folder and try again"
        )
    if not same:
        _log_changes(plugin.name, record.lock, prepared.install.lock)
    return prepared.install


def _fetch_recorded(source: Source, record: Install, uv: "_Uv", why: str) -> Path:
    """The plugin's source as it was installed, or SourceError saying why it is needed."""
    needed = f"{why}, so its source is needed"
    try:
        present = select(source, uv.environment, deadline=uv.deadline) if source.is_local else None
        if present is not None and present.identity != record.identity:
            raise SourceError(
                f"{needed}, and {source.location} no longer has the contents it was installed from"
            )
        uv.check_time()
        return fetch(
            source, record.identity, uv.staging / "source", uv.environment, seconds=uv.remaining()
        )
    except SourceError as error:
        if str(error).startswith(needed):
            raise
        raise SourceError(f"{needed}: {error}") from error


def relock(
    old: str,
    site_requirements: Sequence[str],
    *,
    environment: Mapping[str, str],
    timeout: float = 120.0,
    fitting: Collection[str] | None = None,
) -> str:
    """Pin `site_requirements` again for this Python, keeping every version of `old` it can.

    Only for a changed Python or processor; `_Uv.relock` says what is checked.
    `fitting` names the packages whose recorded file fits this Python; None
    when that is not known.
    """
    with TemporaryDirectory(prefix="solarr-relock-") as name:
        uv = _Uv(Path(name), environment, monotonic() + timeout, timeout)
        return uv.relock(old, site_requirements, fitting=fitting)


class TakenIds:
    """The plugin IDs other managed plugins provide, each plugin's read once, when first needed.

    What a rebuild, or a folder used in place of a plugin's own, is refused, so that
    discovery does not switch off both copies of an ID.
    """

    def __init__(
        self, root: Path, plugins: Mapping[str, ManagedPlugin], *, deadline: float | None = None
    ) -> None:
        self._root = root
        self._plugins = dict(plugins)
        self._deadline = deadline
        self._read: dict[str, dict[str, str]] = {}

    def changed(self, plugin: ManagedPlugin) -> None:
        """`plugin` now uses its current install, which may provide other IDs."""
        self._plugins[plugin.name] = plugin
        self._read.pop(plugin.name, None)

    def besides(self, name: str) -> dict[str, str]:
        """Each plugin ID a managed plugin other than `name` provides, and which provides it."""
        found: dict[str, str] = {}
        for other, plugin in sorted(self._plugins.items()):
            if other == name:
                continue
            if other not in self._read:
                self._read[other] = managed_providers(
                    self._root, {other: plugin}, deadline=self._deadline
                )
            for plugin_id, who in self._read[other].items():
                found.setdefault(plugin_id, who)
        return found


def managed_providers(
    root: Path, plugins: Mapping[str, ManagedPlugin], *, deadline: float | None = None
) -> dict[str, str]:
    """The plugin IDs the current installs of `plugins` provide, and which provides each.

    A plugin whose folder is missing or broken provides nothing.
    """
    taken: dict[str, str] = {}
    for name, plugin in sorted(plugins.items()):
        folder = site(root, plugin.current)
        if not folder.is_dir():
            continue
        with suppress(InstallError):
            for item in provided(folder, deadline=deadline):
                taken.setdefault(item.manifest.plugin_id, f"managed plugin {name}")
    return taken


@dataclass(frozen=True, slots=True)
class Fault:
    """Why an install does not work with this Python and Solarr."""

    reason: str
    #: Whether installing the same version again, for this Python, could help.
    rebuildable: bool


def fault(folder: Path) -> Fault | None:
    """What keeps an install's `site` folder from working here; None when nothing does."""
    if not folder.is_dir():
        return Fault(f"its folder is missing: {folder}", rebuildable=True)
    try:
        packages = list(distributions(path=[str(folder)]))
        foreign = sorted(
            {str(package.name) for package in packages if not _installed_fits(package)}
        )
        if foreign:
            return Fault(
                "it holds compiled code for another Python or processor: " + ", ".join(foreign),
                rebuildable=True,
            )
        here = python_version()
        for package in packages:
            needs = package.metadata.get("Requires-Python")
            if needs and not SpecifierSet(needs).contains(here, prereleases=True):
                return Fault(f"{package.name} needs Python {needs}", rebuildable=True)
        unmet = _unmet(folder)
    except InstallError as error:
        return Fault(str(error), rebuildable=False)
    except Exception as error:  # noqa: BLE001 -- a damaged folder is a problem, not a crash
        return Fault(f"its folder cannot be read: {describe(error)}", rebuildable=False)
    # Solarr's own copies come with Solarr: building again cannot change them.
    shared = sorted(text for name, text in unmet if name in SHARED_PACKAGES | {_HOST_PACKAGE})
    if shared:
        return Fault(f"requirements that cannot be met: {'; '.join(shared)}", rebuildable=False)
    if unmet:
        texts = sorted(text for _, text in unmet)
        return Fault(f"requirements that cannot be met: {'; '.join(texts)}", rebuildable=True)
    return None


def usable(
    root: Path,
    install: Install,
    taken: Callable[[], Mapping[str, str]] | None = None,
    *,
    deadline: float | None = None,
) -> Install | None:
    """`install` when it works here, else another folder of the same version that does.

    The other folder is one with the same source and identity, read from its
    `install.json`, such as `plugin check` builds; one for this Python comes first.
    Like a rebuild, it is refused, with InstallError, a plugin ID `taken` maps to
    who provides it: an older `plugin check` built it without asking.
    """
    if fault(site(root, install)) is None:
        return install
    other = next(
        (other for other in siblings(root, install) if fault(site(root, other)) is None), None
    )
    if other is not None and taken is not None:
        folder = site(root, other)
        try:
            _refuse_taken(provided(folder, deadline=deadline), taken())
        except InstallError as error:
            raise InstallError(f"{folder.parent} cannot be used: {error}") from None
    return other


def siblings(root: Path, install: Install) -> list[Install]:
    """The other published folders of `install`'s source and identity, this Python's first."""
    plugin = (root / install.folder).parent
    try:
        entries = sorted(entry for entry in plugin.iterdir() if entry.is_dir())
    except OSError:
        return []
    found = []
    for entry in entries:
        name = f"{plugin.name}/{entry.name}"
        if name == install.folder:
            continue
        try:
            other = read_install(entry)
        except PluginListError:
            continue
        same = (other.source, other.ref, other.identity) == (
            install.source,
            install.ref,
            install.identity,
        )
        if same and other.folder == name:
            found.append(other)
    here = (PYTHON, sysconfig.get_platform())
    return sorted(found, key=lambda other: (other.python, other.platform) != here)


@cache
def _this_tags() -> frozenset[Tag]:
    return frozenset(sys_tags())


def _wheel_fits(wheel: Path) -> bool:
    try:
        tags = parse_wheel_filename(wheel.name)[3]
    except InvalidWheelFilename:
        return False
    return bool(tags & _this_tags())


def _installed_fits(package: Distribution) -> bool:
    """Whether an installed package's wheel tags fit this Python; untagged ones do."""
    tags = [
        line.removeprefix("Tag:").strip()
        for line in (package.read_text("WHEEL") or "").splitlines()
        if line.startswith("Tag:")
    ]
    return not tags or any(parse_tag(tag) & _this_tags() for tag in tags)


def _fitting(folder: Path, record: Install) -> frozenset[str]:
    """The packages whose recorded file fits this Python, by normalized name.

    Read from the tags of the packages installed in the folder, only when every
    locked package is installed there. Otherwise an install with no compiled
    code has only files that fit everywhere, and for one with compiled code it
    is not known: CannotRebuild.
    """
    recorded = frozenset(_read_lock(record.lock))
    if folder.is_dir():
        with suppress(Exception):
            installed = {
                canonicalize_name(package.name): package
                for package in distributions(path=[str(folder / "site")])
            }
            if recorded <= installed.keys():
                return frozenset(name for name, item in installed.items() if _installed_fits(item))
    if not record.compiled:
        return recorded
    where = (
        f"its folder is missing: {folder}"
        if not folder.is_dir()
        else f"some of its packages are missing from {folder / 'site'}"
    )
    raise CannotRebuild(
        f"{where}, and it holds compiled packages, so which of their recorded files may"
        " change for this Python is not known; restore its folder from a backup,"
        " or remove it and add it again"
    )


def _complete(
    root: Path,
    uv: "_Uv",
    wheel: Path,
    source: Source,
    identity: str,
    lock: Callable[[Distribution], str],
    taken: Mapping[str, str],
    listed: Collection[str],
) -> Prepared:
    """Install the built `wheel` and its locked dependencies, check it and publish it."""
    finished = uv.staging / "install"
    site_folder = finished / "site"
    site_folder.mkdir(parents=True)
    [plugin] = distributions(path=[str(wheel)])
    plugin_name = _checked_name(plugin)
    if plugin_name in listed:
        raise AlreadyListed(plugin_name)
    _check_solarr_provides(plugin)
    locked = lock(plugin)
    uv.install_dependencies(locked, site_folder)
    uv.install_wheel(wheel, site_folder)
    uv.check_time()
    provides = _checked(site_folder, taken, deadline=uv.deadline)

    platform = sysconfig.get_platform()
    version_folder = folder_name(plugin.version, identity, PYTHON, platform, locked)
    record = Install(
        source=source.address,
        ref=source.ref,
        version=plugin.version,
        identity=identity,
        folder=f"{plugin_name}/{version_folder}",
        python=PYTHON,
        platform=platform,
        compiled=_has_compiled_wheel(site_folder),
        lock=locked,
    )
    target = root / record.folder
    if not target.exists():
        (finished / "install.json").write_text(json.dumps(asdict(record), indent=2) + "\n")
        _publish(finished, target)
    # Also for a folder that was there: an earlier install may have stopped before this.
    sync_path(target.parent)
    sync_path(root)
    return Prepared(plugin_name, record, provides)


#: One locked package: its version and the hashes of the files it may come from.
type _Locked = dict[str, tuple[str, set[str]]]


def _read_lock(text: str) -> _Locked:
    """A lock as `uv pip compile --generate-hashes` writes it, by normalized name."""
    entries: _Locked = {}
    for line in text.replace("\\\n", " ").splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        hashes = {word.removeprefix("--hash=") for word in words if word.startswith("--hash=")}
        try:
            requirement = Requirement(" ".join(w for w in words if not w.startswith("--")))
            [pin] = requirement.specifier
        except (InvalidRequirement, ValueError):
            raise InstallError(f"the recorded lock has an unreadable line: {line}") from None
        if pin.operator != "==":
            raise InstallError(f"the recorded lock has an unreadable line: {line}")
        entries[canonicalize_name(requirement.name)] = (pin.version, hashes)
    return entries


def _write_lock(entries: _Locked) -> str:
    return "".join(
        f"{name}=={version}" + "".join(f" \\\n    --hash={item}" for item in sorted(hashes)) + "\n"
        for name, (version, hashes) in sorted(entries.items())
    )


def _log_changes(name: str, old: str, new: str) -> None:
    before, after = _read_lock(old), _read_lock(new)
    changes = [
        f"{package} {before[package][0]} -> {after[package][0]}"
        for package in sorted(before.keys() & after.keys())
        if before[package][0] != after[package][0]
    ]
    changes += [
        f"{package} {after[package][0]} gets a new file for this Python"
        for package in sorted(before.keys() & after.keys())
        if before[package][0] == after[package][0] and after[package][1] - before[package][1]
    ]
    changes += [
        f"{package} {after[package][0]} added" for package in sorted(after.keys() - before.keys())
    ]
    changes += [
        f"{package} {before[package][0]} dropped"
        for package in sorted(before.keys() - after.keys())
    ]
    if changes:
        logger.warning(
            "%s was rebuilt for this Python; dependencies resolved again: %s",
            name,
            ", ".join(changes),
        )
    else:
        logger.info("%s was rebuilt for this Python with its recorded dependency versions", name)


@dataclass(frozen=True, slots=True)
class _Uv:
    """uv, working and caching inside one staging folder, until one deadline."""

    staging: Path
    environment: Mapping[str, str]
    deadline: float
    timeout: float

    def remaining(self) -> float:
        return max(0.0, self.deadline - monotonic())

    def check_time(self) -> None:
        if self.remaining() <= 0:
            raise InstallError(f"the install took longer than {self.timeout:.3g} s")

    def build(self, project: Path, destination: Path) -> Path:
        self._run(
            ["build", "--wheel", "--no-create-gitignore", "--out-dir", str(destination)],
            [str(project)],
            failure="the plugin could not be built",
        )
        [wheel] = destination.glob("*.whl")
        return wheel

    def resolve(self, requirements: Sequence[Requirement | str]) -> str:
        """Pin the requirements and everything they need, with hashes."""
        return self._compile(requirements, "")

    def relock(
        self,
        old: str,
        requirements: Sequence[Requirement | str],
        *,
        fitting: Collection[str] | None = None,
    ) -> str:
        """Pin again for this Python, keeping each version of `old` that has a fitting wheel.

        uv starts from the old versions as its existing output, without their
        hashes, so it states the hashes of the files it offers this Python. A
        version kept from `old` whose recorded file fits this Python (it is in
        `fitting`) keeps only its recorded hashes, which the install enforces.
        One whose recorded files fit only the old Python takes the offered files
        beside them. When `fitting` is None, which recorded files fit is not
        known: an offered file that is recorded is taken to fit, and then every
        offered file must be recorded.
        """
        recorded = _read_lock(old)
        pins = "".join(f"{name}=={version}\n" for name, (version, _) in sorted(recorded.items()))
        entries = _read_lock(self._compile(requirements, pins))
        for name, (version, offered) in entries.items():
            if name not in recorded or recorded[name][0] != version:
                continue
            kept = recorded[name][1]
            fits = name in fitting if fitting is not None else bool(offered & kept)
            if not fits:
                entries[name] = (version, offered | kept)
                continue
            if fitting is None and not offered <= kept:
                raise InstallError(
                    f"{name} {version} is offered as a file whose hash was not recorded"
                    " for it, beside the recorded ones"
                )
            entries[name] = (version, set(kept))
        return _write_lock(entries)

    def _compile(self, requirements: Sequence[Requirement | str], existing: str) -> str:
        if not requirements:
            return ""
        wanted = self.staging / "requirements.in"
        wanted.write_text("".join(f"{item}\n" for item in requirements))
        # Excluded at every depth: uv never looks for them, so no index needs them.
        excluded = self.staging / "excluded.txt"
        excluded.write_text("".join(f"{item}\n" for item in (_HOST_PACKAGE, *SHARED_PACKAGES)))
        locked = self.staging / "requirements.txt"
        # uv keeps the versions an existing output file names, where it can.
        locked.write_text(existing)
        self._run(
            ["pip", "compile", "--only-binary", ":all:", "--generate-hashes"],
            ["--no-header", "--no-annotate", "--excludes", str(excluded)],
            ["--output-file", str(locked), str(wanted)],
            failure="the plugin's dependencies cannot be resolved",
        )
        return locked.read_text()

    def install_dependencies(self, lock: str, site: Path) -> None:
        if not lock:
            return
        locked = self.staging / "locked.txt"
        locked.write_text(lock)
        self._install(["--require-hashes", "--requirements", str(locked)], site)

    def install_wheel(self, wheel: Path, site: Path) -> None:
        self._install([str(wheel)], site)

    def _install(self, what: list[str], site: Path) -> None:
        self._run(
            # Copies: the cache they come from goes away with the staging folder.
            ["pip", "install", "--no-deps", "--only-binary", ":all:", "--link-mode", "copy"],
            ["--target", str(site), *what],
            failure="the plugin's packages cannot be installed",
        )

    def _run(self, *arguments: list[str], failure: str) -> None:
        self.check_time()
        command = ["uv", *(item for part in arguments for item in part)]
        command += ["--python", sys.executable, "--cache-dir", str(self.staging / "cache")]
        command += ["--color", "never", "--no-progress"]
        try:
            # Run from the staging folder, so uv's settings do not depend on where the
            # caller is. uv still searches upwards from here, through the plugin folder.
            result = run_tool(command, self.environment, seconds=self.remaining(), cwd=self.staging)
        except FileNotFoundError:
            raise InstallError("uv was not found; install it and make sure it is on PATH") from None
        except OSError as error:
            raise InstallError(f"uv cannot be started: {error}") from error
        except subprocess.TimeoutExpired:
            raise InstallError(f"the install took longer than {self.timeout:.3g} s") from None
        if result.returncode:
            reason = result.stderr.strip()
            if _NO_WHEEL.search(reason):
                failure = "a dependency has no ready-made wheel for this Python and processor"
            raise InstallError(f"{failure}: {reason}")


_NAME = re.compile(r"[A-Z0-9]|[A-Z0-9][A-Z0-9._-]*[A-Z0-9]", re.IGNORECASE)


def _checked_name(plugin: Distribution) -> str:
    """The plugin's normalized name, once its name and version are safe in a folder name."""
    if not isinstance(plugin.name, str) or not _NAME.fullmatch(plugin.name):
        raise InstallError(f"the package name {plugin.name!r} is not a valid name")
    try:
        if plugin.version.strip() != plugin.version:
            raise InvalidVersion
        Version(plugin.version)
    except InvalidVersion:
        raise InstallError(
            f"the package version {plugin.version!r} is not a valid version"
        ) from None
    return canonicalize_name(plugin.name)


def _active_requirements(package: Distribution, extra: str = "") -> list[Requirement]:
    """What a package needs on this Python and system, without the markers that said so."""
    active = []
    for text in package.requires or ():
        try:
            requirement = Requirement(text)
        except InvalidRequirement as error:
            raise InstallError(f"{package.name} has an unreadable requirement: {error}") from error
        if requirement.marker is None or requirement.marker.evaluate({"extra": extra}):
            requirement.marker = None
            active.append(requirement)
    return active


def _own_requirements(plugin: Distribution) -> list[Requirement]:
    """The plugin's requirements, without those its folder never holds."""
    return [
        requirement
        for requirement in _active_requirements(plugin)
        if canonicalize_name(requirement.name) not in SHARED_PACKAGES | {_HOST_PACKAGE}
    ]


def _solarr_copies() -> dict[str, Distribution]:
    """The shared packages as Solarr has them, by normalized name."""
    copies: dict[str, Distribution] = {}
    for name in SHARED_PACKAGES:
        with suppress(PackageNotFoundError):
            copies[name] = distribution(name)
    return copies


def _check_solarr_provides(plugin: Distribution) -> None:
    """Refuse what the plugin itself asks of Solarr in vain, before anything is downloaded."""
    copies = _solarr_copies()
    _refuse_unmet(
        sorted(
            f"{requirement} ({problem})"
            for requirement in _active_requirements(plugin)
            if (name := canonicalize_name(requirement.name)) in SHARED_PACKAGES | {_HOST_PACKAGE}
            and (problem := _problem(requirement, copies.get(name)))
        )
    )


def _refuse_unmet(unmet: Sequence[str]) -> None:
    if unmet:
        raise InstallError(f"requirements that cannot be met: {'; '.join(unmet)}")


def _checked(
    site: Path, taken: Mapping[str, str], *, deadline: float | None = None
) -> tuple[ProvidedPlugin, ...]:
    """Refuse an installed plugin that would not work here; return what it provides."""
    hidden = {module.name for module in pkgutil.iter_modules([str(site)])}
    if hidden := hidden & sys.stdlib_module_names:
        raise InstallError(
            f"the plugin or a dependency has a module named {', '.join(sorted(hidden))},"
            " which would hide Python's standard library"
        )
    _refuse_unmet(unmet_requirements(site))
    provides = provided(site, deadline=deadline)
    if not provides:
        raise InstallError("the package contains no Solarr plugin")
    for manifest in (item.manifest for item in provides):
        if contract_support(manifest.contract_version, CONTRACT_VERSION) == "unsupported":
            raise InstallError(
                f"{manifest.plugin_id} uses contract version {manifest.contract_version};"
                f" this Solarr supports {supported_contracts(CONTRACT_VERSION)}"
            )
    _refuse_taken(provides, taken)
    # Discovery switches off both copies of an ID that one kind has twice.
    for (_, plugin_id), count in Counter(
        (item.group, item.manifest.plugin_id) for item in provides
    ).items():
        if count > 1:
            raise InstallError(f"the package provides {plugin_id} twice")
    return provides


def _refuse_taken(provides: Sequence[ProvidedPlugin], taken: Mapping[str, str]) -> None:
    for manifest in (item.manifest for item in provides):
        if manifest.plugin_id in taken:
            raise InstallError(
                f"{manifest.plugin_id} is already provided by {taken[manifest.plugin_id]}"
            )


def provided(folder: Path, *, deadline: float | None = None) -> tuple[ProvidedPlugin, ...]:
    """Every plugin definition in an install's `site` folder, each loaded in a child process.

    Each child may take 15 s, and none runs past `deadline` (a `monotonic` time).
    """
    path = str(folder.absolute())
    kinds = {group: definition.__name__ for group, definition in INSTALLED_KINDS}
    found = []
    for package in distributions(path=[path]):
        for entry in package.entry_points:
            if entry.group not in kinds:
                continue
            timeout = _INSPECTION_SECONDS
            if deadline is not None:
                timeout = min(timeout, deadline - monotonic())
                if timeout <= 0:
                    raise InstallError(
                        f"the plugin definition {entry.name} ({entry.value})"
                        " did not load within the time the install has"
                    )
            try:
                inspected = (
                    inspect_entry_point(entry.value, kinds[entry.group], path=path)
                    if deadline is None
                    else inspect_entry_point(
                        entry.value, kinds[entry.group], timeout=timeout, path=path
                    )
                )
            except subprocess.TimeoutExpired as error:
                raise InstallError(
                    f"the plugin definition {entry.name} ({entry.value})"
                    f" did not load within {error.timeout:.0f} s"
                ) from error
            except (subprocess.SubprocessError, OSError, ValueError) as error:
                cause = (
                    error.stderr
                    if isinstance(error, subprocess.CalledProcessError)
                    else describe(error)
                )
                raise InstallError(
                    f"the plugin definition {entry.name} ({entry.value}) could not be loaded"
                    + (f": {cause}" if cause else "")
                ) from error
            found.append(
                ProvidedPlugin(entry.group, inspected.manifest, inspected.upgrade is not None)
            )
    return tuple(found)


def unmet_requirements(site: Path) -> tuple[str, ...]:
    """What the packages in an install's `site` folder need and would not find."""
    return tuple(sorted({text for _, text in _unmet(site)}))


def _unmet(site: Path) -> set[tuple[str, str]]:
    """Each unmet requirement, by the normalized name of the package it asks for."""
    packages: dict[str, Distribution] = {
        canonicalize_name(item.name): item for item in distributions(path=[str(site)])
    }
    for name in SHARED_PACKAGES:
        packages.pop(name, None)
    packages |= _solarr_copies()
    unmet = set()
    # One entry per package and requested extra; an extra adds requirements.
    pending = [(name, "") for name in packages]
    seen = set(pending)
    while pending:
        name, extra = pending.pop()
        for requirement in _active_requirements(packages[name], extra):
            needed = canonicalize_name(requirement.name)
            if problem := _problem(requirement, packages.get(needed)):
                unmet.add((needed, f"{requirement} ({problem})"))
                continue
            wanted = {(needed, canonicalize_name(item)) for item in requirement.extras} - seen
            seen |= wanted
            pending += wanted
    return unmet


def _problem(requirement: Requirement, package: Distribution | None) -> str | None:
    """Why the package a plugin would import does not meet the requirement."""
    name = canonicalize_name(requirement.name)
    if name == _HOST_PACKAGE:
        return "a plugin cannot depend on Solarr itself"
    owner = "Solarr" if name in SHARED_PACKAGES else "the plugin's folder"
    if package is None:
        return f"{owner} does not have it"
    if requirement.url is not None:
        # Plugins may name the contract package by its repository; another
        # shared package from an address of its own is not the copy Solarr has.
        met = name == _CONTRACT_PACKAGE or name not in SHARED_PACKAGES
    else:
        met = requirement.specifier.contains(package.version, prereleases=True)
    return None if met else f"{owner} has {package.version}"


def _has_compiled_wheel(site: Path) -> bool:
    return any(_has_compiled_wheel_lines(package) for package in distributions(path=[str(site)]))


def _has_compiled_wheel_lines(package: Distribution) -> bool:
    return any(
        line.startswith("Tag:") and not line.endswith("-none-any")
        for line in (package.read_text("WHEEL") or "").splitlines()
    )


def _publish(finished: Path, target: Path) -> None:
    """Move a finished install into place, so that a crash cannot leave part of it there.

    The caller syncs the folders above it.
    """
    for folder, _, files in os.walk(finished, topdown=False):
        for file in files:
            sync_path(Path(folder, file))
        sync_path(Path(folder))
    target.parent.mkdir(exist_ok=True)
    try:
        finished.rename(target)
    except BaseException:
        with suppress(OSError):  # it may hold other installs
            target.parent.rmdir()
        raise
