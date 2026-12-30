"""Entry-point discovery and validation shared by every plugin kind."""

from __future__ import annotations

import dataclasses
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from enum import IntEnum
from functools import cache
from importlib.metadata import EntryPoint, distributions, entry_points
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast
from urllib.parse import quote, quote_plus

from solarr.plugins.discovery import (
    FactoryReference,
    InspectedPlugin,
    importable_name,
    inspect_entry_point,
)
from solarr_plugin_api import (
    ConfigurationUpgrade,
    DownloadClient,
    DownloadClientDefinition,
    Indexer,
    IndexerDefinition,
    MediaServer,
    MediaServerDefinition,
    MetadataProvider,
    MetadataProviderDefinition,
    Notifier,
    NotifierDefinition,
    PluginManifest,
)

if TYPE_CHECKING:
    from solarr.plugins.channel import PluginChannel


INDEXER_ENTRY_POINT_GROUP = "solarr.indexers"
DOWNLOAD_CLIENT_ENTRY_POINT_GROUP = "solarr.download_clients"
METADATA_PROVIDER_ENTRY_POINT_GROUP = "solarr.metadata_providers"
NOTIFIER_ENTRY_POINT_GROUP = "solarr.notifiers"
MEDIA_SERVER_ENTRY_POINT_GROUP = "solarr.media_servers"
CONTRACT_VERSION = 1
"""The plugin contract version this host is written for."""

type ContractSupport = Literal["current", "deprecated", "unsupported"]


def contract_support(version: int, current: int = CONTRACT_VERSION) -> ContractSupport:
    """How a host on contract `current` treats a plugin written for `version`.

    The current version and the one before it load; the older with a health
    warning, since the contract package keeps version N's names working only
    until N+2 (ADR-0082).
    """

    if version == current:
        return "current"
    if version == current - 1 and version >= 1:
        return "deprecated"
    return "unsupported"


def supported_contracts(current: int = CONTRACT_VERSION) -> str:
    """The contract versions a host on `current` loads, for a message."""

    return " and ".join(
        str(version)
        for version in (current - 1, current)
        if contract_support(version, current) != "unsupported"
    )


class ConfigurationError(ValueError):
    pass


class ActivationError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class PluginDiagnostic:
    source: str
    plugin_id: str | None
    status: str
    message: str


class PluginDefinitionView[AdapterT_co](Protocol):
    """Structural view of one kind's definition: a manifest plus a factory."""

    @property
    def manifest(self) -> PluginManifest: ...

    @property
    def factory(self) -> Callable[[Mapping[str, str]], AdapterT_co]: ...

    @property
    def upgrade_configuration(self) -> ConfigurationUpgrade | None: ...


class PluginRegistry[AdapterT]:
    """Immutable startup snapshot of valid, uniquely identified adapters."""

    def __init__(
        self,
        definitions: Mapping[str, PluginDefinitionView[AdapterT]],
        diagnostics: tuple[PluginDiagnostic, ...],
    ) -> None:
        self._definitions = MappingProxyType(dict(definitions))
        self.diagnostics = diagnostics
        self._upgrades = MappingProxyType(
            {
                plugin_id: upgrade
                for plugin_id, definition in definitions.items()
                if (upgrade := upgrade_reference(definition.upgrade_configuration)) is not None
            }
        )

    @property
    def manifests(self) -> tuple[PluginManifest, ...]:
        return tuple(definition.manifest for definition in self._definitions.values())

    def manifest(self, plugin_id: str) -> PluginManifest:
        try:
            return self._definitions[plugin_id].manifest
        except KeyError:
            raise LookupError(f"plugin unavailable: {plugin_id!r}") from None

    def folder(self, plugin_id: str) -> str | None:
        """The managed folder the plugin loads from; None when it is not a managed plugin."""

        definition = self._definitions.get(plugin_id)
        if definition is None:
            raise LookupError(f"plugin unavailable: {plugin_id!r}")
        factory = definition.factory
        return factory.path if isinstance(factory, FactoryReference) else None

    def upgrade(self, plugin_id: str) -> FactoryReference | None:
        """The plugin's settings conversion, which runs in a child: ``run_upgrade``.

        A built-in's is named like any other's, so it takes the same path.
        """

        if plugin_id not in self._definitions:
            raise LookupError(f"plugin unavailable: {plugin_id!r}")
        return self._upgrades.get(plugin_id)

    def normalize_configuration(
        self, plugin_id: str, configuration: Mapping[str, object]
    ) -> dict[str, str]:
        manifest = self.manifest(plugin_id)
        fields = {field.name: field for field in manifest.configuration}
        unexpected = set(configuration) - set(fields)
        if unexpected:
            raise ConfigurationError(
                f"unexpected configuration fields: {', '.join(sorted(unexpected))}"
            )
        normalized: dict[str, str] = {}
        for name, field in fields.items():
            value = configuration.get(name)
            if value is None:
                if field.required:
                    raise ConfigurationError(f"missing configuration field: {name}")
                continue
            if not isinstance(value, str) or not value.strip():
                raise ConfigurationError(f"configuration field must be non-blank text: {name}")
            normalized[name] = value
        return normalized

    def factory(
        self, plugin_id: str, config_schema_version: int
    ) -> Callable[[Mapping[str, str]], AdapterT]:
        definition = self._definitions.get(plugin_id)
        if definition is None:
            raise LookupError(f"plugin unavailable: {plugin_id!r}")
        if config_schema_version != definition.manifest.config_schema_version:
            raise ConfigurationError("unsupported stored configuration-schema version")
        return definition.factory

    def activate(
        self,
        plugin_id: str,
        config_schema_version: int,
        configuration: Mapping[str, object],
    ) -> tuple[AdapterT, dict[str, str]]:
        definition = self._definitions.get(plugin_id)
        if definition is None:
            raise LookupError(f"plugin unavailable: {plugin_id!r}")
        if config_schema_version != definition.manifest.config_schema_version:
            raise ConfigurationError("unsupported stored configuration-schema version")
        normalized = self.normalize_configuration(plugin_id, configuration)
        try:
            adapter = definition.factory(MappingProxyType(normalized))
        except UnicodeError:
            # A codec failure is a plugin defect, not a setting to correct.
            raise ActivationError(f"activation failed for plugin {plugin_id!r}") from None
        except ValueError as error:
            # A factory states a refused setting as ``ValueError`` (a URL
            # without a scheme, a header character); that message is what the
            # person must read to fix the form, so it is kept, redacted.
            message = self.redact_text(plugin_id, normalized, str(error)).strip()
            raise ConfigurationError(
                message or f"invalid configuration for plugin {plugin_id!r}"
            ) from None
        except Exception:  # noqa: BLE001 -- activation contains arbitrary trusted plugin code
            raise ActivationError(f"activation failed for plugin {plugin_id!r}") from None
        return adapter, normalized

    def redact_text(self, plugin_id: str, configuration: Mapping[str, str], text: str) -> str:
        """``text`` with every secret configuration value in it replaced."""

        manifest = self.manifest(plugin_id)
        forms: set[str] = set()
        for field in manifest.configuration:
            if field.secret and (value := configuration.get(field.name)):
                # The copies a message is likely to hold: as typed, trimmed,
                # ``!r``-escaped and URL-encoded.
                for form in (
                    value,
                    value.strip(),
                    repr(value)[1:-1],
                    quote(value),
                    quote_plus(value),
                ):
                    if form:
                        forms.add(form)
        redacted = text
        # Longest first, so one secret inside another leaves nothing visible.
        for form in sorted(forms, key=len, reverse=True):
            redacted = redacted.replace(form, "********")
        return redacted

    def redact(self, plugin_id: str, configuration: Mapping[str, str]) -> dict[str, str]:
        manifest = self.manifest(plugin_id)
        secrets = {field.name for field in manifest.configuration if field.secret}
        return {
            name: "********" if name in secrets else value for name, value in configuration.items()
        }


def discover_indexers(
    candidates: Iterable[EntryPoint] | None = None,
    folders: Sequence[Path] = (),
) -> PluginRegistry[Indexer]:
    definitions, diagnostics = _discover(
        INDEXER_ENTRY_POINT_GROUP, IndexerDefinition, candidates, folders
    )
    return PluginRegistry(definitions, diagnostics)


def discover_download_clients(
    candidates: Iterable[EntryPoint] | None = None,
    folders: Sequence[Path] = (),
) -> PluginRegistry[DownloadClient]:
    definitions, diagnostics = _discover(
        DOWNLOAD_CLIENT_ENTRY_POINT_GROUP, DownloadClientDefinition, candidates, folders
    )
    return PluginRegistry(definitions, diagnostics)


def discover_metadata_providers(
    candidates: Iterable[EntryPoint] | None = None,
    folders: Sequence[Path] = (),
) -> PluginRegistry[MetadataProvider]:
    definitions, diagnostics = _discover(
        METADATA_PROVIDER_ENTRY_POINT_GROUP, MetadataProviderDefinition, candidates, folders
    )
    return PluginRegistry(definitions, diagnostics)


def discover_notifiers(
    candidates: Iterable[EntryPoint] | None = None,
    folders: Sequence[Path] = (),
) -> PluginRegistry[Notifier]:
    definitions, diagnostics = _discover(
        NOTIFIER_ENTRY_POINT_GROUP, NotifierDefinition, candidates, folders
    )
    return PluginRegistry(definitions, diagnostics)


def discover_media_servers(
    candidates: Iterable[EntryPoint] | None = None,
    folders: Sequence[Path] = (),
) -> PluginRegistry[MediaServer]:
    definitions, diagnostics = _discover(
        MEDIA_SERVER_ENTRY_POINT_GROUP, MediaServerDefinition, candidates, folders
    )
    return PluginRegistry(definitions, diagnostics)


#: Every plugin kind the host discovers from installed entry points.
INSTALLED_KINDS: tuple[tuple[str, type[PluginDefinitionView[Any]]], ...] = (
    (INDEXER_ENTRY_POINT_GROUP, IndexerDefinition),
    (DOWNLOAD_CLIENT_ENTRY_POINT_GROUP, DownloadClientDefinition),
    (METADATA_PROVIDER_ENTRY_POINT_GROUP, MetadataProviderDefinition),
    (NOTIFIER_ENTRY_POINT_GROUP, NotifierDefinition),
    (MEDIA_SERVER_ENTRY_POINT_GROUP, MediaServerDefinition),
)
#: Each child peaks near 36 MB; four restart a host as fast as eight did.
_MAX_INSPECTIONS = 4


def ships_with_solarr(entry: EntryPoint) -> bool:
    """A built-in: Solarr's own code, imported in the host like the rest of it.

    Only another distribution's plugin needs a disposable interpreter to be
    imported safely; a built-in that failed to import would be a broken host,
    not a broken plugin.
    """

    if entry.dist is not None and entry.dist.name != "solarr":
        # Another wheel may put modules under ``solarr.``; it is still a plugin.
        return False
    return entry.module == "solarr" or entry.module.startswith("solarr.")


class _Origin(IntEnum):
    """Where a plugin was found, in order of precedence for one plugin ID."""

    BUILT_IN = 0
    MANAGED = 1
    ENVIRONMENT = 2


#: Who provides a plugin ID when another copy is ignored; the environment never wins.
_WINNERS = {_Origin.BUILT_IN: "Solarr", _Origin.MANAGED: "a managed plugin"}


@dataclass(frozen=True, slots=True)
class _Candidate:
    entry: EntryPoint
    package: str
    origin: _Origin
    #: The managed folder it was found in, which its processes import from.
    path: str | None = None


def _environment_candidate(entry: EntryPoint) -> _Candidate:
    origin = _Origin.BUILT_IN if ships_with_solarr(entry) else _Origin.ENVIRONMENT
    return _Candidate(entry, entry.name if entry.dist is None else entry.dist.name, origin)


def _managed_candidates(folder: Path, group: str) -> tuple[_Candidate, ...]:
    """One folder's entry points of one kind, read without importing anything.

    Raises whatever a damaged folder's metadata raises. A folder is never
    Solarr's own, whatever its modules or distributions are called.
    """

    path = str(folder.absolute())
    return tuple(
        _Candidate(entry, distribution.name, _Origin.MANAGED, path)
        for distribution in distributions(path=[path])
        for entry in distribution.entry_points
        if entry.group == group
    )


#: One inspection: entry point value, definition class name, managed folder.
type _Inspection = tuple[str, str, str | None]


def _inspect(inspection: _Inspection) -> InspectedPlugin:
    # One call form for every caller, so each reads the others' cached result.
    value, definition_name, path = inspection
    return inspect_entry_point(value, definition_name, path=path)


@cache
def _installed_failures(folders: tuple[Path, ...]) -> dict[_Inspection, BaseException]:
    """Inspect every installed and managed plugin at once, the first time any kind is discovered.

    Each inspection is a child interpreter, and one after another the nine
    bundled ones were most of a host's start. They run concurrently
    here instead, at most four at a time. A success lands in
    ``inspect_entry_point``'s cache, so each kind's discovery reads it there. A
    failure waits for its kind's discovery, which reports it as broken without
    inspecting it again, then takes it out: a later discovery (the next host in
    this process) inspects that plugin afresh, as it did before, so a timeout
    on a loaded machine does not mark it broken for the life of the process.
    """

    found: dict[_Inspection, None] = {}
    for group, definition in INSTALLED_KINDS:
        candidates = [_environment_candidate(entry) for entry in entry_points(group=group)]
        for folder in folders:
            # Each kind's discovery reports a damaged folder.
            with suppress(Exception):
                candidates += _managed_candidates(folder, group)
        for candidate in candidates:
            if candidate.origin is not _Origin.BUILT_IN:
                found[candidate.entry.value, definition.__name__, candidate.path] = None
    jobs = tuple(found)
    if not jobs:
        return {}
    failures: dict[_Inspection, BaseException] = {}
    with ThreadPoolExecutor(max_workers=min(len(jobs), _MAX_INSPECTIONS)) as pool:
        futures = {job: pool.submit(_inspect, job) for job in jobs}
        for job, future in futures.items():
            if (error := future.exception()) is not None:
                failures[job] = error
    return failures


def _host_channel() -> PluginChannel:
    from solarr.plugins.channel import HostPluginChannel

    return HostPluginChannel()


@dataclass(frozen=True, slots=True)
class HostPlugins:
    """The plugin registries one host runs with, one per plugin kind.

    Each kind defaults to the installed entry points, so an embedder or a test
    states only the kinds it controls: ``HostPlugins(indexers=...)`` keeps the
    installed download clients, metadata providers, media servers and notifiers.
    """

    channel: PluginChannel = dataclasses.field(default_factory=_host_channel)

    indexers: PluginRegistry[Indexer] = dataclasses.field(default_factory=discover_indexers)
    download_clients: PluginRegistry[DownloadClient] = dataclasses.field(
        default_factory=discover_download_clients
    )
    metadata_providers: PluginRegistry[MetadataProvider] = dataclasses.field(
        default_factory=discover_metadata_providers
    )
    media_servers: PluginRegistry[MediaServer] = dataclasses.field(
        default_factory=discover_media_servers
    )
    notifiers: PluginRegistry[Notifier] = dataclasses.field(default_factory=discover_notifiers)
    #: What kept a managed plugin from being offered to discovery at all.
    problems: tuple[PluginDiagnostic, ...] = ()

    @classmethod
    def installed(
        cls, folders: Sequence[Path] = (), problems: Sequence[PluginDiagnostic] = ()
    ) -> HostPlugins:
        """Every installed plugin, and those in the managed ``folders``.

        Each folder is the directory that goes on its plugin's import path.
        ``problems`` are reported by the Plugins health check with discovery's.
        """

        return cls(
            problems=tuple(problems),
            indexers=discover_indexers(folders=folders),
            download_clients=discover_download_clients(folders=folders),
            metadata_providers=discover_metadata_providers(folders=folders),
            media_servers=discover_media_servers(folders=folders),
            notifiers=discover_notifiers(folders=folders),
        )


def _discover[DefinitionT: PluginDefinitionView[Any]](
    group: str,
    definition_type: type[DefinitionT],
    candidates: Iterable[EntryPoint] | None,
    folders: Sequence[Path],
) -> tuple[dict[str, DefinitionT], tuple[PluginDiagnostic, ...]]:
    entries = entry_points(group=group) if candidates is None else candidates
    selected = [_environment_candidate(entry) for entry in entries]
    loaded: list[tuple[_Candidate, DefinitionT]] = []
    diagnostics: list[PluginDiagnostic] = []
    for folder in folders:
        try:
            selected += _managed_candidates(folder, group)
        except Exception:  # noqa: BLE001 -- one damaged folder cannot block discovery
            diagnostics.append(
                PluginDiagnostic(str(folder), None, "broken", "plugin folder could not be read")
            )
    for candidate in selected:
        entry = candidate.entry
        try:
            # Explicit candidate collections are the in-process discovery test seam.
            # Installed distributions are inspected in a bounded child, except
            # Solarr's own built-ins. A managed folder always is.
            if candidate.origin is _Origin.MANAGED or (
                candidates is None and candidate.origin is _Origin.ENVIRONMENT
            ):
                key = (entry.value, definition_type.__name__, candidate.path)
                if (failure := _installed_failures(tuple(folders)).pop(key, None)) is not None:
                    raise RuntimeError("plugin inspection failed") from failure
                inspected = _inspect(key)
                # The references stand in for what the child loaded, as they run there.
                value = cast(
                    DefinitionT,
                    cast(Any, definition_type)(
                        inspected.manifest,
                        inspected.factory,
                        upgrade_configuration=inspected.upgrade,
                    ),
                )
            else:
                value = entry.load()
                if not isinstance(value, definition_type):
                    raise TypeError(f"entry point is not a {definition_type.__name__}")
                # Refuse a conversion a child could not import here, as inspection does.
                upgrade_reference(value.upgrade_configuration)
            manifest = value.manifest
            if contract_support(manifest.contract_version, CONTRACT_VERSION) == "unsupported":
                diagnostics.append(
                    PluginDiagnostic(
                        entry.name,
                        manifest.plugin_id,
                        "incompatible",
                        "unsupported contract version",
                    )
                )
                continue
            loaded.append((candidate, value))
        except Exception:  # noqa: BLE001 -- one broken distribution cannot block discovery
            # Managed packages may share an entry point name; each is its own problem.
            name = candidate.package if candidate.origin is _Origin.MANAGED else entry.name
            diagnostics.append(
                PluginDiagnostic(name, None, "broken", "entry point could not be loaded")
            )

    by_id: dict[str, list[tuple[_Candidate, DefinitionT]]] = defaultdict(list)
    for candidate, definition in loaded:
        by_id[definition.manifest.plugin_id].append((candidate, definition))
    definitions: dict[str, DefinitionT] = {}
    for plugin_id, copies in sorted(by_id.items()):
        winner = min(candidate.origin for candidate, _definition in copies)
        diagnostics.extend(
            _shadowed(candidate, plugin_id, winner)
            for candidate, _definition in copies
            if candidate.origin is not winner
        )
        matches = [copy for copy in copies if copy[0].origin is winner]
        if len(matches) != 1:
            diagnostics.extend(
                PluginDiagnostic(
                    candidate.entry.name, plugin_id, "duplicate", "duplicate plugin ID quarantined"
                )
                for candidate, _definition in matches
            )
            continue
        candidate, definition = matches[0]
        definitions[plugin_id] = definition
        diagnostics.append(
            PluginDiagnostic(candidate.entry.name, plugin_id, "available", "adapter available")
        )
        version = definition.manifest.contract_version
        if contract_support(version, CONTRACT_VERSION) == "deprecated":
            diagnostics.append(
                PluginDiagnostic(
                    candidate.entry.name,
                    plugin_id,
                    "deprecated",
                    f"still works, but uses contract version {version},"
                    " which a later Solarr will not load",
                )
            )
    return definitions, tuple(diagnostics)


def upgrade_reference(upgrade: ConfigurationUpgrade | None) -> FactoryReference | None:
    """A definition's conversion by name, so that it runs in a child whoever loaded it.

    Inspection already gives a reference; a conversion the host imported (a
    built-in's) is named here. Raises ``TypeError`` when it cannot be imported by name.
    """

    if upgrade is None or isinstance(upgrade, FactoryReference):
        return upgrade
    return FactoryReference(*importable_name(upgrade, "settings conversion"))


def _shadowed(candidate: _Candidate, plugin_id: str, winner: _Origin) -> PluginDiagnostic:
    kind = "managed package" if candidate.origin is _Origin.MANAGED else "installed package"
    return PluginDiagnostic(
        candidate.entry.name,
        plugin_id,
        "shadowed",
        f"{kind} {candidate.package} ignored: {_WINNERS[winner]} already provides {plugin_id}",
    )
