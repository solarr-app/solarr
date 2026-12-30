"""Review and import files that already exist on the host (ADR-0047).

Transport-independent and media-kind-blind: a file's reading comes from the
claim coordinator and each target's own ``select``, its destination from the
owning module's ``import_layout`` through the acquisition's destination rules,
and its labels from the module's presentation. Nothing here names a kind.

The host never changes a source file and never replaces anything already at a
destination. Every decision is made from the filesystem and the item file
records, which is what makes a repeated request complete an interrupted one
instead of duplicating it. An item of several files is published through the
import journal (ADR-0091), whose open entry a repeat takes up first.
"""

from __future__ import annotations

import filecmp
import logging
import os
import stat
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache, partial
from pathlib import Path, PurePosixPath
from threading import Lock
from time import monotonic
from typing import Literal, Protocol

from solarr.acquisition.contract import AcquirableModule
from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.upgrades import ItemFileService
from solarr.files.library_folders import make_folders
from solarr.files.publication import PlannedPart
from solarr.files.records import VIDEO_SUFFIXES, ItemFile, ItemFilePart
from solarr.files.subtitle_files import (
    ExtraFileConfiguration,
    is_regular_file,
    matching_subtitles,
    place_subtitles,
)
from solarr.host import WriteCoordinator
from solarr.imports.placement import SOURCE_READ_BUDGET, ImportPlacement, SourceReader
from solarr.imports.unit import UnitPlan, manual_item_files, waiting
from solarr.managed_paths import copy_regular, staged_name
from solarr.media import (
    ClaimCoordinator,
    ContentClassifier,
    FolderReader,
    ImportUnit,
    ItemGroup,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    PresentableModule,
    ReleaseReading,
    TargetPresentation,
    TitleReading,
    UnitCompleteness,
    UnitPart,
    classifier_for,
    item_summary,
    states_media,
)
from solarr.media.acquisition_content import non_sample_videos
from solarr.media.info import MediaFacts, UnreadableVideo
from solarr.media_kinds import MediaKindDisabled
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import ReleaseContext
from solarr.queue import AcquisitionRecord, ImportUnfinishedError
from solarr.storage.import_journal import JournalEntry, ManualInventory, path_key
from solarr.transaction import commit_pending
from solarr_parser import Revision

__all__ = [
    "ImportRequest",
    "ImportResult",
    "ImportableModule",
    "InvalidImportFolder",
    "ManualImportService",
    "MatchCandidate",
    "ScanResult",
    "ScannedFile",
    "ScannedPart",
    "SelectionPreview",
    "TitleReading",
]

logger = logging.getLogger(__name__)

MAX_DEPTH = 8
MAX_FILES = 2_000
UNKNOWN_QUALITY = "unknown"

MatchState = Literal["matched", "ambiguous", "unmatched"]
PreviewStatus = Literal["ready", "already_imported", "blocked"]
ResultStatus = Literal["imported", "already_imported", "failed"]


class ImportableModule(AcquirableModule, PresentableModule, Protocol):
    """A media module that claims, names and presents its targets."""


def _owned(modules: Sequence[ImportableModule]) -> dict[str, ImportableModule]:
    return {module.owner: module for module in modules}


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
class _Plan:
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
class _Kind:
    """The modules that take the same files, and how those files are grouped."""

    classifier: ContentClassifier
    modules: dict[str, ImportableModule]


@dataclass(frozen=True, slots=True)
class _Folder:
    """What a walk of the scanned folder found, and what it could not read."""

    files: tuple[Path, ...]
    truncated: bool
    #: Each folder holding something that was not read, or above such a folder
    #: up to the scanned one, and what that was.
    unread: Mapping[Path, str]
    #: The kinds of file the walk stopped listing at its cap: any of them may
    #: be missing anywhere.
    capped: frozenset[frozenset[str]]
    #: The suffixes of the files lying directly in the scanned folder.
    beside: frozenset[str]

    def missing(self, folder: Path, suffixes: frozenset[str]) -> str | None:
        """Why the files of ``suffixes`` at and below ``folder`` may not be all
        there are."""

        if suffixes in self.capped:
            return f"the scan stopped at {MAX_FILES} files; scan a smaller folder"
        why = self.unread.get(folder)
        return None if why is None else f"this folder holds {why}, so files may be missing"


#: The suffixes of the regular files in a folder.
_Suffixes = Callable[[Path], frozenset[str]]


class _Refused(Exception):
    """A per-file refusal whose message is the reason a reader sees."""


class _Tree:
    """The scanned folder, walked once and grouped once for each kind of file."""

    def __init__(self, root: Path, walk: Callable[[], _Folder], suffixes_in: _Suffixes) -> None:
        self.root = root
        self.walk = cache(walk)
        self._suffixes_in = suffixes_in
        self._units: dict[frozenset[str], tuple[ImportUnit, ...]] = {}
        self._holding: dict[frozenset[str], dict[Path, ImportUnit]] = {}

    def ignored(self, classifier: ContentClassifier, source: Path) -> bool:
        return _ignored(classifier, self.root, source, self._suffixes_in)

    def companion(self, classifier: ContentClassifier, source: Path) -> bool:
        """Whether ``source`` lies beside files its own only accompany: in its
        folder, or one between it and the scanned folder."""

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


def _ignored(
    classifier: ContentClassifier, root: Path, source: Path, suffixes_in: _Suffixes
) -> bool:
    """Whether a name and a video beside it, from the scanned folder down, make
    ``source`` no title."""

    return any(
        folder.is_relative_to(root) and classifier.yields_to & suffixes_in(folder)
        for folder in classifier.ignored_beside(source)
    )


def _folder(value: str) -> Path:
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


def _source(folder: Path, relative: str, suffixes: frozenset[str]) -> Path:
    """The regular media file ``relative`` names below ``folder``, links refused."""

    parts = PurePosixPath(relative).parts
    if not relative or "\x00" in relative or PurePosixPath(relative).is_absolute():
        raise _Refused("path must be relative to the scanned folder")
    if any(part in {"", ".", ".."} for part in parts):
        raise _Refused("path must stay inside the scanned folder")
    current = folder
    for index, part in enumerate(parts):
        current = current / part
        try:
            mode = os.lstat(current).st_mode
        except FileNotFoundError:
            raise _Refused("source file no longer exists") from None
        except OSError as error:
            raise _Refused(f"source file cannot be read: {error.strerror}") from None
        if stat.S_ISLNK(mode):
            raise _Refused("symbolic links are not imported")
        last = index == len(parts) - 1
        if not last and not stat.S_ISDIR(mode):
            raise _Refused("source file no longer exists")
        if last and not stat.S_ISREG(mode):
            raise _Refused("source is not a regular file")
    if current.suffix.lower() not in suffixes:
        raise _Refused("source is not a media file")
    return current


def _stage(source: Path, destination: Path) -> Path:
    """Create one attempt-owned staging file beside the destination."""
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    staged = staged_name(destination)
    try:
        # Never follow a link: a source swapped since validation must not
        # import the link target.
        os.link(source, staged, follow_symlinks=False)
    except OSError:
        try:
            try:
                copy_regular(source, staged)
            except ValueError:
                raise _Refused("source is not a regular file") from None
        except BaseException:
            staged.unlink(missing_ok=True)
            raise
    return staged


def _publish(staged: Path, destination: Path) -> None:
    """Publish an attempt-owned stage without replacing another writer."""
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    try:
        os.link(staged, destination)
    except FileExistsError:
        raise _Refused("destination already exists; refusing to overwrite it") from None
    except OSError:
        if os.path.lexists(destination):
            raise _Refused("destination already exists; refusing to overwrite it") from None
        os.rename(staged, destination)
        staged.unlink(missing_ok=True)


def _regular_identity(path: Path) -> tuple[int, int, int, int]:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        value = os.fstat(descriptor)
        if not stat.S_ISREG(value.st_mode):
            raise _Refused("source is not a regular file")
        return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
    finally:
        os.close(descriptor)


class ManualImportService:
    def __init__(
        self,
        modules: Callable[[], Sequence[ImportableModule]],
        acquisitions: AcquisitionService,
        imports: ImportPlacement,
        policy_for: Callable[[LibraryTarget], DecisionPolicy],
        files: ItemFileService,
        writes: WriteCoordinator,
        roots: Callable[[], tuple[Path, ...]],
        *,
        extra_files: Callable[[], ExtraFileConfiguration] | None = None,
        read_source: SourceReader = lambda _path, /, *, timeout=None: None,
        all_modules: Callable[[], Sequence[ImportableModule]] | None = None,
        require_enabled: Callable[[str], None] = lambda _owner: None,
    ) -> None:
        # ``modules`` names what may be matched; an import already under way is
        # finished against ``all_modules``, whatever is switched off meanwhile.
        self._all_modules = all_modules or modules
        self._require_enabled = require_enabled
        # What ffprobe says of a file being named (ADR-0050 Decision 10).
        self._read_source = read_source
        self._modules = modules
        self._acquisitions = acquisitions
        self._imports = imports
        self._policy_for = policy_for
        self._files = files
        self._writes = writes
        self._roots = roots
        # The saved extra-file settings (ADR-0069); absent, no subtitle file
        # is imported.
        self._extra_files = extra_files
        self._serial = Lock()

    # -- scan --------------------------------------------------------------

    def scan(self, folder: str) -> ScanResult:
        root = _folder(folder)
        modules = self._by_owner()
        tree = self._tree(root, modules)
        live = self._acquisitions.live()
        units: list[tuple[ImportUnit, _Kind, ClaimCoordinator]] = []
        for kind in _kinds(modules):
            coordinator = ClaimCoordinator(tuple(kind.modules.values()))
            units.extend((unit, kind, coordinator) for unit in tree.units(kind.classifier))
        scanned: list[ScannedFile] = []
        for unit, kind, coordinator in sorted(units, key=lambda found: found[0].parts[0].source):
            file = self._scanned(root, unit, kind, coordinator, modules, tree, live)
            if file is not None:
                scanned.append(file)
        return ScanResult(str(root), tuple(scanned), tree.walk().truncated)

    def _tree(self, root: Path, modules: Mapping[str, ImportableModule]) -> _Tree:
        suffixes_in = cache(_folder_suffixes)
        walk = partial(self._walk, root, _kinds(modules), suffixes_in)
        return _Tree(root, walk, suffixes_in)

    def _scanned(
        self,
        root: Path,
        unit: ImportUnit,
        kind: _Kind,
        coordinator: ClaimCoordinator,
        modules: dict[str, ImportableModule],
        tree: _Tree,
        live: Sequence[AcquisitionRecord],
    ) -> ScannedFile | None:
        """What a scan lists for ``unit``; None for a companion of no title."""

        classifier = kind.classifier
        walk = tree.walk()
        paths = tuple(part.source.relative_to(root).as_posix() for part in unit.parts)
        sizes = [part.source.stat(follow_symlinks=False).st_size for part in unit.parts]
        several = len(paths) > 1
        parts = (
            tuple(
                ScannedPart(path, size, part.position)
                for path, size, part in zip(paths, sizes, unit.parts, strict=True)
            )
            if several
            else ()
        )
        candidates = self._candidates(coordinator, kind.modules, root, paths[0], several=several)
        companion = any(tree.companion(classifier, part.source) for part in unit.parts)
        if companion and not candidates:
            return None
        reading = None if candidates else classifier.unmatched_title_reading(root, unit)
        missing = (
            None if unit.folder is None else walk.missing(unit.folder, classifier.content_suffixes)
        )
        reason = unit.reason
        proposable = unit.completeness is UnitCompleteness.COMPLETE
        if companion or (
            classifier.yields_to & walk.beside
            and any(part.source.parent == root for part in unit.parts)
        ):
            proposable = False
            reason = "this lies beside a video; choose it only if it is a title of its own"
        reason = missing or reason
        match: MatchState = "unmatched"
        proposal = None
        if candidates:
            match = "ambiguous"
            if len(candidates) == 1 and proposable:
                match = "matched"
                chosen = candidates[0]
                request = ImportRequest(
                    paths[0], chosen.target, chosen.item_keys, paths if several else ()
                )
                # The walk has just listed and grouped these files.
                known = unit if missing is None else _Refused(missing)
                proposal = self._preview(root, request, modules, live, known, compare=False)
        return ScannedFile(
            paths[0], sum(sizes), match, candidates, proposal, reading, parts, reason
        )

    def _by_owner(self) -> dict[str, ImportableModule]:
        # Built once per operation: a module is a snapshot of its whole library.
        return _owned(self._modules())

    def _every_owner(self) -> dict[str, ImportableModule]:
        return _owned(self._all_modules())

    @staticmethod
    def _walk(root: Path, kinds: tuple[_Kind, ...], suffixes_in: _Suffixes) -> _Folder:
        """The files of each kind below ``root``, up to ``MAX_FILES`` of each.

        Companions of other files are capped apart, so they never cost the
        others a place: one left out marks its folder unread and does not
        truncate the scan. Once a kind is at its cap, only ``MAX_FILES`` more
        folders are read for the others.
        """

        taken = {
            suffix: kind.classifier for kind in kinds for suffix in kind.classifier.content_suffixes
        }
        found: list[Path] = []
        #: By kind, and whether the files are companions.
        listed_of: Counter[tuple[frozenset[str], bool]] = Counter()
        capped: set[frozenset[str]] = set()
        unread: dict[Path, str] = {}
        beside: frozenset[str] = frozenset()
        truncated = False
        #: Each with the suffixes of the files in its ancestors below the root.
        pending: list[tuple[Path, int, frozenset[str]]] = [(root, 0, frozenset())]
        further = 0
        while pending and len(capped) < len(kinds):
            if capped:
                if further == MAX_FILES:
                    for directory, _, _ in pending:
                        unread[directory] = "more folders than a scan reads"
                    break
                further += 1
            directory, depth, above = pending.pop()
            try:
                with os.scandir(directory) as entries:
                    listed = sorted(entries, key=lambda entry: entry.name)
            except OSError:
                # An unreadable subfolder costs its own files, not the scan.
                truncated = True
                unread[directory if directory == root else directory.parent] = (
                    "a folder that cannot be read"
                )
                continue
            if directory == root:
                beside, held = _suffixes_of(listed), frozenset[str]()
            else:
                held = above | _suffixes_of(listed)
            subfolders: list[Path] = []
            for entry in listed:
                classifier = taken.get(Path(entry.name).suffix.lower())
                try:
                    folder = entry.is_dir(follow_symlinks=False)
                    if not folder:
                        if classifier is None:
                            if entry.is_symlink() and entry.is_dir():
                                unread[directory] = "a symbolic link, which is not imported"
                            continue
                        if _ignored(classifier, root, Path(entry.path), suffixes_in):
                            continue
                        if entry.is_symlink():
                            unread[directory] = "a symbolic link, which is not imported"
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            unread[directory] = "something that is not a regular file"
                            continue
                except OSError:
                    unread[directory] = "a file that cannot be read"
                    continue
                companion = (
                    not folder and classifier is not None and bool(classifier.yields_to & held)
                )
                try:
                    entry.name.encode("utf-8")
                except UnicodeEncodeError:
                    truncated = truncated or not companion
                    unread[directory] = "a name that cannot be read"
                    continue
                if folder:
                    if depth + 1 <= MAX_DEPTH:
                        subfolders.append(Path(entry.path))
                    else:
                        truncated = True
                        unread[directory] = "folders nested too deep to read"
                    continue
                assert classifier is not None
                kind = classifier.content_suffixes
                if listed_of[kind, companion] == MAX_FILES:
                    if companion:
                        unread[directory] = "more files beside videos than a scan reads"
                    else:
                        capped.add(kind)
                        truncated = True
                    continue
                listed_of[kind, companion] += 1
                found.append(Path(entry.path))
            pending.extend((folder, depth + 1, held) for folder in reversed(subfolders))
        holes: dict[Path, str] = {}
        for where, why in unread.items():
            for folder in (where, *where.parents):
                if folder in holes:
                    break
                holes[folder] = why
                if folder == root:
                    break
        return _Folder(tuple(sorted(found)), truncated, holes, frozenset(capped), beside)

    @staticmethod
    def _candidates(
        coordinator: ClaimCoordinator,
        modules: dict[str, ImportableModule],
        root: Path,
        relative: str,
        *,
        several: bool = False,
    ) -> tuple[MatchCandidate, ...]:
        views = _views(root, relative)
        if several:
            # A chapter's own name may be another title's, so the folder of
            # several files speaks first.
            views = (_folder_view(root, relative), *views)
        claims: frozenset[MediaClaim] = frozenset()
        for view in views:
            claims = coordinator.resolve_path(view)
            if claims:
                break
        if not claims:
            claims = _folder_claims(coordinator, modules, root, relative)
        targets: dict[LibraryTarget, set[MediaClaim]] = {}
        for claim in claims:
            targets.setdefault(claim.target, set()).add(claim)
        candidates: list[MatchCandidate] = []
        for target, owned in targets.items():
            module = modules[target.owner]
            preferred = module.select(target, frozenset(owned))
            if not preferred:
                continue
            presentation = module.presentation(target)
            keys = tuple(item.key for item in preferred[0].items)
            candidates.append(_candidate(presentation, keys))
        candidates.sort(
            key=lambda candidate: (
                candidate.title,
                candidate.target.owner,
                candidate.target.key,
            )
        )
        return tuple(candidates)

    # -- preview -----------------------------------------------------------

    def preview(
        self, folder: str, requests: Sequence[ImportRequest]
    ) -> tuple[SelectionPreview, ...]:
        root = _folder(folder)
        modules = self._by_owner()
        live = self._acquisitions.live()
        units = self._resolve_all(root, requests, modules)
        if any(
            request.paths or (isinstance(unit, ImportUnit) and len(unit.parts) > 1)
            for request, unit in zip(requests, units, strict=True)
        ):
            _refuse_overlaps(root, requests, units)
        return tuple(
            self._preview(root, request, modules, live, unit)
            for request, unit in zip(requests, units, strict=True)
        )

    def _preview(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        live: Sequence[AcquisitionRecord],
        unit: ImportUnit | _Refused,
        *,
        compare: bool = True,
    ) -> SelectionPreview:
        try:
            plan = self._plan(root, request, modules, _resolved(unit), compare=compare)
        except _Refused as refusal:
            return SelectionPreview(
                request.path, request.target, request.item_keys, "blocked", None, None, str(refusal)
            )
        return SelectionPreview(
            request.path,
            request.target,
            tuple(item.key for item in plan.items),
            "already_imported" if plan.already_imported else "ready",
            str(plan.destination),
            plan.quality,
            "already imported at this destination"
            if plan.already_imported
            else "a file already exists at the destination; it is adopted only if identical"
            if plan.unverified_destination
            else "",
            "" if plan.already_imported else _live_warning(plan, live),
            plan.several,
        )

    # -- what a request names ------------------------------------------------

    def _resolve_all(
        self, root: Path, requests: Sequence[ImportRequest], modules: dict[str, ImportableModule]
    ) -> tuple[ImportUnit | _Refused, ...]:
        tree = self._tree(root, modules)
        units: list[ImportUnit | _Refused] = []
        for request in requests:
            try:
                units.append(self._resolve(root, request, modules, tree))
            except _Refused as refusal:
                units.append(refusal)
        return tuple(units)

    def _resolve(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        tree: _Tree,
    ) -> ImportUnit:
        """The files a request stands for, checked, and grouped as a scan would.

        One path names the unit a scan answered it for, so a single chapter of
        several is never imported as the whole. Naming it in ``paths`` too is a
        person's choice of that file where the scan was unsure.
        """

        # First: a kind that is off takes no files, so its own would read as no media.
        try:
            self._require_enabled(request.target.owner)
        except MediaKindDisabled as error:
            raise _Refused(str(error)) from None
        members = request.paths or (request.path,)
        if PurePosixPath(request.path) not in map(PurePosixPath, members):
            raise _Refused("path must be one of paths")
        suffixes = frozenset[str]().union(
            *(classifier_for(one).content_suffixes for one in modules.values())
        )
        sources = [_source(root, member, suffixes) for member in members]
        module = modules.get(request.target.owner)
        if module is None:
            raise _Refused(f"no media module owns targets of kind {request.target.owner!r}")
        classifier = classifier_for(module)
        for source in sources:
            if source.suffix.lower() not in classifier.content_suffixes:
                raise _Refused(f"this title does not take {source.suffix.lower()} files")
            if tree.ignored(classifier, source):
                raise _Refused("this is a companion of a video, so it is not imported")
        alone = classifier.group_manual_files(root, sources)
        if len(sources) > 1:
            return self._grouped(sources, alone, classifier, tree)
        [unit] = alone
        if unit.folder is None:
            return unit
        holding = tree.holding(classifier, sources[0])
        if holding is None:
            raise _Refused("the scan did not reach this file; scan a folder nearer to it")
        unsure = holding.completeness is not UnitCompleteness.COMPLETE
        if len(holding.parts) == 1:
            unit = holding
        elif request.paths and unsure:
            unit = replace(
                unit, completeness=UnitCompleteness.COMPLETE, reason="", folder=holding.folder
            )
        elif holding.parts[0].source != sources[0]:
            raise _Refused("this is one of several files; import them together")
        elif unsure:
            raise _Refused(holding.reason)
        else:
            unit = holding
        assert unit.folder is not None
        if (why := tree.walk().missing(unit.folder, classifier.content_suffixes)) is not None:
            raise _Refused(why)
        return unit

    @staticmethod
    def _grouped(
        sources: Sequence[Path],
        units: Sequence[ImportUnit],
        classifier: ContentClassifier,
        tree: _Tree,
    ) -> ImportUnit:
        """The one unit a person made of several files, in the order they gave."""

        folders = [unit.folder for unit in units if unit.folder is not None]
        if len(folders) != len(units):
            raise _Refused("this title takes one file at a time")
        for folder in folders:
            if (why := tree.walk().missing(folder, classifier.content_suffixes)) is not None:
                raise _Refused(why)
        parts = tuple(
            UnitPart(source, "primary", position=index)
            for index, source in enumerate(sources, start=1)
        )
        return ImportUnit(
            parts,
            representative=sources[0],
            folder=Path(os.path.commonpath(folders)),
        )

    # -- planning ------------------------------------------------------------

    def _probe(
        self, unit: ImportUnit, classifier: ContentClassifier, items: tuple[MediaItem, ...]
    ) -> dict[Path, MediaFacts]:
        """What ffprobe says of a unit's files, as far as the budget reaches.

        Refuses a file that must not be imported as these items. A file not
        read is imported unchecked and ordered by name.
        """

        facts: dict[Path, MediaFacts] = {}
        deadline = monotonic() + SOURCE_READ_BUDGET
        for part in unit.parts:
            left = deadline - monotonic()
            if left <= 0:
                logger.warning("file analysis budget spent; %s is imported unread", part.source)
                continue
            name = part.source.name
            try:
                read = self._read_source(part.source, timeout=left)
            except UnreadableVideo:
                raise _Refused(f"{name}: ffprobe finds no media in it") from None
            except InterruptedError:
                raise _Refused("the host is shutting down; retry after it restarts") from None
            if (why := classifier.valid_probe(read)) is not None:
                raise _Refused(f"{name}: {why}")
            if read is None:
                continue
            if (why := classifier.contradiction(items, read)) is not None:
                raise _Refused(f"{name}: {why}")
            facts[part.source] = read
        return facts

    def _plan(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        unit: ImportUnit,
        *,
        compare: bool = True,
        media: MediaFacts | None = None,
        facts: Mapping[Path, MediaFacts] | None = None,
        read_media: bool = True,
    ) -> _Plan:
        """``read_media`` is off under the host write, which is handed the
        reading its plan was frozen with. A scan (``compare`` off) reads no
        file contents either (ADR-0047 Decision 2)."""

        module = modules[request.target.owner]
        classifier = classifier_for(module)
        items = self._items(module, request)
        # A unit read from a folder is probed, ordered and graded as a whole.
        grouped = unit.folder is not None
        if grouped:
            if facts is None:
                facts = self._probe(unit, classifier, items) if compare else {}
            unit = classifier.order_unit_parts(unit, facts)
        source = unit.parts[0].source
        reading = self._reading(module, root, request)
        if grouped:
            quality, revision = classifier.grade_manual_unit(unit, reading, facts or {})
        else:
            quality = self._quality(request.target, reading, source)
            revision = reading.revision if reading is not None else Revision()
        if len(unit.parts) == 1:
            destination, media, unread = self._file_destination(
                module,
                request.target,
                items,
                source,
                quality,
                revision,
                compare=compare,
                media=media,
                read_media=read_media,
            )
            destinations = (destination,)
        else:
            destinations = self._unit_destinations(classifier, request.target, items, unit)
            unread = False
        recorded = [self._files.get(request.target, item.key) for item in items]
        in_place = False
        present = self._present_paths(unit, destinations) if grouped else None
        if (
            present is not None
            and len(present) == 1
            and os.path.lexists(destinations[0])
            and any(one is None or one.all_paths != (str(present[0]),) for one in recorded)
        ):
            # Another file has the book's own name and may be the book, so this
            # one is adopted as it or refused, like a file from elsewhere.
            present = None
        if present is not None:
            # Where the files are is settled, whatever name the layout gives.
            destinations, in_place, unread = present, True, False
            self._refuse_unrecordable(request.target, items, destinations)
        for destination in destinations:
            if not self._covered(destination):
                raise _Refused(f"destination {destination} is outside every root folder")

        names = set(map(str, destinations))
        occupied = [os.path.lexists(destination) for destination in destinations]
        all_recorded = all(
            existing is not None and set(existing.all_paths) == names for existing in recorded
        )
        sources = [part.source for part in unit.parts]
        if compare:
            same = [
                there and _same_content(one, destination)
                for there, one, destination in zip(occupied, sources, destinations, strict=True)
            ]
        else:
            # A scan reads no file contents (ADR-0047 Decision 2): the records
            # and the inode stand in for the byte comparison an import makes.
            same = [
                there and (_same_file(one, destination) or (all_recorded and destination.is_file()))
                for there, one, destination in zip(occupied, sources, destinations, strict=True)
            ]
        complete = all(same)
        already = complete and all_recorded
        if not already and not unread:
            _refuse_taken(module, request.target, recorded, names if complete else set(), source)
        deferred = False
        for there, matches, destination in zip(occupied, same, destinations, strict=True):
            # A file holding the source's very bytes is adopted where it is.
            if not there or already or matches:
                continue
            if not compare:
                deferred = True
                continue
            raise _Refused(
                f"a different file already exists at {destination}; refusing to overwrite it"
            )
        return _Plan(
            unit,
            destinations,
            request.target,
            items,
            quality,
            revision,
            already,
            deferred,
            media,
            facts,
            in_place,
        )

    def _present_paths(
        self, unit: ImportUnit, destinations: tuple[Path, ...]
    ) -> tuple[Path, ...] | None:
        """Each file's path in the title's folder, when all of them lie there
        already under names the layout would not give them; else None.

        Placing them would leave every file there twice, so a unit only partly
        there under such names is refused.
        """

        folder = destinations[0].parent
        if any(folder == root for root in self._roots()):
            return None
        present: list[Path | None] = []
        for part in unit.parts:
            # By identity: the folder may be scanned under another spelling.
            above = next((one for one in part.source.parents if _same_folder(one, folder)), None)
            present.append(None if above is None else folder / part.source.relative_to(above))
        inside = tuple(path for path in present if path is not None)
        if inside == destinations:
            return None
        if len(inside) == len(present):
            return inside
        if any(
            path is not None and path != destination
            for path, destination in zip(present, destinations, strict=True)
        ):
            raise _Refused(
                "some of these files are already in the title's folder under other names; "
                "put all the files in one place first"
            )
        return None

    def _refuse_unrecordable(
        self, target: LibraryTarget, items: tuple[MediaItem, ...], paths: Sequence[Path]
    ) -> None:
        """Refuse to record files where they are while another import or
        another item speaks for them."""

        for entry in self._imports.units.open_entries():
            if entry.target == target:
                raise _Refused(f"an earlier import of this title is unfinished ({waiting(entry)})")
        keys = tuple(item.key for item in items)
        try:
            self._imports.refuse_foreign_each(target, paths, keys)
        except ValueError as error:
            raise _Refused(str(error)) from None

    def _record_in_place(
        self,
        request: ImportRequest,
        plan: _Plan,
        identities: Sequence[tuple[int, int, int, int]],
    ) -> None:
        """Record files where they are; nothing on disk is touched.

        Called under the host write, so what is checked here still holds when
        the record is written.
        """

        module = self._every_owner()[plan.target.owner]
        self._items(module, request)
        if reason := self._imports.units.busy(plan.target):
            raise _Refused(reason)
        current = self._unit_destinations(
            classifier_for(module), plan.target, plan.items, plan.unit
        )
        if self._present_paths(plan.unit, current) != plan.destinations:
            raise _Refused("the import target changed while the files were checked; retry")
        self._refuse_unrecordable(plan.target, plan.items, plan.destinations)
        if [_regular_identity(path) for path in plan.destinations] != list(identities):
            raise _Refused("a file changed while it was checked; retry")
        _refuse_taken(
            module,
            plan.target,
            (self._files.get(plan.target, item.key) for item in plan.items),
            set(map(str, plan.destinations)),
            plan.source,
        )
        parts = tuple(
            ItemFilePart(str(path), part.role, identity[2], part.position)
            for part, path, identity in zip(
                plan.unit.parts, plan.destinations, identities, strict=True
            )
        )
        for file in manual_item_files(
            plan.target,
            tuple(item.key for item in plan.items),
            parts,
            ManualInventory(plan.quality, plan.revision, plan.release_title),
        ):
            self._files.record(file)

    def _file_destination(
        self,
        module: ImportableModule,
        target: LibraryTarget,
        items: tuple[MediaItem, ...],
        source: Path,
        quality: str,
        revision: Revision,
        *,
        compare: bool,
        media: MediaFacts | None,
        read_media: bool,
    ) -> tuple[Path, MediaFacts | None, bool]:
        """Where one file goes, what its name was rendered from, and whether
        that name may still change once the file is read."""

        classifier = classifier_for(module)
        # The file is recorded with its own name as the release title, so it
        # is named from the same facts it will be graded on (ADR-0050 Decision 9).
        facts = self._policy_for(target).naming_facts(
            quality, revision, source.name, source.stat(follow_symlinks=False).st_size
        )
        if (
            media is None
            and read_media
            and compare
            and facts is not None
            and states_media(lambda file: module.import_layout(items, file), facts)
        ):
            try:
                media = self._read_source(source)
            except UnreadableVideo as error:
                # A person chose this file: it is only named without its facts.
                logger.warning("importing %s by hand though it is no video: %s", source, error)
            except InterruptedError:
                raise _Refused("the host is shutting down; retry after it restarts") from None
        if facts is not None:
            facts = replace(facts, media=media)
        try:
            # How much of the layout the title's recorded folder stands for.
            folder = classifier.unit_layout(items, ImportUnit(()), facts).target_folder
            destination = self._imports.import_destination(
                target,
                module.import_layout(items, facts),
                source.suffix.lower(),
                item_keys=tuple(item.key for item in items),
                folder_depth=len(folder.parts),
            )
        except (LookupError, ValueError, ImportUnfinishedError) as error:
            raise _Refused(str(error)) from None
        # A scan reads no contents, so a name stating media facts is not the
        # file's real name yet, and a recorded file elsewhere proves nothing.
        unread = (
            not compare
            and facts is not None
            and states_media(lambda file: module.import_layout(items, file), facts)
        )
        return destination, media, unread

    def _unit_destinations(
        self,
        classifier: ContentClassifier,
        target: LibraryTarget,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        *,
        held: bool = True,
    ) -> tuple[Path, ...]:
        """Where each file of a several-file unit goes. ``held`` is off for the
        unit's own publication, whose open entry holds these names."""

        try:
            layout = classifier.unit_layout(items, unit)
            return self._imports.import_destinations(
                target,
                tuple(
                    (layout.target_folder / name, part.source.suffix.lower())
                    for part, name in zip(unit.parts, layout.relative_files, strict=True)
                ),
                item_keys=tuple(item.key for item in items),
                folder_depth=len(layout.target_folder.parts),
                held=held,
            )
        except (LookupError, ValueError, ImportUnfinishedError) as error:
            raise _Refused(str(error)) from None

    @staticmethod
    def _items(module: ImportableModule, request: ImportRequest) -> tuple[MediaItem, ...]:
        if not request.item_keys:
            raise _Refused("choose at least one item")
        if len(set(request.item_keys)) != len(request.item_keys):
            raise _Refused("items must be unique")
        try:
            expanded = {item.key: item for item in module.expand(request.target)}
        except LookupError:
            raise _Refused("this title is not in the library") from None
        missing = sorted(key for key in request.item_keys if key not in expanded)
        if missing:
            # The keys are for whoever debugs this, never for the refusal.
            logger.debug("manual import chose unknown items of %s: %s", request.target, missing)
            raise _Refused(
                "a chosen item is not part of this title"
                if len(missing) == 1
                else f"{len(missing)} chosen items are not part of this title"
            )
        return tuple(expanded[key] for key in request.item_keys)

    @staticmethod
    def _reading(
        module: ImportableModule, root: Path, request: ImportRequest
    ) -> ReleaseReading | None:
        """The target's own reading of the path when it has one, else the neutral one."""

        coordinator = ClaimCoordinator((module,))
        views = _views(root, request.path)
        for view in views:
            selected = module.select(
                request.target, coordinator.resolve_path(view, scope=(request.target,))
            )
            if selected:
                return selected[0].reading
        for view in views:
            neutral = module.reader.parse_path_candidates(view)
            if neutral:
                return neutral[0]
        return None

    def _quality(self, target: LibraryTarget, reading: ReleaseReading | None, source: Path) -> str:
        if reading is None:
            return UNKNOWN_QUALITY
        size = source.stat(follow_symlinks=False).st_size
        definition = self._policy_for(target).identify(ReleaseContext(reading, size))
        return UNKNOWN_QUALITY if definition is None else definition.id

    def _covered(self, destination: Path) -> bool:
        for root in self._roots():
            try:
                destination.relative_to(root)
            except ValueError:
                continue
            return ".." not in destination.parts
        return False

    # -- import ------------------------------------------------------------

    def run(self, folder: str, requests: Sequence[ImportRequest]) -> tuple[ImportResult, ...]:
        """Import each reviewed unit independently and report every one."""

        root = _folder(folder)
        sources = [PurePosixPath(request.path).as_posix() for request in requests]
        if len(set(sources)) != len(sources):
            raise ValueError("a file may be imported only once per request")
        with self._serial:
            modules = self._by_owner()
            units = self._resolve_all(root, requests, modules)
            _refuse_overlaps(root, requests, units)
            return tuple(
                self._import(root, request, modules, unit)
                for request, unit in zip(requests, units, strict=True)
            )

    def _import(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        unit: ImportUnit | _Refused,
    ) -> ImportResult:
        def result(status: ResultStatus, message: str, plan: _Plan | None = None) -> ImportResult:
            return ImportResult(
                request.path,
                request.target,
                request.item_keys,
                status,
                None if plan is None else str(plan.destination),
                message,
                () if plan is None else plan.several,
            )

        # Before anything is planned: an unfinished import holds these items,
        # and repeating it is how it is finished.
        left = self._imports.units.reconcile_manual(request.target, request.item_keys)
        if left is not None:
            return result(
                "failed", f"an earlier import of these files is unfinished ({waiting(left)})"
            )
        try:
            plan = self._plan(root, request, modules, _resolved(unit))
        except _Refused as refusal:
            return result("failed", str(refusal))
        # Subtitle files belong to a video, which is never read from a folder.
        video = plan.unit.folder is None
        if plan.already_imported:
            # A retry still brings the subtitles a first attempt did not.
            notes = (
                self._writes.run(
                    lambda: self._import_subtitles(root, plan, modules.get(plan.target.owner))
                )
                if video
                else []
            )
            return result(
                "already_imported",
                "; ".join(("already imported at this destination", *notes)),
                plan,
            )
        if plan.in_place:
            try:
                identities = [_regular_identity(path) for path in plan.destinations]
                self._writes.run(lambda: self._record_in_place(request, plan, identities))
            except _Refused as refusal:
                return result("failed", str(refusal), plan)
            except OSError as error:
                return result("failed", f"import failed: {error.strerror or error}", plan)
            stay = "files stay where they are" if plan.several else "file stays where it is"
            return result("imported", f"imported; the {stay}", plan)
        if len(plan.destinations) > 1:
            try:
                entry, left_behind = self._publish_unit(plan)
            except (_Refused, LookupError, ValueError) as error:
                return result("failed", str(error), plan)
            except OSError as error:
                return result("failed", f"import failed: {error.strerror or error}", plan)
            if entry.phase not in ("done", "retiring"):
                return result("failed", waiting(entry), plan)
            return result("imported", "; ".join(("imported", *left_behind)), plan)
        try:
            created = make_folders(plan.destination.parent)
            staged: Path | None = None
            try:
                try:
                    source_identity = _regular_identity(plan.source)
                    staged = _stage(plan.source, plan.destination)
                    if _regular_identity(plan.source) != source_identity:
                        raise _Refused("source changed while the file was staged; retry")
                    staged_identity = _regular_identity(staged)
                    stage_path = staged
                    self._writes.run(
                        lambda: self._publish_and_record(
                            root,
                            request,
                            plan,
                            stage_path,
                            source_identity,
                            staged_identity,
                        )
                    )
                finally:
                    if staged is not None:
                        staged.unlink(missing_ok=True)
            except BaseException:
                _remove_empty(created)
                raise
        except _Refused as refusal:
            return result("failed", str(refusal), plan)
        except OSError as error:
            return result("failed", f"import failed: {error.strerror or error}", plan)
        # Under the host write, so a deletion or organize of the video cannot
        # run between the check that it is still the one published and the
        # subtitles placed beside it.
        notes = self._writes.run(
            lambda: (
                self._import_subtitles(root, plan, modules.get(plan.target.owner))
                if video and _still_published(plan.destination, staged_identity)
                else []
            )
        )
        return result("imported", "; ".join(("imported", *notes)), plan)

    def _publish_unit(self, plan: _Plan) -> tuple[JournalEntry, tuple[str, ...]]:
        """Publish several files through the journal; the entry, and what was left."""

        identities = [_regular_identity(part.source) for part in plan.unit.parts]
        # An identical copy already at a name is published as itself, which the
        # journal treats as in place: nothing is written over it.
        adopted = [
            os.path.lexists(destination) and not _same_file(part.source, destination)
            for part, destination in zip(plan.unit.parts, plan.destinations, strict=True)
        ]
        parts = tuple(
            PlannedPart(destination if copy else part.source, destination, part.role, part.position)
            for part, destination, copy in zip(
                plan.unit.parts, plan.destinations, adopted, strict=True
            )
        )

        def check(entry: JournalEntry) -> None:
            # The only thing between a person's import and the files the items
            # already have, which the publication would remove as replaced.
            for old in entry.superseded:
                if os.path.lexists(old.path):
                    raise _Refused(
                        f"this title already has a file at {old.path}; "
                        "remove it before importing another"
                    )
            if [_regular_identity(part.source) for part in plan.unit.parts] != identities:
                raise _Refused("a source changed while the files were staged; retry")
            for part, destination, copy in zip(
                plan.unit.parts, plan.destinations, adopted, strict=True
            ):
                if copy and not _same_content(part.source, destination):
                    raise _Refused(f"the file at {destination} changed; retry")
            module = self._every_owner()[plan.target.owner]
            current = self._unit_destinations(
                classifier_for(module), plan.target, plan.items, plan.unit, held=False
            )
            if current != plan.destinations:
                raise _Refused("the import target changed while the files were staged; retry")

        publication = self._imports.units.publish_manual(
            UnitPlan(
                plan.target,
                tuple(item.key for item in plan.items),
                self._imports.publication_root(plan.target, parts),
                parts,
            ),
            ManualInventory(plan.quality, plan.revision, plan.release_title),
            check,
        )
        return publication.entry, publication.notes

    def _import_subtitles(
        self, root: Path, plan: _Plan, module: ImportableModule | None
    ) -> list[str]:
        """Place the subtitle files upstream's rules match to the imported video.

        ADR-0069 Decision 2: the candidates are the files in the video's
        folder, and below it unless that folder is the one scanned; nothing
        already at a subtitle's name is replaced, as nothing at a reviewed
        import's destination is. Returns a note per file not placed.
        """

        configuration = self._extra_files() if self._extra_files is not None else None
        if configuration is None or not configuration.import_files:
            return []
        try:
            return self._place_subtitles(root, plan, module, configuration.suffixes)
        except (LookupError, OSError, ValueError) as error:
            # The video is imported; its subtitles are a note.
            logger.warning("subtitle files of %s were not imported: %s", plan.source, error)
            return [f"subtitle files were not imported: {error}"]

    def _place_subtitles(
        self, root: Path, plan: _Plan, module: ImportableModule | None, wanted: frozenset[str]
    ) -> list[str]:
        folder = plan.source.parent
        files = _regular_files(folder, recursive=folder != root)
        candidates = [path for path in files if path.suffix.lower() in wanted]
        if not candidates:
            return []
        videos = [path for path in files if path.suffix.lower() in VIDEO_SUFFIXES]
        only_video = len(videos) <= 2 and len(non_sample_videos(files)) == 1
        keys = {item.key for item in plan.items}

        def names_same_items(candidate: Path) -> bool:
            if module is None:
                return False
            claims = ClaimCoordinator((module,)).resolve_path(candidate.name, scope=(plan.target,))
            if not claims:
                return False
            narrowest = min(len(claim.items) for claim in claims)
            selected = module.select(
                plan.target,
                frozenset(claim for claim in claims if len(claim.items) == narrowest),
            )
            return bool(selected) and {item.key for item in selected[0].items} == keys

        def place(source: Path, destination: Path) -> None:
            if os.path.lexists(destination):
                if is_regular_file(destination) and filecmp.cmp(source, destination, shallow=False):
                    return  # placed by an earlier attempt
                raise ValueError(f"a file already exists at {destination}")
            staged = _stage(source, destination)
            try:
                _publish(staged, destination)
            except _Refused as refusal:
                raise ValueError(str(refusal)) from None
            finally:
                staged.unlink(missing_ok=True)

        matched = matching_subtitles(
            plan.source, candidates, names_same_items=names_same_items, only_video=only_video
        )
        _placed, notes = place_subtitles(plan.destination, matched, place)
        return notes

    def _publish_and_record(
        self,
        root: Path,
        request: ImportRequest,
        frozen: _Plan,
        staged: Path,
        source_identity: tuple[int, int, int, int],
        staged_identity: tuple[int, int, int, int],
    ) -> None:
        modules = self._every_owner()
        current = self._plan(
            root,
            request,
            modules,
            frozen.unit,
            media=frozen.media,
            facts=frozen.facts,
            read_media=False,
        )
        if current.destination != frozen.destination or current.source != frozen.source:
            raise _Refused("the import target changed while the file was staged; retry")
        if _regular_identity(current.source) != source_identity:
            raise _Refused("source changed while the file was staged; retry")
        if _regular_identity(staged) != staged_identity:
            raise _Refused("staged file changed before publication; retry")
        if not os.path.lexists(current.destination):
            _publish(staged, current.destination)
        elif not _same_content(staged, current.destination):
            raise _Refused(
                "destination appeared while the file was staged; refusing to overwrite it"
            )
        self._record(current, modules.get(current.target.owner), request.path)

    def _record(self, plan: _Plan, module: ImportableModule | None, relative: str) -> None:
        # Re-read under the host write: a completed-download import may have
        # recorded one of these items since the plan was made.
        _refuse_taken(
            module,
            plan.target,
            (self._files.get(plan.target, item.key) for item in plan.items),
            {str(plan.destination)},
            plan.source,
        )
        size = plan.destination.stat().st_size
        for item in plan.items:
            self._files.record(
                ItemFile(
                    None,
                    plan.target,
                    item.key,
                    str(plan.destination),
                    plan.quality,
                    plan.revision,
                    size,
                    0,
                    PurePosixPath(relative).name,
                    None,
                    datetime.now(UTC),
                )
            )


def _present(item_file: ItemFile) -> str | None:
    """The first of the item's files still on disk: any one of several keeps the
    item taken, since recording another file would orphan it (ADR-0091)."""

    return next(filter(os.path.lexists, item_file.all_paths), None)


def _taken(label: str, existing: ItemFile, held: str, source: Path) -> str:
    """Why an item that has a file, ``held`` among them, does not take ``source``."""

    paths = existing.all_paths
    if len(paths) > 1 and any(_same_file(source, Path(path)) for path in paths):
        # Naming a file to remove would invite deleting a part of the item.
        return f"{label} already has this file as one of several"
    return f"{label} already has a file at {held}; remove it before importing another"


def _refuse_taken(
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
            label = (
                "this item" if module is None else _item_label(module, target, existing.item_key)
            )
            raise _Refused(_taken(label, existing, held, source))


def _live_warning(plan: _Plan, live: Sequence[AcquisitionRecord]) -> str:
    """Say that a download for these items is still in progress, if one is.

    Importing now is allowed, but such a download is compared with this file
    when it completes and replaces it only if it is an upgrade (the
    completed-download import's upstream rule), so a person choosing between
    the two should know it is coming.
    """

    wanted = {item.key for item in plan.items}
    if not any(
        record.target == plan.target and wanted.intersection(record.item_keys) for record in live
    ):
        return ""
    return (
        "a download for these items is still in progress; "
        "when it completes it replaces this file only if it is an upgrade"
    )


def _kinds(modules: Mapping[str, ImportableModule]) -> tuple[_Kind, ...]:
    """The modules by the files they take."""

    kinds: dict[frozenset[str], _Kind] = {}
    for owner, module in modules.items():
        classifier = classifier_for(module)
        kind = kinds.setdefault(classifier.content_suffixes, _Kind(classifier, {}))
        kind.modules[owner] = module
    return tuple(kinds.values())


def _suffixes_of(entries: Sequence[os.DirEntry[str]]) -> frozenset[str]:
    """The suffixes of the regular files among ``entries``."""

    found: set[str] = set()
    for entry in entries:
        try:
            if entry.is_file(follow_symlinks=False):
                found.add(Path(entry.name).suffix.lower())
        except OSError:
            continue
    return frozenset(found)


def _folder_suffixes(folder: Path) -> frozenset[str]:
    try:
        with os.scandir(folder) as entries:
            return _suffixes_of(list(entries))
    except OSError:
        return frozenset()


def _resolved(unit: ImportUnit | _Refused) -> ImportUnit:
    if isinstance(unit, _Refused):
        raise unit
    return unit


def _refuse_overlaps(
    root: Path, requests: Sequence[ImportRequest], units: Sequence[ImportUnit | _Refused]
) -> None:
    """Refuse a request list that names one file twice, however it spells it."""

    taken: dict[str, list[str]] = {}
    for request, unit in zip(requests, units, strict=True):
        # A person's list is also checked as written: grouping merges none.
        named = list(request.paths) or (
            [part.source.relative_to(root).as_posix() for part in unit.parts]
            if isinstance(unit, ImportUnit)
            else [request.path]
        )
        for one in named:
            path = PurePosixPath(one).as_posix()
            # Equal but for case or Unicode form is one file only where the
            # mount says so.
            alike = taken.setdefault(path_key(path), [])
            if any(path == other or _same_file(root / path, root / other) for other in alike):
                raise ValueError("a file may be imported only once per request")
            alike.append(path)


def _folder_view(root: Path, relative: str) -> str:
    """The path of ``relative``'s folder, under a file name that says nothing."""

    path = PurePosixPath(relative)
    return (PurePosixPath(root.name) / path.parent / f"1{path.suffix}").as_posix()


def _views(root: Path, relative: str) -> tuple[str, ...]:
    """The file's own name first, then the path with its folders as evidence.

    A file inside a season-pack folder states its own episode; reading the
    folder first would let the pack's name claim the whole season for every
    file in it. Folders are consulted only when the name alone claims nothing
    (ADR-0047 Decision 3).
    """

    return (PurePosixPath(relative).name, f"{root.name}/{relative}")


def _folder_claims(
    coordinator: ClaimCoordinator,
    modules: dict[str, ImportableModule],
    root: Path,
    relative: str,
) -> frozenset[MediaClaim]:
    """Use the first library title named by an ancestor as path scope.

    The upstream manual-import workflow walks folders and resolves a series
    from each folder name before parsing the files below it. Keep that fallback
    behind the file/path readings above: an explicit file title still wins,
    while a file such as ``Show/Season 01/02.mkv`` can inherit both its series
    and season. Every target proposed by one folder remains in scope so
    duplicate titles stay ambiguous and require review.
    """

    path = PurePosixPath(relative)
    folders = (root.name, *path.parts[:-1])
    for index, folder in enumerate(folders):
        neutral_by_domain: dict[str, tuple[ReleaseReading, ...]] = {}
        for module in modules.values():
            domain = module.reader.domain
            if domain not in neutral_by_domain:
                reader = module.reader
                neutral_by_domain[domain] = (
                    reader.parse_folder_candidates(folder)
                    if isinstance(reader, FolderReader)
                    else reader.parse_candidates(folder)
                )
        scope = tuple(
            target
            for module in modules.values()
            for target in module.possible_targets(folder, neutral_by_domain[module.reader.domain])
        )
        if not scope:
            continue
        scoped_path = PurePosixPath(*path.parts[max(0, index - 1) :]).as_posix()
        claims = coordinator.resolve_path(scoped_path, scope=scope)
        scoped_targets = set(scope)
        claimed_targets = {claim.target for claim in claims}
        if len(claimed_targets) == 1:
            (claimed_target,) = claimed_targets
            claimed_domain = modules[claimed_target.owner].reader.domain
            same_domain_scoped = {
                target
                for target in scoped_targets
                if modules[target.owner].reader.domain == claimed_domain
            }
            if len(same_domain_scoped) > 1:
                # The folder title itself is ambiguous. Do not guess the one target
                # whose catalogue happens to fit this file's numbering.
                return frozenset()
        # A path parser can read both the individual file and its enclosing
        # season folder. Manual import is deciding what this file contains, so
        # retain the narrowest valid reading per target before its module ranks
        # any otherwise-equal numbering interpretations.
        widths = {
            target: min(len(claim.items) for claim in claims if claim.target == target)
            for target in {claim.target for claim in claims}
        }
        return frozenset(claim for claim in claims if len(claim.items) == widths[claim.target])
    return frozenset()


def _still_published(path: Path, identity: tuple[int, int, int, int]) -> bool:
    """Whether ``path`` is still the file whose identity was taken."""

    try:
        status = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(status.st_mode) and (status.st_dev, status.st_ino) == identity[:2]


def _regular_files(folder: Path, *, recursive: bool) -> list[Path]:
    """The regular files in ``folder`` (and below it), links never followed."""

    found: list[Path] = []
    pending = [(folder, 0)]
    while pending and len(found) < MAX_FILES:
        directory, depth = pending.pop()
        try:
            with os.scandir(directory) as entries:
                listed = sorted(entries, key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in listed:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if recursive and depth + 1 <= MAX_DEPTH:
                        pending.append((Path(entry.path), depth + 1))
                    continue
                if entry.is_file(follow_symlinks=False):
                    found.append(Path(entry.path))
            except OSError:
                continue
    return found[:MAX_FILES]


def _remove_empty(created: list[Path]) -> None:
    """Best-effort removal of folders a failed import created, deepest first."""

    for path in created:
        try:
            path.rmdir()
        except OSError:
            return


def _same_folder(one: Path, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def _same_file(source: Path, destination: Path) -> bool:
    try:
        return not os.path.islink(destination) and os.path.samefile(source, destination)
    except OSError:
        return False


def _same_content(source: Path, destination: Path) -> bool:
    """Whether the destination already is this file, or holds exactly its bytes."""

    try:
        if os.path.islink(destination) or not destination.is_file():
            return False
        if os.path.samefile(source, destination):
            return True
        return filecmp.cmp(source, destination, shallow=False)
    except OSError:
        return False


def _item_label(module: ImportableModule, target: LibraryTarget, key: str) -> str:
    """An item as a refusal names it: its module's label, never its key."""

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


def _candidate(presentation: TargetPresentation, keys: tuple[str, ...]) -> MatchCandidate:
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
