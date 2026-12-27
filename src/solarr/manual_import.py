"""Review and import files that already exist on the host (ADR-0047).

Transport-independent and media-kind-blind: a file's reading comes from the
claim coordinator and each target's own ``select``, its destination from the
owning module's ``import_layout`` through the acquisition's destination rules,
and its labels from the module's presentation. Nothing here names a kind.

The host never changes a source file and never replaces anything already at a
destination. Every decision is made from the filesystem and the item file
records, which is what makes a repeated request complete an interrupted one
instead of duplicating it.
"""

from __future__ import annotations

import filecmp
import logging
import os
import re
import shutil
import stat
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from threading import Lock
from typing import Literal, Protocol
from uuid import uuid4

from solarr.acquisition import AcquisitionService
from solarr.acquisition_content import non_sample_videos
from solarr.acquisition_contract import AcquirableModule
from solarr.acquisition_import import ImportPlacement
from solarr.decision import DecisionPolicy
from solarr.files import VIDEO_SUFFIXES, ItemFile
from solarr.formats import ReleaseContext
from solarr.host import WriteCoordinator
from solarr.library_folders import make_folders
from solarr.media import (
    ClaimCoordinator,
    ItemGroup,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    PresentableModule,
    ReleaseReading,
    TargetPresentation,
    item_summary,
    states_media,
)
from solarr.media_info import MediaFacts, UnreadableVideo
from solarr.queue import AcquisitionRecord
from solarr.subtitle_files import (
    ExtraFileConfiguration,
    is_regular_file,
    matching_subtitles,
    place_subtitles,
)
from solarr.transaction import commit_pending
from solarr.upgrades import ItemFileService
from solarr_parser import ParsedRelease, Revision, parse_candidates, parse_path_candidates

__all__ = [
    "ImportRequest",
    "ImportResult",
    "ImportableModule",
    "InvalidImportFolder",
    "ManualImportService",
    "MatchCandidate",
    "ScanResult",
    "ScannedFile",
    "SelectionPreview",
    "TitleReading",
]

logger = logging.getLogger(__name__)

MAX_DEPTH = 8
MAX_FILES = 2_000
UNKNOWN_QUALITY = "unknown"

#: A title folder as either application names one: the title, then its year.
_FOLDER_TITLE = re.compile(r"(?P<title>.+?)(?:[ ._]\((?P<year>\d{4})\))?")
#: A folder that divides a title, whose own name is never one.
_PART_FOLDER = re.compile(
    r"(?:season|series|staffel|saison|temporada|s)?[ ._-]*\d+|specials?|extras?", re.IGNORECASE
)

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
class TitleReading:
    """The title a file's name or folder states, whether or not it is in the library."""

    title: str
    year: int | None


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


@dataclass(frozen=True, slots=True)
class ScannedFile:
    path: str
    size: int
    match: MatchState
    candidates: tuple[MatchCandidate, ...]
    #: The matched candidate's preview, or ``None`` when a person must choose.
    proposal: SelectionPreview | None
    #: What an unmatched file says it is, for adding the title it belongs to.
    reading: TitleReading | None = None


@dataclass(frozen=True, slots=True)
class ScanResult:
    folder: str
    files: tuple[ScannedFile, ...]
    truncated: bool


@dataclass(frozen=True, slots=True)
class ImportRequest:
    """One reviewed file: a path relative to the scanned folder and its items."""

    path: str
    target: LibraryTarget
    item_keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ImportResult:
    path: str
    target: LibraryTarget
    item_keys: tuple[str, ...]
    status: ResultStatus
    destination: str | None
    message: str


@dataclass(frozen=True, slots=True)
class _Plan:
    """A validated selection, ready to be placed and recorded."""

    source: Path
    destination: Path
    target: LibraryTarget
    items: tuple[MediaItem, ...]
    quality: str
    revision: Revision
    already_imported: bool
    #: A scan saw a file at the destination and did not read it to compare.
    unverified_destination: bool = False
    #: What the file's name was rendered from, kept for the check under the write.
    media: MediaFacts | None = None


class _Refused(Exception):
    """A per-file refusal whose message is the reason a reader sees."""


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


def _source(folder: Path, relative: str) -> Path:
    """The regular video file ``relative`` names below ``folder``, links refused."""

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
    if current.suffix.lower() not in VIDEO_SUFFIXES:
        raise _Refused("source is not a video file")
    return current


def _stage(source: Path, destination: Path) -> Path:
    """Create one attempt-owned staging file beside the destination."""
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    staged = destination.with_name(f"{destination.name}.{uuid4().hex}.solarr-import")
    try:
        # Never follow a link: a source swapped since validation must not
        # import the link target.
        os.link(source, staged, follow_symlinks=False)
    except OSError:
        try:
            _copy_regular(source, staged)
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


def _copy_regular(source: Path, staged: Path) -> None:
    """Copy bytes and times from a regular file opened without following links."""

    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as reader:
        if not stat.S_ISREG(os.fstat(reader.fileno()).st_mode):
            raise _Refused("source is not a regular file")
        with open(staged, "xb") as writer:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
    shutil.copystat(source, staged, follow_symlinks=False)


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
        read_source: Callable[[Path], MediaFacts | None] = lambda _path: None,
    ) -> None:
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
        paths, truncated = self._walk(root)
        by_owner = self._by_owner()
        coordinator = ClaimCoordinator(tuple(by_owner.values()))
        live = self._acquisitions.live()
        scanned: list[ScannedFile] = []
        for path in paths:
            relative = path.relative_to(root).as_posix()
            candidates = self._candidates(coordinator, by_owner, root, relative)
            size = path.stat(follow_symlinks=False).st_size
            if len(candidates) != 1:
                match: MatchState = "ambiguous" if candidates else "unmatched"
                reading = None if candidates else _title_reading(root, relative)
                scanned.append(ScannedFile(relative, size, match, candidates, None, reading))
                continue
            chosen = next(iter(candidates))
            proposal = self._preview(
                root,
                ImportRequest(relative, chosen.target, chosen.item_keys),
                by_owner,
                live,
                compare=False,
            )
            scanned.append(ScannedFile(relative, size, "matched", candidates, proposal))
        return ScanResult(str(root), tuple(scanned), truncated)

    def _by_owner(self) -> dict[str, ImportableModule]:
        # Built once per operation: a module is a snapshot of its whole library.
        return {module.owner: module for module in self._modules()}

    @staticmethod
    def _walk(root: Path) -> tuple[list[Path], bool]:
        found: list[Path] = []
        truncated = False
        pending: list[tuple[Path, int]] = [(root, 0)]
        while pending:
            directory, depth = pending.pop()
            try:
                with os.scandir(directory) as entries:
                    listed = sorted(entries, key=lambda entry: entry.name)
            except OSError:
                # An unreadable subfolder costs its own files, not the scan.
                truncated = True
                continue
            subfolders: list[Path] = []
            for entry in listed:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if depth + 1 <= MAX_DEPTH:
                            subfolders.append(Path(entry.path))
                        else:
                            truncated = True
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                if Path(entry.name).suffix.lower() not in VIDEO_SUFFIXES:
                    continue
                try:
                    entry.name.encode("utf-8")
                except UnicodeEncodeError:
                    truncated = True
                    continue
                if len(found) == MAX_FILES:
                    return sorted(found), True
                found.append(Path(entry.path))
            pending.extend((folder, depth + 1) for folder in reversed(subfolders))
        return sorted(found), truncated

    @staticmethod
    def _candidates(
        coordinator: ClaimCoordinator,
        modules: dict[str, ImportableModule],
        root: Path,
        relative: str,
    ) -> tuple[MatchCandidate, ...]:
        views = _views(root, relative)
        active = _modules_for_path(modules, views)
        path_coordinator = (
            coordinator if len(active) == len(modules) else ClaimCoordinator(tuple(active.values()))
        )
        claims: frozenset[MediaClaim] = frozenset()
        for view in views:
            claims = path_coordinator.resolve_path(view)
            if claims:
                break
        if not claims:
            claims = _folder_claims(path_coordinator, active, root, relative)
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
        return tuple(self._preview(root, request, modules, live) for request in requests)

    def _preview(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        live: Sequence[AcquisitionRecord],
        *,
        compare: bool = True,
    ) -> SelectionPreview:
        try:
            plan = self._plan(root, request, modules, compare=compare)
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
        )

    def _plan(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        *,
        compare: bool = True,
        media: MediaFacts | None = None,
        read_media: bool = True,
    ) -> _Plan:
        """``read_media`` is off under the host write, which is handed the
        reading its plan was frozen with. A scan (``compare`` off) reads no
        file contents either (ADR-0047 Decision 2)."""

        source = _source(root, request.path)
        module = modules.get(request.target.owner)
        if module is None:
            raise _Refused(f"no media module owns targets of kind {request.target.owner!r}")
        items = self._items(module, request)
        reading = self._reading(module, root, request)
        quality = self._quality(request.target, reading, source)
        revision = reading.quality.revision if reading is not None else Revision()
        # The file is recorded with its own name as the release title, so it
        # is named from the same facts it will be graded on (ADR-0050 Decision 9).
        facts = self._policy_for(request.target).naming_facts(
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
            destination = self._imports.import_destination(
                request.target,
                module.import_layout(items, facts),
                source.suffix.lower(),
                item_keys=tuple(item.key for item in items),
            )
        except (LookupError, ValueError) as error:
            raise _Refused(str(error)) from None
        if not self._covered(destination):
            raise _Refused(f"destination {destination} is outside every root folder")

        recorded = [self._files.get(request.target, item.key) for item in items]
        occupied = os.path.lexists(destination)
        all_recorded = all(
            existing is not None and existing.path == str(destination) for existing in recorded
        )
        if compare:
            same = occupied and _same_content(source, destination)
        else:
            # A scan reads no file contents (ADR-0047 Decision 2): the records
            # and the inode stand in for the byte comparison an import makes.
            same = occupied and (
                _same_file(source, destination) or (all_recorded and destination.is_file())
            )
        deferred = occupied and not same and not compare
        already = same and all_recorded
        # A scan reads no contents, so a name stating media facts is not the
        # file's real name yet, and a recorded file elsewhere proves nothing.
        unread = (
            not compare
            and facts is not None
            and states_media(lambda file: module.import_layout(items, file), facts)
        )
        if not already:
            for existing in recorded:
                if (
                    existing is not None
                    and not unread
                    and not (same and existing.path == str(destination))
                    and os.path.lexists(existing.path)
                ):
                    raise _Refused(
                        f"{_item_label(module, request.target, existing.item_key)} already "
                        f"has a file at {existing.path}; remove it before importing another"
                    )
            if occupied and not same and not deferred:
                raise _Refused(
                    f"a different file already exists at {destination}; refusing to overwrite it"
                )
        return _Plan(
            source, destination, request.target, items, quality, revision, already, deferred, media
        )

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
    ) -> ParsedRelease | None:
        """The target's own reading of the path when it has one, else the neutral one."""

        coordinator = ClaimCoordinator((module,))
        views = _views(root, request.path)
        for view in views:
            selected = module.select(
                request.target, coordinator.resolve_path(view, scope=(request.target,))
            )
            if selected:
                return selected[0].interpretation
        for view in views:
            neutral = parse_path_candidates(view)
            if neutral:
                return neutral[0]
        return None

    def _quality(self, target: LibraryTarget, reading: ParsedRelease | None, source: Path) -> str:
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
        """Import each reviewed file independently and report every one."""

        root = _folder(folder)
        sources = [PurePosixPath(request.path).as_posix() for request in requests]
        if len(set(sources)) != len(sources):
            raise ValueError("a file may be imported only once per request")
        with self._serial:
            modules = self._by_owner()
            return tuple(self._import(root, request, modules) for request in requests)

    def _import(
        self, root: Path, request: ImportRequest, modules: dict[str, ImportableModule]
    ) -> ImportResult:
        def failed(message: str, destination: Path | None = None) -> ImportResult:
            return ImportResult(
                request.path,
                request.target,
                request.item_keys,
                "failed",
                None if destination is None else str(destination),
                message,
            )

        try:
            plan = self._plan(root, request, modules)
        except _Refused as refusal:
            return failed(str(refusal))
        if plan.already_imported:
            # A retry still brings the subtitles a first attempt did not.
            notes = self._writes.run(
                lambda: self._import_subtitles(root, plan, modules.get(plan.target.owner))
            )
            return ImportResult(
                request.path,
                request.target,
                request.item_keys,
                "already_imported",
                str(plan.destination),
                "; ".join(("already imported at this destination", *notes)),
            )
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
            return failed(str(refusal), plan.destination)
        except OSError as error:
            return failed(f"import failed: {error.strerror or error}", plan.destination)
        # Under the host write, so a deletion or organize of the video cannot
        # run between the check that it is still the one published and the
        # subtitles placed beside it.
        notes = self._writes.run(
            lambda: (
                self._import_subtitles(root, plan, modules.get(plan.target.owner))
                if _still_published(plan.destination, staged_identity)
                else []
            )
        )
        return ImportResult(
            request.path,
            request.target,
            request.item_keys,
            "imported",
            str(plan.destination),
            "; ".join(("imported", *notes)),
        )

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
        current = self._plan(root, request, self._by_owner(), media=frozen.media, read_media=False)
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
        self._record(current, request.path)

    def _record(self, plan: _Plan, relative: str) -> None:
        # Re-read under the host write: a completed-download import may have
        # recorded one of these items since the plan was made.
        for item in plan.items:
            existing = self._files.get(plan.target, item.key)
            if (
                existing is not None
                and existing.path != str(plan.destination)
                and os.path.lexists(existing.path)
            ):
                module = self._by_owner().get(plan.target.owner)
                label = (
                    "this item" if module is None else _item_label(module, plan.target, item.key)
                )
                raise _Refused(
                    f"{label} already has a file at {existing.path}; "
                    "remove it before importing another"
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


def _views(root: Path, relative: str) -> tuple[str, ...]:
    """The file's own name first, then the path with its folders as evidence.

    A file inside a season-pack folder states its own episode; reading the
    folder first would let the pack's name claim the whole season for every
    file in it. Folders are consulted only when the name alone claims nothing
    (ADR-0047 Decision 3).
    """

    return (PurePosixPath(relative).name, f"{root.name}/{relative}")


def _modules_for_path(
    modules: dict[str, ImportableModule], views: Sequence[str]
) -> dict[str, ImportableModule]:
    """Modules whose reader produces at least one reading for ``views``.

    Each reader domain is parsed once across ``views``. When no domain produces
    neutral readings (for instance a bare title filename that requires
    target-local context), every module remains eligible.
    """

    readable_domains: dict[str, bool] = {}
    for module in modules.values():
        domain = module.reader.domain
        if domain not in readable_domains:
            readable_domains[domain] = any(
                module.reader.parse_path_candidates(view) for view in views
            )
    if not any(readable_domains.values()):
        return modules
    return {
        owner: module for owner, module in modules.items() if readable_domains[module.reader.domain]
    }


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
                neutral_by_domain[domain] = module.reader.parse_candidates(folder)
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


def _title_reading(root: Path, relative: str) -> TitleReading | None:
    """The title an unmatched file states, its nearest folders standing in for a bare name."""

    path = PurePosixPath(relative)
    for name in (path.name, *reversed(path.parts[:-1]), root.name):
        for parsed in parse_path_candidates(name) if name == path.name else parse_candidates(name):
            if parsed.title_without_year:
                return TitleReading(parsed.title_without_year, parsed.year)
    # ``Dark (2017)/Season 01/02.mkv``: a plain title is no release name. With
    # neither a year nor seasons below it, a folder may as well be ``movies``.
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
