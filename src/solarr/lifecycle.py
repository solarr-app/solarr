"""Generic host-owned lifecycle for durable, configured plugin instances.

One shared implementation of the ADR-0018 lifecycle rules — activation before
persistence, unavailable-instance preservation, secret redaction, adapter
reuse per configuration generation — parameterized only by the adapter type.
Kind-specific operations live in the concrete services.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Event, Thread
from typing import Literal, Protocol, cast

from solarr.configuration_upgrade import current_configuration
from solarr.host import WriteCoordinator
from solarr.log_text import may_be_secret, redact_credentials, strip_urls
from solarr.plugin_channel import Generation, HostPluginChannel, PluginChannel, PluginStarting
from solarr.plugins import ActivationError, ConfigurationError, PluginDiagnostic, PluginRegistry
from solarr.profiles import comparable_name
from solarr.storage import PluginInstance, PluginInstanceStore
from solarr.transaction import commit_pending
from solarr_plugin_api import PluginManifest, ProbeResult, http_origin

logger = logging.getLogger(__name__)


class Probeable(Protocol):
    """Every contract kind exposes a bounded connectivity probe."""

    def probe(self) -> ProbeResult: ...


class InstanceConflict(RuntimeError):
    """A newer save or deletion won while this generation was activating."""


class InstanceNameTaken(ValueError):
    """An instance refused because another of its kind already goes by its name."""

    def __init__(self, kind_label: str, name: str) -> None:
        super().__init__(f"another {kind_label} is already called {name!r}")
        self.name = name


@dataclass(frozen=True, slots=True)
class InstanceStatus:
    instance: PluginInstance
    status: str
    message: str
    configuration: Mapping[str, str]


@dataclass(slots=True)
class PreparedPlugin:
    generation: Generation
    plugin_id: str
    version: int
    configuration: dict[str, str]
    adopted: bool = False


class PluginInstanceService[AdapterT: Probeable]:
    def __init__(
        self,
        registry: PluginRegistry[AdapterT],
        store: PluginInstanceStore,
        writes: WriteCoordinator,
        *,
        kind_label: str,
        channel: PluginChannel | None = None,
    ) -> None:
        self._registry = registry
        self._store = store
        self._writes = writes
        self._kind_label = kind_label
        self._channel = channel if channel is not None else HostPluginChannel()
        self._running: dict[str, Generation] = {}
        self._versions: dict[str, int] = {}
        self._starting: set[str] = set()
        self._unavailable: dict[str, str] = {}
        self._startup_stopped = Event()
        self._startup_threads: list[Thread] = []
        self._configuration_generation = 0
        for instance in store.list():
            self._realize(instance)

    def test(
        self,
        plugin_id: str,
        config_schema_version: int,
        configuration: Mapping[str, object],
        *,
        instance_key: str | None = None,
        retain_secret_fields: Sequence[str] = (),
    ) -> ProbeResult:
        merged = self._writes.run(
            lambda: self._configuration(
                plugin_id,
                config_schema_version,
                configuration,
                instance_key,
                retain_secret_fields,
            )
        )
        generation = Generation(f"test-{plugin_id}")
        normalized = self._activate(generation, plugin_id, config_schema_version, merged)
        try:
            result = cast(
                ProbeResult,
                self._channel.call(
                    generation,
                    "probe",
                    timeout=max(
                        self._channel.limits.probe, self._stated_timeout(plugin_id, normalized)
                    ),
                ),
            )
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            reason = self._describe(plugin_id, normalized, error)
            return ProbeResult(False, f"{self._kind_label} probe failed: {reason}")
        finally:
            self._channel.release(generation)
        return ProbeResult(
            result.ok, self._registry.redact_text(plugin_id, normalized, result.message)
        )

    def probe(self, key: str) -> ProbeResult:
        """Probe one saved, running instance, with its secrets redacted.

        Raises ``LookupError`` for an unknown or disabled instance and
        ``ActivationError`` for one whose adapter is not running, so a caller
        can tell "not contacted" from "contacted and failed".
        """

        instance = self._store.get(key)
        try:
            limit = max(self._channel.limits.probe, self.answer_timeout(key))
            result = cast(ProbeResult, self._call(key, "probe", timeout=limit))
        except PluginStarting:
            raise
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            reason = self._describe(instance.plugin_id, instance.configuration, error)
            return ProbeResult(False, f"{self._kind_label} probe failed: {reason}")
        return ProbeResult(
            result.ok,
            self._registry.redact_text(instance.plugin_id, instance.configuration, result.message),
        )

    def answer_timeout(self, key: str) -> float:
        """How long the instance's own settings let its service take to answer.

        In seconds, at most ``ChannelLimits.answer``; 0 when its plugin marks no
        such field. A caller takes the longer of this and its own limit, so only
        an instance given a longer timeout is waited on for longer.
        """

        try:
            instance = self._store.get(key)
            return self._stated_timeout(instance.plugin_id, instance.configuration)
        except Exception:  # noqa: BLE001 -- without an answer the caller's own limit stands
            return 0.0

    def _stated_timeout(self, plugin_id: str, configuration: Mapping[str, str]) -> float:
        for field in self._registry.manifest(plugin_id).configuration:
            if not field.answer_timeout:
                continue
            try:
                seconds = float(configuration.get(field.name, field.default or ""))
            except ValueError:
                continue
            # False for NaN too.
            if seconds > 0:
                return min(seconds, self._channel.limits.answer)
        return 0.0

    def display_name(self, key: str) -> str:
        """The instance's configured name, or its key once it is gone."""

        try:
            return self._store.get(key).name
        except Exception:  # noqa: BLE001 -- a name is narration, never a failure
            return key

    def _failure(
        self, key: str, operation: str, error: Exception, *, hidden: Sequence[str] = ()
    ) -> str:
        """One instance's failed call, named for people with the plugin's reason.

        The reason is what tells a refused credential from an unreachable host, so the boundary
        keeps it rather than a bare "failed". It is
        the exception's type and message with the instance's secret values,
        anything credential-shaped and any URL removed: the text leaves the
        host as refusals and stored messages, not only through the log's own
        redactor, and a plugin's message can echo its request URL, whose query
        carries credentials or a signed release link (ADR-0049). ``hidden`` is
        further text to remove, such as a link's path, which looks like no URL.
        """

        try:
            instance = self._store.get(key)
        except Exception:  # noqa: BLE001 -- naming a failure must not replace it
            return f"{self._kind_label} {key!r} {operation} failed: {type(error).__name__}"
        reason = self._describe(instance.plugin_id, instance.configuration, error, hidden)
        return f"{self._kind_label} {instance.name!r} {operation} failed: {reason}"

    def _reason(self, key: str, error: Exception, hidden: Sequence[str] = ()) -> str:
        """The plugin's own words for a failed call, redacted; empty when there are none."""

        try:
            instance = self._store.get(key)
        except Exception:  # noqa: BLE001 -- explaining a failure must not replace it
            return ""
        return self._redacted(instance.plugin_id, instance.configuration, error, hidden)

    def _describe(
        self,
        plugin_id: str,
        configuration: Mapping[str, str],
        error: Exception,
        hidden: Sequence[str] = (),
    ) -> str:
        text = self._redacted(plugin_id, configuration, error, hidden)
        name = type(error).__name__
        return f"{name}: {text}" if text else name

    def _redacted(
        self,
        plugin_id: str,
        configuration: Mapping[str, str],
        error: Exception,
        hidden: Sequence[str] = (),
    ) -> str:
        """The error's own words without secrets or URLs; empty when it has none."""

        try:
            text = str(error)
            for value in hidden:
                text = text.replace(value, "(url)")
            redacted = self._registry.redact_text(plugin_id, configuration, text)
            return strip_urls(redact_credentials(redacted)).strip()
        except Exception:  # noqa: BLE001 -- describing a failure must not raise another
            return ""

    def secret_values(self) -> tuple[str, ...]:
        """Every stored secret configuration value, for diagnostic redaction."""

        values: list[str] = []
        for instance in self._store.list():
            if self._mismatch(instance) is not None:
                # Fields of a missing plugin, or of another settings version,
                # cannot be classified, so any stored value that could be a
                # secret is treated as one; only values no credential looks
                # like are left in the text.
                values.extend(
                    value for value in instance.configuration.values() if may_be_secret(value)
                )
                continue
            for field in self._registry.manifest(instance.plugin_id).configuration:
                if field.secret and (value := instance.configuration.get(field.name)):
                    values.append(value)
        return tuple(values)

    @property
    def configuration_generation(self) -> int:
        """Bumped after every stored instance write, so a secret cache knows to reread."""

        return self._configuration_generation

    @property
    def discovery_diagnostics(self) -> tuple[PluginDiagnostic, ...]:
        """Every discovery outcome of this kind: loaded (``available``), outdated or failed."""

        repeated = tuple(
            PluginDiagnostic(
                self.display_name(key),
                None,
                "broken",
                "plugin worker repeatedly crashed or stalled",
            )
            for key, generation in tuple(self._running.items())
            if self._channel.failures(generation) >= 2
        )
        return self._registry.diagnostics + repeated

    @property
    def manifests(self) -> tuple[PluginManifest, ...]:
        """Every installed plugin of this kind.

        A caller cannot configure an instance it cannot see the fields of, so
        discovery is part of the surface rather than something read out of the
        documentation.
        """

        return self._registry.manifests

    def configuration_version(self, plugin_id: str) -> int:
        """The configuration-schema version an instance of ``plugin_id`` must declare."""

        return self._registry.manifest(plugin_id).config_schema_version

    def free_key(self, name: str) -> str:
        """A key no instance of any kind holds, derived from ``name``."""

        return self._store.free_key(name)

    @contextmanager
    def prepare_plugin(
        self, plugin_id: str, version: int, configuration: Mapping[str, object]
    ) -> Generator[PreparedPlugin]:
        """Activate before a host-owned compound write; release unless it adopts the worker."""
        generation = Generation(f"candidate-{plugin_id}")
        normalized = self._activate(generation, plugin_id, version, configuration)
        prepared = PreparedPlugin(generation, plugin_id, version, normalized)
        try:
            yield prepared
        finally:
            if not prepared.adopted:
                self._channel.release(generation)

    def add(
        self,
        instance: PluginInstance,
        *,
        distinct_name: bool = False,
        prepared: PreparedPlugin | None = None,
    ) -> InstanceStatus:
        """Store a new instance; with ``distinct_name``, refuse a name in use.

        Two indexers both called "Newznab" are two rows, two menus and two
        remove questions nobody can tell apart, so the native surface asks for
        a distinct name within the kind, compared as formats and profiles are
        (``comparable_name``). The check runs inside the write, so concurrent
        creates of one name end with one instance and one refusal. The
        compatibility surfaces pass nothing: a client syncing one definition to
        both applications legitimately leaves two instances of one name, and
        each surface applies upstream's own rule to its own resources.
        """

        return self._persist(
            instance,
            None,
            self._store.add,
            distinct_name="add" if distinct_name else False,
            prepared=prepared,
        )

    def replace(
        self,
        instance: PluginInstance,
        *,
        retain_secret_fields: Sequence[str] = (),
        distinct_name: bool = False,
        prepared: PreparedPlugin | None = None,
    ) -> InstanceStatus:
        """Rewrite an instance; with ``distinct_name``, refuse renaming onto another.

        Only a change of name is checked: an instance that already shares its
        name (stored before this rule, or provisioned by a compatibility
        surface) stays editable under it, so an edit is never refused over a
        clash it did not cause.
        """

        return self._persist(
            instance,
            instance.id,
            self._store.replace,
            retain_secret_fields=retain_secret_fields,
            distinct_name="replace" if distinct_name else False,
            prepared=prepared,
        )

    def _refuse_taken_name(self, instance: PluginInstance, *, replacing: bool) -> None:
        wanted = comparable_name(instance.name)
        if replacing and comparable_name(self._store.get(instance.key).name) == wanted:
            return
        if any(
            other.key != instance.key and comparable_name(other.name) == wanted
            for other in self._store.list()
        ):
            raise InstanceNameTaken(self._kind_label, instance.name.strip())

    def _persist(
        self,
        instance: PluginInstance,
        instance_id: int | None,
        save: Callable[[PluginInstance], PluginInstance],
        *,
        retain_secret_fields: Sequence[str] = (),
        distinct_name: Literal["add", "replace", False] = False,
        prepared: PreparedPlugin | None = None,
    ) -> InstanceStatus:
        def prepare() -> tuple[int, dict[str, object]]:
            if distinct_name:
                self._refuse_taken_name(instance, replacing=distinct_name == "replace")
            if instance.notification_events is not None:
                if self._kind_label != "notifier":
                    raise ValueError("notification events require a notifier instance")
                if any(event != "download.imported" for event in instance.notification_events):
                    raise ValueError("unknown notification event")
            if instance.tag_ids and self._kind_label != "indexer":
                raise ValueError("tag scope requires an indexer instance")
            configuration = self._configuration(
                instance.plugin_id,
                instance.config_schema_version,
                instance.configuration,
                instance.key if retain_secret_fields else None,
                retain_secret_fields,
            )
            return self._versions.get(instance.key, 0), configuration

        base, configuration = self._writes.run(prepare)
        if prepared is None:
            generation = Generation(instance.key)
            normalized = self._activate(
                generation, instance.plugin_id, instance.config_schema_version, configuration
            )
        else:
            if prepared.adopted or (
                prepared.plugin_id,
                prepared.version,
                prepared.configuration,
            ) != (instance.plugin_id, instance.config_schema_version, configuration):
                raise ValueError("prepared plugin does not match the saved configuration")
            generation, normalized = prepared.generation, prepared.configuration
        previous: Generation | None = None

        def store() -> InstanceStatus:
            nonlocal previous
            if self._versions.get(instance.key, 0) != base:
                raise InstanceConflict(
                    "plugin instance changed while activation was running; reload and retry"
                )
            if distinct_name:
                self._refuse_taken_name(instance, replacing=distinct_name == "replace")
            validated = PluginInstance(
                instance_id,
                instance.key,
                instance.name,
                instance.plugin_id,
                instance.config_schema_version,
                normalized,
                instance.enabled,
                instance.provenance,
                None
                if instance.notification_events is None
                else tuple(dict.fromkeys(instance.notification_events)),
                tuple(dict.fromkeys(instance.tag_ids)),
            )
            saved = save(validated)
            # The in-memory state below follows a durable row, not one a later
            # failure of an enclosing write could still roll back.
            commit_pending()
            self._versions[instance.key] = base + 1
            previous = self._running.pop(instance.key, None)
            self._starting.discard(instance.key)
            self._unavailable.pop(instance.key, None)
            if saved.enabled:
                self._running[instance.key] = generation
            # Last, so nothing the replaced instance answers counts as the new one's.
            self._configuration_generation += 1
            return self._status(saved)

        try:
            result = self._writes.run(store)
            if prepared is not None:
                prepared.adopted = True
        except BaseException:
            self._channel.release(generation)
            raise
        if previous is not None:
            self._channel.release(previous)
        if not instance.enabled:
            self._channel.release(generation)
        return result

    def _activate(
        self,
        generation: Generation,
        plugin_id: str,
        version: int,
        configuration: Mapping[str, object],
    ) -> dict[str, str]:
        factory = self._registry.factory(plugin_id, version)
        normalized = self._registry.normalize_configuration(plugin_id, configuration)
        try:
            self._channel.activate(generation, factory, normalized, self._kind_label)
        except UnicodeError:
            self._channel.release(generation)
            raise ActivationError(f"activation failed for plugin {plugin_id!r}") from None
        except ValueError as error:
            self._channel.release(generation)
            message = self._registry.redact_text(plugin_id, normalized, str(error)).strip()
            raise ConfigurationError(
                message or f"invalid configuration for plugin {plugin_id!r}"
            ) from None
        except Exception:  # noqa: BLE001 -- arbitrary factory errors are never exposed
            self._channel.release(generation)
            raise ActivationError(f"activation failed for plugin {plugin_id!r}") from None
        return normalized

    def _configuration(
        self,
        plugin_id: str,
        config_schema_version: int,
        configuration: Mapping[str, object],
        instance_key: str | None,
        retain_secret_fields: Sequence[str],
    ) -> dict[str, object]:
        candidate = dict(configuration)
        retained = tuple(retain_secret_fields)
        if instance_key is None:
            if retained:
                raise ValueError("retaining stored secrets requires an instance key")
            return candidate
        existing = self._store.get(instance_key)
        if (
            existing.plugin_id != plugin_id
            or existing.config_schema_version != config_schema_version
        ):
            raise ValueError("stored instance requires matching plugin identity")
        fields = {field.name: field for field in self._registry.manifest(plugin_id).configuration}
        for name in retained:
            field = fields.get(name)
            if field is None:
                raise ValueError(f"unknown retained configuration field: {name}")
            if not field.secret:
                raise ValueError(f"retained configuration field is not secret: {name}")
            if name in candidate:
                raise ValueError(f"retained configuration field also has a candidate value: {name}")
            value = existing.configuration.get(name)
            if value is None:
                raise ValueError(f"stored secret is missing: {name}")
            if field.destination_fields:
                for destination in field.destination_fields:
                    previous = existing.configuration.get(destination)
                    proposed = candidate.get(destination)
                    if previous is None and proposed is None:
                        continue
                    if (
                        previous is None
                        or not isinstance(proposed, str)
                        or http_origin(previous) != http_origin(proposed)
                    ):
                        raise ValueError("retained secret requires an unchanged destination origin")
            elif {
                key: value
                for key, value in candidate.items()
                if key not in fields or not fields[key].secret
            } != {
                key: value
                for key, value in existing.configuration.items()
                if key not in fields or not fields[key].secret
            }:
                raise ValueError("retained secret requires unchanged non-secret configuration")
            candidate[name] = value
        return candidate

    def remove(self, key: str) -> None:
        def remove() -> None:
            self._store.remove(key)
            commit_pending()
            self._versions[key] = self._versions.get(key, 0) + 1
            generation = self._running.pop(key, None)
            self._starting.discard(key)
            self._unavailable.pop(key, None)
            self._configuration_generation += 1
            if generation is not None:
                self._channel.release(generation)

        self._writes.run(remove)

    def get(self, key: str) -> InstanceStatus:
        return self._status(self._store.get(key))

    def list(self) -> tuple[InstanceStatus, ...]:
        return tuple(self._status(instance) for instance in self._store.list())

    def capable_keys(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None = None
    ) -> tuple[str, ...]:
        """Enabled, running instance keys whose manifest capabilities cover ``required``.

        This is the only instance-selection surface acquisition may use:
        contract kind (this service) plus capabilities (ADR-0020 Decision 1).
        """

        return self.capable_selection(required, target_tag_ids=target_tag_ids)[0]

    def capable_selection(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None
    ) -> tuple[tuple[str, ...], bool]:
        """Eligible keys and whether any capable instance existed before tag scoping."""

        keys: list[str] = []
        capable = False
        for instance in self._store.list():
            if not instance.enabled or instance.key not in self._running:
                continue
            try:
                manifest = self._registry.manifest(instance.plugin_id)
            except LookupError:
                continue
            if required <= manifest.capabilities:
                capable = True
                if (
                    target_tag_ids is None
                    or not instance.tag_ids
                    or target_tag_ids.intersection(instance.tag_ids)
                ):
                    keys.append(instance.key)
        return tuple(keys), capable

    def _generation(self, key: str) -> Generation:
        generation = self._running.get(key)
        if key in self._starting:
            raise PluginStarting("plugin instance starting")
        if generation is not None:
            return generation
        if not self._store.get(key).enabled:
            raise LookupError(f"plugin instance is disabled: {key!r}")
        message = self._unavailable.get(key, "adapter is not running")
        raise ActivationError(f"plugin instance unavailable: {message}")

    def _call(
        self,
        key: str,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object:
        return self._channel.call(
            self._generation(key),
            method,
            arguments,
            timeout=timeout,
            keywords=keywords,
            on_late=on_late,
        )

    @property
    def channel(self) -> PluginChannel:
        """The host-owned call collaborator supplied when this service was built."""
        return self._channel

    def shutdown(self) -> None:
        self.stop_startup()
        self._channel.shutdown()
        self.join_startup()

    def stop_startup(self) -> None:
        """Cancel pending startup retries without affecting the shared channel."""
        self._startup_stopped.set()

    def join_startup(self) -> None:
        """Wait for saved-instance activation threads after the channel closes."""
        for thread in self._startup_threads:
            thread.join()
        self._startup_threads.clear()

    def _mismatch(self, instance: PluginInstance) -> str | None:
        """Why the installed plugin cannot say which stored values are secret, if it cannot."""

        try:
            manifest = self._registry.manifest(instance.plugin_id)
        except LookupError as error:
            return str(error)
        if manifest.config_schema_version != instance.config_schema_version:
            return (
                f"stored settings are version {instance.config_schema_version};"
                f" the plugin uses version {manifest.config_schema_version}"
            )
        return None

    def _status(self, instance: PluginInstance) -> InstanceStatus:
        # One read: a save or activation finishing on another thread can drop
        # the key between a membership test and a lookup.
        failure = self._unavailable.get(instance.key)
        state = "unavailable"
        if failure is None:
            # Enabled or not, settings the plugin cannot classify are all masked.
            failure = self._mismatch(instance)
            if failure is not None and instance.key in self._starting:
                # Their conversion is still running.
                state, failure = "starting", "plugin instance starting"
        if failure is not None:
            configuration = {name: "********" for name in instance.configuration}
            return InstanceStatus(instance, state, failure, configuration)
        normalized = dict(instance.configuration)
        state, message = ("disabled", "instance disabled")
        if instance.enabled:
            generation = self._running.get(instance.key)
            if instance.key in self._starting:
                state, message = "starting", "plugin instance starting"
            elif generation is not None:
                state, message = self._channel.status(generation)
            else:
                state, message = "unavailable", "adapter is not running"
        return InstanceStatus(
            instance,
            state,
            self._registry.redact_text(instance.plugin_id, normalized, message),
            self._registry.redact(instance.plugin_id, normalized),
        )

    def _realize(self, instance: PluginInstance) -> None:
        """Bring a saved connection's settings up to date, then start it if it is enabled.

        The settings conversion runs once, before and outside the activation
        retries, and for disabled connections too.
        """

        generation = Generation(instance.key)
        if instance.enabled:
            self._running[instance.key] = generation
            self._starting.add(instance.key)

        def attempt(current: PluginInstance) -> tuple[str | None, bool]:
            try:
                self._activate(
                    generation,
                    current.plugin_id,
                    current.config_schema_version,
                    current.configuration,
                )
            except ActivationError as error:
                return str(error), True
            except (LookupError, ValueError) as error:
                return str(error), False
            return None, False

        def activate() -> None:
            if self._startup_stopped.is_set():
                return
            outcome = self._bring_up_to_date(instance.key)
            if not instance.enabled:
                return
            if outcome is None:
                # An edit or delete won; ``adopt`` leaves what it did alone.
                failure = (
                    "its settings changed while they were converted;"
                    " restart Solarr or enter its settings again"
                )
                retryable = False
            else:
                current, failure = outcome
                retryable = False
                if failure is None:
                    failure, retryable = attempt(current)
            # Do not block startup or the shared write coordinator during backoff.
            # Configuration refusals won't improve without an edit.
            if self._channel.asynchronous_startup and outcome is not None:
                for delay in (1.0, 2.0):
                    if not retryable:
                        break
                    if self._startup_stopped.wait(delay):
                        return
                    if self._running.get(instance.key) != generation:
                        return
                    failure, retryable = attempt(outcome[0])

            def adopt() -> None:
                if self._startup_stopped.is_set() or self._running.get(instance.key) != generation:
                    self._channel.release(generation)
                    return
                self._starting.discard(instance.key)
                if failure is not None:
                    self._running.pop(instance.key, None)
                    self._unavailable[instance.key] = failure

            self._writes.run(adopt)

        if self._channel.asynchronous_startup:
            thread = Thread(target=activate, name="solarr-plugin-activate", daemon=True)
            self._startup_threads.append(thread)
            thread.start()
        else:
            activate()

    def _bring_up_to_date(self, key: str) -> tuple[PluginInstance, str | None] | None:
        """The saved connection in its plugin's settings version, or why it cannot be.

        Converted or restored settings are stored, the old ones kept, before
        anything activates them (ADR-0082). The plugin's function runs outside
        the write coordinator; an edit or delete saved meanwhile wins and the
        result is dropped: ``None``. A failure is recorded in the same
        coordinated write, so it never outlives such an edit either.
        """

        def read() -> tuple[int, PluginInstance]:
            return self._versions.get(key, 0), self._store.get(key)

        try:
            base, instance = self._writes.run(read)
        except LookupError:
            return None
        failure: str | None = None
        version, configuration = instance.config_schema_version, dict(instance.configuration)
        try:
            version, configuration = current_configuration(
                self._registry, self._store, instance, timeout=self._channel.limits.activation
            )
        except ConfigurationError as error:
            failure = str(error)
        except LookupError:
            # The plugin is not installed: activation says so.
            return instance, None
        except Exception as error:  # noqa: BLE001 -- a plugin problem must not stop the host
            # Only the type is named: the text may quote settings of another version.
            failure = (
                f"its settings could not be brought up to date: {type(error).__name__};"
                " enter its settings again"
            )
        if failure is None and version == instance.config_schema_version:
            return instance, None

        def store() -> tuple[PluginInstance, str | None] | None:
            try:
                if self._versions.get(key, 0) != base or self._store.get(key) != instance:
                    return None
            except LookupError:
                return None
            if failure is not None:
                self._unavailable[key] = failure
                return instance, failure
            converted = self._store.convert(instance, version, configuration)
            commit_pending()
            self._configuration_generation += 1
            self._versions[key] = base + 1
            return converted, None

        outcome = self._writes.run(store)
        if outcome is not None:
            name = f"{self._kind_label} {instance.name!r}"
            if failure is not None:
                logger.warning("%s is unavailable: %s", name, failure)
            elif version < instance.config_schema_version:
                logger.warning(
                    "%s: restored its version %d settings, kept from before the plugin was"
                    " updated; changes made to it since then are lost",
                    name,
                    version,
                )
            else:
                logger.info(
                    "%s: converted its settings from version %d to %d",
                    name,
                    instance.config_schema_version,
                    version,
                )
        return outcome
