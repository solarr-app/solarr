"""Importing a finished transfer into the library (ADR-0021, ADR-0047).

Each video is read as the items it names, placed at the target's layout
by hardlink or copy, recorded, and announced; refusals fail and block the
release, while disk and permission failures leave it to retry.
"""

from __future__ import annotations

import builtins
import errno
import logging
import os
import shutil
import stat
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePosixPath
from time import monotonic, time
from typing import Protocol

from solarr.acquisition_content import (
    NothingToImport,
    TransferNotVisible,
    transfer_root,
    unseen_content,
    visible_videos,
)
from solarr.acquisition_contract import AcquirableModule, TransferLifecycle
from solarr.blocklist import BlocklistEntry, entry_for
from solarr.decision import DecisionPolicy, revision_key
from solarr.download_clients import DownloadClientService
from solarr.events import AcquisitionUpdated, EventBus, ImportCompleted
from solarr.files import VIDEO_SUFFIXES, ItemFile
from solarr.host import WriteCoordinator
from solarr.import_publication import PlannedPart, PublicationRefusedError
from solarr.library_folders import make_folders
from solarr.managed_paths import STAGED_SUFFIX, staged_name
from solarr.managed_paths import copy_regular as _copy_regular
from solarr.media import (
    ClaimCoordinator,
    ContentClassifier,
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
    UnitCompleteness,
    classifier_for,
    describe_items,
    presented_items,
)
from solarr.media_info import MediaFacts, UnreadableVideo
from solarr.plugins import ActivationError
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    ImportFailure,
    ImportUnfinishedError,
)
from solarr.storage import AcquisitionStore, ImportJournalStore, ItemFileStore, JournalEntry
from solarr.storage.import_journal import ImportJournalConflictError
from solarr.subtitle_files import (
    ExtraFileConfiguration,
    is_regular_file,
    matching_subtitles,
    place_subtitles,
)
from solarr.transaction import commit_pending
from solarr.unit_import import UnitImports, UnitPlan, refusal_message, refusal_note, waiting
from solarr_parser import Revision
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus, MetadataResult, Release

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.acquisition")

#: Seconds after which one import starts reading no further file with ffprobe.
#: A pack's videos share it, so a hung mount delays an import once, not per file.
SOURCE_READ_BUDGET = 300.0
#: Seconds since its last change before a file ffprobe finds no video in is
#: judged by that: one still being moved to its folder reads the same.
UNREADABLE_SETTLE = 5 * 60.0


def _grabbed_reading(
    coordinator: ClaimCoordinator, module: MediaTypeModule, record: AcquisitionRecord
) -> ReleaseReading | None:
    """How the grabbed release's name reads as its target, if it names it."""

    if record.release is None:
        return None
    claims = coordinator.resolve(record.release.title, scope=(record.target,))
    selected = module.select(record.target, claims)
    return selected[0].reading if selected else None


def _file_items(
    coordinator: ClaimCoordinator,
    module: MediaTypeModule,
    target: LibraryTarget,
    root: Path | None,
    source: Path,
    grabbed: ReleaseReading | None,
) -> tuple[MediaClaim | None, bool]:
    """The claim one video of a transfer reads as, by its module's reading of
    its path, and whether that reading came from its folders rather than its name.

    The file's own name first, then its path below the transfer's folder: a
    pack's folder names the whole season, so it is evidence only when the name
    alone says nothing — a name that reads as a release outside the target
    (another season, say) is not rescued by its folder — and the narrowest
    reading wins (ADR-0047 Decision 3). A name that states no title is read
    under the one ``grabbed`` states, so ``S01E01.mkv`` counts seasons as its
    release does.
    """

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


def _import_refusal(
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


def _restates_grab(
    module: MediaTypeModule, claim: MediaClaim, grabbed: ReleaseReading | None
) -> bool:
    return (
        grabbed is not None
        and isinstance(module, ImportScopedModule)
        and module.restates_grab(claim, grabbed)
    )


@dataclass(frozen=True, slots=True)
class _Placed:
    """One file an import placed, and the items it became the file of."""

    destination: Path
    source: Path
    item_keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _ImportOutcome:
    """What one placed file announces once the import is persisted."""

    item_keys: tuple[str, ...]
    source_path: str
    is_upgrade: bool


def _not_an_upgrade(
    policy: DecisionPolicy, incoming: ItemFile, present: ItemFile, *, several: bool = False
) -> str | None:
    """Why ``incoming`` must not replace ``present`` at import, if it must not.

    Upstream's import-time ``UpgradeSpecification`` (ADR-0040 Decision 8,
    read 2026-09-26): refused when its quality ranks below the
    present file's, or — at the same quality — when its revision is lower or
    its custom-format score is lower. A file equal on every term is accepted,
    as upstream accepts it. Unlike the search-time gate there is no cutoff or
    upgrade-allowed check here: the release was already chosen, and this only
    stops a worse file from replacing a better one that arrived meanwhile. A
    present file the profile no longer grades is no bar (ADR-0022 Decision 5);
    an incoming file the profile does not grade is refused over one it does.

    ``several`` is a release for several items, which may have been chosen for
    the others alone (ADR-0085): a present file the profile does not list is
    then kept when it is of a better quality.
    """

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


#: A file's size and times, which differ once it is written to again.
type _Stamp = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class _SourceReadings:
    """What ffprobe read of a transfer's videos, before the host write."""

    media: Mapping[Path, MediaFacts] = field(default_factory=dict[Path, MediaFacts])
    #: Those that must not be imported, with the reason.
    refused: Mapping[Path, str] = field(default_factory=dict[Path, str])
    #: One refused that may still be being written.
    settling: ImportFailure | None = None
    #: Parts of a unit of several files that no reading was had of in time.
    unread: frozenset[Path] = frozenset()
    #: Each file's size and times, taken before it was read.
    stamps: Mapping[Path, _Stamp] = field(default_factory=dict[Path, _Stamp])


class SourceReader(Protocol):
    """What ffprobe says of a file, within ``timeout`` seconds when one is given."""

    def __call__(self, path: Path, /, *, timeout: float | None = None) -> MediaFacts | None: ...


def _no_reading(path: Path, *, timeout: float | None = None) -> MediaFacts | None:
    del path, timeout
    return None


def _stamp(path: Path) -> _Stamp:
    status = path.stat()
    return status.st_size, status.st_mtime_ns, status.st_ctime_ns


@dataclass(frozen=True, slots=True)
class _Proven:
    """A download its module has checked: what to place, and what that rests on."""

    units: tuple[ImportUnit, ...]
    name: str
    #: Not every file could be read, so no present file may be replaced.
    unread: bool
    #: No file could be read, so what their suffixes say is a guess.
    guessed: bool
    stamps: Mapping[Path, _Stamp]


def _require_unchanged(entry: JournalEntry, proven: _Proven) -> None:
    """Refuse to publish a file that changed since it was read."""

    for part in entry.parts:
        probed = proven.stamps.get(Path(part.source))
        if probed is None:
            raise _UnitHeld(
                Path(part.source).name, "it was not read before it was imported; reading it again"
            )
        status = os.stat(part.source)
        # Not the change time: hard linking the file to stage it changes that.
        if (
            part.identity is None
            or (status.st_size, status.st_mtime_ns) != probed[:2]
            or part.identity.size != probed[0]
        ):
            raise _UnitHeld(
                Path(part.source).name, "it changed while it was being imported; reading it again"
            )


def _no_strict_improvement(
    policy: DecisionPolicy, incoming: ItemFile, present: ItemFile
) -> str | None:
    """Why files that are not what their release name said must not replace ``present``.

    Equal is refused, or two such releases would take turns. With upgrades off
    only a revision of the present quality replaces it, as at the grab.
    """

    revision = incoming.quality == present.quality and revision_key(
        incoming.revision
    ) > revision_key(present.revision)
    if not policy.profile.upgrade_allowed and not revision:
        return (
            f"profile {policy.profile.name!r} does not allow upgrading the "
            f"present {policy.quality_name(present)} file"
        )
    current = policy.grade_present(present)
    new = policy.grade_present(incoming)
    if current is None:
        better = not policy.ranks_below_unlisted(incoming.quality, present.quality)
    else:
        better = new is not None and (
            new.group_rank,
            revision_key(new.revision),
            new.format_score,
        ) > (current.group_rank, revision_key(current.revision), current.format_score)
    if better:
        return None
    return (
        f"not an upgrade for the existing file: existing quality "
        f"{policy.quality_name(present)}, the files are {policy.quality_name(incoming)}"
    )


class _ImportRefused(ValueError):
    """The finished download must not be imported: every item's present file is
    at least as good, or its module found it is not what was asked for.

    Upstream leaves such a download in its queue, import blocked, and its queue
    check keeps the next RSS sync from grabbing it again. Solarr fails the
    acquisition, which frees its items, so an automatic one's release is
    blocklisted as a release that can never import, or the next pass grabs it
    again. A manual grab only fails: no automatic pass repeats it.
    """

    def __init__(self, message: str, files: str | None = None) -> None:
        super().__init__(message)
        #: The quality the files are, where verifying them refused them.
        self.files = files


class _SettledElsewhere(Exception):
    """The acquisition stopped being this grabbed transfer before the host write."""

    def __init__(self, record: AcquisitionRecord) -> None:
        super().__init__(record.id)
        self.record = record


#: Errors no later attempt at the same import can get past: the destination or
#: the file itself is wrong, not the disk, a mount or a permission.
_NEVER_PLACED = frozenset(
    (errno.ENAMETOOLONG, errno.ENOTDIR, errno.EISDIR, errno.ELOOP, errno.EINVAL)
)


def _os_reason(error: Exception) -> str:
    """An error's text, the same for every attempt: a staged name differs in each."""

    return STAGED_SUFFIX.sub("", str(error))


def _failure_text(failures: Sequence[ImportFailure]) -> str:
    return "; ".join(f"{failure.file}: {failure.reason}" for failure in failures)


def same_entry(old: Path, placed: Path) -> bool:
    """Whether two recorded names are one directory entry's file.

    A case-insensitive or aliasing mount can spell the placed file under the
    old name (a template edit that only changed case); unlinking the old name
    would then delete the file just imported. Links are not followed: a
    symlink at the old name is its own entry, refused later by the unlink.
    """

    try:
        first = os.lstat(old)
        second = os.lstat(placed)
    except OSError:
        return False
    return (first.st_dev, first.st_ino) == (second.st_dev, second.st_ino)


class _UnitHeld(Exception):
    """A transfer with a unit the host cannot place yet: nothing of it is."""

    def __init__(self, name: str, reason: str, *, unseen: bool = False) -> None:
        self.failure = ImportFailure(name, f"{name}: {reason}", unseen=unseen)
        super().__init__(self.failure.reason)


class _NeedsJournal(Exception):
    """A unit to publish through the journal, outside the host write."""

    def __init__(self, plan: UnitPlan) -> None:
        super().__init__(f"journaled import of {len(plan.parts)} file(s)")
        self.plan = plan


def _unit_name(unit: ImportUnit, transfer: str) -> str:
    """A unit as a failure names it: its representative file."""

    first = unit.representative or next((part.source for part in unit.parts), None)
    return transfer if first is None else first.name


def _require_complete(
    units: Sequence[ImportUnit], transfer: str, unread: frozenset[Path], *, verified: bool = False
) -> None:
    """Refuse a transfer with a unit that is not complete, so none is half-imported.

    One still incomplete waits; one that is invalid never imports; one the
    classifier cannot make out is a person's to import.
    """

    for unit in units:
        incomplete = unit.completeness is UnitCompleteness.INCOMPLETE
        left = [part.source for part in unit.parts if part.source in unread]
        if incomplete or left:
            name = _unit_name(unit, transfer)
            reason = (
                unit.reason or "the files are incomplete"
                if incomplete
                else f"{len(left)} of {len(unit.parts)} files are not yet read by ffprobe"
            )
            unseen = any(not os.path.lexists(part.source) for part in unit.parts)
            raise _UnitHeld(name, reason, unseen=unseen)
    for unit in units:
        name = _unit_name(unit, transfer)
        if unit.completeness is UnitCompleteness.INVALID:
            raise NothingToImport(f"{name}: {unit.reason or 'the files are invalid'}")
    for unit in units:
        name = _unit_name(unit, transfer)
        if unit.completeness is UnitCompleteness.AMBIGUOUS:
            reason = f"{name}: {unit.reason or 'the files are ambiguous'}"
            if verified:
                # A verdict on the release, so another one is looked for.
                raise _ImportRefused(f"{reason}; import it with manual import")
            raise ValueError(f"{reason}; import them with manual import")


def _unit_path(layout: ImportLayout) -> tuple[PurePosixPath, int]:
    """A one-file unit's name, and how many of its segments are the title's folder."""

    (relative,) = layout.relative_files
    return layout.target_folder / relative, len(layout.target_folder.parts)


def _stored_layout(stored: PurePosixPath, folder_depth: int) -> ImportLayout:
    """The name a release was grabbed with, split after its title folder."""

    return ImportLayout(
        PurePosixPath(*stored.parts[:folder_depth]), (PurePosixPath(*stored.parts[folder_depth:]),)
    )


class _NeedsCopy(Exception):
    """Cross-filesystem placement must stage its copy outside ``WriteCoordinator``."""

    def __init__(self, pairs: tuple[tuple[Path, Path], ...]) -> None:
        super().__init__(f"copy required for {len(pairs)} file(s)")
        self.pairs = pairs


def _stage_copy_regular(source: Path, destination: Path) -> Path:
    """Stage a copy of ``source`` beside ``destination`` outside the write lock."""

    staged = staged_name(destination)
    try:
        _copy_regular(source, staged)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return staged


def _stage_link_regular(source: Path, destination: Path) -> Path | None:
    """Stage a hardlink of regular ``source`` beside ``destination`` without following symlinks.

    Returns ``None`` when ``os.link`` fails with ``OSError`` so the caller can
    fall back to copying outside ``WriteCoordinator._lock``.
    """

    staged = staged_name(destination)
    try:
        os.link(source, staged, follow_symlinks=False)
    except OSError:
        staged.unlink(missing_ok=True)
        return None
    try:
        if not stat.S_ISREG(os.lstat(staged).st_mode):
            raise ValueError("not a regular file")
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return staged


def _place_regular(source: Path, destination: Path, *, defer_copy: bool = False) -> None:
    """Put ``source`` at ``destination``, replacing whatever was there.

    Staged beside the destination and moved onto it, so a reader of the library
    sees either the file that was there or the file that replaced it, never a
    half-written one. A hard link costs nothing when the transfer shares the
    destination's filesystem; a copy is the fallback when it does not. Neither
    its link nor its copy follows a symlink the transfer may have put at
    ``source``.

    When ``defer_copy`` is true and ``os.link`` fails, raises :class:`_NeedsCopy`
    so the caller can copy outside ``WriteCoordinator._lock``.
    """
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    staged = staged_name(destination)
    try:
        try:
            os.link(source, staged, follow_symlinks=False)
        except OSError:
            if defer_copy:
                raise _NeedsCopy(((source, destination),)) from None
            _copy_regular(source, staged)
        if not stat.S_ISREG(os.lstat(staged).st_mode):
            raise ValueError("not a regular file")
        os.replace(staged, destination)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def _place(source: Path, destination: Path) -> None:
    """Place a regular video file at ``destination`` without following symlinks."""

    _place_regular(source, destination)


_default_place = _place


def _no_path(target: LibraryTarget) -> str | None:
    """No host-recorded path for any target: the ``--library-root`` fallback."""

    del target
    return None


def _always_exists(target: LibraryTarget) -> bool:
    del target
    return True


#: How long a transfer its client does not list stays grabbed. Upstream
#: stops tracking it and fails nothing; failing it after a while frees its items
#: for a new search, as upstream's untracked items are.
MISSING_TRANSFER_GRACE = 15 * 60.0
#: How long an import may keep failing to place a file before health names it: a disk-full spell
#: clears, a permission or a foreign file does not.
STUCK_IMPORT_AFTER = 60 * 60.0


class ImportPlacement:
    """Import a finished transfer: place its videos and subtitles, record them, settle the acquisition."""

    def __init__(
        self,
        *,
        module_for: Callable[[str], AcquirableModule | None],
        policy_for: Callable[[LibraryTarget], DecisionPolicy],
        download_clients: DownloadClientService,
        store: AcquisitionStore,
        writes: WriteCoordinator,
        files: ItemFileStore,
        events: EventBus | None,
        transfer_lifecycle: TransferLifecycle,
        library_root: Path | None,
        path_for: Callable[[LibraryTarget], str | None] = _no_path,
        target_exists: Callable[[LibraryTarget], bool] = _always_exists,
        metadata_for: Callable[[LibraryTarget], MetadataResult | None] | None = None,
        block_release: Callable[[BlocklistEntry], object] | None = None,
        remove_file: Callable[[LibraryTarget, str], object] | None = None,
        observe_status: Callable[[str, Exception | None], None] | None = None,
        observe_transfer: Callable[[AcquisitionRecord, DownloadStatus | Exception], None]
        | None = None,
        extra_files: Callable[[], ExtraFileConfiguration] | None = None,
        remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None = None,
        journal: ImportJournalStore,
        root_for: Callable[[LibraryTarget], str | None] = _no_path,
        busy: Callable[[LibraryTarget], str | None] = lambda _target: None,
        read_source: SourceReader = _no_reading,
        stored_media: Callable[[str], MediaFacts | None] = lambda _path: None,
        clock: Callable[[], float] = time,
    ) -> None:
        """
        ``block_release`` durably records a blocklist entry (ADR-0046); absent,
        nothing is blocked. ``remove_file`` is the host's authorized unlink of a
        recorded file (ADR-0045), used for a file an upgrade superseded at
        another path; absent, nothing is removed. ``observe_status`` is told
        each import status poll's outcome per client, so an outage the queue
        only shows as a stale message also reaches the log, and
        ``observe_transfer`` each poll's observation with the record polled,
        the stall clock's input (ADR-0064). ``extra_files`` gives the saved
        extra-file settings (ADR-0069); absent, no subtitle file is imported.
        ``remove_subtitles`` is the host's authorized unlink of a recorded
        video's subtitle files, returning a note per file left behind (ADR-0069
        Decision 5); absent, nothing is removed. ``read_source`` says what
        ffprobe reads of a file about to be imported, raising
        ``UnreadableVideo`` for one that is no video (ADR-0070). ``journal``
        records the units of several files (ADR-0091), whose publication
        ``root_for``, a target's recorded root folder, and ``busy``, why its
        files may not be replaced just now, guard.
        """

        self._block_release = block_release
        self._clock = clock
        self._download_clients = download_clients
        self._events = events
        self._extra_files = extra_files
        self._files = files
        self._library_root = library_root
        self._metadata_for = metadata_for
        self._module_for = module_for
        self._observe_status = observe_status
        self._observe_transfer = observe_transfer
        self._path_for = path_for
        self._policy_for = policy_for
        self._read_source = read_source
        self._remove_file = remove_file
        self._remove_subtitles = remove_subtitles
        self._store = store
        self._stored_media = stored_media
        self._target_exists = target_exists
        self._transfer_lifecycle = transfer_lifecycle
        self._writes = writes
        # When each acquisition's transfer was first seen unlisted, in this
        # process: a restart, which is when a client may not list it, waits anew.
        self._missing_since: dict[str, float] = {}
        # Each grabbed acquisition whose import placed only some files: the
        # latest reason, and when it first failed in this process.
        self._incomplete: dict[str, tuple[str, float]] = {}
        # What was read of each unsettled acquisition's files.
        self._held_media: dict[str, dict[Path, tuple[_Stamp, MediaFacts]]] = {}
        self._root_for = root_for
        #: Unfinished imports, for startup, removal and the guards.
        self.units = UnitImports(
            journal=journal,
            files=files,
            store=store,
            writes=writes,
            transfer_lifecycle=transfer_lifecycle,
            events=events,
            target_exists=target_exists,
            busy=busy,
            revision_of=self._revision,
            refusals=self._import_refusals,
            remove_subtitles=remove_subtitles,
        )

    def stuck_imports(self) -> tuple[tuple[str, str], ...]:
        """Each grabbed acquisition whose import has failed to place a file for
        longer than ``STUCK_IMPORT_AFTER``, with the latest reason."""

        now = monotonic()
        stuck: list[tuple[str, str]] = []
        for acquisition_id, (reason, since) in tuple(self._incomplete.items()):
            if now - since < STUCK_IMPORT_AFTER:
                continue
            try:
                record, _layout = self._store.get(acquisition_id)
            except LookupError:
                record = None
            if record is None or record.state is not AcquisitionState.GRABBED:
                # Removed, failed or imported another way since.
                self._incomplete.pop(acquisition_id, None)
                self._held_media.pop(acquisition_id, None)
                continue
            stuck.append((acquisition_id, reason))
        return tuple(sorted(stuck, key=lambda entry: int(entry[0])))

    def _note_incomplete(self, acquisition_id: str, failures: Sequence[ImportFailure]) -> None:
        if not failures:
            self._incomplete.pop(acquisition_id, None)
            return
        reason = _failure_text(failures)
        held = self._incomplete.get(acquisition_id)
        if held is None or held[0] != reason:
            # Once when a reason first appears, not on every poll's retry.
            logger.warning(
                "import of acquisition %s did not place every file and will retry: %s",
                acquisition_id,
                reason,
            )
        self._incomplete[acquisition_id] = (reason, monotonic() if held is None else held[1])

    def import_completed(self, acquisition_id: str) -> AcquisitionRecord:
        initial, _ = self._store.get(acquisition_id)
        self._store.require_canonical(acquisition_id)
        status = self._import_status(initial)
        # Before the lock as well as the write: ffprobe may take minutes over a
        # slow mount, and a person removing this transfer must not wait for it.
        readings = _SourceReadings()
        if (
            initial.state is AcquisitionState.GRABBED
            and isinstance(status, DownloadStatus)
            and status.state is DownloadState.COMPLETED
        ):
            readings = self._read_sources(initial, status.files)
        lock = self._transfer_lifecycle.for_record(initial)
        with lock:
            self._store.require_canonical(acquisition_id)
            current, _ = self._store.get(acquisition_id)
            if (current.download_client, current.handle) != (
                initial.download_client,
                initial.handle,
            ):
                raise LookupError("this download's transfer changed")
            # An unfinished import is taken up before the client's answer is
            # read: a transfer it lost says nothing of files half published.
            if self.units.open_entry(acquisition_id) is None:
                settled = self._import_completed(acquisition_id, status, readings)
            else:
                settled = self._resume(acquisition_id, status, readings)
        if settled.state is not AcquisitionState.GRABBED:
            self._held_media.pop(acquisition_id, None)
        return settled

    def _resume(
        self,
        acquisition_id: str,
        status: DownloadStatus | Exception | None,
        readings: _SourceReadings,
    ) -> AcquisitionRecord:
        """Finish an earlier attempt's publication, and import only once it is closed."""

        entry = self.units.finish(acquisition_id)
        if entry is not None:
            return self._unfinished(acquisition_id, entry)
        record, _layout = self._store.get(acquisition_id)
        if record.state is not AcquisitionState.GRABBED:
            self._note_incomplete(acquisition_id, ())
            return record
        # Rolled back: nothing of it was published.
        return self._import_completed(acquisition_id, status, readings)

    def _unfinished(self, acquisition_id: str, entry: JournalEntry) -> AcquisitionRecord:
        """Hold a download whose import is still open, saying why."""

        record, _layout = self._store.get(acquisition_id)
        if record.state is not AcquisitionState.GRABBED:
            return record
        reason = f"an earlier import of it is unfinished: {waiting(entry)}"
        return self._hold(record, ImportFailure(record.query, reason))

    def _import_status(self, record: AcquisitionRecord) -> DownloadStatus | Exception | None:
        if (
            record.state is not AcquisitionState.GRABBED
            or record.download_client is None
            or record.handle is None
        ):
            return None
        try:
            status = self._download_clients.download_status_with_timeout(
                record.download_client, DownloadHandle(record.handle), timeout=30.0
            )
        except LookupError as error:
            # A disabled or removed client is configuration, not an outage.
            self._observe(record, None, error)
            return error
        except (ActivationError, TimeoutError) as error:
            self._observe(record, record.download_client, error)
            return error
        self._observe(record, record.download_client, status)
        return status

    def _observe(
        self,
        record: AcquisitionRecord,
        client: str | None,
        observed: DownloadStatus | Exception,
    ) -> None:
        error = observed if isinstance(observed, Exception) else None
        if self._observe_status is not None and client is not None:
            try:
                self._observe_status(client, error)
            except Exception:
                logger.exception("could not record a status poll for client %s", client)
        if self._observe_transfer is not None:
            try:
                self._observe_transfer(record, observed)
            except Exception:
                logger.exception("could not record a status poll for %s", record.id)

    def _import_completed(
        self,
        acquisition_id: str,
        status_result: DownloadStatus | Exception | None,
        readings: _SourceReadings,
    ) -> AcquisitionRecord:
        record, layout = self._store.get(acquisition_id)
        if record.state is AcquisitionState.IMPORTED:
            return record
        if (
            record.state is not AcquisitionState.GRABBED
            or record.download_client is None
            or record.handle is None
            or layout is None
        ):
            raise ValueError("this download has no active transfer")

        if isinstance(status_result, Exception):
            # A failed status poll is not evidence the transfer failed; keep
            # the acquisition grabbed and pollable with the fresh diagnostic.
            return self._update(replace(record, message=str(status_result), import_failures=()))
        if status_result is None:
            raise ValueError("this download has no active transfer")
        status = status_result
        if status.missing and status.state is DownloadState.FAILED:
            since = self._missing_since.setdefault(record.id, monotonic())
            if monotonic() - since < MISSING_TRANSFER_GRACE:
                return self._update(
                    replace(
                        record,
                        message=f"{status.message}; failing it if still unlisted in "
                        f"{MISSING_TRANSFER_GRACE / 60:.0f} minutes",
                    )
                )
        self._missing_since.pop(record.id, None)
        if status.state is DownloadState.FAILED:
            return self._update(
                replace(record, state=AcquisitionState.FAILED, message=status.message)
            )
        if status.state is not DownloadState.COMPLETED:
            # A transfer fetching again (a recheck, missing data) waits on the
            # client, not on an import that failed before.
            self._note_incomplete(record.id, ())
            return self._update(
                replace(record, message=f"transfer is {status.state.value}", import_failures=())
            )
        if readings.settling is not None:
            return self._hold(record, readings.settling)
        pre_staged: dict[tuple[Path, Path], Path] = {}
        pre_stage_errors: dict[tuple[Path, Path], Exception] = {}
        proven = None
        try:
            record, proven = self._prove(record, status.files, readings)
            while True:
                try:
                    imported, outcomes = self._writes.run(
                        lambda: self._place_and_persist_import(
                            record,
                            layout,
                            status.files,
                            readings,
                            pre_staged=pre_staged,
                            pre_stage_errors=pre_stage_errors,
                            defer_copy=True,
                            proven=proven,
                        )
                    )
                    break
                except _NeedsJournal as needed:
                    return self._publish_unit(record, needed.plan, status.files, proven)
                except _NeedsCopy as needed:
                    pending = [
                        pair
                        for pair in needed.pairs
                        if pair not in pre_staged and pair not in pre_stage_errors
                    ]
                    if not pending:
                        raise RuntimeError("import staging made no progress") from None
                    for src, dst in pending:
                        try:
                            pre_staged[(src, dst)] = _stage_copy_regular(src, dst)
                        except (OSError, ValueError) as error:
                            pre_stage_errors[(src, dst)] = error
        except _SettledElsewhere as settled:
            return settled.record
        except _UnitHeld as held:
            return self._hold(record, held.failure)
        except _ImportRefused as error:
            judged = error.files if proven is None else record.quality
            self._log_judgement(record, judged, str(error))
            if record.manual:
                # A person chose this release: fail it with the reason and
                # leave the choice of blocking it to them.
                return self._update(
                    replace(record, state=AcquisitionState.FAILED, message=str(error))
                )
            return self._fail_and_block(record, str(error))
        except NothingToImport as error:
            classifier = classifier_for(self._module_for(record.target.owner))
            unseen = unseen_content(status.files, classifier.content_suffixes)
            if unseen:
                # The items' own files may still be on their way: a client
                # moving them, or a mount that shows only some of them.
                missing = TransferNotVisible(unseen)
                return self._hold(record, ImportFailure(missing.file, str(missing), unseen=True))
            self._log_judgement(record, None if proven is None else record.quality, str(error))
            return self._fail_and_block(record, str(error))
        except TransferNotVisible as error:
            return self._hold(record, ImportFailure(error.file, str(error), unseen=True))
        except (
            PublicationRefusedError,
            ImportJournalConflictError,
            ImportUnfinishedError,
        ) as error:
            # What is on disk or being done just now, not a verdict on the release.
            return self._hold(record, ImportFailure(record.query, str(error)))
        except OSError as error:
            if error.errno in _NEVER_PLACED or isinstance(error, shutil.SpecialFileError):
                return self._update(
                    replace(record, state=AcquisitionState.FAILED, message=_os_reason(error))
                )
            return self._hold(record, ImportFailure(record.query, _os_reason(error)))
        except (ActivationError, LookupError, ValueError) as error:
            return self._update(replace(record, state=AcquisitionState.FAILED, message=str(error)))
        finally:
            for staged in pre_staged.values():
                staged.unlink(missing_ok=True)
        if self._events is not None:
            # Each placed file announces only the items it actually became the
            # file of: a release some of whose items refused it, or one video
            # of a pack (upstream raises EpisodeImportedEvent per file).
            for outcome in outcomes:
                self._events.publish(
                    ImportCompleted(
                        replace(imported, item_keys=outcome.item_keys),
                        outcome.is_upgrade,
                        outcome.source_path,
                    )
                )
        return imported

    def _prove(
        self, record: AcquisitionRecord, files: tuple[str, ...], readings: _SourceReadings
    ) -> tuple[AcquisitionRecord, _Proven | None]:
        """Check a finished download against its item before anything is touched,
        where its module does that.

        Returns the record with the quality the files are, stored, so that the
        refusals, the journal and the item file all read that one.
        """

        module = self._module_for(record.target.owner)
        if not isinstance(module, ImportVerifyingModule):
            return record, None
        classifier = classifier_for(module)
        # Both again: reading the sources keeps what these raise to itself.
        if not classifier.classify_transfer(files, requested_items=len(record.item_keys)):
            raise NothingToImport("completed transfer contains no file to import")
        if unseen := unseen_content(files, classifier.content_suffixes):
            raise TransferNotVisible(unseen)
        for path, reason in readings.refused.items():
            # Before completeness: an unread file may leave the order unknown,
            # which only holds. One still being written has not come this far.
            raise NothingToImport(f"{path.name}: {reason}")
        items = tuple(item for item in module.expand(record.target) if item.key in record.item_keys)
        units = module.settle_units(items, tuple(map(Path, files)), readings.media)
        if not units:
            raise NothingToImport("completed transfer contains no file to import")
        _require_complete(units, record.query, readings.unread, verified=True)
        unit = units[0]
        verdict = module.verify_unit(items, unit, readings.media, self._named_quality(record))
        name = _unit_name(unit, record.query)
        if verdict.refusal is not None:
            raise _ImportRefused(f"{name}: {verdict.refusal}", verdict.quality)
        guessed = not any(part.source in readings.media for part in unit.parts)
        proven = _Proven(units, name, verdict.unproven is not None, guessed, readings.stamps)
        if verdict.unproven is not None:
            logger.info("import of acquisition %s: %s", record.id, verdict.unproven)
        self._require_unread_replaces_nothing(record, proven)
        if verdict.quality is not None:
            record = self._update(replace(record, quality=verdict.quality))
        return record, proven

    def _require_unread_replaces_nothing(self, record: AcquisitionRecord, proven: _Proven) -> None:
        if proven.unread and any(
            self._files.get(record.target, key) is not None for key in record.item_keys
        ):
            raise _UnitHeld(
                proven.name,
                "the files could not be read, so nothing is replaced; check that ffprobe works",
            )

    def _log_judgement(self, record: AcquisitionRecord, files: str | None, outcome: str) -> None:
        """One line on what a verified import made of its files."""

        if isinstance(self._module_for(record.target.owner), ImportVerifyingModule):
            logger.info(
                "import of acquisition %s: its name says %s, the files are %s: %s",
                record.id,
                self._named_quality(record),
                files or "not judged",
                outcome,
            )

    def _judged_again(self, record: AcquisitionRecord, guessed: bool) -> bool:
        """Whether an automatic grab's files are not what its name said, on more
        than a guess, so it is weighed again."""

        if record.manual or not isinstance(
            self._module_for(record.target.owner), ImportVerifyingModule
        ):
            return False
        named = self._named_quality(record)
        return record.quality != named and not (guessed and named in (None, "unknown"))

    def _named_quality(self, record: AcquisitionRecord) -> str | None:
        """The quality the release's name gives, whatever its files turned out to be."""

        if record.release is None:
            return record.quality
        reading = self._policy_for(record.target).reader.parse_title(record.release.title)
        return None if reading is None else reading.quality_definition_id

    def _read_sources(self, record: AcquisitionRecord, files: tuple[str, ...]) -> _SourceReadings:
        """What ffprobe reads of the files an import will place.

        As upstream reads every imported file: for its name (ADR-0050), and so
        that one which is no video replaces nothing (ADR-0070). Whatever
        cannot be read in time is imported with its name's media tokens empty.
        """

        module = self._module_for(record.target.owner)
        classifier = classifier_for(module)
        # For a module that verifies, facts that prove nothing are read again.
        proof_needed = isinstance(module, ImportVerifyingModule)
        noun = module.content_noun if isinstance(module, ImportVerifyingModule) else "video"

        def kept(media: Mapping[Path, MediaFacts]) -> dict[Path, tuple[_Stamp, MediaFacts]]:
            return {
                path: (stamps[path], facts)
                for path, facts in media.items()
                if not proof_needed or facts.duration_seconds > 0
            }

        try:
            units = classifier.classify_transfer(files, requested_items=len(record.item_keys))
        except (OSError, ValueError):
            return _SourceReadings()
        # A unit of several files is never imported with a part unread; one
        # file is read however long it takes.
        several = {part.source for unit in units if len(unit.parts) > 1 for part in unit.parts}
        unread: set[Path] = set()
        stamps: dict[Path, _Stamp] = {}
        for unit in units:
            for part in unit.parts:
                try:
                    stamps[part.source] = _stamp(part.source)
                except OSError:
                    if not several:
                        return _SourceReadings()
                    unread.add(part.source)
        deadline = monotonic() + SOURCE_READ_BUDGET
        # A held import comes back every poll; its files are read once.
        held = self._held_media.get(record.id, {})
        media: dict[Path, MediaFacts] = {}
        refused: dict[Path, str] = {}
        for source, stamp in stamps.items():
            if source in held and held[source][0] == stamp:
                media[source] = held[source][1]
                continue
            if monotonic() >= deadline:
                if source in several:
                    unread.add(source)
                else:
                    logger.warning("file analysis budget spent; %s is imported unread", source)
                continue
            read = None
            try:
                if source in several:
                    read = self._read_source(source, timeout=deadline - monotonic())
                else:
                    read = self._read_source(source)
            except UnreadableVideo as error:
                what = "a video" if noun == "video" else noun
                logger.warning("%s is not %s: %s", source, what, error)
                reason = f"ffprobe finds no {noun} in it, so the file is damaged or fake"
                waiting = f"ffprobe finds no {noun} in it yet"
            else:
                if read is None and source in several and monotonic() >= deadline:
                    # The read ran out of time, which says nothing of the file.
                    unread.add(source)
                    continue
                reason = classifier.valid_probe(read)
                waiting = f"{reason}; it may still be being written"
            if reason is None:
                if read is not None:
                    media[source] = read
                continue
            if self._still_written(source, stamp):
                # What was read is kept, so the next poll reads only the rest.
                self._held_media[record.id] = held | kept(media)
                return _SourceReadings(
                    settling=ImportFailure(source.name, f"{source.name}: {waiting}")
                )
            refused[source] = reason
        self._held_media[record.id] = kept(media)
        return _SourceReadings(media, refused, unread=frozenset(unread), stamps=stamps)

    def _still_written(self, path: Path, stamp: _Stamp) -> bool:
        """Whether a file changed since ``stamp`` was taken, or shortly before.

        A copy may restore the original's modification time when it is done,
        never its change time, and a file server's clock may run ahead.
        """

        try:
            if _stamp(path) != stamp:
                return True
        except OSError:
            return True
        return abs(self._clock() - max(stamp[1:]) / 1e9) < UNREADABLE_SETTLE

    def _place_and_persist_import(
        self,
        record: AcquisitionRecord,
        layout: PurePosixPath,
        files: tuple[str, ...],
        readings: _SourceReadings,
        *,
        pre_staged: dict[tuple[Path, Path], Path] | None = None,
        pre_stage_errors: dict[tuple[Path, Path], Exception] | None = None,
        defer_copy: bool = False,
        proven: _Proven | None = None,
    ) -> tuple[AcquisitionRecord, tuple[_ImportOutcome, ...]]:
        """Place bytes and record their ownership as one host write.

        Decided under the host write, so a file imported for these items since
        the grab — a reviewed import, another acquisition — is the file this
        import is compared against (upstream's import-time upgrade check).
        """

        self._require_same_transfer(record)
        media = readings.media
        # Before the items are compared: what an unfinished import has written
        # of them is not recorded yet.
        self.units.refuse_held(record.target, record.item_keys)
        if proven is not None:
            self._require_unread_replaces_nothing(record, proven)
        refused = self._import_refusals(record, guessed=proven is not None and proven.guessed)
        accepted = tuple(key for key in record.item_keys if key not in refused)
        if not accepted:
            # Nothing is placed: the present files stay, and the transfer's
            # data is retained for a person to inspect (ADR-0040 Decision 4).
            raise _ImportRefused(refusal_message(refused))
        module = self._module_for(record.target.owner)
        classifier = classifier_for(module)
        if proven is None:
            units = classifier.classify_transfer(files, requested_items=len(record.item_keys))
            if not units:
                raise NothingToImport("completed transfer contains no file to import")
            _require_complete(units, record.query, readings.unread)
        else:
            units = proven.units
        # Several units are a pack: each is its own items' file (ADR-0061 Decision 9).
        pack = len(units) > 1
        source = units[0].parts[0].source
        if not pack:
            # One part that is no good is a verdict on its whole unit.
            for part in units[0].parts:
                if part.source in readings.refused:
                    raise NothingToImport(f"{part.source.name}: {readings.refused[part.source]}")
        # The journal keeps a file the library does not know, and recovers.
        journaled = proven is not None or self._needs_journal(record.target, units, accepted)
        # Every video of the transfer, the ones no unit took among them.
        videos = visible_videos([Path(name) for name in files])
        names_its_own = False
        # The names of one file among several say nothing of the items, and a
        # checked download is its grab's.
        if proven is None and module is not None and not pack and len(units[0].parts) == 1:
            coordinator = ClaimCoordinator((module,))
            grabbed = _grabbed_reading(coordinator, module, record)
            claim, from_folder = _file_items(
                coordinator, module, record.target, None, source, grabbed
            )
            requested_items = tuple(
                item for item in module.expand(record.target) if item.key in record.item_keys
            )
            refusal = _import_refusal(module, requested_items, claim, from_folder, source)
            if refusal is not None:
                raise _ImportRefused(f"{source.name}: {refusal}")
            # A video whose own name names other items than the release is the
            # file of those it names, as one video of a pack is (upstream's
            # ``MatchesGrabSpecification``): never of every item the release
            # covered, which for a pack of several seasons would be the
            # wrong season's episodes. The only video may instead number the
            # release's own items another way.
            names_its_own = (
                claim is not None
                and {item.key for item in claim.items} != set(record.item_keys)
                and not (len(videos) == 1 and _restates_grab(module, claim, grabbed))
            )
        if journaled:
            if pack or names_its_own:
                name = _unit_name(units[0], record.query)
                raise _UnitHeld(
                    name,
                    "a release of several titles or items with files in parts cannot be imported",
                )
            raise _NeedsJournal(self._plan_unit(record, layout, units[0], accepted, readings))
        if module is not None and (pack or names_its_own):
            placed, notes, failures = self._import_each(
                record,
                module,
                units,
                refused,
                readings,
                pre_staged=pre_staged,
                pre_stage_errors=pre_stage_errors,
                defer_copy=defer_copy,
            )
        else:
            failures: list[ImportFailure] = []
            # Refused items are not ours to replace: passing only the accepted
            # keys makes a destination one of them still records a sibling
            # collision.
            single = next(iter(media.values())) if len(media) == 1 else None
            destination = self._import_file(
                record.target,
                self._current_layout(record, layout, units[0], single),
                source,
                item_keys=accepted,
                pre_staged=pre_staged,
                pre_stage_errors=pre_stage_errors,
                defer_copy=defer_copy,
            )
            placed = [_Placed(destination, source, accepted)]
            notes: list[str] = []
            if refused:
                # The stored record keeps every requested item; this note is
                # what says which of them the file did not become (ADR-0040
                # Decision 8).
                notes.append(refusal_note(len(refused), len(record.item_keys), refused))
        destinations = [entry.destination for entry in placed]
        previous: set[str] = set()
        # Videos this import replaced under their own name: their subtitles
        # belonged to the replaced release (ADR-0069 Decision 5).
        replaced_in_place: list[Path] = []
        outcomes: list[_ImportOutcome] = []
        for entry in placed:
            existing = [self._files.get(record.target, key) for key in entry.item_keys]
            if any(
                item_file is not None
                and item_file.acquisition_id != record.id
                and (
                    item_file.path == str(entry.destination)
                    # The same entry under a name that differs only in case,
                    # on a mount that does not tell them apart.
                    or same_entry(Path(item_file.path), entry.destination)
                )
                for item_file in existing
            ):
                replaced_in_place.append(entry.destination)
            if any(
                item_file is None
                or item_file.acquisition_id != record.id
                or item_file.path != str(entry.destination)
                for item_file in existing
            ):
                # A retried import announces only what it newly placed.
                outcomes.append(
                    _ImportOutcome(
                        entry.item_keys,
                        str(entry.source),
                        any(item_file is not None for item_file in existing),
                    )
                )
            # Only an item this import replaced gives up its old file.
            previous.update(
                path
                for item_file in existing
                if item_file is not None
                for path in item_file.all_paths
                if Path(path) not in destinations
            )
        for entry in placed:
            self._record_files(record, entry.destination, entry.item_keys)
        # Persisted before any superseded file is unlinked, so a failure of
        # this write never follows an irreversible filesystem effect. A file
        # that could not be placed keeps the acquisition grabbed, its items
        # live, and the next poll imports again; what was placed stays placed.
        self._note_incomplete(record.id, failures)
        imported = self._store.update(
            replace(
                record,
                state=AcquisitionState.GRABBED if failures else AcquisitionState.IMPORTED,
                import_failures=tuple(failures),
                message="; ".join(
                    ("import incomplete, retrying: " + _failure_text(failures), *notes)
                    if failures
                    else ("import complete", *notes)
                ),
                files=tuple(str(destination) for destination in destinations),
            )
        )
        problems = self._remove_superseded(record.target, previous, destinations)
        problems.extend(self._replace_subtitles(record, placed, replaced_in_place, files, videos))
        if problems:
            imported = self._store.update(
                replace(imported, message="; ".join((imported.message, *problems)))
            )
        return imported, tuple(outcomes)

    def _needs_journal(
        self, target: LibraryTarget, units: Sequence[ImportUnit], item_keys: Sequence[str]
    ) -> bool:
        """Whether publishing takes the journal (ADR-0091 section 4): a unit of
        several files, or one replacing a file set of several. Everything else
        is one file replacing one, placed under the host write."""

        if any(len(unit.parts) > 1 for unit in units):
            return True
        present = (self._files.get(target, key) for key in item_keys)
        return any(record is not None and len(record.all_paths) > 1 for record in present)

    def _plan_unit(
        self,
        record: AcquisitionRecord,
        stored: PurePosixPath,
        unit: ImportUnit,
        accepted: tuple[str, ...],
        readings: _SourceReadings,
    ) -> UnitPlan:
        """Where each of the unit's files goes, under this host's rules."""

        representative = unit.representative or unit.parts[0].source
        layout = self._current_layout(record, stored, unit, readings.media.get(representative))
        if len(layout.relative_files) != len(unit.parts):
            # Only the stored name of one file is left.
            name = representative.name
            raise _UnitHeld(name, "the title's files can no longer be named")
        parts: list[PlannedPart] = []
        for part, relative in zip(unit.parts, layout.relative_files, strict=True):
            destination = self._destination(
                record.target,
                layout.target_folder / relative,
                part.source.suffix.lower(),
                len(layout.target_folder.parts),
            )
            self.refuse_foreign(record.target, destination, accepted)
            parts.append(PlannedPart(part.source, destination, part.role, part.position))
        return UnitPlan(
            record.target, accepted, self.publication_root(record.target, parts), tuple(parts)
        )

    def publication_root(self, target: LibraryTarget, parts: Sequence[PlannedPart]) -> Path:
        """The folder whose presence says the drive the unit goes to is there."""

        recorded = self._path_for(target)
        root_folder = self._root_for(target)
        for root in (None if root_folder is None else Path(root_folder), self._library_root):
            if root is not None and all(part.destination.is_relative_to(root) for part in parts):
                if recorded is None:
                    # The fallback root need not exist before its first import.
                    make_folders(root)
                return root
        if recorded is None:
            raise ValueError("library root is not configured")
        return Path(recorded).parent

    def _publish_unit(
        self,
        record: AcquisitionRecord,
        plan: UnitPlan,
        files: Sequence[str],
        proven: _Proven | None,
    ) -> AcquisitionRecord:
        """Publish through the journal, under the transfer's lock and no host write."""

        try:
            entry = self.units.publish(record, plan, partial(self._check_unit, record, proven))
        except Exception as error:
            left = self.units.open_entry(record.id)
            current, _layout = self._store.get(record.id)
            # Once imported, nothing may act on the record as it was grabbed.
            if left is None and current.state is not AcquisitionState.IMPORTED:
                raise
            logger.exception("the import of acquisition %s did not finish cleanly", record.id)
            if left is None:
                return current
            return self._unfinished(record.id, replace(left, message=left.message or str(error)))
        if entry.phase == "unresolved":
            return self._unfinished(record.id, entry)
        self._note_incomplete(record.id, ())
        if proven is not None and self._judged_again(record, proven.guessed):
            self._log_judgement(record, record.quality, "imported")
        videos = [
            _Placed(Path(part.destination), Path(part.source), plan.item_keys)
            for part in entry.parts
            if Path(part.destination).suffix.lower() in VIDEO_SUFFIXES
        ]
        if videos:
            try:
                self._writes.run(lambda: self._add_subtitles(record, videos, files))
            except Exception:
                logger.exception("the subtitles of acquisition %s were not imported", record.id)
        current, _layout = self._store.get(record.id)
        return current

    def _add_subtitles(
        self, record: AcquisitionRecord, placed: Sequence[_Placed], files: Sequence[str]
    ) -> None:
        problems = self._replace_subtitles(
            record, placed, (), files, visible_videos([Path(name) for name in files])
        )
        if problems:
            self.units.note(record.id, problems)

    def _check_unit(
        self, record: AcquisitionRecord, proven: _Proven | None, entry: JournalEntry
    ) -> None:
        """What must still hold under the host write before a destination is replaced."""

        self._require_same_transfer(record)
        if proven is not None:
            _require_unchanged(entry, proven)
            self._require_unread_replaces_nothing(record, proven)
        refused = self._import_refusals(record, guessed=proven is not None and proven.guessed)
        if any(key in refused for key in entry.item_keys):
            if all(key in refused for key in record.item_keys):
                raise _ImportRefused(refusal_message(refused))
            name = Path(entry.parts[0].source).name
            raise _UnitHeld(name, refusal_message(refused))
        for part in entry.parts:
            self.refuse_foreign(entry.target, Path(part.destination), entry.item_keys)

    def _require_same_transfer(self, record: AcquisitionRecord) -> None:
        """The record was read before the host write; a concurrent import or
        removal may have settled it since, and nothing irreversible may happen
        for a record that is no longer this grabbed transfer."""

        self._store.require_canonical(record.id)
        current, _layout = self._store.get(record.id)
        if current.state is not AcquisitionState.GRABBED or (
            current.download_client,
            current.handle,
        ) != (record.download_client, record.handle):
            raise _SettledElsewhere(current)
        if not self._target_exists(record.target):
            raise LookupError("the title this download was for is no longer in the library")

    def _revision(
        self, record: AcquisitionRecord, policy: DecisionPolicy | None = None
    ) -> Revision:
        release = record.release
        if release is None:
            return Revision()
        reading = (policy or self._policy_for(record.target)).reader.parse_title(release.title)
        return reading.revision if reading is not None else Revision()

    def _replace_subtitles(
        self,
        record: AcquisitionRecord,
        placed: Sequence[_Placed],
        replaced_in_place: Sequence[Path],
        files: Sequence[str],
        sources: Sequence[Path],
    ) -> builtins.list[str]:
        """Remove the replaced releases' subtitles, then import this one's.

        ADR-0069: a video replaced under its own name loses its old subtitle
        files (one replaced at another name lost them with it); then, when
        extra files are imported, each placed video takes the subtitles of the
        transfer that upstream's rules match to it. Returns a note for each
        file that was not removed or placed: none of them fails the import.
        """

        problems: list[str] = []
        if self._remove_subtitles is not None:
            for destination in replaced_in_place:
                problems.extend(self._remove_subtitles(record.target, str(destination)))
        try:
            problems.extend(self._import_subtitles(record, placed, files, sources))
        except (LookupError, OSError, ValueError) as error:
            # The videos are placed and recorded; their subtitles are a note.
            logger.warning("subtitle files of %s were not imported: %s", record.release, error)
            problems.append(f"subtitle files were not imported: {error}")
        return problems

    def _import_subtitles(
        self,
        record: AcquisitionRecord,
        placed: Sequence[_Placed],
        files: Sequence[str],
        sources: Sequence[Path],
    ) -> builtins.list[str]:
        problems: list[str] = []
        configuration = self._extra_files() if self._extra_files is not None else None
        if configuration is None or not configuration.import_files:
            return problems
        wanted = configuration.suffixes
        paths = [Path(name) for name in files]
        subtitles = [path for path in paths if path.suffix.lower() in wanted]
        if not subtitles:
            return problems
        videos = [path for path in paths if path.suffix.lower() in VIDEO_SUFFIXES]
        module = self._module_for(record.target.owner)
        coordinator = ClaimCoordinator((module,)) if module is not None else None
        grabbed = (
            None
            if coordinator is None or module is None
            else _grabbed_reading(coordinator, module, record)
        )
        root = transfer_root(paths)
        for entry in placed:
            folder = entry.source.parent
            # A link in a transfer is never followed: it could name any file
            # this host can read.
            candidates = [
                path for path in subtitles if path.is_relative_to(folder) and is_regular_file(path)
            ]
            if not candidates:
                continue
            # Upstream takes every subtitle for the one video of its folder,
            # samples aside, and none when the folder holds more than two.
            only_video = (
                sum(video.is_relative_to(folder) for video in videos) <= 2
                and sum(source.is_relative_to(folder) for source in sources) == 1
            )

            def names_same_items(candidate: Path, entry: _Placed = entry) -> bool:
                if coordinator is None or module is None:
                    return False
                claim, _from_folder = _file_items(
                    coordinator, module, record.target, root, candidate, grabbed
                )
                return claim is not None and {item.key for item in claim.items} == set(
                    entry.item_keys
                )

            matched = matching_subtitles(
                entry.source, candidates, names_same_items=names_same_items, only_video=only_video
            )
            _placed, notes = place_subtitles(entry.destination, matched, _place_regular)
            problems.extend(notes)
        return problems

    def _import_each(
        self,
        record: AcquisitionRecord,
        module: AcquirableModule,
        units: Sequence[ImportUnit],
        refused: Mapping[str, str],
        readings: _SourceReadings,
        *,
        pre_staged: dict[tuple[Path, Path], Path] | None = None,
        pre_stage_errors: dict[tuple[Path, Path], Exception] | None = None,
        defer_copy: bool = False,
    ) -> tuple[builtins.list[_Placed], builtins.list[str], builtins.list[ImportFailure]]:
        """Place each video of a pack as the file of the items it names.

        Returns what was placed, the notes for what was not, and the files
        whose placement failed (a disk, permission or destination problem):
        those are not a verdict on the release, so the import is retried.

        Upstream's ImportDecisionMaker parses every file of a download and
        matches it to its episodes; ``MatchesGrabSpecification`` rejects a file
        naming an episode the grab did not cover, ``ImportApprovedEpisodes``
        takes files in episode order (largest first) and rejects one whose
        episodes were already imported, and ``UpgradeSpecification`` rejects
        a file not upgrading any of its episodes' present files. Which items a
        file names is the module's reading of its path, so the host keeps no
        notion of an episode. What was not imported is reported, as upstream's
        "one or more episodes expected in this release were not imported or
        missing from the release", and stays wanted.
        """

        target = record.target
        media = readings.media
        classifier = classifier_for(module)
        # One file each: units of several take the journal.
        by_source = {unit.parts[0].source: unit for unit in units}
        sources = tuple(by_source)
        expanded = module.expand(target)
        position = {item.key: index for index, item in enumerate(expanded)}
        requested = set(record.item_keys)
        coordinator = ClaimCoordinator((module,))
        grabbed = _grabbed_reading(coordinator, module, record)
        root = transfer_root(sources)
        rejections: list[str] = []
        matched: list[tuple[Path, tuple[MediaItem, ...]]] = []
        requested_items = tuple(item for item in expanded if item.key in requested)
        for source in sources:
            claim, from_folder = _file_items(coordinator, module, target, root, source, grabbed)
            items = () if claim is None else claim.items
            if from_folder and requested.issubset(item.key for item in items):
                # A file whose own name says nothing, read through its folder
                # as the whole release, is the pack's folder speaking, not the
                # file: a featurette in a season folder is not the season. A
                # file named for every item (S01E01E02) is that file.
                items = ()
            if not items:
                rejections.append(f"{source.name}: unable to match the file to this release")
                continue
            refusal = _import_refusal(module, requested_items, claim, from_folder, source)
            if refusal is not None:
                rejections.append(f"{source.name}: {refusal}")
                continue
            foreign = [item for item in items if item.key not in requested]
            if foreign:
                rejections.append(
                    f"{source.name}: {self._item_labels(target, foreign)} "
                    "was not found in the grabbed release"
                )
                continue
            if source in readings.refused:
                rejections.append(f"{source.name}: {readings.refused[source]}")
                continue
            matched.append((source, items))

        def order(match: tuple[Path, tuple[MediaItem, ...]]) -> tuple[int, int]:
            return (
                min(position.get(item.key, len(position)) for item in match[1]),
                -match[0].stat().st_size,
            )

        matched.sort(key=order)
        if defer_copy and _place is _default_place and pre_staged is not None:
            # Stage all pack files before replacing any destination so a later
            # cross-filesystem file never causes an earlier replaced file to be
            # re-copied on retry.
            planned_keys: set[str] = set()
            planned_destinations: set[Path] = set()
            needs_copy: list[tuple[Path, Path]] = []
            for source, items in matched:
                keys = tuple(item.key for item in items)
                if planned_keys.intersection(keys):
                    continue
                if any(key in refused for key in keys):
                    continue
                try:
                    destination = self._unit_destination(
                        record, classifier, items, by_source[source], media.get(source)
                    )
                    if destination in planned_destinations:
                        continue
                    self.units.refuse_held(target, keys, str(destination))
                    self.refuse_foreign(target, destination, keys)
                    make_folders(destination.parent)
                except (OSError, ValueError, ImportUnfinishedError):
                    continue
                planned_destinations.add(destination)
                planned_keys.update(keys)
                key = (source, destination)
                if (
                    self._already_placed_intact(record, source, destination, keys)
                    or key in pre_staged
                    or (pre_stage_errors is not None and key in pre_stage_errors)
                ):
                    continue
                try:
                    staged = _stage_link_regular(source, destination)
                except ValueError as error:
                    if pre_stage_errors is not None:
                        pre_stage_errors[key] = error
                    continue
                if staged is None:
                    needs_copy.append(key)
                else:
                    pre_staged[key] = staged
            if needs_copy:
                raise _NeedsCopy(tuple(needs_copy))
        placed: list[_Placed] = []
        taken: set[str] = set()
        failures: list[ImportFailure] = []
        refusals = 0
        for source, items in matched:
            keys = tuple(item.key for item in items)
            if taken.intersection(keys):
                rejections.append(f"{source.name}: already imported from another file")
                continue
            reasons = [refused[key] for key in keys if key in refused]
            if reasons:
                # Any covered item it would not upgrade refuses the whole file,
                # as upstream's UpgradeSpecification does.
                refusals += 1
                rejections.append(f"{source.name}: {'; '.join(dict.fromkeys(reasons))}")
                continue
            try:
                destination = self._unit_destination(
                    record, classifier, items, by_source[source], media.get(source)
                )
                if destination in (entry.destination for entry in placed):
                    # Naming that gives two items one name (ADR-0050) must not
                    # let a later file overwrite one this import just placed.
                    raise ValueError(f"destination {destination} is already this import's file")
                self.units.refuse_held(target, keys, str(destination))
                self.refuse_foreign(target, destination, keys)
                if not self._already_placed_intact(record, source, destination, keys):
                    self._place_at(
                        target,
                        destination,
                        source,
                        keys,
                        pre_staged=pre_staged,
                        pre_stage_errors=pre_stage_errors,
                        defer_copy=defer_copy,
                    )
            except (OSError, ValueError, ImportUnfinishedError) as error:
                # A name an unfinished import holds fails its own file only:
                # what was already placed stays recorded.
                failures.append(ImportFailure(source.name, _os_reason(error)))
                continue
            taken.update(keys)
            placed.append(_Placed(destination, source, keys))
        if not placed and not failures:
            if refusals and refusals == len(rejections):
                # Every file that names this release's items is no upgrade:
                # refused for good, as a single file refused for every item.
                raise _ImportRefused("; ".join(rejections))
            raise NothingToImport(
                "completed transfer has no file this release's items could import from: "
                + "; ".join(rejections)
            )
        missing = [item for item in expanded if item.key in requested - taken]
        notes: list[str] = []
        if missing:
            notes.append(
                "one or more items expected in this release were not imported or missing "
                f"from the release: {self._item_labels(target, missing)}"
            )
        notes.extend(rejections)
        return placed, notes, failures

    def _already_placed_intact(
        self,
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
        existing = [self._files.get(record.target, key) for key in item_keys]
        return all(
            item_file is not None
            and item_file.acquisition_id == record.id
            and item_file.path == str(destination)
            for item_file in existing
        )

    def _unit_destination(
        self,
        record: AcquisitionRecord,
        classifier: ContentClassifier,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        media: MediaFacts | None,
    ) -> Path:
        """Where one video of a pack belongs, named from its own size and reading."""

        source = unit.parts[0].source
        facts = self.file_facts(
            record.target, record.quality, record.release, source.stat().st_size, media
        )
        path, folder_depth = _unit_path(classifier.unit_layout(items, unit, facts))
        return self._destination(record.target, path, source.suffix.lower(), folder_depth)

    def _item_labels(self, target: LibraryTarget, items: Sequence[MediaItem]) -> str:
        """Items as a note names them: their module's labels, never their keys."""

        return describe_items(
            presented_items(self._module_for(target.owner), target),
            {item.key for item in items},
            names=False,
        )

    def _import_refusals(
        self, record: AcquisitionRecord, *, guessed: bool = False
    ) -> dict[str, str]:
        """Each requested item the incoming file does not upgrade, with the reason."""

        release = record.release
        if record.quality is None or release is None:
            return {}
        policy = self._policy_for(record.target)
        revision = self._revision(record, policy)
        regraded = self._judged_again(record, guessed)
        if regraded and policy.profile.rank(record.quality) is None:
            reason = (
                f"the files are {policy.name_of(record.quality)}, which profile "
                f"{policy.profile.name!r} does not allow"
            )
            return dict.fromkeys(record.item_keys, reason)
        refused: dict[str, str] = {}
        for key in record.item_keys:
            present = self._files.get(record.target, key)
            if present is None:
                continue
            # The item's record as this import would leave it, graded by the
            # same machinery that grades what is present.
            incoming = replace(
                present,
                id=None,
                quality=record.quality,
                revision=revision,
                size=release.size,
                format_score=record.format_score,
                release_title=release.title,
                acquisition_id=record.id,
                # The present file's parts do not add up to the release's size.
                parts=(),
            )
            if regraded:
                reason = _no_strict_improvement(policy, incoming, present)
            else:
                several = len(record.item_keys) > 1
                reason = _not_an_upgrade(policy, incoming, present, several=several)
            if reason is not None:
                refused[key] = reason
        return refused

    def _remove_superseded(
        self, target: LibraryTarget, paths: set[str], placed: Sequence[Path]
    ) -> builtins.list[str]:
        """Remove files an import superseded at another path; report what was not removed.

        Before configurable naming an upgrade replaced its file in place; a
        saved template can now name the upgrade differently, and the old file
        would stay on disk untracked (ADR-0050 Decision 6). Only a path this
        host had recorded for the target is considered, and only once no
        record of any target still names it — the other episodes of a
        multi-episode file keep it. The authorized unlink applies ADR-0045's
        containment and no-follow rules. A failure never fails the import: the
        new file is already recorded, and the note says what is left behind.
        """

        problems: list[str] = []
        for path in sorted(paths):
            if (
                self._remove_file is None
                or self._files.targets_at(path)
                or any(same_entry(Path(path), entry) for entry in placed)
            ):
                continue
            try:
                self._remove_file(target, path)
            except (LookupError, OSError, ValueError) as error:
                logger.warning("superseded file %s was not removed: %s", path, error)
                problems.append(f"superseded file {path} was not removed: {error}")
                continue
            # Its subtitles went with it (ADR-0069 Decision 5).
            if self._remove_subtitles is not None:
                problems.extend(self._remove_subtitles(target, path))
        return problems

    def _current_layout(
        self,
        record: AcquisitionRecord,
        stored: PurePosixPath,
        unit: ImportUnit,
        media: MediaFacts | None = None,
    ) -> ImportLayout:
        """The destination by the naming in force now, not when the release was chosen.

        Naming saved between a grab and its import names that import
        (ADR-0050), as upstream renames at import time rather than at grab. A
        target whose items can no longer be named — one removed since the grab,
        say — keeps the layout it was grabbed with, and the import proceeds or
        fails on its own terms instead of on a naming question.
        """

        module = self._module_for(record.target.owner)
        if module is None:
            return _stored_layout(stored, record.folder_depth)
        try:
            expanded = {item.key: item for item in module.expand(record.target)}
            return classifier_for(module).unit_layout(
                tuple(expanded[key] for key in record.item_keys),
                unit,
                self.file_facts(record.target, record.quality, record.release, media=media),
            )
        except (LookupError, ValueError):
            return _stored_layout(stored, record.folder_depth)

    def stored_file_facts(self, item_file: ItemFile) -> FileFacts | None:
        """The facts a recorded file's name may state (organize, ADR-0050 Decision 9)."""

        facts = self._policy_for(item_file.target).naming_facts(
            item_file.quality, item_file.revision, item_file.release_title, item_file.size
        )
        if facts is None:
            return None
        # Upstream's ``GetSceneOrFileName``: the file's own name stands in for
        # a release title it never had, when the codec names are chosen.
        return replace(
            facts,
            release_title=facts.release_title or Path(item_file.path).name,
            media=self._stored_media(item_file.path),
        )

    def file_facts(
        self,
        target: LibraryTarget,
        quality: str | None,
        release: Release | None,
        size: int | None = None,
        media: MediaFacts | None = None,
    ) -> FileFacts | None:
        """The facts a file name may state about this release (ADR-0050 Decision 9).

        ``size`` is the placed file's own when it is known: one video of a
        pack is graded on its size, as the record it gets is, so a
        size format names it as organize later would.
        """

        if quality is None or release is None:
            return None
        policy = self._policy_for(target)
        reading = policy.reader.parse_title(release.title)
        revision = reading.revision if reading is not None else Revision()
        facts = policy.naming_facts(
            quality, revision, release.title, release.size if size is None else size
        )
        return None if facts is None else replace(facts, media=media)

    def _record_files(
        self, record: AcquisitionRecord, path: Path, item_keys: tuple[str, ...]
    ) -> None:
        """Make one imported file the present file of the items it holds.

        Items one file holds share it — a multi-episode file, or a release
        imported as a single video: what is on disk for each of them is the
        same path. A pack's videos are each recorded for their own items only.
        """

        release = record.release
        if record.quality is None or release is None:
            return
        revision = self._revision(record)
        size = path.stat().st_size if path.is_file() else release.size
        for item_key in item_keys:
            self._files.record(
                ItemFile(
                    None,
                    record.target,
                    item_key,
                    str(path),
                    record.quality,
                    revision,
                    size,
                    record.format_score,
                    release.title,
                    record.id,
                    datetime.now(UTC),
                )
            )

    def import_destination(
        self,
        target: LibraryTarget,
        layout: PurePosixPath,
        suffix: str,
        *,
        item_keys: tuple[str, ...] | None = None,
        folder_depth: int = 1,
        held: bool = True,
    ) -> Path:
        """Where an import with this module layout would be filed, under this host's rules.

        The same folder, foreign-record and sibling-item refusals the
        completed-download import applies, exposed so a reviewed import of
        existing files names the destination an acquisition would have
        (ADR-0047 Decision 4, ADR-0050). ``held`` is off for a publication
        checking the names its own open journal entry holds.
        """

        [destination] = self.import_destinations(
            target,
            ((layout, suffix),),
            item_keys=item_keys,
            folder_depth=folder_depth,
            held=held,
        )
        return destination

    def import_destinations(
        self,
        target: LibraryTarget,
        files: Sequence[tuple[PurePosixPath, str]],
        *,
        item_keys: tuple[str, ...] | None = None,
        folder_depth: int = 1,
        held: bool = True,
    ) -> tuple[Path, ...]:
        """:meth:`import_destination` for each (layout, suffix) of one title's
        files, reading what is recorded once for them all."""

        destinations = tuple(
            self._destination(target, layout, suffix, folder_depth) for layout, suffix in files
        )

        def refuse_held(destination: Path) -> None:
            self.units.refuse_held(target, item_keys or (), str(destination))

        self.refuse_foreign_each(
            target,
            destinations,
            item_keys,
            first=refuse_held if held and self.units.any_open() else None,
        )
        return destinations

    def unfinished_manual_imports(self) -> tuple[str, ...]:
        """The titles whose manual import stopped."""

        return tuple(
            self._title_of(target, "a removed title") for target in self.units.waiting_manual()
        )

    def _destination(
        self, target: LibraryTarget, layout: PurePosixPath, suffix: str, folder_depth: int = 1
    ) -> Path:
        """Where one import's file belongs, under the target's own folder.

        A layout names the target's folder first (``folder_depth`` segments of
        it) and everything below it after, because a media-type module knows the
        shape of its content and nothing about where the library sits. The host
        owns the folder: a target added under a root folder records its path, so
        joining the layout's remainder onto that path files the content where
        the target says it lives rather than where a process-level default would
        have put it.

        The ``--library-root`` fallback is for a target the host has no recorded
        path for — a library built before paths were recorded, or a module-owned
        target added without one.
        """

        if layout.is_absolute() or ".." in layout.parts or not 0 < folder_depth < len(layout.parts):
            raise ValueError(
                f"layout {str(layout)!r} does not name a file inside the title's folder"
            )
        *above, name = layout.parts
        name += suffix
        recorded = self._path_for(target)
        if recorded is not None:
            return Path(recorded).joinpath(*above[folder_depth:], name)
        if self._library_root is None:
            raise ValueError("library root is not configured")
        return self._library_root.joinpath(*above, name)

    def _import_file(
        self,
        target: LibraryTarget,
        layout: ImportLayout,
        source: Path,
        *,
        item_keys: tuple[str, ...] | None = None,
        pre_staged: dict[tuple[Path, Path], Path] | None = None,
        pre_stage_errors: Mapping[tuple[Path, Path], Exception] | None = None,
        defer_copy: bool = False,
    ) -> Path:
        path, folder_depth = _unit_path(layout)
        destination = self._destination(target, path, source.suffix.lower(), folder_depth)
        self._place_at(
            target,
            destination,
            source,
            item_keys,
            pre_staged=pre_staged,
            pre_stage_errors=pre_stage_errors,
            defer_copy=defer_copy,
        )
        return destination

    def _place_at(
        self,
        target: LibraryTarget,
        destination: Path,
        source: Path,
        item_keys: tuple[str, ...] | None,
        *,
        pre_staged: dict[tuple[Path, Path], Path] | None = None,
        pre_stage_errors: Mapping[tuple[Path, Path], Exception] | None = None,
        defer_copy: bool = False,
    ) -> None:
        self.units.refuse_held(target, path=str(destination))
        self.refuse_foreign(target, destination, item_keys)
        make_folders(destination.parent)
        # Importing what is already there is the same fact stated twice, not a
        # collision: an import re-run over its own result must succeed.
        if same_entry(destination, source):
            return
        key = (source, destination)
        if pre_stage_errors is not None and key in pre_stage_errors:
            raise pre_stage_errors[key]
        if pre_staged is not None and key in pre_staged:
            staged = pre_staged.pop(key)
            commit_pending()
            try:
                os.replace(staged, destination)
            except BaseException:
                staged.unlink(missing_ok=True)
                raise
            return
        if defer_copy and _place is _default_place:
            _place_regular(source, destination, defer_copy=True)
        else:
            _place(source, destination)

    def refuse_foreign(
        self,
        target: LibraryTarget,
        destination: Path,
        item_keys: tuple[str, ...] | None = None,
    ) -> None:
        """Refuse an import that would replace another target's recorded file.

        Placing a file at the destination is only safe on the belief that
        whatever is there is the file this import supersedes, and that belief
        holds only while the destination is unrecorded or recorded for this
        target. Two targets can name one path — the table is unique on
        owner/target/item, and a target's own path is only checked against its
        root folder — and replacing on that state destroys one target's file
        while its record still claims the other's content. Failing the import
        leaves both files intact and names the target to fix, which is
        recoverable; a silent replacement is not.

        The question is who has the path recorded, not whether a file is there:
        a recorded path whose file is missing is the same hazard one step later,
        because the import would hand this file to the other target's record.
        """

        self.refuse_foreign_each(target, (destination,), item_keys)

    def refuse_foreign_each(
        self,
        target: LibraryTarget,
        destinations: Sequence[Path],
        item_keys: tuple[str, ...] | None = None,
        *,
        first: Callable[[Path], None] | None = None,
    ) -> None:
        """:meth:`refuse_foreign` for each destination in turn, after ``first``."""

        holders = self._files.holders_at_each(tuple(map(str, destinations)))
        for destination in destinations:
            if first is not None:
                first(destination)
            held = holders.get(str(destination), ())
            foreign = tuple(dict.fromkeys(other for other, _key in held if other != target))
            if foreign:
                named = ", ".join(self._title_of(other, "another title") for other in foreign)
                raise ValueError(
                    f"destination {destination} is already the recorded file of {named}; "
                    "refusing to replace it"
                )
            if item_keys is not None:
                clashing = {key for _target, key in held}.difference(item_keys)
                self._refuse_sibling_destination(target, destination, clashing)

    def _title_of(self, target: LibraryTarget, unknown: str) -> str:
        """The target as a refusal names it: its title, never its key.

        The owning module's presentation is the title the library shows; stored
        metadata is the fallback for a module that presents nothing.
        """

        module = self._module_for(target.owner)
        if isinstance(module, PresentableModule):
            try:
                return module.presentation(target).title
            except LookupError:
                return unknown
        metadata = None if self._metadata_for is None else self._metadata_for(target)
        return unknown if metadata is None else metadata.title

    def _refuse_sibling_destination(
        self, target: LibraryTarget, destination: Path, clashing: Collection[str]
    ) -> None:
        """Refuse an import that would replace another item's file of this target.

        Configurable naming makes this reachable (ADR-0050): a movie file
        template without an edition token names every edition the same file,
        and a daily template names two same-day episodes alike. Replacing
        would leave the other item's record claiming this import's content, so
        the import fails naming the item instead, and both files stay intact.
        """

        if clashing:
            items = "another item" if len(clashing) == 1 else f"{len(clashing)} other items"
            raise ValueError(
                f"destination {destination} is already the recorded file of "
                f"{items} of {self._title_of(target, 'this title')}; refusing to replace it"
            )

    def _hold(self, record: AcquisitionRecord, failure: ImportFailure) -> AcquisitionRecord:
        """Keep a finished transfer the host could not read or place, and retry it.

        A mount, a permission or a full disk says nothing about the release, so
        failing it would only offer to download the same thing again.
        As in ``_import_each`` it stays grabbed, its items stay live, and every
        poll tries again, as upstream's import-pending queue does.
        """

        self._note_incomplete(record.id, (failure,))
        return self._update(
            replace(
                record,
                message=f"not imported yet, retrying: {failure.reason}",
                import_failures=(failure,),
            )
        )

    def _fail_and_block(self, record: AcquisitionRecord, message: str) -> AcquisitionRecord:
        """Fail a release that can never import and blocklist it for its target.

        Upstream fails such a download and blocklists it through its failed
        download handling, so the next search picks a different release. A
        failed acquisition alone frees its items for the next RSS sync or
        sweep, which would grab the same release again, hourly. The
        transfer and its data stay in the client, as for every failed import
        (ADR-0040 Decision 4).
        """

        block = self._block_release
        entry = None
        if block is not None and record.release is not None:
            entry = entry_for(record, f"Import failed: {message}")
            message = f"{message}; release blocklisted"
        failed = replace(record, state=AcquisitionState.FAILED, message=message, import_failures=())

        def settle() -> AcquisitionRecord:
            # One host write, re-checked under it: a removal or import that
            # settled this record since leaves it untouched and unblocked.
            self._store.require_canonical(record.id)
            current, _layout = self._store.get(record.id)
            if current.state is not AcquisitionState.GRABBED or (
                current.download_client,
                current.handle,
            ) != (record.download_client, record.handle):
                raise _SettledElsewhere(current)
            if block is not None and entry is not None:
                block(entry)
            return self._store.update(failed)

        try:
            updated = self._writes.run(settle)
        except _SettledElsewhere as settled:
            return settled.record
        if self._events is not None:
            self._events.publish(AcquisitionUpdated(updated))
        return updated

    def _update(self, record: AcquisitionRecord) -> AcquisitionRecord:
        if record.state is not AcquisitionState.GRABBED and record.import_failures:
            # What an import could not place is a reason to retry it, and this
            # one is settled.
            record = replace(record, import_failures=())
        current, _layout = self._store.get(record.id)
        if current == record:
            return current
        updated = self._writes.run(lambda: self._store.update(record))
        if self._events is not None:
            self._events.publish(AcquisitionUpdated(updated))
        return updated
