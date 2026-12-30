"""Root folders and host-owned target facts (ADR-0026 Decision 1).

Identification and location are native concepts, not compatibility sidecars: a
native client asking where a series lives on disk deserves an answer for the
same reason an ecosystem tool does. Nothing here reads a media kind — a target
is an opaque owner and key throughout, so no core path branches on what kind of
thing it is describing.
"""

from __future__ import annotations

import logging
import os
import stat
import tempfile
from collections.abc import Callable, Collection, Generator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from functools import partial
from pathlib import Path
from threading import Lock
from time import sleep
from typing import Literal

from sqlalchemy import Engine, select

from solarr.acquisition.upgrades import ItemFileService
from solarr.events import EventBus, TargetMonitoringChanged, TargetRemoved
from solarr.files.records import ItemFile
from solarr.files.subtitle_files import subtitles_of
from solarr.host import WriteCoordinator
from solarr.log_text import counted
from solarr.managed_paths import open_directory_no_follow
from solarr.media import FutureScopedModule, LibraryTarget, PresentableModule
from solarr.policy.profiles import QualityProfileService
from solarr.queue import ImportUnfinishedError, UnfinishedImport
from solarr.storage.details import (
    ItemMonitoring,
    ItemMonitoringStore,
    TargetDetails,
    TargetDetailStore,
)
from solarr.storage.folders import RootFolder, RootFolderStore, normalize_root_path
from solarr.storage.schema import ItemFileRow
from solarr.transaction import commit_pending, store_session

logger = logging.getLogger(__name__)

__all__ = [
    "BulkEditOutcome",
    "BulkTargetEditService",
    "FileRemovalOutcome",
    "LibraryDetailService",
    "MonitoringPresetOutcome",
    "RootFolderService",
    "TargetMonitoringService",
    "TargetRemovalOutcome",
    "TargetRemovalService",
]

MonitoringPreset = Literal["all", "missing", "future", "none"]


@dataclass(frozen=True, slots=True)
class MonitoringPresetOutcome:
    """The catalog and state committed by one target-wide monitoring action."""

    preset: MonitoringPreset
    target_monitored: bool
    item_count: int
    monitored_item_count: int
    missing_item_count: int


class TargetMonitoringService:
    """Apply one monitoring preset to a target's complete current catalog."""

    def __init__(
        self,
        engine: Engine,
        modules: Callable[[], Sequence[PresentableModule]],
        writes: WriteCoordinator,
        events: EventBus | None = None,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self._engine = engine
        self._modules = modules
        self._today = today
        self._writes = writes
        self._events = events
        self._details = TargetDetailStore(engine)
        self._monitoring = ItemMonitoringStore(engine)

    def apply(self, target: LibraryTarget, preset: MonitoringPreset) -> MonitoringPresetOutcome:
        """Resolve and commit the preset while no other in-process write can intervene.

        A :class:`ValueError` refuses ``future`` where the media type has none.
        """

        def run() -> MonitoringPresetOutcome:
            module = self._owning(target)
            item_keys = tuple(item.item.key for item in module.presentation(target).items)
            future: frozenset[str] = frozenset()
            if preset == "future":
                if not isinstance(module, FutureScopedModule):
                    raise ValueError(f"{target.owner} titles have no future items to monitor")
                future = module.future_items(target, self._today())
            with store_session(self._engine) as session, session.begin():
                present = set(
                    session.scalars(
                        select(ItemFileRow.item_key).where(
                            ItemFileRow.owner == target.owner,
                            ItemFileRow.target_key == target.key,
                        )
                    )
                )
                target_monitored = preset != "none"
                states = {
                    key: preset == "all"
                    or (preset == "missing" and key not in present)
                    or key in future
                    for key in item_keys
                }
                existing = self._details.get(target)
                self._details._record(
                    session,
                    TargetDetails(target, monitored=target_monitored)
                    if existing is None
                    else replace(existing, monitored=target_monitored),
                )
                for key, monitored in states.items():
                    self._monitoring._record(session, ItemMonitoring(target, key, monitored))
            return MonitoringPresetOutcome(
                preset,
                target_monitored,
                len(item_keys),
                sum(states.values()),
                sum(key not in present for key in item_keys),
            )

        outcome = self._writes.run(run)
        if self._events is not None:
            self._events.publish(TargetMonitoringChanged(target))
        return outcome

    def _owning(self, target: LibraryTarget) -> PresentableModule:
        for module in self._modules():
            if module.owner == target.owner:
                return module
        raise LookupError(f"no media module owns {target.owner} titles")


def _unusable_root(path: str) -> str | None:
    """Why titles cannot be filed in ``path``, or ``None`` when they can."""

    if "\x00" in path or not os.path.isabs(path):
        return f"{path} is not a full path; start it with /"
    try:
        # Written to rather than asked about: a network share's permissions are
        # the server's, and only a write finds them out. The file has no name.
        with tempfile.TemporaryFile(dir=path):
            return None
    except FileNotFoundError:
        return f"{path} does not exist on this host"
    except NotADirectoryError:
        return f"{path} is not a folder"
    except OSError as error:
        return f"Solarr cannot write in {path}: {error.strerror or error}"


class RootFolderService:
    """Transport-independent root folder lifecycle, written under the coordinator."""

    def __init__(self, store: RootFolderStore, writes: WriteCoordinator) -> None:
        self._store = store
        self._writes = writes

    def add(self, folder: RootFolder) -> RootFolder:
        """Record a folder this host can file titles in, or refuse with the reason.

        Checked here, where the person can still correct it, as upstream's
        ``RootFolderService.Add`` does: a path with a typo was accepted
        and failed days later, at the first import. A folder already
        recorded is not asked again; health reports one that goes away.
        """

        path = normalize_root_path(folder.path)
        # One already recorded is refused as that, whatever its disk says now.
        if (
            path
            and path not in {held.path for held in self._store.list()}
            and (refusal := _unusable_root(path)) is not None
        ):
            raise ValueError(refusal)
        return self.adopt(folder)

    def adopt(self, folder: RootFolder) -> RootFolder:
        """Record a folder another application already files in, as it is.

        A migration runs before its disks are necessarily mounted here.
        """

        return self._writes.run(lambda: self._store.add(folder))

    def rename(self, key: str, name: str | None) -> RootFolder:
        return self._writes.run(lambda: self._store.rename(key, name))

    def remove(self, key: str) -> str:
        return self._writes.run(lambda: self._store.remove(key))

    def get(self, key: str) -> RootFolder:
        return self._store.get(key)

    def list(self) -> tuple[RootFolder, ...]:
        return self._store.list()

    def covering(self, path: str) -> str | None:
        """The key (path) of the stored root folder a path sits under, if any."""

        return self._store.covering(path)


class LibraryDetailService:
    """Where targets live, and what the host monitors."""

    def __init__(
        self,
        details: TargetDetailStore,
        monitoring: ItemMonitoringStore,
        writes: WriteCoordinator,
        events: EventBus | None = None,
        importing: Callable[[LibraryTarget], UnfinishedImport | None] = lambda _target: None,
    ) -> None:
        self._importing = importing
        self._details = details
        self._monitoring = monitoring
        self._writes = writes
        self._events = events

    def record(self, details: TargetDetails, *, created: bool | None = None) -> TargetDetails:
        """Store one target's details, defaulting ``added`` on the host's rule.

        ``created`` is what the caller's write was, not what the transport is:
        when it is stated and the caller said nothing about ``added``, a create
        stamps now — when a target was added is a fact the host knows whether or
        not the client said so — and an update keeps what the target already
        had rather than restamping it. A target being updated that somehow has
        no stored row is stamped too, because the alternative is a record whose
        ``added`` stays unknown forever.

        Omitting ``created`` records ``added`` exactly as given. That is what
        the importers want: an upstream timestamp, or nothing when upstream
        carried none, and never a stamp of when the import happened.
        """

        if created is not None and details.added is None:
            existing = self._details.get(details.target)
            details = replace(
                details,
                added=datetime.now(UTC) if created or existing is None else existing.added,
            )

        def run() -> TargetDetails:
            # An unfinished import has names in the folder recorded now.
            if unfinished := self._importing(details.target):
                held = self._details.get(details.target)
                if held is not None and (held.path, held.root_folder) != (
                    details.path,
                    details.root_folder,
                ):
                    raise ImportUnfinishedError(
                        unfinished.refusal("move the title once that has finished")
                    )
            return self._details.record(details)

        return self._writes.run(run)

    def forget_target(self, target: LibraryTarget) -> None:
        """Drop everything the host knows about one target, items included."""

        def run() -> None:
            self._details.forget(target)
            self._monitoring.forget_target(target)

        self._writes.run(run)

    def get(self, target: LibraryTarget) -> TargetDetails | None:
        return self._details.get(target)

    def set_monitor_new_items(self, target: LibraryTarget, value: bool) -> None:
        """Whether a new group of items a refresh finds starts monitored (ADR-0056)."""

        self._writes.run(lambda: self._details.set_monitor_new_items(target, value))

    def monitor_item(self, target: LibraryTarget, item_key: str, *, monitored: bool) -> None:
        self._writes.run(
            lambda: self._monitoring.record(ItemMonitoring(target, item_key, monitored))
        )
        self._announce(target)

    def set_monitoring(
        self,
        target: LibraryTarget,
        *,
        monitored: bool | None = None,
        items: Mapping[str, bool] | None = None,
    ) -> None:
        """Set what the host monitors for one target, in one critical section.

        The target flag and its item flags are one editorial act — "stop
        watching this series except the finale" is a single decision — so they
        are written together rather than as a burst of requests a reader could
        see half of. ``None`` and an empty mapping both mean "say nothing about
        this", which is what makes repeating the same request a no-op.

        A target flag is recorded even when nothing else about the target is,
        because monitoring is a host-owned fact keyed on the opaque target
        rather than a column of whatever aggregate the media module stores.
        """

        states = dict(items or {})
        if monitored is None and not states:
            return

        def run() -> None:
            if monitored is not None:
                existing = self._details.get(target)
                self._details.record(
                    TargetDetails(target, monitored=monitored)
                    if existing is None
                    else replace(existing, monitored=monitored)
                )
            for item_key, value in states.items():
                self._monitoring.record(ItemMonitoring(target, item_key, value))

        self._writes.run(run)
        self._announce(target)

    def _announce(self, target: LibraryTarget) -> None:
        """Announced after the write, so a reader never refetches the old state."""

        if self._events is not None:
            self._events.publish(TargetMonitoringChanged(target))

    def item_monitored(self, target: LibraryTarget, item_key: str) -> bool | None:
        return self._monitoring.get(target, item_key)

    def monitored_items(self, target: LibraryTarget) -> dict[str, bool]:
        """One target's recorded item flags, keyed by item; unrecorded items are absent."""

        return {state.item_key: state.monitored for state in self._monitoring.list(target)}

    def all_details(self, owner: str | None = None) -> Mapping[LibraryTarget, TargetDetails]:
        """Every stored target's details, or one owner's, keyed by target, in one read."""

        return self._details.by_target(owner)

    def all_monitored_items(
        self, owner: str | None = None
    ) -> Mapping[LibraryTarget, Mapping[str, bool]]:
        """Every recorded item flag, grouped by target, in one read.

        The per-target readers above are what a detail page wants; a list over
        the whole library wants this, because the alternative is a query per
        row and the library is as large as the person's collection.
        """

        return self._monitoring.flags(owner)


FileRemovalStatus = Literal["preserved", "deleted", "already_missing", "failed"]


@dataclass(frozen=True, slots=True)
class PartRemovalOutcome:
    """The physical result for one file of an item."""

    path: str
    status: FileRemovalStatus
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FileRemovalOutcome:
    """The durable and physical result for one managed item file.

    ``status`` and ``error`` sum up ``parts``: failed if any part failed, else
    deleted if any was. ``path`` is the item's header path.
    """

    item: str
    path: str
    record_removed: bool
    status: FileRemovalStatus
    error: str | None = None
    parts: tuple[PartRemovalOutcome, ...] = ()


def _removal_outcome(
    item_file: ItemFile, parts: tuple[PartRemovalOutcome, ...]
) -> FileRemovalOutcome:
    """One item's outcome from its parts', the record not yet forgotten."""

    failed = tuple(part for part in parts if part.status == "failed")
    status: FileRemovalStatus = (
        "failed"
        if failed
        else "deleted"
        if any(part.status == "deleted" for part in parts)
        else "already_missing"
    )
    # With several parts, the error has to say which of them it is about.
    error = "; ".join(
        f"{part.path}: {part.error}" if len(parts) > 1 else f"{part.error}" for part in failed
    )
    return FileRemovalOutcome(
        item_file.item_key, item_file.path, False, status, error or None, parts
    )


#: Told how many of a title's recorded files were handled, and of how many.
FileProgress = Callable[[int, int], None]

#: How long a removal leaves the host write free between two files. The lock is
#: not fair: taken again at once, a write waiting for it could wait for them all.
_BETWEEN_FILES_SECONDS = 0.005


@dataclass(frozen=True, slots=True)
class TargetRemovalOutcome:
    """One target's result, including physical work a caller may need to retry."""

    target: LibraryTarget
    removed: bool
    files: tuple[FileRemovalOutcome, ...] = ()
    error: str | None = None


class TargetRemovalService:
    """The one place that knows what removing a library target means.

    Host-owned facts — the profile assignment, the file projections, the
    location and per-item state — are keyed on a target's opaque owner and key
    rather than on its row, so nothing in the schema takes them with it. Every
    transport goes through :meth:`remove` rather than remembering the step list
    itself, for the reason ``LibraryStore._drop_files`` exists: a transport that
    forgot one call left an orphan a later target reusing the key would inherit,
    and a forgotten assignment is worse than stale — it is invisible, and it
    blocks deleting its profile forever with an error naming a target that is
    gone. Adding a fifth host-owned table is an edit here and nowhere else.
    """

    def __init__(
        self,
        profiles: QualityProfileService,
        item_files: ItemFileService,
        details: LibraryDetailService,
        root_folders: RootFolderService,
        writes: WriteCoordinator,
        owners: Mapping[str, Callable[[LibraryTarget], None]] | None = None,
        events: EventBus | None = None,
        title_of: Callable[[LibraryTarget], str | None] | None = None,
        importing: Callable[[LibraryTarget], UnfinishedImport | None] = lambda _target: None,
        releasing_imports: Callable[[LibraryTarget], AbstractContextManager[Callable[[], None]]]
        | None = None,
    ) -> None:
        """``releasing_imports`` lets a title be removed without its files while
        its import is unfinished (``UnitImports.releasing``)."""

        self._importing = importing
        self._releasing_imports = releasing_imports
        self._profiles = profiles
        self._item_files = item_files
        self._details = details
        self._root_folders = root_folders
        self._writes = writes
        self._owners = dict(owners or {})
        self._events = events
        self._title_of = title_of
        self._removing_lock = Lock()
        #: Titles whose files are being deleted; one twice if two callers ask for it.
        self._removing: list[LibraryTarget] = []

    def removing(self) -> tuple[LibraryTarget, ...]:
        """Titles whose files are being deleted now, some before their records."""

        with self._removing_lock:
            return tuple(self._removing)

    @contextmanager
    def _marked_removing(self, target: LibraryTarget) -> Generator[None]:
        with self._removing_lock:
            self._removing.append(target)
        try:
            yield
        finally:
            with self._removing_lock:
                self._removing.remove(target)

    def _require_no_import(self, target: LibraryTarget, *, deleting_title: bool = False) -> None:
        """Refuse while an import of the title is unfinished (ADR-0091); called
        under the host write, which one begins under.

        ``deleting_title``: the title is being removed with its files.
        """

        if unfinished := self._importing(target):
            then = "remove it once that has finished"
            if deleting_title and unfinished.stuck and self._releasing_imports is not None:
                then += ", or remove the title without its files"
            message = unfinished.refusal(then)
            if self._releasing_imports is None:
                # The offline CLI holds no transfer's lock, so it can end none.
                message += (
                    " in the running app"
                    if unfinished.needs_person
                    else ". A stuck import is cleared through the running app"
                )
            raise ImportUnfinishedError(message)

    def title_of(self, target: LibraryTarget) -> str:
        """What a target is called; empty when nothing can name it."""

        return (self._title_of(target) if self._title_of is not None else None) or ""

    def remove_owned(
        self,
        target: LibraryTarget,
        *,
        delete_files: bool = False,
        on_file: FileProgress | None = None,
    ) -> TargetRemovalOutcome:
        """Remove a target addressed by nothing but its owner and key.

        A caller holding an opaque target — a web client following a link, a
        script reading the combined library — should not have to know which
        media type filed it in order to delete it. The owners are a registry
        supplied at the composition root next to the other per-kind bindings,
        so nothing here reads a media kind and a third media type is one more
        entry rather than a branch.
        """

        drop = self._owners.get(target.owner)
        if drop is None:
            raise LookupError(f"no media module owns targets of kind {target.owner!r}")
        return self.remove(target, drop, delete_files=delete_files, on_file=on_file)

    def remove(
        self,
        target: LibraryTarget,
        remove: Callable[[LibraryTarget], None],
        *,
        delete_files: bool = False,
        on_file: FileProgress | None = None,
    ) -> TargetRemovalOutcome:
        """Remove a library record and every host-owned fact keyed on its target.

        All but its last file go first, each in its own host write (ADR-0088),
        so a title with hundreds of them does not hold every other write.
        ``on_file`` is told before the first file and after each of those,
        outside the write; what it raises stops the removal there, with the
        title and its records kept, and the title unmonitored if a file is gone.
        """

        # Named before the write: once removed, nothing can say what it was.
        title = self.title_of(target)
        unlinked: set[tuple[str, str]] = set()

        # Without its files nothing on disk is touched, so an unfinished import
        # is dropped with the title: the way out when it can never finish.
        release = None if delete_files else self._releasing_imports

        def run() -> TargetRemovalOutcome:
            if drop_imports is None:
                self._require_no_import(target, deleting_title=delete_files)
            outcomes = self._delete_target_files(target, unlinked) if delete_files else ()
            failures = tuple(outcome for outcome in outcomes if outcome.status == "failed")
            if failures:
                return TargetRemovalOutcome(
                    target,
                    False,
                    outcomes,
                    f"{counted(len(failures), 'managed file')} could not be deleted",
                )
            remove(target)
            self._profiles.unassign(target)
            self._item_files.forget_target(target)
            self._details.forget_target(target)
            if drop_imports is not None:
                drop_imports()
            return TargetRemovalOutcome(target, True, outcomes)

        with (
            self._marked_removing(target) if delete_files else nullcontext(),
            nullcontext() if release is None else release(target) as drop_imports,
        ):
            try:
                if delete_files:
                    # Before the first unlink; marked as removing above, so no
                    # import begins after this.
                    self._writes.run(partial(self._require_no_import, target, deleting_title=True))
                    self._unlink_all_but_last(target, unlinked, on_file)
                outcome = self._writes.run(run)
            except Exception:
                if unlinked:
                    self._stop_monitoring(target, len(unlinked))
                raise
        if outcome.removed and self._events is not None:
            self._events.publish(TargetRemoved(target, title))
        return outcome

    def _stop_monitoring(self, target: LibraryTarget, deleted: int) -> None:
        """Keep what a stopped removal deleted from being downloaded again.

        Its records name files that are gone, and the missing-file scan forgets
        them once the title is no longer in :meth:`removing`.
        """

        def run() -> None:
            # Another caller may have removed the title meanwhile.
            if self._details.get(target) is None:
                return
            self._details.set_monitoring(target, monitored=False)
            logger.info(
                "removal of %s/%s stopped with %s deleted; the title is no longer monitored",
                target.owner,
                target.key,
                counted(deleted, "file"),
            )

        self._writes.run(run)

    def remove_many(
        self, targets: Sequence[LibraryTarget], *, delete_files: bool = False
    ) -> tuple[TargetRemovalOutcome, ...]:
        """Remove unique targets independently and preserve every target's result."""

        if not targets:
            raise ValueError("bulk removal needs at least one target")
        if len(set(targets)) != len(targets):
            raise ValueError("bulk removal names a target twice")
        outcomes: list[TargetRemovalOutcome] = []
        for target in targets:
            try:
                outcomes.append(self.remove_owned(target, delete_files=delete_files))
            except (LookupError, OSError, ValueError, ImportUnfinishedError) as error:
                outcomes.append(TargetRemovalOutcome(target, False, error=str(error)))
        return tuple(outcomes)

    def remove_item_file(
        self, target: LibraryTarget, item: str, *, delete_file: bool = False
    ) -> FileRemovalOutcome:
        """Forget one record, deleting its managed file first only when requested."""

        def run() -> FileRemovalOutcome:
            self._require_no_import(target)
            item_file = self._item_files.get(target, item)
            if item_file is None:
                raise LookupError("no file is recorded for this item")
            if not delete_file:
                self._item_files.forget(target, item)
                kept = tuple(PartRemovalOutcome(path, "preserved") for path in item_file.all_paths)
                return FileRemovalOutcome(item, item_file.path, True, "preserved", parts=kept)
            outcome = self._delete_item_file(target, item_file, allow_target_siblings=False)
            if outcome.status != "failed":
                self._item_files.forget(target, item)
                return replace(outcome, record_removed=True)
            self._keep_survivors(item_file, outcome)
            return outcome

        return self._writes.run(run)

    def remove_superseded(self, target: LibraryTarget, recorded: str) -> bool:
        """Unlink a file an import superseded once no record names it any more.

        Upgrade replacement, not a removal request (ADR-0050 Decision 6): the
        caller holds the host write and has already recorded the new file, so
        ``recorded`` was this target's managed file and is now nobody's. The
        same containment and no-follow rules as an explicit deletion apply.
        Returns whether a file was unlinked; raises when it may not be.
        """

        if self._item_files.at_path(recorded):
            raise ValueError(f"managed file path is still recorded: {recorded!r}")
        return self._unlink_authorized(target, recorded)

    def remove_subtitles(self, target: LibraryTarget, recorded: str) -> list[str]:
        """Unlink the subtitle files of the video at ``recorded`` (ADR-0069).

        The caller holds the host write and has decided the video is gone or
        replaced. Each file is unlinked under the same containment and
        no-follow rules as the video; one that cannot be is logged and named
        in the returned notes, and never fails the caller.
        """

        problems: list[str] = []
        for subtitle in subtitles_of(Path(recorded)):
            try:
                self._unlink_authorized(target, str(subtitle))
            except (LookupError, OSError, ValueError) as error:
                logger.warning("subtitle file %s was not removed: %s", subtitle, error)
                problems.append(f"subtitle file {subtitle} was not removed: {error}")
        return problems

    def _unlink_all_but_last(
        self,
        target: LibraryTarget,
        unlinked: set[tuple[str, str]],
        on_file: FileProgress | None,
    ) -> None:
        """Unlink all but the last of a title's files, one host write at a time.

        Every part of every item is a file of its own, one named by two items
        counted once. The last goes with the title in the pass that follows, so
        a title with one file leaves no gap for an import to land in. Every
        record stays: one forgotten here would make its item look missing, and
        an automatic search could download it again before the title is gone.
        The missing-file scan leaves a title in :meth:`removing` alone for the
        same reason. What fails is left to that pass too, which tries it again
        and reports it. Adds the item and path of each file to ``unlinked`` as
        it goes, which says what is gone if this stops midway.
        """

        recorded: dict[str, str] = {}
        for item_file in self._item_files.list(target):
            for path in item_file.all_paths:
                recorded.setdefault(path, item_file.item_key)
        report = on_file or (lambda _done, _total: None)
        report(0, len(recorded))
        checked: dict[str, tuple[tuple[str, ...], bool]] = {}
        for done, (path, item) in enumerate(tuple(recorded.items())[:-1], start=1):
            if self._writes.run(partial(self._unlink_recorded, target, item, path, checked)):
                unlinked.add((item, path))
            report(done, len(recorded))
            sleep(_BETWEEN_FILES_SECONDS)

    def _unlink_recorded(
        self,
        target: LibraryTarget,
        item: str,
        path: str,
        checked: dict[str, tuple[tuple[str, ...], bool]],
    ) -> bool:
        """Unlink one file unless an import replaced it since it was listed.

        Before an item's first file goes, all of its parts are checked for
        another title sharing them; ``checked`` remembers each item's parts and
        whether they passed, so they are not all checked again for every one of
        them. A refused item is left to the final pass.
        """

        current = self._item_files.get(target, item)
        if current is None or path not in current.all_paths:
            return False
        paths = current.all_paths
        previous = checked.get(item)
        if previous is None or previous[0] != paths:
            _referenced, refused = self._sharing(target, current, allow_target_siblings=True)
            previous = checked[item] = (paths, not refused)
        if not previous[1]:
            return False
        # Another host write may have come between: the part is looked at again.
        try:
            references = self._other_references(target, item, path, allow_target_siblings=True)
        except ValueError:
            return False
        return self._delete_file(target, path, referenced=bool(references)).status == "deleted"

    def _delete_target_files(
        self, target: LibraryTarget, unlinked: set[tuple[str, str]]
    ) -> tuple[FileRemovalOutcome, ...]:
        """Delete what is left of a title's files, inside its final host write.

        Records are forgotten one by one only when a file failed and the title
        stays; otherwise they go with it. A record forgotten before the next
        unlink is a commit of its own, which rebuilds the title's summary, and
        every other write waits for all of them.
        """

        outcomes: list[FileRemovalOutcome] = []
        kept: list[tuple[ItemFile, FileRemovalOutcome]] = []
        handled: set[str] = set()
        for item_file in self._item_files.list(target):
            item = item_file.item_key
            outcome = self._delete_item_file(
                target, item_file, allow_target_siblings=True, handled=handled, unlinked=unlinked
            )
            unlinked.update((item, part.path) for part in outcome.parts if part.status == "deleted")
            if outcome.status == "failed":
                kept.append((item_file, outcome))
            else:
                handled.add(item)
                outcome = replace(outcome, record_removed=True)
            outcomes.append(outcome)
        if kept:
            for item in handled:
                self._item_files.forget(target, item)
            for item_file, outcome in kept:
                self._keep_survivors(item_file, outcome)
        return tuple(outcomes)

    def _delete_item_file(
        self,
        target: LibraryTarget,
        item_file: ItemFile,
        *,
        allow_target_siblings: bool,
        handled: Collection[str] = (),
        unlinked: Collection[tuple[str, str]] = (),
    ) -> FileRemovalOutcome:
        """Delete every part of one item, or none of them when one is shared.

        A part that fails does not stop the others. ``handled`` items of the
        title no longer count as naming a part, and a part ``unlinked`` earlier
        in this removal is reported deleted.
        """

        item = item_file.item_key
        referenced, refused = self._sharing(
            target, item_file, allow_target_siblings=allow_target_siblings, handled=handled
        )
        parts: list[PartRemovalOutcome] = []
        for path in item_file.all_paths:
            if path in refused:
                part = PartRemovalOutcome(path, "failed", refused[path])
            elif refused:
                part = PartRemovalOutcome(path, "preserved")
            else:
                part = self._delete_file(target, path, referenced=referenced[path])
            if part.status != "failed" and (item, path) in unlinked:
                part = replace(part, status="deleted")
            parts.append(part)
        return _removal_outcome(item_file, tuple(parts))

    def _sharing(
        self,
        target: LibraryTarget,
        item_file: ItemFile,
        *,
        allow_target_siblings: bool,
        handled: Collection[str] = (),
    ) -> tuple[dict[str, bool], dict[str, str]]:
        """Which of an item's parts other records name, and which may not go.

        A record of the title that names one of them must be free to lose its
        own parts too, and so on through the records naming those: one that is
        refused keeps everything it names.
        """

        item = item_file.item_key
        referenced: dict[str, bool] = {}
        refused: dict[str, str] = {}
        pending: list[ItemFile] = []
        for path in item_file.all_paths:
            try:
                references = self._other_references(
                    target,
                    item,
                    path,
                    allow_target_siblings=allow_target_siblings,
                    handled=handled,
                )
                referenced[path] = bool(references)
                pending.extend(references)
            except (LookupError, OSError, ValueError) as error:
                refused[path] = str(error)
        if refused:
            return referenced, refused
        items = {item}
        paths = set(item_file.all_paths)
        try:
            while pending:
                sibling = pending.pop()
                if sibling.item_key in items:
                    continue
                items.add(sibling.item_key)
                for path in sibling.all_paths:
                    if path not in paths:
                        paths.add(path)
                        pending.extend(
                            self._other_references(
                                target,
                                sibling.item_key,
                                path,
                                allow_target_siblings=True,
                                handled=handled,
                            )
                        )
        except (LookupError, OSError, ValueError) as error:
            refused = {path: str(error) for path, shared in referenced.items() if shared}
        return referenced, refused

    def _keep_survivors(self, item_file: ItemFile, outcome: FileRemovalOutcome) -> None:
        """Flag what a failed removal did delete; the record keeps every part.

        Not as lost, or the item would be downloaded again (ADR-0091).
        """

        gone = {
            part.path for part in outcome.parts if part.status in ("deleted", "already_missing")
        }
        self._item_files.mark_parts_missing(
            item_file.target,
            item_file.item_key,
            gone | {part.path for part in item_file.all_parts if part.missing},
            lost=False,
        )

    def _other_references(
        self,
        target: LibraryTarget,
        item: str,
        recorded: str,
        *,
        allow_target_siblings: bool,
        handled: Collection[str] = (),
    ) -> tuple[ItemFile, ...]:
        """The other records naming ``recorded``; raises when one of them holds it."""

        references = tuple(
            existing
            for existing in self._item_files.at_path(recorded)
            if existing.target != target
            or (existing.item_key != item and existing.item_key not in handled)
        )
        if any(reference.target != target for reference in references) or (
            references and not allow_target_siblings
        ):
            raise ValueError(f"managed file path is shared by another record: {recorded!r}")
        return references

    def _delete_file(
        self, target: LibraryTarget, recorded: str, *, referenced: bool
    ) -> PartRemovalOutcome:
        try:
            removed = self._unlink_authorized(target, recorded)
            if not referenced:
                # While a sibling item still names the file, its own turn
                # takes the subtitles. One left behind is logged; the video
                # is gone, so the outcome is still the video's.
                self.remove_subtitles(target, recorded)
            return PartRemovalOutcome(recorded, "deleted" if removed else "already_missing")
        except (LookupError, OSError, ValueError) as error:
            return PartRemovalOutcome(recorded, "failed", str(error))

    def _unlink_authorized(self, target: LibraryTarget, recorded: str) -> bool:
        """Unlink below an opened root without following mutable descendant links."""
        # Stored state that precedes this effect is durable before it.
        commit_pending()

        details = self._details.get(target)
        if details is None or details.root_folder is None or details.path is None:
            raise ValueError("target has no complete managed library path")
        root = Path(self._root_folders.get(details.root_folder).path)
        target_path = Path(details.path)
        candidate = Path(recorded)
        if not root.is_absolute() or not target_path.is_absolute() or not candidate.is_absolute():
            raise ValueError("managed library paths must be absolute")
        resolved_root = root.resolve(strict=False)
        try:
            target_parts = target_path.relative_to(root).parts
            file_parts = candidate.relative_to(target_path).parts
        except ValueError:
            raise ValueError(
                f"recorded file is outside the managed target path: {recorded!r}"
            ) from None
        if not file_parts or ".." in target_parts or ".." in file_parts:
            raise ValueError(f"recorded file is outside the managed target path: {recorded!r}")
        directory_parts = (*target_parts, *file_parts[:-1])
        descriptor = open_directory_no_follow(resolved_root)
        try:
            for part in directory_parts:
                next_descriptor = os.open(
                    part,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=descriptor,
                )
                os.close(descriptor)
                descriptor = next_descriptor
            name = file_parts[-1]
            try:
                file_stat = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            except FileNotFoundError:
                return False
            if stat.S_ISLNK(file_stat.st_mode):
                raise ValueError(f"refusing symlinked managed file path: {recorded!r}")
            if not stat.S_ISREG(file_stat.st_mode):
                raise ValueError(f"managed file path is not a regular file: {recorded!r}")
            os.unlink(name, dir_fd=descriptor)
            return True
        except FileNotFoundError:
            return False
        finally:
            os.close(descriptor)


@dataclass(frozen=True, slots=True)
class BulkEditOutcome:
    """What one target in a bulk edit ended up doing."""

    target: LibraryTarget
    applied: bool
    error: str | None = None


class BulkTargetEditService:
    """One editorial decision applied to many targets at once.

    The reason this is a host operation rather than a loop in a client: a user
    selecting forty series and switching them to a profile means one decision,
    and a client applying it as forty requests can be interrupted halfway with
    no record of which half. Here the whole selection runs inside a single
    critical section of the write coordinator, so no other writer interleaves
    with it and no reader sees a partially applied batch commit alongside
    somebody else's edit.

    It is not one transaction: a target the host does not own cannot be edited,
    and refusing the other thirty-nine because one link was stale would be a
    worse answer than applying them and saying which one failed. Every target
    is reported, applied or not, and the caller decides what to do about it.
    """

    def __init__(
        self,
        details: LibraryDetailService,
        profiles: QualityProfileService,
        owned: Callable[[LibraryTarget], bool],
        writes: WriteCoordinator,
    ) -> None:
        self._details = details
        self._profiles = profiles
        self._owned = owned
        self._writes = writes

    def apply(
        self,
        targets: Sequence[LibraryTarget],
        *,
        monitored: bool | None = None,
        profile: str | None = None,
        unassign_profile: bool = False,
    ) -> tuple[BulkEditOutcome, ...]:
        """Apply one monitoring value, one profile assignment, or both.

        ``None`` says nothing, exactly as it does for a single target: omitting
        ``monitored`` edits only the profile, and omitting both is refused
        rather than answered with a list of targets nothing happened to.
        Clearing an assignment is ``unassign_profile``, because "use the
        default again" is a different act from "leave the assignment alone".
        """

        if not targets:
            raise ValueError("bulk edit needs at least one target")
        if monitored is None and profile is None and not unassign_profile:
            raise ValueError("bulk edit states no change")
        if profile is not None and unassign_profile:
            raise ValueError("bulk edit cannot both assign and unassign a profile")
        if len(set(targets)) != len(targets):
            raise ValueError("bulk edit names a target twice")

        def run() -> tuple[BulkEditOutcome, ...]:
            if profile is not None:
                try:
                    stored_profile = self._profiles.get(profile)
                except LookupError:
                    stored_profile = None
                if stored_profile is not None:
                    checked_owners: set[str] = set()
                    for target in targets:
                        if target.owner in checked_owners:
                            continue
                        try:
                            self._profiles.validate_domain(target, stored_profile)
                        except LookupError:
                            checked_owners.add(target.owner)
                            continue
                        except ValueError:
                            if self._owned(target):
                                raise
                            continue
                        checked_owners.add(target.owner)
            outcomes: list[BulkEditOutcome] = []
            for target in targets:
                outcomes.append(self._one(target, monitored, profile, unassign_profile))
                # Each target commits on its own: one reported as applied
                # stays applied whatever a later target does (ADR-0076).
                commit_pending()
            return tuple(outcomes)

        return self._writes.run(run)

    def _one(
        self,
        target: LibraryTarget,
        monitored: bool | None,
        profile: str | None,
        unassign_profile: bool,
    ) -> BulkEditOutcome:
        if not self._owned(target):
            return BulkEditOutcome(target, False, f"no media module owns {target.owner} titles")
        try:
            if profile is not None:
                self._profiles.assign(target, profile)
            elif unassign_profile:
                self._profiles.unassign(target)
            if monitored is not None:
                self._details.set_monitoring(target, monitored=monitored)
        except (LookupError, ValueError) as error:
            return BulkEditOutcome(target, False, str(error))
        return BulkEditOutcome(target, True)
