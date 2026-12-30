"""Pure rules, layout resolution, upgrade checks, and subtitle helpers for import placement."""

from __future__ import annotations

import errno
import logging
import os
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Protocol

from solarr.acquisition.contract import AcquirableModule
from solarr.files.records import VIDEO_SUFFIXES, ItemFile
from solarr.files.subtitle_files import (
    ExtraFileConfiguration,
    is_regular_file,
    matching_subtitles,
    place_subtitles,
)
from solarr.imports.proof import Proven, Stamp, judged_again, no_strict_improvement
from solarr.imports.unit import UnitPlan
from solarr.managed_paths import STAGED_SUFFIX
from solarr.media import (
    ClaimCoordinator,
    FileFacts,
    ImportLayout,
    ImportScopedModule,
    ImportUnit,
    ImportVerifyingModule,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MediaTypeModule,
    PresentableModule,
    ReleaseReading,
    classifier_for,
)
from solarr.media.acquisition_content import transfer_root
from solarr.media.info import MediaFacts
from solarr.policy.decision import DecisionPolicy, revision_key
from solarr.queue import AcquisitionRecord, ImportFailure
from solarr.storage.files import ItemFileStore
from solarr_parser import Revision
from solarr_plugin_api import MetadataResult, Release

logger = logging.getLogger("solarr.acquisition")

#: Errors no later attempt at the same import can get past: the destination or
#: the file itself is wrong, not the disk, a mount or a permission.
NEVER_PLACED = frozenset(
    (errno.ENAMETOOLONG, errno.ENOTDIR, errno.EISDIR, errno.ELOOP, errno.EINVAL)
)


class SourceReader(Protocol):
    """What ffprobe says of a file, within ``timeout`` seconds when one is given."""

    def __call__(self, path: Path, /, *, timeout: float | None = None) -> MediaFacts | None: ...


def no_reading(path: Path, *, timeout: float | None = None) -> MediaFacts | None:
    del path, timeout
    return None


def stamp(path: Path) -> Stamp:
    status = path.stat()
    return status.st_size, status.st_mtime_ns, status.st_ctime_ns


@dataclass(frozen=True, slots=True)
class Placed:
    """One file an import placed, and the items it became the file of."""

    destination: Path
    source: Path
    item_keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ImportOutcome:
    """What one placed file announces once the import is persisted."""

    item_keys: tuple[str, ...]
    source_path: str
    is_upgrade: bool


@dataclass(frozen=True, slots=True)
class SourceReadings:
    """What ffprobe read of a transfer's videos, before the host write."""

    media: Mapping[Path, MediaFacts] = field(default_factory=dict[Path, MediaFacts])
    #: Those that must not be imported, with the reason.
    refused: Mapping[Path, str] = field(default_factory=dict[Path, str])
    #: One refused that may still be being written.
    settling: ImportFailure | None = None
    #: Parts of a unit of several files that no reading was had of in time.
    unread: frozenset[Path] = frozenset()
    #: Each file's size and times, taken before it was read.
    stamps: Mapping[Path, Stamp] = field(default_factory=dict[Path, Stamp])


class SettledElsewhere(Exception):
    """The acquisition stopped being this grabbed transfer before the host write."""

    def __init__(self, record: AcquisitionRecord) -> None:
        super().__init__(record.id)
        self.record = record


class NeedsJournal(Exception):
    """A unit to publish through the journal, outside the host write."""

    def __init__(self, plan: UnitPlan) -> None:
        super().__init__(f"journaled import of {len(plan.parts)} file(s)")
        self.plan = plan


class NeedsCopy(Exception):
    """Cross-filesystem placement must stage its copy outside ``WriteCoordinator``."""

    def __init__(self, pairs: tuple[tuple[Path, Path], ...]) -> None:
        super().__init__(f"copy required for {len(pairs)} file(s)")
        self.pairs = pairs


def os_reason(error: Exception) -> str:
    """An error's text, the same for every attempt: a staged name differs in each."""

    return STAGED_SUFFIX.sub("", str(error))


def failure_text(failures: Sequence[ImportFailure]) -> str:
    return "; ".join(f"{failure.file}: {failure.reason}" for failure in failures)


def same_entry(old: Path, placed: Path) -> bool:
    """Whether two recorded names are one directory entry's file."""

    try:
        first = os.lstat(old)
        second = os.lstat(placed)
    except OSError:
        return False
    return (first.st_dev, first.st_ino) == (second.st_dev, second.st_ino)


def unit_path(layout: ImportLayout) -> tuple[PurePosixPath, int]:
    """A one-file unit's name, and how many of its segments are the title's folder."""

    (relative,) = layout.relative_files
    return layout.target_folder / relative, len(layout.target_folder.parts)


def stored_layout(stored: PurePosixPath, folder_depth: int) -> ImportLayout:
    """The name a release was grabbed with, split after its title folder."""

    return ImportLayout(
        PurePosixPath(*stored.parts[:folder_depth]), (PurePosixPath(*stored.parts[folder_depth:]),)
    )


def grabbed_reading(
    coordinator: ClaimCoordinator, module: MediaTypeModule, record: AcquisitionRecord
) -> ReleaseReading | None:
    """How the grabbed release's name reads as its target, if it names it."""

    if record.release is None:
        return None
    claims = coordinator.resolve(record.release.title, scope=(record.target,))
    selected = module.select(record.target, claims)
    return selected[0].reading if selected else None


def file_items(
    coordinator: ClaimCoordinator,
    module: MediaTypeModule,
    target: LibraryTarget,
    root: Path | None,
    source: Path,
    grabbed: ReleaseReading | None,
) -> tuple[MediaClaim | None, bool]:
    """The claim one video of a transfer reads as, and whether it came from its folders."""

    views = [(source.name, False)]
    if (
        not module.reader.parse_path_candidates(source.name)
        and root is not None
        and source.is_relative_to(root)
    ):
        views.append((f"{root.name}/{source.relative_to(root).as_posix()}", True))
    for view, from_folder in views:
        claims = coordinator.resolve_path(view, scope=(target,), grabbed=grabbed)
        if not claims:
            continue
        narrowest = min(len(claim.items) for claim in claims)
        selected = module.select(
            target, frozenset(claim for claim in claims if len(claim.items) == narrowest)
        )
        if selected:
            return selected[0], from_folder
    return None, False


def import_refusal(
    module: MediaTypeModule,
    requested: Sequence[MediaItem],
    claim: MediaClaim | None,
    from_folder: bool,
    source: Path,
) -> str | None:
    """The module's refusal of one video, judged by its own name's reading."""

    if not isinstance(module, ImportScopedModule):
        return None
    own = None if from_folder else claim
    return module.import_refusal(frozenset(requested), own, source.parent.name)


def restates_grab(
    module: MediaTypeModule, claim: MediaClaim, grabbed: ReleaseReading | None
) -> bool:
    return (
        grabbed is not None
        and isinstance(module, ImportScopedModule)
        and module.restates_grab(claim, grabbed)
    )


def not_an_upgrade(
    policy: DecisionPolicy, incoming: ItemFile, present: ItemFile, *, several: bool = False
) -> str | None:
    """Why ``incoming`` must not replace ``present`` at import, if it must not."""

    current = policy.grade_present(present)
    if current is None:
        if several and policy.ranks_below_unlisted(incoming.quality, present.quality):
            return (
                f"not an upgrade for the existing file: existing quality "
                f"{policy.quality_name(present)}, new quality {policy.quality_name(incoming)}"
            )
        return None
    new = policy.grade_present(incoming)
    if new is None:
        return (
            f"not an upgrade for the existing file: quality {incoming.quality} is not "
            f"allowed by profile {policy.profile.name!r}; existing quality "
            f"{current.definition.name}"
        )
    if new.group_rank < current.group_rank:
        return (
            f"not an upgrade for the existing file: existing quality "
            f"{current.definition.name}, new quality {new.definition.name}"
        )
    if new.group_rank > current.group_rank:
        return None
    if revision_key(new.revision) < revision_key(current.revision):
        return "not a quality revision upgrade for the existing file"
    if new.format_score < current.format_score:
        return (
            f"not a custom format upgrade for the existing file: new score "
            f"{new.format_score} does not improve on existing {current.format_score}"
        )
    return None


def compute_import_refusals(
    record: AcquisitionRecord,
    *,
    files: ItemFileStore,
    policy_for: Callable[[LibraryTarget], DecisionPolicy],
    module_for: Callable[[str], AcquirableModule | None],
    revision_of: Callable[[AcquisitionRecord, DecisionPolicy | None], Revision],
    proven: Proven | None = None,
) -> dict[str, str]:
    """Each requested item the incoming file does not upgrade, with the reason."""

    release = record.release
    if record.quality is None or release is None:
        return {}
    policy = policy_for(record.target)
    revision = revision_of(record, policy)
    verified = isinstance(module_for(record.target.owner), ImportVerifyingModule)
    guessed = proven is not None and proven.guessed
    regraded = verified and judged_again(record, guessed, policy)
    if regraded and policy.profile.rank(record.quality) is None:
        reason = (
            f"the files are {policy.name_of(record.quality)}, which profile "
            f"{policy.profile.name!r} does not allow"
        )
        return dict.fromkeys(record.item_keys, reason)
    refused: dict[str, str] = {}
    for key in record.item_keys:
        present = files.get(record.target, key)
        if present is None:
            continue
        incoming = replace(
            present,
            id=None,
            quality=record.quality,
            revision=revision,
            size=release.size,
            format_score=record.format_score,
            release_title=release.title,
            acquisition_id=record.id,
            parts=(),
        )
        if regraded and not present.incomplete:
            reason = no_strict_improvement(policy, incoming, present)
        else:
            several = len(record.item_keys) > 1
            reason = not_an_upgrade(policy, incoming, present, several=several)
        if reason is not None:
            refused[key] = reason
    return refused


def build_file_facts(
    policy_for: Callable[[LibraryTarget], DecisionPolicy],
    target: LibraryTarget,
    quality: str | None,
    release: Release | None,
    size: int | None = None,
    media: MediaFacts | None = None,
) -> FileFacts | None:
    """The facts a file name may state about this release (ADR-0050 Decision 9)."""

    if quality is None or release is None:
        return None
    policy = policy_for(target)
    reading = policy.reader.parse_title(release.title)
    revision = reading.revision if reading is not None else Revision()
    facts = policy.naming_facts(
        quality, revision, release.title, release.size if size is None else size
    )
    return None if facts is None else replace(facts, media=media)


def build_stored_file_facts(
    policy_for: Callable[[LibraryTarget], DecisionPolicy],
    stored_media: Callable[[str], MediaFacts | None],
    item_file: ItemFile,
) -> FileFacts | None:
    """The facts a recorded file's name may state (organize, ADR-0050 Decision 9)."""

    facts = policy_for(item_file.target).naming_facts(
        item_file.quality, item_file.revision, item_file.release_title, item_file.size
    )
    if facts is None:
        return None
    return replace(
        facts,
        release_title=facts.release_title or Path(item_file.path).name,
        media=stored_media(item_file.path),
    )


def resolve_destination(
    path_for: Callable[[LibraryTarget], str | None],
    library_root: Path | None,
    target: LibraryTarget,
    layout: PurePosixPath,
    suffix: str,
    folder_depth: int = 1,
) -> Path:
    """Where one import's file belongs, under the target's own folder."""

    if layout.is_absolute() or ".." in layout.parts or not 0 < folder_depth < len(layout.parts):
        raise ValueError(f"layout {str(layout)!r} does not name a file inside the title's folder")
    *above, name = layout.parts
    name += suffix
    recorded = path_for(target)
    if recorded is not None:
        return Path(recorded).joinpath(*above[folder_depth:], name)
    if library_root is None:
        raise ValueError("library root is not configured")
    return library_root.joinpath(*above, name)


def current_layout(
    module_for: Callable[[str], AcquirableModule | None],
    policy_for: Callable[[LibraryTarget], DecisionPolicy],
    record: AcquisitionRecord,
    stored: PurePosixPath,
    unit: ImportUnit,
    media: MediaFacts | None = None,
) -> ImportLayout:
    """The destination by the naming in force now, not when the release was chosen."""

    module = module_for(record.target.owner)
    if module is None:
        return stored_layout(stored, record.folder_depth)
    try:
        expanded = {item.key: item for item in module.expand(record.target)}
        return classifier_for(module).unit_layout(
            tuple(expanded[key] for key in record.item_keys),
            unit,
            build_file_facts(
                policy_for, record.target, record.quality, record.release, media=media
            ),
        )
    except (LookupError, ValueError):
        return stored_layout(stored, record.folder_depth)


def already_placed_intact(
    files: ItemFileStore,
    record: AcquisitionRecord,
    source: Path,
    destination: Path,
    item_keys: tuple[str, ...],
) -> bool:
    """Whether ``destination`` already holds this acquisition's regular file intact."""

    try:
        src = os.lstat(source)
        dst = os.lstat(destination)
    except OSError:
        return False
    if not (stat.S_ISREG(src.st_mode) and stat.S_ISREG(dst.st_mode)):
        return False
    if (src.st_dev, src.st_ino) == (dst.st_dev, dst.st_ino):
        return True
    if dst.st_size != src.st_size:
        return False
    existing = [files.get(record.target, key) for key in item_keys]
    return all(
        item_file is not None
        and item_file.acquisition_id == record.id
        and item_file.path == str(destination)
        for item_file in existing
    )


def remove_superseded(
    files: ItemFileStore,
    remove_file: Callable[[LibraryTarget, str], object] | None,
    remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None,
    target: LibraryTarget,
    paths: set[str],
    placed: Sequence[Path],
) -> list[str]:
    """Remove files an import superseded at another path; report what was not removed."""

    problems: list[str] = []
    for path in sorted(paths):
        if (
            remove_file is None
            or files.targets_at(path)
            or any(same_entry(Path(path), entry) for entry in placed)
        ):
            continue
        try:
            remove_file(target, path)
        except (LookupError, OSError, ValueError) as error:
            logger.warning("superseded file %s was not removed: %s", path, error)
            problems.append(f"superseded file {path} was not removed: {error}")
            continue
        if remove_subtitles is not None:
            problems.extend(remove_subtitles(target, path))
    return problems


def replace_subtitles(
    *,
    extra_files: Callable[[], ExtraFileConfiguration] | None,
    remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None,
    module_for: Callable[[str], AcquirableModule | None],
    place_file: Callable[[Path, Path], None],
    record: AcquisitionRecord,
    placed: Sequence[Placed],
    replaced_in_place: Sequence[Path],
    files: Sequence[str],
    sources: Sequence[Path],
) -> list[str]:
    """Remove replaced releases' subtitles, then import this one's."""

    problems: list[str] = []
    if remove_subtitles is not None:
        for destination in replaced_in_place:
            problems.extend(remove_subtitles(record.target, str(destination)))
    try:
        problems.extend(
            _import_subtitles(
                extra_files=extra_files,
                module_for=module_for,
                place_file=place_file,
                record=record,
                placed=placed,
                files=files,
                sources=sources,
            )
        )
    except (LookupError, OSError, ValueError) as error:
        logger.warning("subtitle files of %s were not imported: %s", record.release, error)
        problems.append(f"subtitle files were not imported: {error}")
    return problems


def _import_subtitles(
    *,
    extra_files: Callable[[], ExtraFileConfiguration] | None,
    module_for: Callable[[str], AcquirableModule | None],
    place_file: Callable[[Path, Path], None],
    record: AcquisitionRecord,
    placed: Sequence[Placed],
    files: Sequence[str],
    sources: Sequence[Path],
) -> list[str]:
    problems: list[str] = []
    configuration = extra_files() if extra_files is not None else None
    if configuration is None or not configuration.import_files:
        return problems
    wanted = configuration.suffixes
    paths = [Path(name) for name in files]
    subtitles = [path for path in paths if path.suffix.lower() in wanted]
    if not subtitles:
        return problems
    videos = [path for path in paths if path.suffix.lower() in VIDEO_SUFFIXES]
    module = module_for(record.target.owner)
    coordinator = ClaimCoordinator((module,)) if module is not None else None
    grabbed = (
        None
        if coordinator is None or module is None
        else grabbed_reading(coordinator, module, record)
    )
    root = transfer_root(paths)
    for entry in placed:
        folder = entry.source.parent
        candidates = [
            path for path in subtitles if path.is_relative_to(folder) and is_regular_file(path)
        ]
        if not candidates:
            continue
        only_video = (
            sum(video.is_relative_to(folder) for video in videos) <= 2
            and sum(source.is_relative_to(folder) for source in sources) == 1
        )

        def names_same_items(candidate: Path, entry: Placed = entry) -> bool:
            if coordinator is None or module is None:
                return False
            claim, _from_folder = file_items(
                coordinator, module, record.target, root, candidate, grabbed
            )
            return claim is not None and {item.key for item in claim.items} == set(entry.item_keys)

        matched = matching_subtitles(
            entry.source, candidates, names_same_items=names_same_items, only_video=only_video
        )
        _placed, notes = place_subtitles(entry.destination, matched, place_file)
        problems.extend(notes)
    return problems


def title_of(
    module_for: Callable[[str], AcquirableModule | None],
    metadata_for: Callable[[LibraryTarget], MetadataResult | None] | None,
    target: LibraryTarget,
    unknown: str,
) -> str:
    """Human-readable title for ``target``, falling back to ``unknown``."""

    module = module_for(target.owner)
    if isinstance(module, PresentableModule):
        try:
            return module.presentation(target).title
        except LookupError:
            return unknown
    metadata = None if metadata_for is None else metadata_for(target)
    return unknown if metadata is None else metadata.title


def refuse_foreign_destinations(
    *,
    files: ItemFileStore,
    module_for: Callable[[str], AcquirableModule | None],
    metadata_for: Callable[[LibraryTarget], MetadataResult | None] | None,
    target: LibraryTarget,
    destinations: Sequence[Path],
    item_keys: tuple[str, ...] | None = None,
    first: Callable[[Path], None] | None = None,
) -> None:
    """Refuse destinations already held by another target or sibling items."""

    holders = files.holders_at_each(tuple(map(str, destinations)))
    for destination in destinations:
        if first is not None:
            first(destination)
        held = holders.get(str(destination), ())
        foreign = tuple(dict.fromkeys(other for other, _key in held if other != target))
        if foreign:
            named = ", ".join(
                title_of(module_for, metadata_for, other, "another title") for other in foreign
            )
            raise ValueError(
                f"destination {destination} is already the recorded file of {named}; "
                "refusing to replace it"
            )
        if item_keys is not None:
            clashing = {key for _target, key in held}.difference(item_keys)
            if clashing:
                items = "another item" if len(clashing) == 1 else f"{len(clashing)} other items"
                title = title_of(module_for, metadata_for, target, "this title")
                raise ValueError(
                    f"destination {destination} is already the recorded file of "
                    f"{items} of {title}; refusing to replace it"
                )
