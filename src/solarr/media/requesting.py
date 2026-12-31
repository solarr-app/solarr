"""What of a title a media type lets a person request.

Core knows a request names a title and perhaps one part of it. Only a module
knows what its parts are and which items a request stands for.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from solarr_plugin_api import MetadataResult

from .claims import LibraryTarget
from .presentation import ItemGroup

__all__ = ["RequestableModule", "RequestablePartItem", "requestable_module"]


@dataclass(frozen=True, slots=True)
class RequestablePartItem:
    """One item inside a requestable part, projected from metadata alone."""

    code: str
    number: int
    title: str
    air_date: date | None = None
    runtime_minutes: int | None = None
    overview: str = ""
    image_url: str = ""


@runtime_checkable
class RequestableModule(Protocol):
    """A media-type module whose titles can be requested."""

    def request_parts(self, metadata: MetadataResult) -> tuple[ItemGroup, ...] | None:
        """What can be requested, from metadata alone. None: the type divides nothing."""
        ...

    def request_part_items(
        self, metadata: MetadataResult, part_key: str
    ) -> tuple[RequestablePartItem, ...]:
        """Items within ``part_key``, from metadata alone; () when the type or part has none."""
        ...

    def request_variant(self, metadata: MetadataResult) -> str | None:
        """Which of the type's variants a title is; None for an ordinary one."""
        ...

    def requested_items(self, target: LibraryTarget, part: str | None) -> tuple[str, ...]:
        """Item keys of the part, or of the default edition; () when there is none.

        Raises ``LookupError`` for a title the module does not hold.
        """
        ...

    def request_refusal(
        self, target: LibraryTarget, metadata: MetadataResult, parts: Collection[str]
    ) -> str | None:
        """Why these cannot be requested of a held title, in words for the log.

        Raises ``LookupError`` for a title the module does not hold.
        """
        ...


def requestable_module(module: object, owner: str) -> RequestableModule:
    """``module``, which must be of a media type whose titles can be requested."""

    if not isinstance(module, RequestableModule):
        raise TypeError(f"titles of {owner!r} cannot be requested")
    return module
