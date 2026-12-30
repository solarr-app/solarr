"""Data types, folder/source validation, and small filesystem helpers for manual import."""

from __future__ import annotations

import filecmp
import os
import stat
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol

from solarr.acquisition.contract import AcquirableModule
from solarr.files.records import ItemFile
from solarr.media import (
    ContentClassifier,
    ImportUnit,
    ItemGroup,
    LibraryTarget,
    MediaItem,
    PresentableModule,
    TargetPresentation,
    TitleReading,
    classifier_for,
    item_summary,
)
from solarr.media.info import MediaFacts
from solarr.queue import AcquisitionRecord
from solarr_parser import Revision

MatchState = Literal["matched", "ambiguous", "unmatched"]
PreviewStatus = Literal["ready", "already_imported", "blocked"]
ResultStatus = Literal["imported", "already_imported", "failed"]


class ImportableModule(AcquirableModule, PresentableModule, Protocol):
    """A media module that claims, names and presents its targets."""


class InvalidImportFolder(ValueError):
    """The named folder is not one a scan or import may read."""


@dataclass(frozen=True, slots=True)
class MatchCandidate:
    """One target's preferred reading of one file, with reader labels."""

    target: LibraryTarget
    kind: str
    title: str
    year: int | None
    item_keys: tuple[str, ...]
    item_labels: tuple[str, ...]
    #: What the match names beside its title; empty when the title says it.
    item_summary: str
    #: The section every matched item sits in; ``None`` when there is not one.
    group: ItemGroup | None


@dataclass(frozen=True, slots=True)
class SelectionPreview:
    """What importing one file as these items would do, decided without writing."""

    path: str
    target: LibraryTarget | None
    item_keys: tuple[str, ...]
    status: PreviewStatus
    destination: str | None
    quality: str | None
    reason: str
    #: Set when a download for these items is still in progress.
    warning: str = ""
    #: Where each file of a several-file import goes, in the order of its
    #: parts; empty for one file. ``destination`` is the first of them.
    destinations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ScannedPart:
    """One file of a unit of several, at the position it would be imported."""

    path: str
    size: int
    position: int


@dataclass(frozen=True, slots=True)
class ScannedFile:
    """One importable unit: a file, or the files that are imported together."""

    #: The file, or the first of several.
    path: str
    #: Of all the files.
    size: int
    match: MatchState
    candidates: tuple[MatchCandidate, ...]
    #: The matched candidate's preview, or ``None`` when a person must choose.
    proposal: SelectionPreview | None
    #: What an unmatched file says it is, for adding the title it belongs to.
    reading: TitleReading | None = None
    #: Empty for one file.
    parts: tuple[ScannedPart, ...] = ()
    #: Why a person must look before this is imported, when the files say so.
    reason: str = ""


@dataclass(frozen=True, slots=True)
class ScanResult:
    folder: str
    files: tuple[ScannedFile, ...]
    truncated: bool


@dataclass(frozen=True, slots=True)
class ImportRequest:
    """One reviewed unit: a path relative to the scanned folder and its items.

    ``paths`` names every file of a unit a person grouped, ``path`` among
    them. Without it, ``path`` stands for the unit the scan answered it for.
    """

    path: str
    target: LibraryTarget
    item_keys: tuple[str, ...]
    paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ImportResult:
    path: str
    target: LibraryTarget
    item_keys: tuple[str, ...]
    status: ResultStatus
    destination: str | None
    message: str
    #: As a preview's: every file's, for a several-file import.
    destinations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Plan:
    """A validated selection, ready to be placed and recorded."""

    #: The files in their final order, and where each goes.
    unit: ImportUnit
    destinations: tuple[Path, ...]
    target: LibraryTarget
    items: tuple[MediaItem, ...]
    quality: str
    revision: Revision
    already_imported: bool
    #: A scan saw a file at the destination and did not read it to compare.
    unverified_destination: bool = False
    #: What the file's name was rendered from, kept for the check under the write.
    media: MediaFacts | None = None
    #: What was probed of a unit's files, kept for the same check.
    facts: Mapping[Path, MediaFacts] | None = None
    #: The files already lie in the title's folder: ``destinations`` are their
    #: present paths, and importing only records them.
    in_place: bool = False

    @property
    def source(self) -> Path:
        return self.unit.parts[0].source

    @property
    def destination(self) -> Path:
        return self.destinations[0]

    @property
    def release_title(self) -> str:
        """What a unit is recorded as: its folder's name, or its one file's."""

        folder = self.unit.folder
        alone = folder is None or len(self.unit.parts) == 1
        return (self.source if alone else folder).name

    @property
    def several(self) -> tuple[str, ...]:
        """Every destination of a several-file import; empty for one file."""

        paths = tuple(map(str, self.destinations))
        return paths if len(paths) > 1 else ()


@dataclass(frozen=True, slots=True)
class Kind:
    """The modules that take the same files, and how those files are grouped."""

    classifier: ContentClassifier
    modules: dict[str, ImportableModule]


@dataclass(frozen=True, slots=True)
class Folder:
    """What a walk of the scanned folder found, and what it could not read."""

    files: tuple[Path, ...]
    truncated: bool
    unread: Mapping[Path, str]
    capped: frozenset[frozenset[str]]
    beside: frozenset[str]
    max_files: int

    def missing(self, folder: Path, suffixes: frozenset[str]) -> str | None:
        """Why the files of ``suffixes`` at and below ``folder`` may not be all
        there are."""

        if suffixes in self.capped:
            return f"the scan stopped at {self.max_files} files; scan a smaller folder"
        why = self.unread.get(folder)
        return None if why is None else f"this folder holds {why}, so files may be missing"


#: The suffixes of the regular files in a folder.
type Suffixes = Callable[[Path], frozenset[str]]
type CompareFiles = Callable[..., bool]


class Refused(Exception):
    """A per-file refusal whose message is the reason a reader sees."""


class Tree:
    """The scanned folder, walked once and grouped once for each kind of file."""

    def __init__(self, root: Path, walk: Callable[[], Folder], suffixes_in: Suffixes) -> None:
        self.root = root
        self.walk = cache(walk)
        self._suffixes_in = suffixes_in
        self._units: dict[frozenset[str], tuple[ImportUnit, ...]] = {}
        self._holding: dict[frozenset[str], dict[Path, ImportUnit]] = {}

    def ignored(self, classifier: ContentClassifier, source: Path) -> bool:
        return ignored_file(classifier, self.root, source, self._suffixes_in)

    def companion(self, classifier: ContentClassifier, source: Path) -> bool:
        """Whether ``source`` lies beside files its own only accompany."""

        folder = source.parent
        while classifier.yields_to and folder != self.root:
            if classifier.yields_to & self._suffixes_in(folder):
                return True
            folder = folder.parent
        return False

    def units(self, classifier: ContentClassifier) -> tuple[ImportUnit, ...]:
        suffixes = classifier.content_suffixes
        if suffixes not in self._units:
            files = [path for path in self.walk().files if path.suffix.lower() in suffixes]
            self._units[suffixes] = classifier.group_manual_files(self.root, files)
        return self._units[suffixes]

    def holding(self, classifier: ContentClassifier, source: Path) -> ImportUnit | None:
        """The unit a scan puts ``source`` in; None when it lists none."""

        suffixes = classifier.content_suffixes
        if suffixes not in self._holding:
            self._holding[suffixes] = {
                part.source: unit for unit in self.units(classifier) for part in unit.parts
            }
        return self._holding[suffixes].get(source)


def owned_modules(modules: Sequence[ImportableModule]) -> dict[str, ImportableModule]:
    return {module.owner: module for module in modules}


def kinds_of(modules: Mapping[str, ImportableModule]) -> tuple[Kind, ...]:
    """The modules by the files they take."""

    kinds: dict[frozenset[str], Kind] = {}
    for owner, module in modules.items():
        classifier = classifier_for(module)
        kind = kinds.setdefault(classifier.content_suffixes, Kind(classifier, {}))
        kind.modules[owner] = module
    return tuple(kinds.values())


def ignored_file(
    classifier: ContentClassifier, root: Path, source: Path, suffixes_in: Suffixes
) -> bool:
    return any(
        folder.is_relative_to(root) and classifier.yields_to & suffixes_in(folder)
        for folder in classifier.ignored_beside(source)
    )


def suffixes_of(entries: Sequence[os.DirEntry[str]]) -> frozenset[str]:
    found: set[str] = set()
    for entry in entries:
        try:
            if entry.is_file(follow_symlinks=False):
                found.add(Path(entry.name).suffix.lower())
        except OSError:
            continue
    return frozenset(found)


def folder_suffixes(folder: Path) -> frozenset[str]:
    try:
        with os.scandir(folder) as entries:
            return suffixes_of(list(entries))
    except OSError:
        return frozenset()


def validate_folder(value: str) -> Path:
    if not value or "\x00" in value:
        raise InvalidImportFolder("folder must be an absolute path")
    candidate = Path(value)
    if not candidate.is_absolute():
        raise InvalidImportFolder("folder must be an absolute path")
    if ".." in candidate.parts or os.path.normpath(value) != str(candidate):
        raise InvalidImportFolder("folder must be a normalized absolute path")
    if candidate == Path(candidate.anchor):
        raise InvalidImportFolder("the filesystem root cannot be scanned")
    try:
        mode = os.stat(candidate).st_mode
    except FileNotFoundError:
        raise FileNotFoundError("folder does not exist") from None
    except OSError:
        raise PermissionError("folder cannot be read") from None
    if not stat.S_ISDIR(mode):
        raise NotADirectoryError("folder is not a directory")
    if not os.access(candidate, os.R_OK | os.X_OK):
        raise PermissionError("folder cannot be read")
    return candidate


def validate_source(folder: Path, relative: str, suffixes: frozenset[str]) -> Path:
    """The regular media file ``relative`` names below ``folder``, links refused."""

    parts = PurePosixPath(relative).parts
    if not relative or "\x00" in relative or PurePosixPath(relative).is_absolute():
        raise Refused("path must be relative to the scanned folder")
    if any(part in {"", ".", ".."} for part in parts):
        raise Refused("path must stay inside the scanned folder")
    current = folder
    for index, part in enumerate(parts):
        current = current / part
        try:
            mode = os.lstat(current).st_mode
        except FileNotFoundError:
            raise Refused("source file no longer exists") from None
        except OSError as error:
            raise Refused(f"source file cannot be read: {error.strerror}") from None
        if stat.S_ISLNK(mode):
            raise Refused("symbolic links are not imported")
        last = index == len(parts) - 1
        if not last and not stat.S_ISDIR(mode):
            raise Refused("source file no longer exists")
        if last and not stat.S_ISREG(mode):
            raise Refused("source is not a regular file")
    if current.suffix.lower() not in suffixes:
        raise Refused("source is not a media file")
    return current


def regular_identity(path: Path) -> tuple[int, int, int, int]:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        value = os.fstat(descriptor)
        if not stat.S_ISREG(value.st_mode):
            raise Refused("source is not a regular file")
        return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
    finally:
        os.close(descriptor)


def still_published(path: Path, identity: tuple[int, int, int, int]) -> bool:
    try:
        status = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(status.st_mode) and (status.st_dev, status.st_ino) == identity[:2]


def remove_empty(created: list[Path]) -> None:
    """Best-effort removal of folders a failed import created, deepest first."""

    for path in created:
        try:
            path.rmdir()
        except OSError:
            return


def same_folder(one: Path, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def same_file(source: Path, destination: Path) -> bool:
    try:
        return not os.path.islink(destination) and os.path.samefile(source, destination)
    except OSError:
        return False


def same_content(
    source: Path, destination: Path, *, compare_files: CompareFiles = filecmp.cmp
) -> bool:
    """Whether the destination already is this file, or holds exactly its bytes."""

    try:
        if os.path.islink(destination) or not destination.is_file():
            return False
        if os.path.samefile(source, destination):
            return True
        return compare_files(source, destination, shallow=False)
    except OSError:
        return False


def _present(item_file: ItemFile) -> str | None:
    return next(filter(os.path.lexists, item_file.all_paths), None)


def _taken(label: str, existing: ItemFile, held: str, source: Path) -> str:
    paths = existing.all_paths
    if len(paths) > 1 and any(same_file(source, Path(path)) for path in paths):
        return f"{label} already has this file as one of several"
    return f"{label} already has a file at {held}; remove it before importing another"


def item_label(module: ImportableModule, target: LibraryTarget, key: str) -> str:
    try:
        presentation = module.presentation(target)
    except LookupError:
        return "this item"
    for item in presentation.items:
        if item.item.key == key:
            if item.label.casefold() == presentation.title.casefold():
                return item.label
            return f"{presentation.title} — {item.label}"
    return "this item"


def refuse_taken(
    module: ImportableModule | None,
    target: LibraryTarget,
    recorded: Iterable[ItemFile | None],
    paths: set[str],
    source: Path,
) -> None:
    """Refuse ``source`` for an item whose record names other files than
    ``paths`` and still has one of them on disk."""

    for existing in recorded:
        if (
            existing is not None
            and set(existing.all_paths) != paths
            and (held := _present(existing)) is not None
        ):
            label = "this item" if module is None else item_label(module, target, existing.item_key)
            raise Refused(_taken(label, existing, held, source))


def live_warning(plan: Plan, live: Sequence[AcquisitionRecord]) -> str:
    """Say that a download for these items is still in progress, if one is."""

    wanted = {item.key for item in plan.items}
    if not any(
        record.target == plan.target and wanted.intersection(record.item_keys) for record in live
    ):
        return ""
    return (
        "a download for these items is still in progress; "
        "when it completes it replaces this file only if it is an upgrade"
    )


def build_candidate(presentation: TargetPresentation, keys: tuple[str, ...]) -> MatchCandidate:
    labels = {item.item.key: item.label for item in presentation.items}
    chosen = set(keys)
    groups = {item.group for item in presentation.items if item.item.key in chosen}
    return MatchCandidate(
        presentation.target,
        presentation.kind,
        presentation.title,
        presentation.year,
        keys,
        tuple(labels.get(key, key) for key in keys),
        item_summary(presentation, keys),
        next(iter(groups)) if len(groups) == 1 else None,
    )


def resolved_unit(unit: ImportUnit | Refused) -> ImportUnit:
    if isinstance(unit, Refused):
        raise unit
    return unit
