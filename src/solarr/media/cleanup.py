"""Media-owned descriptions used by the host cleanup-review policy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from solarr_plugin_api import MetadataIdentifier

from .claims import LibraryTarget

CleanupPreset = Literal["movies", "series", "anime"]


@dataclass(frozen=True, slots=True)
class CleanupItem:
    key: str
    locator: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CleanupDescriptor:
    target: LibraryTarget
    title: str
    preset: CleanupPreset
    external_kind: str
    identifiers: tuple[MetadataIdentifier, ...]
    items: tuple[CleanupItem, ...]


class CleanupModule(Protocol):
    @property
    def owner(self) -> str: ...

    def cleanup_descriptors(self) -> tuple[CleanupDescriptor, ...]: ...
