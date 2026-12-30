"""How a media type groups a finished transfer's files into import units, and
names each unit (ADR-0091).

``ContentClassifier`` is an optional facet of a media module. A module without
it, like a missing one, gets the video behaviour: one one-file unit per video.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol, override, runtime_checkable

from solarr.media.acquisition_content import content_files
from solarr.media.info import VIDEO_SUFFIXES, MediaFacts
from solarr_parser import Revision, parse_candidates, parse_path_candidates

from ._naming import FileFacts
from .claims import MediaItem
from .reader import ReleaseReading

#: A supplemental part is a companion file of an item (ADR-0091).
PartRole = Literal["primary", "supplemental"]

#: A title folder as either video application names one: the title, then its year.
_FOLDER_TITLE = re.compile(r"(?P<title>.+?)(?:[ ._]\((?P<year>\d{4})\))?")
#: A folder that divides a title, whose own name is never one.
_PART_FOLDER = re.compile(
    r"(?:season|series|staffel|saison|temporada|s)?[ ._-]*\d+|specials?|extras?", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class TitleReading:
    """The title a file's name or folder states, whether or not it is in the library."""

    title: str
    year: int | None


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
    #: The folder a unit of a manual import was read from, when files there
    #: may belong to it: one the scan could not read whole is then not
    #: imported. None when a unit is whole by itself, as a video is.
    folder: Path | None = None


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
    @property
    def content_suffixes(self) -> frozenset[str]: ...

    @property
    def yields_to(self) -> frozenset[str]:
        """Suffixes of files beside which this module's files are only companions."""
        ...

    def ignored_beside(self, path: Path) -> tuple[Path, ...]:
        """The folders that make ``path`` no file for a manual import when one
        of them holds a file of ``yields_to``; none unless a name says it may
        be another title's theme or the like."""
        ...

    def classify_transfer(
        self, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]: ...

    def group_manual_files(self, root: Path, files: Sequence[Path]) -> tuple[ImportUnit, ...]:
        """Pure path/folder grouping for manual import, with zero file-content IO."""
        ...

    def order_unit_parts(self, unit: ImportUnit, facts: Mapping[Path, MediaFacts]) -> ImportUnit:
        """Refine part ordering from probed tags at preview or import time."""
        ...

    def unmatched_title_reading(self, root: Path, unit: ImportUnit) -> TitleReading | None:
        """Path/folder-only title reading for an unmatched manual import unit."""
        ...

    def grade_manual_unit(
        self,
        unit: ImportUnit,
        reading: ReleaseReading | None,
        facts: Mapping[Path, MediaFacts],
    ) -> tuple[str, Revision]:
        """Quality definition id and revision for a manual import unit."""
        ...

    def valid_probe(self, facts: MediaFacts | None) -> str | None:
        """Why a file ffprobe read this way must not be imported, if it must not."""
        ...

    def contradiction(self, items: tuple[MediaItem, ...], facts: MediaFacts) -> str | None:
        """Why a file tagged this way is not one of these items', if it is not."""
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


def _relative_posix(root: Path, path: Path) -> PurePosixPath:
    if path.is_relative_to(root):
        return PurePosixPath(*path.relative_to(root).parts)
    return PurePosixPath(*path.parts)


def _video_title_reading(root: Path, path: PurePosixPath) -> TitleReading | None:
    """The title an unmatched video file states, its nearest folders standing in for a bare name."""

    for name in (path.name, *reversed(path.parts[:-1]), root.name):
        for parsed in parse_path_candidates(name) if name == path.name else parse_candidates(name):
            if parsed.title_without_year:
                return TitleReading(parsed.title_without_year, parsed.year)
    below = ""
    for name in reversed(path.parts[:-1]):
        plain = _FOLDER_TITLE.fullmatch(name)
        if (
            plain is not None
            and not _PART_FOLDER.fullmatch(name)
            and (plain["year"] or _PART_FOLDER.fullmatch(below))
        ):
            title = " ".join(re.split(r"[ ._]+", plain["title"])).strip()
            return TitleReading(title, int(plain["year"]) if plain["year"] else None)
        below = name
    return None


class VideoContentClassifier:
    """The video behaviour, over the module's own ``import_layout``."""

    content_suffixes: frozenset[str] = VIDEO_SUFFIXES
    yields_to: frozenset[str] = frozenset()

    def ignored_beside(self, path: Path) -> tuple[Path, ...]:
        return ()

    def classify_transfer(
        self, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        """One unit per video; the largest video alone for one requested item."""

        videos = content_files(files)
        if requested_items <= 1:
            videos = [max(videos, key=lambda path: path.stat().st_size)]
        return tuple(ImportUnit((UnitPart(video, "primary"),)) for video in videos)

    def group_manual_files(self, root: Path, files: Sequence[Path]) -> tuple[ImportUnit, ...]:
        """One single-file unit per video path, in deterministic relative path order."""

        videos = [path for path in files if path.suffix.lower() in self.content_suffixes]
        return tuple(
            ImportUnit((UnitPart(video, "primary"),), representative=video)
            for video in sorted(videos, key=lambda path: _relative_posix(root, path).as_posix())
        )

    def order_unit_parts(self, unit: ImportUnit, facts: Mapping[Path, MediaFacts]) -> ImportUnit:
        del facts
        return unit

    def unmatched_title_reading(self, root: Path, unit: ImportUnit) -> TitleReading | None:
        source = unit.representative or (unit.parts[0].source if unit.parts else None)
        if source is None:
            return None
        return _video_title_reading(root, _relative_posix(root, source))

    def grade_manual_unit(
        self,
        unit: ImportUnit,
        reading: ReleaseReading | None,
        facts: Mapping[Path, MediaFacts],
    ) -> tuple[str, Revision]:
        del unit, facts
        if reading is None:
            return "unknown", Revision()
        return reading.quality_definition_id or "unknown", reading.revision

    def valid_probe(self, facts: MediaFacts | None) -> str | None:
        # A file that is no video at all is refused where it is read (ADR-0070).
        return None

    def contradiction(self, items: tuple[MediaItem, ...], facts: MediaFacts) -> str | None:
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
