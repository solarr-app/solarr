"""The local ``solarr plugin`` actions: add, list, update, roll back, remove and check managed plugins.

They run where Solarr runs, on the plugin folder, and never ask a host to install
anything. The code of a plugin is not imported here.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import partial
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from packaging.utils import canonicalize_name

from solarr.managed_plugins.compatibility import stranded
from solarr.managed_plugins.installer import (
    AlreadyListed,
    InstallError,
    Prepared,
    ProvidedPlugin,
    TakenIds,
    fault,
    install,
    managed_providers,
    provided,
    rebuild,
    usable,
)
from solarr.managed_plugins.records import (
    Install,
    ManagedPlugin,
    locked,
    plugins_root,
    read_list,
    site,
    write_list,
)
from solarr.managed_plugins.sources import Selected, Source, parse_source, select
from solarr.plugins import HostPlugins
from solarr.plugins.registry import (
    CONTRACT_VERSION,
    DOWNLOAD_CLIENT_ENTRY_POINT_GROUP,
    INDEXER_ENTRY_POINT_GROUP,
    INSTALLED_KINDS,
    MEDIA_SERVER_ENTRY_POINT_GROUP,
    METADATA_PROVIDER_ENTRY_POINT_GROUP,
    NOTIFIER_ENTRY_POINT_GROUP,
    PluginRegistry,
    contract_support,
    ships_with_solarr,
    supported_contracts,
)
from solarr_cli import CliUsageError, Local
from solarr_cli.arguments import optional_string, required_string
from solarr_cli.commands import SubparserGroup

PLUGIN_ACTIONS = ("add", "check", "installed", "remove", "rollback", "update")
_PLUGINS_DIR = "SOLARR_PLUGINS_DIR"
_TRUST = "A plugin can read and change everything Solarr can. Install only code you trust."
_FORCE = "replace an installed version even if saved connections would stop working"


def add_plugin_actions(actions: SubparserGroup) -> None:
    add = actions.add_parser("add", help="install a plugin into its own folder")
    add.add_argument(
        "source",
        help="https://HOST/PATH[@TAG_BRANCH_OR_COMMIT][#subdirectory=PATH], or an absolute folder",
    )
    add.add_argument("--yes", action="store_true", help="install without asking")
    add.add_argument("--force", action="store_true", help=_FORCE)
    actions.add_parser("installed", help="list the plugins installed this way")
    update = actions.add_parser("update", help="move installed plugins to their newest version")
    update.add_argument("name", nargs="?", help="the plugin to update; every plugin without it")
    update.add_argument("--yes", action="store_true", help="update without asking")
    update.add_argument("--dry-run", action="store_true", help="only report what would change")
    update.add_argument("--force", action="store_true", help=_FORCE)
    rollback = actions.add_parser(
        "rollback", help="return a plugin to the version installed before, with its settings"
    )
    rollback.add_argument("name", help="the plugin's name, as plugin installed lists it")
    remove = actions.add_parser(
        "remove", help="forget an installed plugin; its connections are kept"
    )
    remove.add_argument("name", help="the plugin's name, as plugin installed lists it")
    actions.add_parser(
        "check",
        help="report whether this version of Solarr loads each plugin, building what it needs",
    )


def execute_plugin_action(arguments: argparse.Namespace, environment: Mapping[str, str]) -> Local:
    try:
        root = plugins_root(environment)
    except ValueError as error:
        raise CliUsageError(str(error)) from None
    if root is None:
        raise CliUsageError(f"{_PLUGINS_DIR} must name the folder managed plugins are kept in")
    action = required_string(arguments, "action")
    previous = os.umask(0o077)
    try:
        with _explained(root):
            if action == "add":
                return Local(_add(root, arguments, environment))
            if action == "remove":
                return Local(_remove(root, required_string(arguments, "name")))
            if action == "update":
                return _update(root, arguments, environment)
            if action == "rollback":
                return Local(_rollback(root, required_string(arguments, "name")))
            if action == "check":
                return _check(root, environment)
            return Local(_installed(root))
    finally:
        os.umask(previous)


@contextmanager
def _explained(root: Path) -> Generator[None]:
    """Turn a failure to write the plugin folder into a sentence."""
    try:
        yield
    except OSError as error:
        reason = error.strerror or str(error)
        where = Path(error.filename) if isinstance(error.filename, (str, os.PathLike)) else None
        inside = where is None or Path(os.path.abspath(where)).is_relative_to(root.absolute())
        if not inside:
            raise CliUsageError(f"cannot read {where}: {reason}") from error
        if isinstance(error, PermissionError):
            raise CliUsageError(
                f"cannot write to {root}: {reason}. The command runs as uid {os.getuid()};"
                " give that user write access to the folder or run it as the user that owns it"
            ) from error
        raise CliUsageError(f"cannot use {root}: {error}") from error


def _add(root: Path, arguments: argparse.Namespace, environment: Mapping[str, str]) -> object:
    interactive = sys.stdin.isatty()
    if not arguments.yes and not interactive:
        raise CliUsageError("confirm with --yes")
    source = parse_source(required_string(arguments, "source"))
    # Refuse and ask before taking the lock: a person thinking must not hold up others.
    plugins = read_list(root)
    _refuse_same_source(root, source, plugins)
    # Another pin of an installed source is known to replace it before anything is built.
    known = next((item for item in plugins.values() if item.current.source == source.address), None)
    selected = select(source, environment)
    if known is None:
        _announce(source, selected)
    else:
        print(_replaces(known), file=sys.stderr)
        _announce_update(known, source, selected)
        print(_TRUST, file=sys.stderr)
    if not arguments.yes and not _agreed("Install it?" if known is None else "Update?"):
        raise CliUsageError("nothing was installed")
    with locked(root):
        plugins = read_list(root)  # it may have changed while the question was open
        _refuse_same_source(root, source, plugins)
        try:
            prepared = install(
                root,
                source,
                selected,
                environment=environment,
                taken=_taken(root, plugins),
                listed=frozenset(plugins),
            )
            record = ManagedPlugin(prepared.name, prepared.install)
        except AlreadyListed as error:
            # A new source or pin for an installed plugin: an update, with its checks.
            replaced = plugins[error.name]
            others = {name: plugin for name, plugin in plugins.items() if name != error.name}
            prepared = install(
                root,
                source,
                selected,
                environment=environment,
                taken=_taken(root, others),
                listed=frozenset(others),
            )
            if prepared.name != replaced.name:
                raise CliUsageError(
                    f"{source.address} changed while it was installed; run the command again"
                ) from None
            if known is None or known.name != replaced.name:
                print(_replaces(replaced), file=sys.stderr)
            record = _replacement(root, replaced, prepared, force=arguments.force)
        write_list(root, {**plugins, prepared.name: record})
    print("Restart Solarr to use it.", file=sys.stderr)
    answer = _added(prepared)
    return answer if record.previous is None else {**answer, "previous": _version(record.previous)}


def _refuse_same_source(root: Path, source: Source, plugins: Mapping[str, ManagedPlugin]) -> None:
    for plugin in plugins.values():
        if plugin.current.source == source.address and plugin.current.ref == source.ref:
            raise CliUsageError(_already_installed(root, plugin))


def _announce(source: Source, selected: Selected) -> None:
    what = "Contents" if source.is_local else "Commit"
    lines = [
        f"Plugin: {source.address}",
        f"Version: {selected.tag or 'unreleased'}",
        f"{what}: {selected.identity}",
        _TRUST,
    ]
    print("\n".join(lines), file=sys.stderr)


def _agreed(question: str) -> bool:
    print(f"{question} [y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def _already_installed(root: Path, plugin: ManagedPlugin) -> str:
    message = f"{plugin.name} {plugin.current.version} is already installed from that source"
    if not site(root, plugin.current).is_dir():
        return f"{message}, but {_missing_folder(root, plugin)}"
    return f"{message}; run `solarr plugin update {plugin.name}` for a newer version"


def _missing_folder(root: Path, plugin: ManagedPlugin) -> str:
    return (
        f"its folder is missing: {site(root, plugin.current)};"
        f" run `solarr plugin update {plugin.name}` to rebuild it"
    )


def _built_in_providers() -> dict[str, str]:
    """Plugin IDs Solarr's own code provides. Packages in the Python environment lose to managed ones."""
    taken: dict[str, str] = {}
    for group, _ in INSTALLED_KINDS:
        for entry in entry_points(group=group):
            if ships_with_solarr(entry):
                taken[entry.load().manifest.plugin_id] = "Solarr"
    return taken


def _taken(root: Path, plugins: Mapping[str, ManagedPlugin]) -> dict[str, str]:
    built_in = _built_in_providers()
    return {**managed_providers(root, plugins), **built_in}


def _provides(items: tuple[ProvidedPlugin, ...]) -> list[dict[str, object]]:
    return [
        {
            "kind": item.manifest.kind,
            "plugin_id": item.manifest.plugin_id,
            "display_name": item.manifest.display_name,
        }
        for item in items
    ]


def _added(prepared: Prepared) -> dict[str, object]:
    record = prepared.install
    return {
        "name": prepared.name,
        "version": record.version,
        "identity": record.identity,
        "source": record.source,
        "ref": record.ref,
        "provides": _provides(prepared.provides),
        "restart_required": True,
    }


def _installed(root: Path) -> object:
    listing: list[dict[str, object]] = []
    for name, plugin in sorted(read_list(root).items()):
        record = plugin.current
        entry: dict[str, object] = {
            "name": name,
            "version": record.version,
            "identity": record.identity,
            "source": record.source,
            "ref": record.ref,
            "path": str(site(root, record)),
            "previous": None if plugin.previous is None else _version(plugin.previous),
        }
        entry["provides"] = []
        try:
            if not site(root, record).is_dir():
                entry["problem"] = _missing_folder(root, plugin)
            else:
                entry["provides"] = _provides(provided(site(root, record)))
        except InstallError as error:
            entry["problem"] = str(error)
        except OSError as error:
            entry["problem"] = f"{site(root, record)} cannot be read: {error.strerror or error}"
        listing.append(entry)
    return listing


def _remove(root: Path, name: str) -> object:
    name = canonicalize_name(name)
    if not root.exists():  # nothing is installed, and taking the lock would make the folder
        raise LookupError(f"{name} is not installed")
    with locked(root):
        plugins = read_list(root)
        if name not in plugins:
            raise LookupError(f"{name} is not installed")
        write_list(root, {key: value for key, value in plugins.items() if key != name})
    print(
        f"Saved connections that use {name} are kept; they work again if it is added again."
        " Restart Solarr to stop it.",
        file=sys.stderr,
    )
    return {"name": name, "removed": True, "restart_required": True}


def _rollback(root: Path, name: str) -> object:
    """Make the previous install current again, and the current one previous."""
    name = canonicalize_name(name)
    if not root.exists():  # nothing is installed, and taking the lock would make the folder
        raise LookupError(f"{name} is not installed")
    with locked(root):
        plugins = read_list(root)
        if name not in plugins:
            raise LookupError(f"{name} is not installed")
        plugin = plugins[name]
        if plugin.previous is None:
            raise CliUsageError(f"{name} has no previous version to roll back to")
        folder = site(root, plugin.previous)
        if not folder.is_dir():
            raise CliUsageError(
                f"the folder of {name} {plugin.previous.version} is missing: {folder};"
                " nothing was changed"
            )
        write_list(root, {**plugins, name: ManagedPlugin(name, plugin.previous, plugin.current)})
    for line in _lost_changes(root, name, plugin.current, plugin.previous):
        print(line, file=sys.stderr)
    print("Restart Solarr to use it.", file=sys.stderr)
    record = plugin.previous
    return {
        "name": name,
        "version": record.version,
        "identity": record.identity,
        "source": record.source,
        "ref": record.ref,
        "previous": _version(plugin.current),
        "restart_required": True,
    }


def _lost_changes(root: Path, name: str, leaving: Install, returning: Install) -> list[str]:
    """What going from `leaving` to `returning` undoes in saved connections.

    A connection saved under a newer settings version gets the settings kept
    from before the update back at the next start (ADR-0082). Any other change
    that stops saved connections working is a warning: the rollback is done.
    The list is already written, so a failure to read either install only
    turns these notices into a general one.
    """
    if not site(root, leaving).is_dir():
        return [_unread_settings(name)]
    try:
        now = provided(site(root, leaving))
        back = provided(site(root, returning))
    except Exception:  # noqa: BLE001 -- only a notice depends on it
        return [_unread_settings(name)]
    versions = {item.manifest.plugin_id: item.manifest.config_schema_version for item in back}
    notices: list[str] = []
    kept: list[ProvidedPlugin] = []
    for item in now:
        plugin_id, newer = item.manifest.plugin_id, item.manifest.config_schema_version
        older = versions.get(plugin_id)
        if older is not None and older < newer:
            notices.append(
                f"{plugin_id} goes back from settings version {newer} to {older}: at the next"
                f" start its connections get their version {older} settings, kept from before"
                " the update, back; changes made to its connections since the update are lost;"
                f" {_CREATED_SINCE}"
            )
        else:
            kept.append(item)
    notices += (f"Warning: {reason}" for reason in stranded(kept, back))
    return notices


def _unread_settings(name: str) -> str:
    return (
        f"The definitions of {name} cannot be read, so its settings versions were"
        " not compared. Connections whose settings are newer than the version rolled back"
        " to get the settings kept from before the update back at the next start;"
        f" changes made to them since the update are lost; {_CREATED_SINCE}"
    )


#: Only a connection that existed before the update has settings kept from then.
_CREATED_SINCE = (
    "a connection created after the update has no kept copy, so it stays unavailable"
    " until its settings are entered again"
)


def _version(record: Install) -> dict[str, object]:
    return {"version": record.version, "identity": record.identity}


@dataclass(frozen=True, slots=True)
class _Planned:
    """An install an update will make, chosen before the lock is taken."""

    plugin: ManagedPlugin
    source: Source
    selected: Selected
    #: The recorded install again, because its folder is missing.
    rebuild: bool


def _update(root: Path, arguments: argparse.Namespace, environment: Mapping[str, str]) -> Local:
    interactive = sys.stdin.isatty()
    only = optional_string(arguments, "name")
    plugins = read_list(root)
    if only is not None:
        only = canonicalize_name(only)
        if only not in plugins:
            raise LookupError(f"{only} is not installed")
    names = [only] if only is not None else sorted(plugins)
    results: dict[str, dict[str, object]] = {}
    planned: list[_Planned] = []
    for name in names:
        try:
            with _explained(root):
                outcome = _plan(root, plugins[name], environment)
        except _FAILURES as error:
            if only is not None:
                raise
            results[name] = _failed(name, error)
            continue
        if isinstance(outcome, _Planned):
            planned.append(outcome)
        else:
            results[name] = outcome
    if arguments.dry_run:
        return _finish(results | {plan.plugin.name: _would(plan) for plan in planned}, only)
    # Refuse and ask before taking the lock: a person thinking must not hold up others.
    changes = [plan for plan in planned if not plan.rebuild]
    if changes and not arguments.yes and not interactive:
        raise CliUsageError("confirm with --yes")
    for plan in changes:
        _announce_update(plan.plugin, plan.source, plan.selected)
    if changes:
        print(_TRUST, file=sys.stderr)
    if changes and not arguments.yes and not _agreed("Update?"):
        raise CliUsageError("nothing was updated")
    if planned:
        with locked(root):
            plugins = read_list(root)  # it may have changed while the question was open
            for plan in planned:
                name = plan.plugin.name
                try:
                    with _explained(root):
                        results[name], plugins = _apply(
                            root, plan, plugins, environment, force=arguments.force
                        )
                except _FAILURES as error:
                    if only is not None:
                        raise
                    results[name] = _failed(name, error)
        if any(result["status"] in ("updated", "rebuilt") for result in results.values()):
            print("Restart Solarr to use it.", file=sys.stderr)
    return _finish(results, only)


#: What stops one plugin's update without stopping the others.
_FAILURES = (CliUsageError, LookupError, ValueError)


def _plan(
    root: Path, plugin: ManagedPlugin, environment: Mapping[str, str]
) -> _Planned | dict[str, object]:
    """What updating `plugin` installs, or the report when it installs nothing."""
    record = plugin.current
    source = replace(parse_source(record.source), ref=record.ref)
    # A missing folder gets the recorded install again, with its lock; a newer version
    # is the next update's. A local folder holds only its present contents: once they
    # change, the recorded install cannot be made again, and installing them is an update.
    if not site(root, record).is_dir() and (
        not source.is_local or select(source, environment).identity == record.identity
    ):
        return _Planned(plugin, source, Selected(record.identity, None), rebuild=True)
    if record.ref is not None:
        return _report(record, plugin.name, "pinned")
    selected = select(source, environment)
    if selected.identity == record.identity:
        return _report(record, plugin.name, "unchanged")
    return _Planned(plugin, source, selected, rebuild=False)


def _report(record: Install, name: str, status: str) -> dict[str, object]:
    return {
        "name": name,
        "status": status,
        "version": record.version,
        "identity": record.identity,
        "source": record.source,
        "ref": record.ref,
    }


def _would(plan: _Planned) -> dict[str, object]:
    record = plan.plugin.current
    if plan.rebuild:
        return _report(record, plan.plugin.name, "rebuild")
    available = {"tag": plan.selected.tag, "identity": plan.selected.identity}
    return {**_report(record, plan.plugin.name, "available"), "available": available}


def _failed(name: str, error: Exception) -> dict[str, object]:
    return {"name": name, "status": "failed", "error": str(error)}


def _announce_update(plugin: ManagedPlugin, source: Source, selected: Selected) -> None:
    """What one update installs; the caller states the trust line once."""
    what = "Contents" if source.is_local else "Commit"
    lines = [
        f"Plugin: {plugin.name} ({source.address})",
        f"Version: {plugin.current.version} -> {selected.tag or 'unreleased'}",
        f"{what}: {selected.identity}",
    ]
    print("\n".join(lines), file=sys.stderr)


def _replaces(plugin: ManagedPlugin) -> str:
    record = plugin.current
    pin = "" if record.ref is None else f"@{record.ref}"
    return f"Replaces {plugin.name} {record.version} from {record.source}{pin}"


def _apply(
    root: Path,
    plan: _Planned,
    plugins: Mapping[str, ManagedPlugin],
    environment: Mapping[str, str],
    *,
    force: bool,
) -> tuple[dict[str, object], dict[str, ManagedPlugin]]:
    """Install one planned update and record it; return its report and the new list."""
    name = plan.plugin.name
    if name not in plugins:
        raise LookupError(f"{name} is not installed")
    if plugins[name] != plan.plugin:
        raise CliUsageError(f"{name} changed while the update waited; run the update again")
    others = {key: plugin for key, plugin in plugins.items() if key != name}
    if plan.rebuild:
        # The recorded version again, as a start rebuilds it: the IDs it provides were
        # accepted when it was installed, and discovery reports any clash since.
        rebuilt = rebuild(
            root,
            plan.plugin,
            environment=environment,
            timeout=_REBUILD_SECONDS,
            taken=_taken(root, others),
        )
        prepared = Prepared(name, rebuilt, provided(site(root, rebuilt)))
        record = ManagedPlugin(name, rebuilt, plan.plugin.previous)
        plugins = {**plugins, name: record}
        write_list(root, plugins)
        report = {"status": "rebuilt", **_added(prepared)}
        if record.previous is not None:
            report["previous"] = _version(record.previous)
        return report, plugins
    try:
        prepared = install(
            root,
            plan.source,
            plan.selected,
            environment=environment,
            taken=_taken(root, others),
            listed=frozenset(others),
        )
    except AlreadyListed as error:
        raise CliUsageError(
            f"{plan.source.address} now builds {error.name}, which is installed separately"
        ) from None
    if prepared.name != name:
        raise CliUsageError(
            f"{plan.source.address} now builds {prepared.name}, not {name};"
            f" add it with `solarr plugin add` instead"
        )
    record = _replacement(root, plan.plugin, prepared, force=force)
    plugins = {**plugins, name: record}
    write_list(root, plugins)
    report = {"status": "updated", **_added(prepared)}
    if record.previous is not None:
        report["previous"] = _version(record.previous)
    return report, plugins


def _replacement(
    root: Path, plugin: ManagedPlugin, prepared: Prepared, *, force: bool
) -> ManagedPlugin:
    """`plugin` with `prepared` as its current install, unless saved connections would stop.

    A refused install's folder stays for the next start to remove.
    """
    folder = site(root, plugin.current)
    try:
        old = provided(folder) if folder.is_dir() else None
    except InstallError:
        old = None
    if old is None:
        print(
            f"The definitions of {plugin.name} {plugin.current.version} cannot be read from"
            f" {folder}, so its saved connections were not checked against the new version",
            file=sys.stderr,
        )
    reasons = stranded(old or (), prepared.provides)
    if reasons and not force:
        raise CliUsageError(
            f"{plugin.name} {prepared.install.version} would stop saved connections working: "
            + "; ".join(reasons)
            + ". Nothing was changed; --force installs it anyway"
        )
    for reason in reasons:
        print(f"Installing anyway: {reason}", file=sys.stderr)
    previous = plugin.previous if prepared.install == plugin.current else plugin.current
    return ManagedPlugin(plugin.name, prepared.install, previous)


def _finish(results: Mapping[str, dict[str, object]], only: str | None) -> Local:
    if only is not None:
        return Local(results[only])
    listing = [results[name] for name in sorted(results)]
    failures = sum(1 for result in listing if result["status"] == "failed")
    if not failures:
        return Local(listing)
    print(json.dumps(listing, sort_keys=True))
    print(f"error: {failures} of {len(listing)} plugins could not be updated", file=sys.stderr)
    return Local(status=1)


#: A rebuild by a command may take as long as an install.
_REBUILD_SECONDS = 300.0


def _check(root: Path, environment: Mapping[str, str]) -> Local:
    """Load each plugin as this version of Solarr will, building a folder it needs.

    A build goes beside the plugin's other folders, for the next start to use;
    the list, and so what a running Solarr uses, is left as it is.
    """
    if not root.exists():  # nothing is installed, and taking the lock would make the folder
        return Local([])
    results: dict[str, dict[str, object]] = {}
    with locked(root):
        plugins = read_list(root)
        # A start refuses a folder whose plugin ID another plugin provides; so does this.
        ids = TakenIds(root, plugins)
        folders: dict[str, Path] = {}
        for name, plugin in sorted(plugins.items()):
            try:
                with _explained(root):
                    ready = _ready(root, plugin, environment, partial(ids.besides, name))
                    folders[name] = site(root, ready)
                if ready != plugin.current:
                    ids.changed(replace(plugin, current=ready))
            except _FAILURES as error:
                results[name] = _verdict(name, str(error))
        # Under the lock, so that a start does not remove a folder while it is loaded.
        results |= _loads(folders)
    listing = [results[name] for name in sorted(results)]
    failures = sum(1 for result in listing if not result["ok"])
    if not failures:
        return Local(listing)
    print(json.dumps(listing, sort_keys=True))
    print(
        f"error: this version of Solarr would not load {failures} of {len(listing)} plugins",
        file=sys.stderr,
    )
    return Local(status=1)


def _ready(
    root: Path,
    plugin: ManagedPlugin,
    environment: Mapping[str, str],
    taken: Callable[[], Mapping[str, str]],
) -> Install:
    """The install a start would use, built beside the others when there is none."""
    found = usable(root, plugin.current, taken)
    if found is not None:
        return found
    problem = fault(site(root, plugin.current))
    if problem is not None and not problem.rebuildable:
        raise InstallError(problem.reason)
    print(
        f"Building {plugin.name} {plugin.current.version} for this version of Solarr",
        file=sys.stderr,
    )
    return rebuild(root, plugin, environment=environment, timeout=_REBUILD_SECONDS, taken=taken())


def _loads(folders: Mapping[str, Path]) -> dict[str, dict[str, object]]:
    """Whether each plugin's every definition is loaded, by a start's own discovery."""
    found = HostPlugins.installed(tuple(folders.values()))
    registries: dict[str, PluginRegistry[Any]] = {
        INDEXER_ENTRY_POINT_GROUP: found.indexers,
        DOWNLOAD_CLIENT_ENTRY_POINT_GROUP: found.download_clients,
        METADATA_PROVIDER_ENTRY_POINT_GROUP: found.metadata_providers,
        MEDIA_SERVER_ENTRY_POINT_GROUP: found.media_servers,
        NOTIFIER_ENTRY_POINT_GROUP: found.notifiers,
    }
    provides: dict[str, tuple[ProvidedPlugin, ...] | str] = {}
    for name, folder in folders.items():
        try:
            provides[name] = provided(folder)
        except InstallError as error:
            provides[name] = str(error)
    verdicts: dict[str, dict[str, object]] = {}
    for name, folder in folders.items():
        items = provides[name]
        if isinstance(items, str):
            verdicts[name] = _verdict(name, items)
            continue
        reasons = [
            _not_loaded(name, item, registries[item.group], provides)
            for item in items
            if _loaded_from(registries[item.group], item.manifest.plugin_id)
            != str(folder.absolute())
        ]
        if not items:
            reasons.append("it provides no Solarr plugin")
        verdicts[name] = _verdict(name, "; ".join(reasons) or None)
    return verdicts


def _loaded_from(registry: PluginRegistry[Any], plugin_id: str) -> str | None:
    try:
        return registry.folder(plugin_id)
    except LookupError:
        return None


def _not_loaded(
    name: str,
    item: ProvidedPlugin,
    registry: PluginRegistry[Any],
    provides: Mapping[str, tuple[ProvidedPlugin, ...] | str],
) -> str:
    plugin_id = item.manifest.plugin_id
    if plugin_id in {manifest.plugin_id for manifest in registry.manifests}:
        # Discovery prefers Solarr's own copy, and never one from the Python environment.
        return f"Solarr now provides {plugin_id}, so this plugin's copy is ignored"
    others = sorted(
        other
        for other, items in provides.items()
        if other != name
        and not isinstance(items, str)
        and any((each.group, each.manifest.plugin_id) == (item.group, plugin_id) for each in items)
    )
    if others:
        return f"{plugin_id} is also provided by {', '.join(others)}; neither is loaded"
    version = item.manifest.contract_version
    if contract_support(version, CONTRACT_VERSION) == "unsupported":
        return (
            f"{plugin_id} uses contract version {version};"
            f" this Solarr supports {supported_contracts(CONTRACT_VERSION)}"
        )
    return f"{plugin_id} could not be loaded"


def _verdict(name: str, reason: str | None) -> dict[str, object]:
    return {"name": name, "ok": reason is None, "reason": reason}
