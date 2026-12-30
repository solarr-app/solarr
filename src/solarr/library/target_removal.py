"""Target and managed-file removal service (ADR-0026, ADR-0088, ADR-0091)."""

from __future__ import annotations

import logging
import os
import stat
from collections.abc import Callable, Collection, Generator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from threading import Lock
from time import sleep
from typing import Literal

from solarr.acquisition.upgrades import ItemFileService
from solarr.events import EventBus, TargetRemoved
from solarr.files.records import ItemFile
from solarr.files.subtitle_files import subtitles_of
from solarr.host import WriteCoordinator
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.log_text import counted
from solarr.managed_paths import open_directory_no_follow
from solarr.media import LibraryTarget
from solarr.policy.profiles import QualityProfileService
from solarr.queue import ImportUnfinishedError, UnfinishedImport
from solarr.transaction import commit_pending

logger = logging.getLogger(__name__)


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
