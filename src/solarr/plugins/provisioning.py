"""Transport-independent provisioning of indexer instances for a compatibility surface.

A compatibility adapter translates its upstream payloads into the normalized
commands here; this module then creates, inspects, updates, and removes
ordinary durable indexer plugin instances (ADR-0018 Decision 5). It knows
nothing about upstream field names, implementation literals, or HTTP.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace

from solarr.host import WriteCoordinator
from solarr.plugins.indexers import IndexerService
from solarr.plugins.lifecycle import InstanceConflict, PreparedPlugin
from solarr.plugins.registry import ActivationError
from solarr.storage.compat import CompatibilityIndexer, CompatibilityIndexerStore
from solarr.storage.plugins import PluginInstance


class ProvisioningError(Exception):
    """A command that a compatibility surface must report as a validation failure."""

    def __init__(self, message: str, *, property_name: str = "") -> None:
        super().__init__(message)
        self.property_name = property_name
        self.message = message


class NameInUse(ProvisioningError):
    """Another resource of this surface already has the requested name."""

    def __init__(self) -> None:
        super().__init__("name is already in use", property_name="name")


@dataclass(frozen=True, slots=True)
class IndexerRequest:
    """One upstream definition, already normalized by its compatibility adapter."""

    name: str
    plugin_id: str
    configuration: Mapping[str, str]
    document: str
    enabled: bool = True
    # Configuration fields the upstream definition has no way to state. An
    # update keeps their stored values instead of resetting them.
    inexpressible: frozenset[str] = frozenset()
    # Values a new instance starts with; an update never applies them.
    creation_defaults: Mapping[str, str] = field(default_factory=dict[str, str])
    # What an earlier definition of the resource stated of the fields that a
    # person may set instead. An update follows the new definition only while
    # the stored value is still the one the earlier definition stated.
    overridable: Callable[[str], Mapping[str, str]] = field(default=lambda _document: {})


@dataclass(frozen=True, slots=True)
class ProvisionedIndexer:
    remote_id: int
    instance_key: str
    document: str
    # The instance's stored configuration, so an adapter that had to keep a
    # secret out of its own document can put the value back when it renders.
    configuration: Mapping[str, str]


class IndexerProvisioning:
    def __init__(
        self,
        indexers: IndexerService,
        resources: CompatibilityIndexerStore,
        writes: WriteCoordinator,
        *,
        surface: str,
    ) -> None:
        self._indexers = indexers
        self._resources = resources
        self._writes = writes
        self._surface = surface

    def list(self) -> tuple[ProvisionedIndexer, ...]:
        return tuple(self._provisioned(resource) for resource in self._resources.list())

    def get(self, remote_id: int) -> ProvisionedIndexer:
        return self._provisioned(self._resources.get(remote_id))

    def _provisioned(self, resource: CompatibilityIndexer) -> ProvisionedIndexer:
        configuration: Mapping[str, str] = {}
        with suppress(LookupError):
            configuration = self._indexers.get(resource.instance_key).instance.configuration
        return ProvisionedIndexer(
            resource.remote_id, resource.instance_key, resource.document, configuration
        )

    def test(self, plugin_id: str, configuration: Mapping[str, str]) -> None:
        """Probe an ephemeral configuration; raise when it is not usable."""

        try:
            result = self._indexers.test(
                plugin_id, self._indexers.configuration_version(plugin_id), configuration
            )
        except (ActivationError, LookupError, TypeError, ValueError) as error:
            raise ProvisioningError(str(error)) from None
        if not result.ok:
            raise ProvisioningError(result.message)

    def check_name(self, name: str, *, remote_id: int | None) -> None:
        """Refuse ``name`` if another resource holds it, before anything is probed.

        Upstream validates the resource before it tests the connection, so a
        duplicate answers as a duplicate even when its indexer is unreachable.
        This early read is advisory; the write repeats it under the lock.
        """

        replacing: str | None = None
        if remote_id is not None:
            with suppress(LookupError):
                replacing = self._resources.get(remote_id).instance_key
        self._check_name(name, replacing=replacing)

    def provision(self, request: IndexerRequest, *, validate: bool = True) -> ProvisionedIndexer:
        # Merged before the probe, so it tests the configuration that is stored.
        request = replace(
            request, configuration={**request.creation_defaults, **request.configuration}
        )
        self.check_name(request.name, remote_id=None)
        # The probe talks to a remote host over the network, so it stays outside
        # the write lock: every other writer in the host would otherwise wait on
        # an unreachable indexer. A forced save skips the probe, because it is
        # the client's one retry after a refusal.
        if validate:
            self.test(request.plugin_id, request.configuration)

        def store() -> ProvisionedIndexer:
            # The name check, unlike the probe, must hold the lock: a name
            # checked outside it can be taken before the instance lands. It is
            # upstream's shared validation, which a forced save does not skip.
            self._check_name(request.name, replacing=None)
            # The resource is numbered first because its remote ID names the
            # plugin instance; a failed activation then rolls it straight back.
            resource = self._resources.add(request.document, self._key)
            try:
                self._instance(
                    resource.remote_id, resource.instance_key, request, prepared=prepared
                )
            except Exception:
                self._rollback(resource.remote_id)
                raise
            return self._provisioned(resource)

        with self._prepare(request) as prepared:
            return self._writes.run(store)

    def update(
        self, remote_id: int, request: IndexerRequest, *, validate: bool = True
    ) -> ProvisionedIndexer:
        self.check_name(request.name, remote_id=remote_id)

        def snapshot() -> tuple[CompatibilityIndexer, PluginInstance]:
            resource = self._resources.get(remote_id)
            return resource, self._indexers.get(resource.instance_key).instance

        base_resource, base_instance = self._writes.run(snapshot)
        # Merged before the probe, so it tests the configuration that is stored.
        kept = {
            field: value
            for field, value in base_instance.configuration.items()
            if field in request.inexpressible
        }
        configuration = {**kept, **request.configuration}
        for name, stated in request.overridable(base_resource.document).items():
            current = base_instance.configuration.get(name, "")
            if current == stated:
                continue
            # A field a person cleared is stored by leaving it out.
            configuration.pop(name, None)
            if current:
                configuration[name] = current
        request = replace(request, configuration=configuration)
        if validate:
            self.test(request.plugin_id, request.configuration)

        def store() -> ProvisionedIndexer:
            resource = self._resources.get(remote_id)
            if (
                resource != base_resource
                or self._indexers.get(resource.instance_key).instance != base_instance
            ):
                raise InstanceConflict(
                    "indexer changed while activation was running; reload and retry"
                )
            self._check_name(request.name, replacing=resource.instance_key)
            updated = self._resources.replace(remote_id, request.document)
            try:
                self._instance(
                    remote_id, resource.instance_key, request, replace=True, prepared=prepared
                )
            except Exception:
                # The instance's save commits on its own (ADR-0076), so a
                # refused activation must not leave a document the running
                # adapter does not match.
                self._resources.replace(remote_id, resource.document)
                raise
            return self._provisioned(updated)

        with self._prepare(request) as prepared:
            return self._writes.run(store)

    def remove(self, remote_id: int) -> None:
        def store() -> None:
            resource = self._resources.get(remote_id)
            # The instance goes first: a failure then leaves the resource in
            # place and the delete retryable, rather than orphaning an adapter.
            # An instance already gone must not keep its resource alive.
            with suppress(LookupError):
                self._indexers.remove(resource.instance_key)
            self._resources.remove(remote_id)

        self._writes.run(store)

    @contextmanager
    def _prepare(self, request: IndexerRequest) -> Generator[PreparedPlugin]:
        try:
            with self._indexers.prepare_plugin(
                request.plugin_id, self._version(request.plugin_id), request.configuration
            ) as prepared:
                yield prepared
        except (ActivationError, FileExistsError, LookupError, TypeError, ValueError) as error:
            raise ProvisioningError(str(error)) from None

    def _instance(
        self,
        remote_id: int,
        key: str,
        request: IndexerRequest,
        *,
        replace: bool = False,
        prepared: PreparedPlugin,
    ) -> None:
        tag_ids = self._indexers.get(key).instance.tag_ids if replace else ()
        instance = PluginInstance(
            None,
            key,
            request.name,
            request.plugin_id,
            self._version(request.plugin_id),
            dict(request.configuration),
            request.enabled,
            # Provenance records which surface manages the instance, so a later
            # slice can correlate the surfaces without merging them by name.
            f"{self._surface}:{remote_id}",
            None,
            tag_ids,
        )
        try:
            if replace:
                self._indexers.replace(instance, prepared=prepared)
            else:
                self._indexers.add(instance, prepared=prepared)
        except (ActivationError, FileExistsError, LookupError, TypeError, ValueError) as error:
            raise ProvisioningError(str(error)) from None

    def _version(self, plugin_id: str) -> int:
        try:
            return self._indexers.configuration_version(plugin_id)
        except LookupError as error:
            raise ProvisioningError(str(error)) from None

    def _check_name(self, name: str, *, replacing: str | None) -> None:
        """Upstream's provider rule: no other resource of this surface by this name.

        Upstream compares ignoring case and refuses even under a forced save,
        which skips only the connection test; its own resources are the scope,
        so the same definition synced to both surfaces is two instances.
        """

        # ``lower`` approximates upstream's invariant-culture ignore-case
        # compare; the two can differ for a few non-ASCII letters.
        wanted = name.lower()
        for resource in self._resources.list():
            if resource.instance_key == replacing:
                continue
            try:
                existing = self._indexers.get(resource.instance_key)
            except LookupError:
                continue
            if existing.instance.name.lower() == wanted:
                raise NameInUse

    def _rollback(self, remote_id: int) -> None:
        with suppress(LookupError):
            self._resources.remove(remote_id)

    def _key(self, remote_id: int) -> str:
        return f"{self._surface}:indexer:{remote_id}"
