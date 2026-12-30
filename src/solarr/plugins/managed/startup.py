"""Ready the managed plugin folders before a host discovers its plugins.

At start, under the plugin lock, the host makes sure each plugin's current
install works with this Python and Solarr: it uses another folder of the same
version that does, such as `plugin check` builds, or rebuilds it, within one
time limit for all rebuilds. It records what it changed, removes install folders
no listed install needs and the staging folders an interrupted command left,
then hands discovery the folder of each plugin's current install. A plugin
problem never stops the host starting: it is returned, for the Plugins health
check to report.
"""

import errno
import logging
import os
import re
import shutil
import sysconfig
from collections.abc import Callable, Mapping
from contextlib import ExitStack, suppress
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from time import monotonic

from solarr.plugins.discovery import describe
from solarr.plugins.managed.installer import (
    PYTHON,
    CannotRebuild,
    InstallError,
    TakenIds,
    fault,
    rebuild,
    usable,
)
from solarr.plugins.managed.records import (
    LIST_NAME,
    Install,
    ManagedPlugin,
    PluginListError,
    locked,
    read_install,
    read_list,
    site,
    write_list,
)
from solarr.plugins.registry import PluginDiagnostic

logger = logging.getLogger(__name__)

_STAGING = ".staging-"
#: `<version>-<16 hex digits>`, as `records.folder_name` makes it, holding the
#: record every published install has. Nothing else is removed, so a plugin
#: folder set to a shared folder by mistake loses nothing.
_INSTALL_FOLDER = re.compile(r".+-[0-9a-f]{16}")
_INSTALL_RECORD = "install.json"


@dataclass(frozen=True, slots=True)
class PreparedFolders:
    folders: tuple[Path, ...]
    problems: tuple[PluginDiagnostic, ...]


def prepare(
    root: Path | None, *, environment: Mapping[str, str], budget: float = 120.0
) -> PreparedFolders:
    """The current install folder of each listed plugin, and what stops any from loading.

    Takes the plugin lock without waiting. While a command holds it, the list is
    used as it stands: nothing is rebuilt, recorded or removed. Rebuilds run
    with `environment` and end, together, within `budget` seconds.
    """

    deadline = monotonic() + budget
    if root is None:
        return PreparedFolders((), ())
    # Why the root itself cannot be used, and whether to tell the person to grant access.
    unusable: tuple[str, bool] | None = None
    # Each plugin's folder, or why it has none; only when the lock is held.
    ready: dict[str, Path | PluginDiagnostic] = {}
    with ExitStack() as stack:
        try:
            stack.enter_context(locked(root))
            held = True
        except PluginListError:  # a command is changing the list
            held = False
        except OSError as error:
            held = False
            unusable = _reason(error)
        if held and not os.access(root, os.W_OK | os.X_OK):
            held = False  # nothing could be removed
            unusable = ("it is not writable", True)
        try:
            plugins = read_list(root)
        except PluginListError as error:
            if unusable is not None and isinstance(error.__cause__, OSError):
                # The list is unreadable because the root is: one cause, one problem.
                return PreparedFolders((), (_unusable(root, *unusable, off=True),))
            path = root / LIST_NAME
            reason = str(error).removeprefix(f"{path}: ")
            damaged = PluginDiagnostic(
                str(path),
                None,
                "broken",
                f"{reason}; managed plugins are off until it is repaired or restored",
            )
            problems = [] if unusable is None else [_unusable(root, *unusable, off=False)]
            return PreparedFolders((), (*problems, damaged))
        if held:
            plugins, ready, recorded = _bring_up(root, plugins, environment, deadline)
            if recorded:
                _prune(root, plugins)
    problems = [] if unusable is None else [_unusable(root, *unusable, off=False)]
    folders: list[Path] = []
    for name, plugin in sorted(plugins.items()):
        outcome = ready.get(name)
        if outcome is None:  # the list as it stands
            folder = site(root, plugin.current)
            outcome = folder if folder.is_dir() else _missing(name, folder)
        if isinstance(outcome, Path):
            folders.append(outcome)
        else:
            problems.append(outcome)
    return PreparedFolders(tuple(folders), tuple(problems))


def _bring_up(
    root: Path,
    plugins: Mapping[str, ManagedPlugin],
    environment: Mapping[str, str],
    deadline: float,
) -> tuple[dict[str, ManagedPlugin], dict[str, Path | PluginDiagnostic], bool]:
    """Ready each plugin's folder and record the folders that changed.

    Returns the list as it now is, each plugin's folder or problem, and whether
    the list is as recorded, which pruning needs: it must not remove a new folder
    the list failed to name.
    """

    updated = dict(plugins)
    ready: dict[str, Path | PluginDiagnostic] = {}
    ids = TakenIds(root, plugins, deadline=deadline)
    for name, plugin in sorted(plugins.items()):
        try:
            outcome = _ready(root, plugin, partial(ids.besides, name), environment, deadline)
        except Exception as error:  # a plugin problem never stops the host starting
            logger.exception("managed plugin %s could not be made ready", name)
            outcome = PluginDiagnostic(
                name, None, "broken", f"it could not be made ready: {describe(error)}"
            )
        if isinstance(outcome, Install):
            if outcome != plugin.current:
                logger.info("managed plugin %s now uses %s", name, root / outcome.folder)
                updated[name] = replace(plugin, current=outcome)
                ids.changed(updated[name])
            ready[name] = site(root, outcome)
        else:
            ready[name] = outcome
    if updated == plugins:
        return updated, ready, True
    try:
        write_list(root, updated)
    except OSError as error:
        logger.warning("the plugin list could not be updated: %s", error.strerror or error)
        return updated, ready, False
    return updated, ready, True


def _ready(
    root: Path,
    plugin: ManagedPlugin,
    taken: Callable[[], Mapping[str, str]],
    environment: Mapping[str, str],
    deadline: float,
) -> Install | PluginDiagnostic:
    """The install `plugin` loads from here, rebuilt if it must be, or why there is none.

    A rebuild, or another folder of the same version, is refused a plugin ID
    another managed plugin provides (`taken`), so that the two are not both
    switched off.
    """

    name, current = plugin.name, plugin.current
    try:
        found = usable(root, current, taken, deadline=deadline)
    except InstallError as error:
        return PluginDiagnostic(
            name,
            None,
            "broken",
            f"{error}; remove one of the two plugins, or run `solarr plugin update {name}`",
        )
    if found is not None:
        return found
    folder = site(root, current)
    problem = fault(folder)
    if problem is not None and not problem.rebuildable:
        return PluginDiagnostic(
            name,
            None,
            "broken",
            f"{problem.reason}; run `solarr plugin update {name}` for a version that works"
            " with this version of Solarr",
        )
    reason = _OUT_OF_TIME
    if deadline > monotonic():
        logger.info("rebuilding managed plugin %s %s for this Python", name, current.version)
        try:
            ids = taken()
            if deadline > monotonic():
                return rebuild(
                    root,
                    plugin,
                    environment=environment,
                    timeout=deadline - monotonic(),
                    taken=ids,
                )
        except CannotRebuild as error:
            return PluginDiagnostic(name, None, "broken", str(error))
        except ValueError as error:  # InstallError, SourceError
            reason = str(error)
        except OSError as error:
            reason = f"{error.filename or root}: {error.strerror or error}"
    logger.warning("managed plugin %s could not be rebuilt: %s", name, reason)
    if not folder.is_dir():
        return _missing(name, folder, reason)
    why = "" if problem is None else f" ({problem.reason})"
    return PluginDiagnostic(
        name,
        None,
        "broken",
        f"it must be rebuilt for this version of Solarr{why}, and that failed: {reason};"
        " run `solarr plugin check`, then restart Solarr",
    )


_OUT_OF_TIME = "the time for rebuilding plugins at start ran out"
_ACCESS_ERRORS = frozenset({errno.EACCES, errno.EPERM, errno.EROFS})


def _reason(error: OSError) -> tuple[str, bool]:
    """What is wrong with the root, and whether granting access would fix it."""

    if isinstance(error, (FileExistsError, NotADirectoryError)):
        return "it is not a folder", False
    return error.strerror or str(error), error.errno in _ACCESS_ERRORS


def _unusable(root: Path, reason: str, advise: bool, *, off: bool) -> PluginDiagnostic:
    message = f"the plugin folder cannot be used: {reason}"
    if advise:
        message += f"; give uid {os.getuid()} read and write access to it"
    message += "; managed plugins are off" if off else "; unused plugin folders are not removed"
    return PluginDiagnostic(str(root), None, "broken", message)


def _missing(name: str, folder: Path, reason: str | None = None) -> PluginDiagnostic:
    failed = "" if reason is None else f"; it could not be rebuilt: {reason}"
    return PluginDiagnostic(
        name,
        None,
        "broken",
        f"its folder is missing: {folder}{failed}; run `solarr plugin update {name}` to rebuild it",
    )


def _prune(root: Path, plugins: Mapping[str, ManagedPlugin]) -> None:
    """Remove install folders no listed install needs, and staging leftovers.

    The previous install stays as well as the current one, so a rollback needs
    nothing rebuilt. So do builds of a listed install for another Python or
    processor, which an older or newer Solarr uses; one for this Python that the
    list no longer names was replaced. A failure is logged; the host starts regardless.
    """

    listed = [
        install
        for plugin in plugins.values()
        for install in (plugin.current, plugin.previous)
        if install is not None
    ]
    kept = {install.folder for install in listed}
    versions = {(install.source, install.ref, install.identity) for install in listed}
    try:
        entries = list(os.scandir(root))
    except OSError as error:
        logger.warning("plugin folder %s cannot be read: %s", root, error.strerror or error)
        return
    for entry in entries:
        if not entry.is_dir(follow_symlinks=False):
            continue
        if entry.name.startswith(_STAGING):
            _remove(Path(entry.path))
        elif not entry.name.startswith("."):
            _prune_plugin(Path(entry.path), kept, versions)


def _prune_plugin(folder: Path, kept: set[str], versions: set[tuple[str, str | None, str]]) -> None:
    try:
        installs = [
            entry
            for entry in os.scandir(folder)
            if entry.is_dir(follow_symlinks=False)
            and _INSTALL_FOLDER.fullmatch(entry.name)
            and Path(entry.path, _INSTALL_RECORD).is_file()
        ]
    except OSError as error:
        logger.warning("plugin folder %s cannot be read: %s", folder, error.strerror or error)
        return
    here = (PYTHON, sysconfig.get_platform())
    for entry in installs:
        if f"{folder.name}/{entry.name}" not in kept and not _elsewhere(
            Path(entry.path), versions, here
        ):
            _remove(Path(entry.path))
    if installs:
        with suppress(OSError):  # only once nothing is left in it
            folder.rmdir()


def _elsewhere(
    folder: Path, versions: set[tuple[str, str | None, str]], here: tuple[str, str]
) -> bool:
    """Whether an install folder is a listed version built for another Python or processor."""

    try:
        install = read_install(folder)
    except PluginListError:
        return False
    listed = (install.source, install.ref, install.identity) in versions
    return listed and (install.python, install.platform) != here


def _remove(folder: Path) -> None:
    logger.info("removing unused plugin folder %s", folder)
    try:
        shutil.rmtree(folder)
    except OSError as error:
        logger.warning("plugin folder %s cannot be removed: %s", folder, error.strerror or error)
