"""What is present on disk for one media item (ADR-0022 Decision 5).

The file records the quality **definition id**, not a rank: re-ordering a
profile then changes what counts as an upgrade immediately and retroactively,
with no migration and no rescan. The format score is the opposite choice and
stored as-of-import, because it is a historical fact about one decision;
wherever the *current* score matters it is recomputed from the retained release
title rather than read back out of this record.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from solarr.media import LibraryTarget, PartRole
from solarr.media.info import VIDEO_SUFFIXES
from solarr_parser import Revision

__all__ = [
    "VIDEO_SUFFIXES",
    "ItemFile",
    "ItemFilePart",
    "PartRole",
    "header_of",
    "paths_of",
    "sizes_by_path",
]


@dataclass(frozen=True, slots=True)
class ItemFilePart:
    """One physical file of an item (ADR-0091).

    A supplemental part is a companion: it moves and goes with the item but
    carries no quality and does not make it incomplete.
    """

    path: str
    role: PartRole = "primary"
    size: int | None = None
    position: int = 0
    missing: bool = False
    # When a scan first found it gone (UTC); None while it is there.
    missing_since: datetime | None = None

    def __post_init__(self) -> None:
        if not self.path.strip():
            raise ValueError("item file part path must be non-blank")
        if self.size is not None and self.size < 0:
            raise ValueError("item file part size cannot be negative")


def header_of(parts: Iterable[ItemFilePart]) -> tuple[str, int | None]:
    """The path and size an item file with ``parts`` has.

    The path is the first primary part's by position; parts with none are
    refused. The size is the sum of every part's, or None if any is unknown.
    """

    ordered = sorted(parts, key=lambda part: part.position)
    path = next((part.path for part in ordered if part.role == "primary"), None)
    if path is None:
        raise ValueError("an item file needs a primary part")
    sizes = [part.size for part in ordered if part.size is not None]
    return path, sum(sizes) if len(sizes) == len(ordered) else None


@dataclass(frozen=True, slots=True)
class ItemFile:
    id: int | None
    target: LibraryTarget
    item_key: str
    path: str
    quality: str
    revision: Revision = field(default_factory=Revision)
    size: int | None = None
    # The score this file was imported under, kept as history rather than
    # recomputed on read.
    format_score: int = 0
    # The parse input, retained so the upgrade loop can re-grade the file
    # against edited formats without touching the disk.
    release_title: str = ""
    acquisition_id: str | None = None
    # When an import made this the item's file (UTC), or None when unknown:
    # RSS sync takes a proper or repack only of a recent file. A
    # write without it keeps the stored instant, so a rename or rescan does
    # not make an old file new.
    added: datetime | None = None
    # In position order. Then ``path`` and ``size`` must be what ``header_of``
    # makes of them, so changing either means changing the parts too. Empty
    # means ``path`` is the one file.
    parts: tuple[ItemFilePart, ...] = ()

    @property
    def all_parts(self) -> tuple[ItemFilePart, ...]:
        return self.parts or (ItemFilePart(self.path, "primary", self.size),)

    @property
    def all_paths(self) -> tuple[str, ...]:
        return tuple(part.path for part in self.all_parts)

    @property
    def primary_parts(self) -> tuple[ItemFilePart, ...]:
        return tuple(part for part in self.all_parts if part.role == "primary")

    @property
    def incomplete(self) -> bool:
        return any(part.missing for part in self.primary_parts)

    @property
    def incomplete_since(self) -> datetime | None:
        """When the last of the missing primary parts was found gone; None while
        the item is whole, or where that is not known."""

        since = [part.missing_since for part in self.primary_parts if part.missing]
        known = [moment for moment in since if moment is not None]
        return max(known) if known and len(known) == len(since) else None

    def __post_init__(self) -> None:
        for value, label in (
            (self.item_key, "item key"),
            (self.path, "file path"),
            (self.quality, "quality definition id"),
        ):
            if not value.strip():
                raise ValueError(f"item file {label} must be non-blank")
        if self.size is not None and self.size < 0:
            raise ValueError("item file size cannot be negative")
        if self.parts and (self.path, self.size) != header_of(self.parts):
            raise ValueError("item file path or size disagrees with its parts")
        # A naive instant would be read as the host's local time when stored,
        # and compared against UTC instants it cannot be ordered with.
        if self.added is not None and self.added.utcoffset() is None:
            raise ValueError("item file added instant must carry a time zone")


def paths_of(files: Iterable[ItemFile]) -> tuple[str, ...]:
    """Every path the records name, each once, in the records' and parts' order."""

    return tuple(dict.fromkeys(path for item_file in files for path in item_file.all_paths))


def sizes_by_path(files: Iterable[ItemFile]) -> dict[str, int]:
    """Every file the records name, each once, with its bytes (unknown as 0).

    A part that is missing is not on disk and is left out.

    A multi-episode file is one record per episode and one file on disk, so
    the largest size stated for a path stands for it.
    """

    sizes: dict[str, int] = {}
    for item_file in files:
        for part in item_file.all_parts:
            if part.missing:
                continue
            sizes[part.path] = max(sizes.get(part.path, 0), part.size or 0)
    return sizes
