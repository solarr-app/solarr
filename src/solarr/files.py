"""What is present on disk for one media item (ADR-0022 Decision 5).

The file records the quality **definition id**, not a rank: re-ordering a
profile then changes what counts as an upgrade immediately and retroactively,
with no migration and no rescan. The format score is the opposite choice and
stored as-of-import, because it is a historical fact about one decision;
wherever the *current* score matters it is recomputed from the retained release
title rather than read back out of this record.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from solarr.media import LibraryTarget
from solarr.media_info import VIDEO_SUFFIXES
from solarr_parser import Revision

__all__ = ["VIDEO_SUFFIXES", "ItemFile"]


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
        # A naive instant would be read as the host's local time when stored,
        # and compared against UTC instants it cannot be ordered with.
        if self.added is not None and self.added.utcoffset() is None:
            raise ValueError("item file added instant must carry a time zone")
