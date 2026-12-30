"""How a target's items are numbered in release and file names, where a type has a choice.

Core never names the numberings. A module whose titles can be numbered in
several ways states the one in force for a target through
:class:`NumberedModule`; the words are the module's own (ADR-0098).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from solarr_plugin_api import MetadataResult

from .claims import LibraryTarget


@dataclass(frozen=True, slots=True)
class Numbering:
    """One target's numbering and what else it could be.

    ``current`` is one of ``choices``, in the order a reader chooses among
    them. ``suggested`` is the choice its metadata speaks for when that is
    another one than ``current``, else ``None``.
    """

    current: str
    choices: tuple[str, ...]
    suggested: str | None = None


@runtime_checkable
class NumberedModule(Protocol):
    @property
    def owner(self) -> str: ...

    def numbering(self, target: LibraryTarget, metadata: MetadataResult | None) -> Numbering:
        """The target's numbering; ``metadata`` is None where no provider has answered."""
        ...
