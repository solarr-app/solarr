"""Transport-independent lifecycle and operations for metadata providers."""

from __future__ import annotations

import logging
from typing import cast, override

from solarr.host import WriteCoordinator
from solarr.lifecycle import InstanceStatus, PluginInstanceService
from solarr.plugin_channel import PluginChannel
from solarr.plugins import ActivationError, PluginRegistry
from solarr.storage import PluginInstanceStore
from solarr_plugin_api import (
    MetadataCandidate,
    MetadataLookup,
    MetadataProvider,
    MetadataQuery,
    MetadataResult,
)

__all__ = ["DEFAULT_PROVENANCE", "InstanceStatus", "MetadataProviderService"]

logger = logging.getLogger(__name__)

#: Marks a source the host added itself; editing the source keeps it (ADR-0083).
DEFAULT_PROVENANCE = "solarr-default"


class MetadataProviderService(PluginInstanceService[MetadataProvider]):
    def __init__(
        self,
        registry: PluginRegistry[MetadataProvider],
        store: PluginInstanceStore,
        writes: WriteCoordinator,
        *,
        channel: PluginChannel | None = None,
    ) -> None:
        super().__init__(registry, store, writes, kind_label="metadata provider", channel=channel)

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

    def discover(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        """Search through every configured provider that declares the capability.

        Every capable instance is asked rather than only the first: a term is
        not an identifier, so two providers of the same kind hold genuinely
        different answers, and a reader choosing a title wants both. Hits are
        deduplicated on the identifier they would be added by, and on title and
        year against the sources asked before, so one title two sources list is
        offered once, from the source that also answers its lookup first. The
        answer stays inside the caller's limit. A provider that fails is passed over
        while another finds something; when none does, its failure is raised,
        so a broken source never reads as "nothing matched".
        """

        keys = self.capable_keys(frozenset({"search", request.kind.value}))
        if not keys:
            raise LookupError(
                f"no enabled metadata provider is configured for {request.kind.value} search"
            )
        seen: set[tuple[str, str]] = set()
        found: list[MetadataCandidate] = []
        failure: ActivationError | None = None
        for key in keys:
            try:
                candidates = self.search(key, request)
            except ActivationError as error:
                logger.warning("%s", error)
                failure = failure or error
                continue
            # One source's own hits are never compared: it lists two titles on purpose.
            named = {_name(candidate) for candidate in found}
            for candidate in candidates:
                if candidate.kind is not request.kind:
                    continue
                if candidate.year is not None and _name(candidate) in named:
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

    def resolve(self, request: MetadataLookup) -> MetadataResult | None:
        """Resolve through the first configured provider declaring the exact capability set."""

        _key, result = self.resolve_with_provider(request)
        return result

    def resolve_with_provider(self, request: MetadataLookup) -> tuple[str, MetadataResult | None]:
        """Resolve and retain the configured instance that supplied the facts."""

        required = frozenset({"lookup", request.kind.value, request.identifier.namespace})
        keys = self.capable_keys(required)
        if not keys:
            raise LookupError(
                "no enabled metadata provider is configured for "
                f"{request.kind.value}/{request.identifier.namespace} lookup"
            )
        key = keys[0]
        return key, self.lookup(key, request)


def _name(candidate: MetadataCandidate) -> tuple[str, int | None]:
    return " ".join(candidate.title.casefold().split()), candidate.year
