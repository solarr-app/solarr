"""How a media type groups a finished transfer's files into import units, and
names each unit (ADR-0091).

``ContentClassifier`` is an optional facet of a media module. A module without
it, like a missing one, gets the video behaviour: one one-file unit per video.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol, override, runtime_checkable

from solarr.acquisition_content import content_files
from solarr.media_info import MediaFacts

from ._naming import FileFacts
from .claims import MediaItem

#: A supplemental part is a companion file of an item (ADR-0091).
PartRole = Literal["primary", "supplemental"]


class UnitCompleteness(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    AMBIGUOUS = "ambiguous"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class UnitPart:
    source: Path
    role: PartRole
    position: int = 0


@dataclass(frozen=True, slots=True)
class ImportUnit:
    """Files of a transfer that are imported together, or not at all."""

    parts: tuple[UnitPart, ...]
    completeness: UnitCompleteness = UnitCompleteness.COMPLETE
    #: Why a unit is not complete, as a person reads it.
    reason: str = ""
    representative: Path | None = None


@dataclass(frozen=True, slots=True)
class ImportLayout:
    """Where a unit is filed: the title's folder, then each part's name in it.

    The host owns where the title's folder is, so ``target_folder`` also says
    how many leading segments a recorded folder already stands for. Names carry
    no suffix; the host appends the source's.
    """

    target_folder: PurePosixPath
    relative_files: tuple[PurePosixPath, ...]  # 1:1 with the unit's parts


@runtime_checkable
class ContentClassifier(Protocol):
    def classify_transfer(
        self, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]: ...

    def valid_probe(self, facts: MediaFacts | None) -> str | None:
        """Why a file ffprobe read this way must not be imported, if it must not."""
        ...

    def unit_layout(
        self, items: tuple[MediaItem, ...], unit: ImportUnit, file: FileFacts | None = None
    ) -> ImportLayout:
        """Where the items' title folder is and what each of ``unit``'s files is called.

        At a grab nothing is downloaded yet: ``unit.parts`` is empty then, and
        only ``target_folder`` is used.
        """
        ...


class _ImportNaming(Protocol):
    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath: ...


class VideoContentClassifier:
    """The video behaviour, over the module's own ``import_layout``."""

    def classify_transfer(
        self, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        """One unit per video; the largest video alone for one requested item."""

        videos = content_files(files)
        if requested_items <= 1:
            videos = [max(videos, key=lambda path: path.stat().st_size)]
        return tuple(ImportUnit((UnitPart(video, "primary"),)) for video in videos)

    def valid_probe(self, facts: MediaFacts | None) -> str | None:
        # A file that is no video at all is refused where it is read (ADR-0070).
        return None

    def unit_layout(
        self: _ImportNaming,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        file: FileFacts | None = None,
    ) -> ImportLayout:
        folder, *below = self.import_layout(items, file).parts
        return ImportLayout(PurePosixPath(folder), (PurePosixPath(*below),))


class _WithoutFacet(VideoContentClassifier):
    def __init__(self, naming: _ImportNaming | None) -> None:
        self._naming = naming

    @override
    def classify_transfer(
        self, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        # Without its module nothing says which video is whose: the largest is
        # the release's, as for a single requested item.
        if self._naming is None:
            requested_items = 1
        return super().classify_transfer(files, requested_items=requested_items)

    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath:
        if self._naming is None:
            raise LookupError("no media module names this import")
        return self._naming.import_layout(items, file)


def classifier_for(module: _ImportNaming | None) -> ContentClassifier:
    """The module's own classifier, else the video behaviour around its names."""

    return module if isinstance(module, ContentClassifier) else _WithoutFacet(module)
