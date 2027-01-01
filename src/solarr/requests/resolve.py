"""Operator identity resolution and local-only batch lookup for Discover."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from solarr.library.media_types import MediaTypeRegistry
from solarr.library.writes import canonical_identifier
from solarr.media import LibraryTarget, requestable_module
from solarr.plugins.metadata import AnswerCache, MetadataProviderService
from solarr.requests.identity import CannotTell, HeldTitleFinder
from solarr.requests.service import BridgeIdentifierCache, SourceUnavailable, resolve_requestable
from solarr.requests.status import OperatorTargetState, RequestStatusService
from solarr_plugin_api import MetadataIdentifier

__all__ = [
    "BatchResolveItem",
    "BatchResolveMatch",
    "OperatorResolution",
    "OperatorResolveService",
    "UnavailableReason",
]

logger = logging.getLogger(__name__)

UnavailableReason = Literal["unbridged", "ambiguous", "removing", "kind_off", "refused"]


@dataclass(frozen=True, slots=True)
class OperatorResolution:
    """Outcome of resolving one external identifier to native identity and held target."""

    target: LibraryTarget | None
    native: MetadataIdentifier | None
    addable: bool
    unavailable_reason: UnavailableReason | None
    refused_parts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BatchResolveItem:
    """One external identifier requested in a local-only batch lookup."""

    kind: str
    identifier: MetadataIdentifier


@dataclass(frozen=True, slots=True)
class BatchResolveMatch:
    """One unambiguous local match and its operator status from the shared snapshot."""

    kind: str
    identifier: MetadataIdentifier
    target: LibraryTarget
    state: OperatorTargetState


class OperatorResolveService:
    """Resolve external Discover identifiers for operators without media-kind branches."""

    def __init__(
        self,
        media_types: MediaTypeRegistry,
        providers: MetadataProviderService,
        held: HeldTitleFinder,
        status: RequestStatusService,
        being_removed: Callable[[], Collection[LibraryTarget]],
        *,
        answers: AnswerCache,
        bridge_cache: BridgeIdentifierCache,
    ) -> None:
        self._media_types = media_types
        self._providers = providers
        self._held = held
        self._status = status
        self._being_removed = being_removed
        self._answers = answers
        self._bridge_cache = bridge_cache

    def resolve(self, kind: str, identifier: MetadataIdentifier) -> OperatorResolution:
        """Resolve one identifier directly or via bridge, checking held state and refusals.

        Calls :func:`resolve_requestable` directly so transient provider failures
        propagate as :class:`SourceUnavailable` instead of collapsing to ``unbridged``.
        """

        descriptor = self._media_types.of_kind(kind)
        if not self._media_types.enabled(descriptor.owner):
            return OperatorResolution(None, None, False, "kind_off")

        try:
            resolved = resolve_requestable(
                self._providers,
                descriptor,
                identifier,
                answers=self._answers,
                bridge_cache=self._bridge_cache,
            )
        except SourceUnavailable as error:
            logger.info(
                "resolving %s %s:%r failed: %s",
                kind,
                identifier.namespace,
                identifier.value,
                error.reason,
            )
            raise

        if (
            resolved is None
            or not resolved.requestable
            or resolved.native_identifier is None
            or resolved.metadata is None
        ):
            return OperatorResolution(None, None, False, "unbridged")

        native = resolved.native_identifier
        metadata = resolved.metadata
        try:
            target = self._held.find(descriptor.owner, metadata)
        except CannotTell as error:
            logger.info(
                "resolving %s %s:%r is ambiguous: %s",
                kind,
                identifier.namespace,
                identifier.value,
                error,
            )
            return OperatorResolution(None, native, False, "ambiguous")

        if target is None:
            return OperatorResolution(None, native, True, None)

        if target in self._being_removed():
            return OperatorResolution(target, native, False, "removing")

        module = requestable_module(
            self._media_types.module_for(target.owner, target.key), target.owner
        )
        whole_refusal = module.request_refusal(target, metadata, ())
        if whole_refusal is not None:
            logger.info(
                "resolving %s %s:%r for %s/%s refused: %s",
                kind,
                identifier.namespace,
                identifier.value,
                target.owner,
                target.key,
                whole_refusal,
            )
            return OperatorResolution(target, native, False, "refused")

        parts = module.request_parts(metadata)
        refused_parts: list[str] = []
        if parts is not None:
            for part in parts:
                part_refusal = module.request_refusal(target, metadata, (part.key,))
                if part_refusal is not None:
                    logger.info(
                        "resolving %s %s:%r for %s/%s refused part %s: %s",
                        kind,
                        identifier.namespace,
                        identifier.value,
                        target.owner,
                        target.key,
                        part.key,
                        part_refusal,
                    )
                    refused_parts.append(part.key)
        if parts and len(refused_parts) == len(parts):
            return OperatorResolution(target, native, False, "refused", tuple(refused_parts))
        return OperatorResolution(target, native, True, None, tuple(refused_parts))

    def resolve_batch(self, items: Sequence[BatchResolveItem]) -> tuple[BatchResolveMatch, ...]:
        """Match identifiers locally with zero outbound provider calls.

        Omits unknown/disabled kinds, unmatched entries, and ambiguous multi-target
        matches. Reads all matched target statuses from one shared snapshot.
        """

        if not items:
            return ()
        indices: dict[str, dict[tuple[str, str], frozenset[LibraryTarget]]] = {}
        matched: list[tuple[BatchResolveItem, LibraryTarget]] = []
        seen: set[tuple[str, MetadataIdentifier]] = set()
        for item in items:
            key = (item.kind, item.identifier)
            if key in seen:
                continue
            seen.add(key)
            try:
                descriptor = self._media_types.of_kind(item.kind)
            except LookupError:
                continue
            if not self._media_types.enabled(descriptor.owner):
                continue
            owner = descriptor.owner
            if owner not in indices:
                indices[owner] = self._held.targets_by_identifier(owner)
            index = indices[owner]
            candidate_ids = {canonical_identifier(item.identifier)}
            bridged = self._bridge_cache.get(item.kind, item.identifier)
            if bridged is not None:
                candidate_ids.add(canonical_identifier(bridged))
            targets: set[LibraryTarget] = set()
            for candidate_id in candidate_ids:
                targets.update(index.get(candidate_id, ()))
            if len(targets) != 1:
                continue
            matched.append((item, next(iter(targets))))

        if not matched:
            return ()
        states = self._status.operator_states(
            [target for _, target in matched], removing=self._being_removed()
        )
        return tuple(
            BatchResolveMatch(item.kind, item.identifier, target, states[target])
            for item, target in matched
            if target in states
        )
