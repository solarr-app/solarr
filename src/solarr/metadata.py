"""Transport-independent lifecycle and operations for metadata providers."""

from __future__ import annotations

from typing import cast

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

__all__ = ["InstanceStatus", "MetadataProviderService"]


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
        deduplicated on the identifier they would be added by, and the answer
        stays inside the caller's limit.
        """

        keys = self.capable_keys(frozenset({"search", request.kind.value}))
        if not keys:
            raise LookupError(
                f"no enabled metadata provider is configured for {request.kind.value} search"
            )
        seen: set[tuple[str, str]] = set()
        found: list[MetadataCandidate] = []
        for key in keys:
            for candidate in self.search(key, request):
                if candidate.kind is not request.kind:
                    continue
                identity = (candidate.identifier.namespace, candidate.identifier.value)
                if identity in seen:
                    continue
                seen.add(identity)
                found.append(candidate)
                if len(found) == request.limit:
                    return tuple(found)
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
