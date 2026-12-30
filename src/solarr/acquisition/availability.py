"""The availability gate automatic acquisition applies before grabbing (ADR-0060).

RSS sync and the monitored sweep ask it before they search or submit; a
search a person starts does not, as upstream's ``AvailabilitySpecification``
accepts a user-invoked search. What makes a
target available belongs to its media module; a module without a policy is
always available.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from solarr.media import Availability, AvailabilityGatedModule, LibraryTarget
from solarr_plugin_api import MetadataResult

__all__ = ["AvailabilityGate"]


class AvailabilityGate:
    def __init__(
        self,
        metadata_for: Callable[[LibraryTarget], MetadataResult | None],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._metadata_for = metadata_for
        self._clock = clock

    def held(self, module: object, target: LibraryTarget) -> Availability | None:
        """The verdict holding ``target`` back today (UTC), or ``None`` when
        automatic acquisition may grab its items."""

        if not isinstance(module, AvailabilityGatedModule):
            return None
        today = self._clock().astimezone(UTC).date()
        verdict = module.availability(target, self._metadata_for(target), today)
        return None if verdict.available else verdict
