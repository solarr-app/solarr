"""Transport-independent lifecycle and operations for metadata providers."""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from threading import Event, Lock
from time import monotonic
from typing import cast, override

from solarr.host import WriteCoordinator
from solarr.plugins.channel import PluginChannel
from solarr.plugins.lifecycle import InstanceStatus, PluginInstanceService
from solarr.plugins.registry import ActivationError, PluginRegistry
from solarr.storage.plugins import PluginInstanceStore
from solarr_plugin_api import (
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataDiscoveryPage,
    MetadataDiscoveryQuery,
    MetadataExploreQuery,
    MetadataKind,
    MetadataLookup,
    MetadataPerson,
    MetadataPersonLookup,
    MetadataProvider,
    MetadataQuery,
    MetadataResult,
    MetadataTitleExplore,
    MetadataUpdates,
    PluginManifest,
)

__all__ = [
    "DEFAULT_PROVENANCE",
    "AnswerCache",
    "InstanceStatus",
    "MetadataProviderService",
    "NoMetadataSource",
    "UnservedNamespace",
]

logger = logging.getLogger(__name__)

#: Marks a source the host added itself; editing the source keeps it (ADR-0083).
DEFAULT_PROVENANCE = "solarr-default"

#: How long an answer to a person's search or add is given again (ADR-0083).
ANSWER_LIFETIME = 5 * 60.0
#: Answers held at once. Few, because one long series is a megabyte or two and an
#: idle host keeps what it holds until the next question.
ANSWERS_HELD = 16


class NoMetadataSource(LookupError):
    """No enabled instance could answer this, running or not."""


class UnservedNamespace(LookupError):
    """Sources look up this media type, and none of them under this namespace."""


class MetadataProviderService(PluginInstanceService[MetadataProvider]):
    def __init__(
        self,
        registry: PluginRegistry[MetadataProvider],
        store: PluginInstanceStore,
        writes: WriteCoordinator,
        *,
        channel: PluginChannel | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        super().__init__(registry, store, writes, kind_label="metadata provider", channel=channel)
        self._answers = AnswerCache(clock)

    @override
    def capable_keys(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None = None
    ) -> tuple[str, ...]:
        """As for any kind, but a source a person added comes before the host's defaults.

        The first capable source answers a lookup, and TVmaze resolves TheTVDB
        ids too, without absolute numbers: as a default it must not answer for
        a TheTVDB source added after it (ADR-0083).
        """

        keys = super().capable_keys(required, target_tag_ids=target_tag_ids)
        if len(keys) < 2:
            return keys
        defaults = {
            item.key for item in self._store.list() if item.provenance == DEFAULT_PROVENANCE
        }
        return tuple(sorted(keys, key=defaults.__contains__))

    def lookup(self, key: str, request: MetadataLookup) -> MetadataResult | None:
        try:
            return cast(MetadataResult | None, self._call(key, "lookup", (request,)))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "lookup", error)) from None

    def search(self, key: str, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        try:
            return cast(tuple[MetadataCandidate, ...], self._call(key, "search", (request,)))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "search", error)) from None

    def updated_since(self, key: str, since: datetime) -> MetadataUpdates:
        try:
            return cast(MetadataUpdates, self._call(key, "updated_since", (since,)))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "updated_since", error)) from None

    def supports_browse(self, kind: MetadataKind) -> bool:
        """Whether an enabled, running provider declares discovery browsing for ``kind``."""

        return bool(self.capable_keys(frozenset({f"browse:{kind.value}"})))

    def _browse_provider(self, key: str, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage:
        try:
            return cast(MetadataDiscoveryPage, self._call(key, "browse", (request,)))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "browse", error)) from None

    def browse(
        self, request: MetadataDiscoveryQuery, *, answers: AnswerCache | None = None
    ) -> MetadataDiscoveryPage:
        """Browse a paged discovery feed across capable providers for ``request.kind``.

        Matches :meth:`discover` for failure handling and deduplication: a
        provider that fails is skipped while another returns candidates, and
        when none does its failure is raised so a broken source never reads as
        an empty feed. Empty pages are not held in ``answers``.
        """

        required = frozenset({f"browse:{request.kind.value}"})
        keys = self.capable_keys(required)
        if not keys:
            absent = (
                LookupError
                if self._has_enabled_source(required, unknown=True)
                else NoMetadataSource
            )
            raise absent(
                f"no enabled metadata provider is configured for {request.kind.value} browse"
            )
        seen: set[tuple[str, str]] = set()
        found: list[MetadataCandidate] = []
        has_more = False
        failure: ActivationError | None = None
        for key in keys:
            try:
                page = self._remembered(
                    key,
                    "browse",
                    request,
                    self._browse_provider,
                    answers,
                    is_present=lambda value: bool(value.candidates),
                )
            except ActivationError as error:
                logger.warning("%s", error)
                failure = failure or error
                continue
            if page.has_more:
                has_more = True
            for candidate in page.candidates:
                if candidate.kind is not request.kind:
                    continue
                identity = (candidate.identifier.namespace, candidate.identifier.value)
                if identity in seen:
                    continue
                seen.add(identity)
                found.append(candidate)
                if len(found) == request.limit:
                    return MetadataDiscoveryPage(tuple(found), has_more=has_more)
        if failure is not None and not found:
            raise failure
        return MetadataDiscoveryPage(tuple(found), has_more=has_more)

    def _bridge_provider(self, key: str, request: MetadataLookup) -> MetadataBridgeResult | None:
        try:
            return cast(
                MetadataBridgeResult | None, self._call(key, "bridge_identifier", (request,))
            )
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "bridge_identifier", error)) from None

    def bridge_identifier(
        self, request: MetadataLookup, *, answers: AnswerCache | None = None
    ) -> MetadataBridgeResult | None:
        """Resolve cross-provider identifiers and detail through capable bridge providers.

        Returns ``None`` when no enabled, running provider declares
        ``bridge:<kind>`` or none knows the identifier. A provider that fails
        is skipped while another answers; when none does, its failure is raised.
        """

        keys = self.capable_keys(frozenset({f"bridge:{request.kind.value}"}))
        if not keys:
            return None
        failure: ActivationError | None = None
        for key in keys:
            try:
                result = self._remembered(
                    key, "bridge_identifier", request, self._bridge_provider, answers
                )
            except ActivationError as error:
                logger.warning("%s", error)
                failure = failure or error
                continue
            if result is not None:
                return result
        if failure is not None:
            raise failure
        return None

    def _explore_provider(
        self, key: str, request: MetadataExploreQuery
    ) -> MetadataTitleExplore | None:
        try:
            return cast(MetadataTitleExplore | None, self._call(key, "explore_title", (request,)))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "explore_title", error)) from None

    def explore_title(
        self, request: MetadataExploreQuery, *, answers: AnswerCache | None = None
    ) -> MetadataTitleExplore | None:
        """Fetch on-demand exploration detail, preferring ``recommendations:<kind>`` providers.

        Falls back across remaining ``explore:<kind>`` providers when a higher-tier
        provider returns ``None`` or fails. Raises ``ActivationError`` only when
        every tried provider failed and none answered.
        """

        keys = self.capable_keys(frozenset({f"explore:{request.kind.value}"}))
        if not keys:
            return None
        preferred = set(self.capable_keys(frozenset({f"recommendations:{request.kind.value}"})))
        ordered = (
            *[key for key in keys if key in preferred],
            *[key for key in keys if key not in preferred],
        )
        failure: ActivationError | None = None
        for key in ordered:
            try:
                result = self._remembered(
                    key, "explore_title", request, self._explore_provider, answers
                )
            except ActivationError as error:
                logger.warning("%s", error)
                failure = failure or error
                continue
            if result is not None:
                return result
        if failure is not None:
            raise failure
        return None

    def has_person_source(self, namespace: str, allowed_kinds: Collection[str]) -> bool:
        """Whether an enabled provider serves ``person:<namespace>`` for any allowed kind."""

        if not allowed_kinds:
            return False
        return self._has_enabled_person_source(namespace, allowed_kinds, unknown=False)

    def _person_keys(self, namespace: str, allowed_kinds: Collection[str]) -> tuple[str, ...]:
        if not allowed_kinds:
            return ()
        instances = {item.key: item for item in self._store.list()}
        result: list[str] = []
        for key in self.capable_keys(frozenset({f"person:{namespace}"})):
            instance = instances.get(key)
            if instance is None:
                continue
            try:
                manifest = self._registry.manifest(instance.plugin_id)
            except LookupError:
                continue
            if _manifest_covers_any_kind(manifest, allowed_kinds):
                result.append(key)
        return tuple(result)

    def _has_enabled_person_source(
        self, namespace: str, allowed_kinds: Collection[str], *, unknown: bool
    ) -> bool:
        if not allowed_kinds:
            return False
        required = f"person:{namespace}"
        for instance in self._store.list():
            if not instance.enabled:
                continue
            try:
                manifest = self._registry.manifest(instance.plugin_id)
            except LookupError:
                if unknown:
                    return True
                continue
            if required in manifest.capabilities and _manifest_covers_any_kind(
                manifest, allowed_kinds
            ):
                return True
        return False

    def _person_provider(self, key: str, request: MetadataPersonLookup) -> MetadataPerson | None:
        try:
            return cast(MetadataPerson | None, self._call(key, "lookup_person", (request,)))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "lookup_person", error)) from None

    def lookup_person(
        self,
        request: MetadataPersonLookup,
        *,
        allowed_kinds: Collection[str],
        answers: AnswerCache | None = None,
    ) -> MetadataPerson | None:
        """Resolve a person through ``person:<namespace>`` providers covering ``allowed_kinds``.

        Raises ``UnservedNamespace`` when no enabled provider serves this namespace
        for any allowed kind, ``LookupError`` when one is enabled but not running,
        and ``ActivationError`` when all tried providers fail.
        """

        namespace = request.identifier.namespace
        if not allowed_kinds:
            raise UnservedNamespace(f"no allowed media kinds for person/{namespace} lookup")
        keys = self._person_keys(namespace, allowed_kinds)
        if not keys:
            absent = (
                LookupError
                if self._has_enabled_person_source(namespace, allowed_kinds, unknown=True)
                else UnservedNamespace
            )
            raise absent(f"no enabled metadata provider serves person/{namespace} lookup")
        failure: ActivationError | None = None
        for key in keys:
            try:
                result = self._remembered(
                    key, "lookup_person", request, self._person_provider, answers
                )
            except ActivationError as error:
                logger.warning("%s", error)
                failure = failure or error
                continue
            if result is not None:
                return result
        if failure is not None:
            raise failure
        return None

    def discover(
        self, request: MetadataQuery, *, answers: AnswerCache | None = None
    ) -> tuple[MetadataCandidate, ...]:
        """Search through every configured provider that declares the capability.

        Every capable instance is asked rather than only the first: a term is
        not an identifier, so two providers of the same kind hold genuinely
        different answers, and a reader choosing a title wants both. Hits are
        deduplicated on the identifier they would be added by, and the answer
        stays inside the caller's limit. A provider that fails is passed over
        while another finds something; when none does, its failure is raised,
        so a broken source never reads as "nothing matched". ``answers`` is as
        for :meth:`resolve_with_provider`.
        """

        required = frozenset({"search", request.kind.value})
        keys = self.capable_keys(required)
        if not keys:
            absent = (
                LookupError
                if self._has_enabled_source(required, unknown=True)
                else NoMetadataSource
            )
            raise absent(
                f"no enabled metadata provider is configured for {request.kind.value} search"
            )
        seen: set[tuple[str, str]] = set()
        found: list[MetadataCandidate] = []
        failure: ActivationError | None = None
        for key in keys:
            try:
                candidates = self._remembered(key, "search", request, self.search, answers)
            except ActivationError as error:
                logger.warning("%s", error)
                failure = failure or error
                continue
            for candidate in candidates:
                if candidate.kind is not request.kind:
                    continue
                identity = (candidate.identifier.namespace, candidate.identifier.value)
                if identity in seen:
                    continue
                seen.add(identity)
                found.append(candidate)
                if len(found) == request.limit:
                    return tuple(found)
        if failure is not None and not found:
            raise failure
        return tuple(found)

    def _has_enabled_source(self, required: frozenset[str], *, unknown: bool) -> bool:
        """Whether an instance somebody enabled covers ``required``, running or not.

        One whose plugin is gone says nothing of what it covered: it answers
        ``unknown``.
        """

        for instance in self._store.list():
            if not instance.enabled:
                continue
            try:
                manifest = self._registry.manifest(instance.plugin_id)
            except LookupError:
                if unknown:
                    return True
                continue
            if required <= manifest.capabilities:
                return True
        return False

    def has_source(self, capability: str) -> bool:
        """Whether an enabled instance is known to serve ``capability``, running or not.

        One whose plugin is gone is not known to, so it does not.
        """

        return self._has_enabled_source(frozenset({capability}), unknown=False)

    def resolve(self, request: MetadataLookup) -> MetadataResult | None:
        """Resolve through configured providers in priority order declaring the exact capability set."""

        _key, result = self.resolve_with_provider(request)
        return result

    def resolve_with_provider(
        self, request: MetadataLookup, *, answers: AnswerCache | None = None
    ) -> tuple[str, MetadataResult | None]:
        """Resolve and retain the configured instance that supplied the facts.

        Tries each capable instance in order until one returns a match, falling
        back to ``(keys[0], None)`` when none do. May repeat an answer of the
        last few minutes. A refresh asks through ``lookup``, which always goes
        to the source. A caller kept apart from the library's lookups passes
        ``answers`` of its own: only those are then read and filled.
        """

        required = frozenset({"lookup", request.kind.value, request.identifier.namespace})
        keys = self.capable_keys(required)
        if not keys:
            # One that would serve the pair but is not running is a failure.
            unserved = not self._has_enabled_source(
                required, unknown=True
            ) and self._has_enabled_source(frozenset({"lookup", request.kind.value}), unknown=False)
            raise (UnservedNamespace if unserved else LookupError)(
                "no enabled metadata provider is configured for "
                f"{request.kind.value}/{request.identifier.namespace} lookup"
            )
        for key in keys:
            result = self._remembered(key, "lookup", request, self.lookup, answers)
            if result is not None:
                return key, result
        return keys[0], None

    def _remembered[RequestT, AnswerT](
        self,
        key: str,
        operation: str,
        request: RequestT,
        ask: Callable[[str, RequestT], AnswerT],
        answers: AnswerCache | None,
        *,
        is_present: Callable[[AnswerT], bool] = bool,
    ) -> AnswerT:
        """The held answer to this very question, or one shared source call (ADR-0083).

        Concurrent callers for the same question wait on one outbound request.
        Only a non-empty answer from the current configuration is held: a person
        retries the others.
        """

        generation = self.configuration_generation
        # Include the operation name because lookup and bridge_identifier share MetadataLookup.
        question = (generation, key, operation, request)
        return (self._answers if answers is None else answers).get_or_ask(
            question,
            lambda: ask(key, request),
            should_hold=lambda: self.configuration_generation == generation,
            is_present=is_present,
        )


def _manifest_covers_any_kind(manifest: PluginManifest, allowed_kinds: Collection[str]) -> bool:
    for kind in allowed_kinds:
        if manifest.capabilities & {kind, f"explore:{kind}", f"browse:{kind}"}:
            return True
    return False


def _clone_error(error: BaseException) -> BaseException:
    """Build a fresh exception so concurrent waiters never share a traceback."""

    if isinstance(error, (SystemExit, KeyboardInterrupt)):
        return error
    try:
        rebuilt = type(error)(*error.args)
    except Exception:  # noqa: BLE001 -- fall back cleanly when constructor differs
        return RuntimeError(str(error))
    if str(rebuilt) != str(error):
        return RuntimeError(str(error))
    return rebuilt


@dataclass(slots=True)
class _Flight:
    done: Event
    value: object = None
    error: BaseException | None = None


class AnswerCache:
    """A bounded, short-lived store of what sources answered, with in-flight coalescing.

    Without a ``lifetime``, :data:`ANSWER_LIFETIME` as it stands when an answer is held.
    """

    def __init__(
        self,
        clock: Callable[[], float] = monotonic,
        *,
        lifetime: float | None = None,
        size: int = ANSWERS_HELD,
    ) -> None:
        self._clock = clock
        self._lifetime = lifetime
        self._size = size
        self._guard = Lock()
        self._held: OrderedDict[object, tuple[float, object]] = OrderedDict()
        self._in_flight: dict[object, _Flight] = {}

    def get_or_ask[AnswerT](
        self,
        question: object,
        ask: Callable[[], AnswerT],
        *,
        should_hold: Callable[[], bool],
        is_present: Callable[[AnswerT], bool] = bool,
    ) -> AnswerT:
        with self._guard:
            self._drop_expired()
            held = self._held.get(question)
            if held is not None:
                return cast(AnswerT, held[1])
            existing = self._in_flight.get(question)
            if existing is None:
                flight = _Flight(Event())
                self._in_flight[question] = flight
                owner = True
            else:
                flight = existing
                owner = False
        if not owner:
            flight.done.wait()
            if flight.error is not None:
                raise _clone_error(flight.error) from None
            return cast(AnswerT, flight.value)
        try:
            answer = ask()
        except BaseException as error:
            flight.error = error
            with self._guard:
                if self._in_flight.get(question) is flight:
                    del self._in_flight[question]
            flight.done.set()
            raise
        flight.value = answer
        with self._guard:
            if self._in_flight.get(question) is flight:
                del self._in_flight[question]
            if is_present(answer) and should_hold():
                self._drop_expired()
                lifetime = ANSWER_LIFETIME if self._lifetime is None else self._lifetime
                self._held[question] = (self._clock() + lifetime, answer)
                while len(self._held) > self._size:
                    self._held.popitem(last=False)
        flight.done.set()
        return answer

    def _drop_expired(self) -> None:
        now = self._clock()
        for question in [key for key, (expires, _) in self._held.items() if expires <= now]:
            del self._held[question]
