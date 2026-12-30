"""When automatic acquisition may grab a target's items: the module-owned gate (ADR-0060).

Some media types hold a title back from automatic grabs until it reaches a
release stage the reader chose: a movie waits for its minimum availability.
Core never names those stages. A module that gates states its policy for one
target through :class:`AvailabilityGatedModule`; a module that does not is
always available, which is how TV keeps acquiring what has aired.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from solarr_plugin_api import MetadataResult

from .claims import LibraryTarget


@dataclass(frozen=True, slots=True)
class Availability:
    """One target's availability policy and today's verdict on it.

    ``minimum`` is one of ``stages``, the module's own vocabulary in the order
    a reader chooses among them; core passes both through without reading them.
    ``dated`` is whether the provider dates the title at all, so a title held
    back for want of any date reads apart from one waiting for a known date.
    ``available_from`` is the date ``available`` was decided by, None where no
    date decides it.
    """

    minimum: str
    available: bool
    stages: tuple[str, ...]
    dated: bool
    available_from: date | None = None


@runtime_checkable
class AvailabilityGatedModule(Protocol):
    @property
    def owner(self) -> str: ...

    def availability(
        self, target: LibraryTarget, metadata: MetadataResult | None, today: date
    ) -> Availability:
        """The target's policy and whether automatic acquisition may grab it on ``today``.

        ``metadata`` is the provider's recorded document, or ``None`` where no
        provider has answered; a module decides what an unknown date means.
        """
        ...
