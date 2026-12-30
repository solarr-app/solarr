"""Publish an import unit of several files so a crash never mixes its records (ADR-0091).

A unit is ``begin``-ed (its journal entry is committed before any byte is
written), ``stage``-d under temporary names beside its destinations (slow, so
outside the write lock), ``publish``-ed under the destinations' names, and
``retire``-d by unlinking the files it superseded. ``reconcile`` finishes or
undoes whatever an earlier attempt left open. Every method takes the write
coordinator itself and commits as it goes, so none may be called inside it.
"""

from __future__ import annotations

import logging
import os
import stat
from collections.abc import Callable, Collection, Generator, Iterable, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from solarr.files.library_folders import make_folders
from solarr.host import WriteCoordinator
from solarr.managed_paths import (
    copy_regular,
    fsync_where_supported,
    open_directory_no_follow,
    staged_name,
    unavailable_root,
)
from solarr.media import LibraryTarget, PartRole
from solarr.storage.files import ItemFileStore
from solarr.storage.import_journal import (
    ImportJournalStore,
    JournalEntry,
    JournalPart,
    ManualInventory,
    PartIdentity,
    SupersededPart,
    decode_inventory,
    path_key,
)
from solarr.transaction import commit_pending, in_write_scope

__all__ = [
    "CommitStep",
    "ImportPublisher",
    "PlannedPart",
    "PublicationRefusedError",
    "RootUnavailableError",
    "Settlement",
]

logger = logging.getLogger(__name__)

#: Writes the unit's records and its acquisition's state from the entry, in the
#: transaction that moves the entry to ``retiring``. It must not commit.
type CommitStep = Callable[[JournalEntry], None]

#: Stands for a name that holds something other than a regular file.
_NOT_A_FILE = PartIdentity(-1, -1)


class PublicationRefusedError(ValueError):
    """A unit that must not be published; nothing of it was."""


class RootUnavailableError(OSError):
    """The root folder looks unmounted: nothing was changed."""


@dataclass(frozen=True, slots=True)
class PlannedPart:
    """One file of a unit to publish."""

    source: Path
    destination: Path
    role: PartRole = "primary"
    position: int = 0


@dataclass(frozen=True, slots=True)
class Settlement:
    """Where an entry got to, and what became of the files it superseded."""

    entry: JournalEntry
    removed: tuple[str, ...] = ()
    #: One note for each superseded file that could not be removed.
    problems: tuple[str, ...] = ()


class ImportPublisher:
    def __init__(
        self,
        journal: ImportJournalStore,
        files: ItemFileStore,
        writes: WriteCoordinator,
        target_exists: Callable[[LibraryTarget], bool],
        busy: Callable[[LibraryTarget], str | None] = lambda _target: None,
    ) -> None:
        """``busy`` says why the title's files may not be replaced just now."""

        self._journal = journal
        self._files = files
        self._writes = writes
        self._target_exists = target_exists
        self._busy = busy

    def begin(
        self,
        target: LibraryTarget,
        item_keys: Sequence[str],
        acquisition_id: str,
        root: Path,
        parts: Sequence[PlannedPart],
        inventory: ManualInventory | None = None,
    ) -> JournalEntry:
        """Commit a ``staging`` entry naming every temporary and destination file.

        What the items have recorded now is what the unit supersedes. Refuses a
        unit whose parts share a destination, or whose destination another
        item records or holds a file the unit does not replace, before anything
        is written. An ``inventory`` makes it a manual import's entry, under
        ``acquisition_id`` as its own key.
        """

        self._require_outside_write()
        if not item_keys or not any(part.role == "primary" for part in parts):
            raise ValueError("a unit needs items and a primary file")
        if len({part.position for part in parts}) != len(parts):
            raise ValueError("a unit's files need distinct positions")
        if len({path_key(str(part.destination)) for part in parts}) != len(parts):
            raise PublicationRefusedError("two files of this import would take one name")
        for part in parts:
            # An otherwise empty root would look unmounted once it is taken away.
            if len(_below(part.destination, root)) == 1:
                raise PublicationRefusedError(
                    f"{part.destination} is directly in the root folder, not in a title's folder"
                )

        def run() -> JournalEntry:
            if not self._target_exists(target):
                raise LookupError("the title this import is for is no longer in the library")
            # Asked in the write that commits the entry: whatever starts after
            # it finds the entry and refuses.
            if reason := self._busy(target):
                raise PublicationRefusedError(reason)
            superseded = self._recorded(target, item_keys)
            # An empty root with files on record is an unmounted drive. A first
            # import into an empty one is not.
            if not root.is_dir() or (superseded and unavailable_root(root)):
                raise RootUnavailableError(f"root folder {root} is not available")
            elsewhere = self._recorded_elsewhere(
                target,
                item_keys,
                [str(part.destination) for part in parts] + [old.path for old in superseded],
            )
            for part in parts:
                if not stat.S_ISREG(os.lstat(part.source).st_mode):
                    raise PublicationRefusedError(f"not a regular file: {part.source}")
                if str(part.destination) in elsewhere:
                    raise PublicationRefusedError(
                        f"destination {part.destination} is already the recorded file of "
                        "another item; refusing to replace it"
                    )
                # Refused here too, before the files are copied beside it: the
                # part's source stands for the staged file it will become.
                if not self._may_take(
                    elsewhere,
                    superseded,
                    str(part.destination),
                    _look(part.destination),
                    _look(part.source),
                ):
                    raise PublicationRefusedError(_in_the_way(part.destination))
            # Before the entry exists, so that its root is never found empty
            # once it does, which recovery would take for unmounted.
            _make_folders(root, {part.destination.parent for part in parts})
            return self._journal.create(
                target,
                item_keys,
                acquisition_id,
                str(root),
                tuple(
                    JournalPart(
                        str(part.source),
                        str(staged_name(part.destination)),
                        str(part.destination),
                        part.role,
                        part.position,
                    )
                    for part in sorted(parts, key=lambda part: part.position)
                ),
                superseded,
                inventory,
            )

        return self._writes.run(run)

    def stage(self, entry: JournalEntry) -> JournalEntry:
        """Put every file under its temporary name, durably, and note its identity.

        A hard link where the source shares the destination's filesystem, else a
        copy. An error undoes the unit (``rolled_back``).
        """

        self._require_outside_write()
        entry = self._journal.get(entry.id)
        if entry.phase != "staging":
            raise ValueError(f"import journal entry is {entry.phase}; it cannot be staged")
        root = Path(entry.root_path)
        try:
            identities: dict[int, PartIdentity] = {}
            for part in entry.parts:
                identities[part.position] = _stage(
                    root, Path(part.source), Path(part.staged), Path(part.destination)
                )
            _sync(root, (Path(part.staged).parent for part in entry.parts))
            return self._writes.run(lambda: self._journal.record_staged(entry.id, identities))
        except Exception as error:
            reason = str(error)
            self._writes.run(lambda: self._abandon(entry, reason))
            raise

    def publish(
        self,
        entry: JournalEntry,
        commit: CommitStep,
        check: Callable[[JournalEntry], None] | None = None,
    ) -> JournalEntry:
        """Publish the destinations and commit the records; the entry is then ``retiring``.

        ``check`` runs first, under the write lock, and only reads: raising
        there, like a destination holding a file the unit does not replace,
        rolls the unit back and is raised on. From ``publishing`` on nothing
        rolls back; an error leaves the entry for ``reconcile``, and a file
        that cannot be accounted for leaves it ``unresolved``.
        """

        self._require_outside_write()
        refused: list[Exception] = []

        def run() -> JournalEntry:
            current = self._journal.get(entry.id)
            if current.phase != "staging" or any(part.identity is None for part in current.parts):
                raise ValueError("only a staged import can be published")
            root = Path(current.root_path)
            if reason := unavailable_root(root):
                raise RootUnavailableError(reason)
            try:
                self._revalidate(current)
                if check is not None:
                    check(current)
            except Exception as error:  # noqa: BLE001 -- raised once the rollback commits
                refused.append(error)
                self._abandon(current, str(error))
                return current
            current = self._journal.advance(current.id, "publishing")
            commit_pending()
            return self._forward(current, commit)

        published = self._run_noting_failure(entry, run)
        if refused:
            raise refused[0]
        return published

    def retire(self, entry: JournalEntry) -> Settlement:
        """Unlink the superseded files and close the entry as ``done``.

        A file is unlinked only while no record names it and it is still the
        one the unit found. What cannot be unlinked is noted and left.
        """

        self._require_outside_write()

        def run() -> Settlement:
            current = self._journal.get(entry.id)
            if not current.is_open:
                return Settlement(current)
            if current.phase != "retiring":
                raise ValueError(f"import journal entry is {current.phase}; it cannot be retired")
            root = Path(current.root_path)
            if unavailable_root(root):
                return Settlement(current)
            _drop_leftover_names(current)
            # On a mount that aliases names, an old name can be the new file's.
            removed: list[str] = []
            problems: list[str] = []
            absent: list[str] = []
            superseded = current.superseded
            try:
                published = {_look(part.destination) for part in current.parts}
            except OSError as error:
                # Without them no old name is known to be safe to unlink.
                logger.warning("superseded files were not removed: %s", error)
                problems.append(f"superseded files were not removed: {error}")
                published, superseded = set[PartIdentity | None](), ()
            for old in superseded:
                if old.identity is None or self._files.targets_at(old.path):
                    continue
                try:
                    found = _look(old.path)
                    if found is None:
                        absent.append(old.path)
                    if found != old.identity or found in published:
                        continue
                    if os.path.islink(old.path):
                        # As a single-file upgrade leaves it (ADR-0045).
                        raise ValueError("it is a symbolic link")
                    _unlink(root, Path(old.path))
                    removed.append(old.path)
                except (OSError, ValueError) as error:
                    logger.warning("superseded file %s was not removed: %s", old.path, error)
                    problems.append(f"superseded file {old.path} was not removed: {error}")
            # A new file gone too means the title's folder is not all there, as
            # with one of its mounts away: absent then does not mean removed.
            # The entry still closes, since an open one blocks removing the title.
            if absent and None in published:
                logger.info(
                    "replaced files of import %s could not be checked: %s",
                    current.acquisition_id,
                    ", ".join(absent),
                )
                problems.append("the replaced files could not be checked and may still be there")
            closed = self._journal.advance(current.id, "done", "; ".join(problems))
            return Settlement(closed, tuple(removed), tuple(problems))

        return self._run_noting_failure(entry, run)

    def reconcile(self, entry: JournalEntry, commit: CommitStep) -> Settlement:
        """Take an open entry as far as the disk allows.

        ``staging`` is undone, ``publishing`` and ``unresolved`` go forward and
        ``retiring`` finishes. Nothing changes while the root folder is away.
        """

        self._require_outside_write()

        def run() -> JournalEntry:
            current = self._journal.get(entry.id)
            if not current.is_open or unavailable_root(Path(current.root_path)):
                return current
            if current.phase == "staging":
                return self._roll_back(current, "interrupted before publishing")
            if current.phase == "retiring":
                return current
            return self._forward(current, commit)

        current = self._run_noting_failure(entry, run)
        return self.retire(current) if current.phase == "retiring" else Settlement(current)

    def _run_noting_failure[Result](
        self, entry: JournalEntry, operation: Callable[[], Result]
    ) -> Result:
        """``operation`` as one host write; an error that leaves the entry
        ``publishing`` or ``retiring`` is kept as its message."""

        try:
            return self._writes.run(operation)
        except Exception as error:
            reason = str(error) or type(error).__name__
            try:
                self._writes.run(lambda: self._journal.note_failure(entry.id, reason))
            except Exception:
                logger.exception("could not note why an import is unfinished")
            raise

    def _forward(self, entry: JournalEntry, commit: CommitStep) -> JournalEntry:
        """Publish what is left of a ``publishing`` or ``unresolved`` entry."""

        root = Path(entry.root_path)
        if not self._target_exists(entry.target):
            return self._unresolve(entry, "the title is no longer in the library")
        if entry.inventory_json is not None:
            # Before a file moves: without it nothing could be recorded.
            try:
                decode_inventory(entry.inventory_json)
            except ValueError:
                return self._unresolve(entry, "the import's stored details cannot be read")
        # Every part is judged before any is touched: an unresolved unit is
        # left exactly as it was found.
        # Asked once: only a commit records anything, and this write makes it last.
        elsewhere = self._elsewhere_of(entry)
        for part in entry.parts:
            if self._step(entry, part, elsewhere) is None:
                return self._unresolve(entry, _unaccounted(part))
        if entry.phase == "unresolved":
            entry = self._journal.advance(entry.id, "publishing")
            commit_pending()
        for part in entry.parts:
            match self._step(entry, part, elsewhere):
                case "place" | "replace" as step:
                    if not _publish(
                        root,
                        Path(part.staged),
                        Path(part.destination),
                        replacing=step == "replace",
                    ) and (_look(part.destination) != part.identity):
                        # One took the name since it was judged.
                        return self._unresolve(entry, _unaccounted(part))
                    # The staged name too, where linking left it beside the other.
                    _drop(root, Path(part.staged))
                case "placed":
                    _drop(root, Path(part.staged))
                case None:
                    return self._unresolve(entry, _unaccounted(part))
        # The new names are durable before anything says they are there.
        _sync(root, (Path(part.destination).parent for part in entry.parts))
        # One transaction: nothing has been written since the last commit, and
        # the run that ends next commits the records and the phase together.
        commit(entry)
        return self._journal.advance(entry.id, "retiring")

    def _step(
        self, entry: JournalEntry, part: JournalPart, elsewhere: Collection[str]
    ) -> Literal["placed", "place", "replace"] | None:
        """What publishing ``part`` still takes, or None when the disk does not say.

        The destination decides first. Holding the staged identity, it is the
        staged file's inode, so those bytes are there, whether a replace put
        them there or the two were already links of one file. ``place`` takes a
        free name and ``replace`` the superseded file holding it.
        """

        found = _look(part.destination)
        if found == part.identity:
            return "placed"
        if (
            _look(part.staged) == part.identity
            and part.destination not in elsewhere
            and self._may_take(
                elsewhere,
                entry.superseded,
                part.destination,
                found,
                part.identity,
            )
        ):
            return "place" if found is None else "replace"
        return None

    def _may_take(
        self,
        elsewhere: Collection[str],
        superseded: Sequence[SupersededPart],
        destination: str,
        found: PartIdentity | None,
        own: PartIdentity | None,
    ) -> bool:
        """Whether a unit's file may take ``destination``, which holds ``found``:
        nothing, the file ``own`` itself, or one this unit alone supersedes."""

        if found is None or found == own:
            return True
        return any(
            old.identity == found
            and path_key(old.path) == path_key(destination)
            and old.path not in elsewhere
            for old in superseded
        )

    def _revalidate(self, entry: JournalEntry) -> None:
        if not self._target_exists(entry.target):
            raise LookupError("the title this import is for is no longer in the library")
        elsewhere = self._elsewhere_of(entry)
        for part in entry.parts:
            step = self._step(entry, part, elsewhere)
            if step != "placed" and _look(part.staged) != part.identity:
                raise PublicationRefusedError(f"staged file {part.staged} changed or is gone")
            if step is None:
                raise PublicationRefusedError(_in_the_way(part.destination))

    def _recorded(
        self, target: LibraryTarget, item_keys: Sequence[str]
    ) -> tuple[SupersededPart, ...]:
        paths: dict[str, None] = {}
        for key in item_keys:
            if (record := self._files.get(target, key)) is not None:
                paths.update(dict.fromkeys(record.all_paths))
        found = ((path, _look(path)) for path in paths)
        return tuple(
            SupersededPart(path, None if identity == _NOT_A_FILE else identity)
            for path, identity in found
        )

    def _recorded_elsewhere(
        self, target: LibraryTarget, item_keys: Sequence[str], paths: Sequence[str]
    ) -> frozenset[str]:
        """Those of ``paths`` a record of another title or item names."""

        return frozenset(
            path
            for path, holders in self._files.holders_at_each(paths).items()
            if any(other != target or key not in item_keys for other, key in holders)
        )

    def _elsewhere_of(self, entry: JournalEntry) -> frozenset[str]:
        return self._recorded_elsewhere(
            entry.target,
            entry.item_keys,
            [part.destination for part in entry.parts] + [old.path for old in entry.superseded],
        )

    def _unresolve(self, entry: JournalEntry, message: str) -> JournalEntry:
        if (entry.phase, entry.message) == ("unresolved", message):
            return entry
        logger.warning("import %s needs a person: %s", entry.acquisition_id, message)
        return self._journal.advance(entry.id, "unresolved", message)

    def _abandon(self, entry: JournalEntry, reason: str) -> None:
        """Undo a unit that failed before publishing, as far as the disk allows now.

        What cannot be undone keeps ``reason``, so the open entry says why.
        """

        if unavailable_root(Path(entry.root_path)):
            self._journal.note_failure(entry.id, reason)
            return
        try:
            current = self._journal.get(entry.id)
            if current.phase == "staging":
                self._roll_back(entry, reason)
            elif not current.is_open:
                # Undone by someone else while this attempt still wrote.
                _discard(entry)
        except Exception:
            logger.exception("an unfinished import was left for recovery")
            try:
                self._journal.note_failure(entry.id, reason)
            except Exception:
                logger.exception("could not note why an import is unfinished")

    def _roll_back(self, entry: JournalEntry, reason: str) -> JournalEntry:
        _discard(entry)
        return self._journal.advance(entry.id, "rolled_back", reason)

    @staticmethod
    def _require_outside_write() -> None:
        if in_write_scope():
            raise RuntimeError("import publication commits its own writes; call it outside one")


def left_behind(entry: JournalEntry) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The published destinations and the temporary files of an open entry.

    What cannot be looked at, as with its root folder away, counts as there.
    """

    away = unavailable_root(Path(entry.root_path)) is not None

    def published(part: JournalPart) -> bool:
        try:
            return away or (part.identity is not None and _look(part.destination) == part.identity)
        except OSError:
            return True

    return (
        tuple(part.destination for part in entry.parts if published(part)),
        tuple(part.staged for part in entry.parts if away or os.path.lexists(part.staged)),
    )


def _in_the_way(destination: str | Path) -> str:
    return f"destination {destination} holds a file this import does not replace"


def _unaccounted(part: JournalPart) -> str:
    return (
        f"cannot publish {part.destination}: it holds another file, "
        "or the staged file is gone or changed"
    )


def _below(path: Path, root: Path) -> tuple[str, ...]:
    """The segments of ``path`` under ``root``, refusing anything outside it."""

    if not path.is_absolute() or ".." in path.parts or not path.is_relative_to(root):
        raise ValueError(f"managed file is outside its root folder: {path}")
    return path.relative_to(root).parts


@contextmanager
def _folder(root: Path, folder: Path) -> Generator[int]:
    """``folder`` under ``root``, following no link below the root (ADR-0045)."""

    parts = () if folder == root else _below(folder, root)
    descriptor = open_directory_no_follow(root.resolve().joinpath(*parts))
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def _sync(root: Path, folders: Iterable[Path]) -> None:
    for folder in dict.fromkeys(folders):
        with _folder(root, folder) as descriptor:
            fsync_where_supported(descriptor)


def _refuse_linked_folders(root: Path, folder: Path) -> None:
    """Refuse a link below ``root`` before anything is made through it."""

    current = root
    for name in _below(folder, root):
        current /= name
        try:
            mode = os.lstat(current).st_mode
        except FileNotFoundError:
            return
        if stat.S_ISLNK(mode):
            raise PublicationRefusedError(
                f"{current} is a symbolic link; a multi-file import does not write through one"
            )


def _make_folders(root: Path, folders: Iterable[Path]) -> None:
    for folder in folders:
        _refuse_linked_folders(root, folder)
        made = make_folders(folder)
        # Checked again, opened as every later write opens it.
        with _folder(root, folder):
            pass
        _sync(root, (path.parent for path in made))


def _look(path: str | Path) -> PartIdentity | None:
    """What is at ``path``, links not followed; None when nothing is."""

    try:
        found = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    # A link is its own file: replacing or unlinking it leaves its target.
    if not (stat.S_ISREG(found.st_mode) or stat.S_ISLNK(found.st_mode)):
        return _NOT_A_FILE
    return PartIdentity(found.st_ino, found.st_size)


def _same_regular(source_stat: os.stat_result, destination: Path) -> os.stat_result | None:
    """Stat result when ``destination`` is the same regular file without following links."""

    try:
        destination_stat = os.lstat(destination)
    except (FileNotFoundError, NotADirectoryError):
        return None
    if not stat.S_ISREG(destination_stat.st_mode):
        return None
    if (source_stat.st_dev, source_stat.st_ino) != (
        destination_stat.st_dev,
        destination_stat.st_ino,
    ):
        return None
    return destination_stat


def _stage(root: Path, source: Path, staged: Path, destination: Path | None = None) -> PartIdentity:
    source_stat = os.lstat(source)
    if not stat.S_ISREG(source_stat.st_mode):
        raise ValueError(f"not a regular file: {source}")
    if destination is not None and (same := _same_regular(source_stat, destination)) is not None:
        with _folder(root, destination.parent) as folder:
            descriptor = os.open(destination.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder)
            try:
                found = os.fstat(descriptor)
                if not stat.S_ISREG(found.st_mode):
                    raise ValueError(f"not a regular file: {destination}")
                if (found.st_dev, found.st_ino) != (same.st_dev, same.st_ino):
                    raise PublicationRefusedError(
                        f"destination {destination} changed while staging"
                    )
                fsync_where_supported(descriptor)
            finally:
                os.close(descriptor)
        return PartIdentity(found.st_ino, found.st_size)
    with _folder(root, staged.parent) as folder:
        try:
            os.link(source, staged.name, dst_dir_fd=folder, follow_symlinks=False)
        except OSError:
            copy_regular(source, staged)
        descriptor = os.open(staged.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder)
        try:
            found = os.fstat(descriptor)
            if not stat.S_ISREG(found.st_mode):
                raise ValueError(f"not a regular file: {source}")
            # A linked download may not be on disk yet either.
            fsync_where_supported(descriptor)
        finally:
            os.close(descriptor)
    return PartIdentity(found.st_ino, found.st_size)


def _publish(root: Path, staged: Path, destination: Path, *, replacing: bool) -> bool:
    """Give the staged file its name; False when the name is not free after all.

    Only ``replacing``, a superseded file, is ever overwritten. A free name is
    linked, which cannot overwrite, and the caller then drops the staged one; a
    filesystem without hard links looks and then renames.
    """

    with _folder(root, destination.parent) as folder:
        if replacing:
            os.replace(staged.name, destination.name, src_dir_fd=folder, dst_dir_fd=folder)
            return True
        try:
            os.link(
                staged.name,
                destination.name,
                src_dir_fd=folder,
                dst_dir_fd=folder,
                follow_symlinks=False,
            )
        except FileExistsError:
            return False
        except OSError:
            try:
                os.stat(destination.name, dir_fd=folder, follow_symlinks=False)
            except FileNotFoundError:
                os.rename(staged.name, destination.name, src_dir_fd=folder, dst_dir_fd=folder)
                return True
            return False
    return True


def _drop(root: Path, staged: Path) -> None:
    """Unlink a staged name whose file is published; the caller syncs the folder."""

    with _folder(root, staged.parent) as folder, suppress(FileNotFoundError):
        os.unlink(staged.name, dir_fd=folder)


def _drop_leftover_names(entry: JournalEntry) -> None:
    """Drop a staged name still linked beside its published one, which a folder
    that could not be synced can bring back."""

    root = Path(entry.root_path)
    for part in entry.parts:
        try:
            if _look(part.staged) == part.identity == _look(part.destination):
                _drop(root, Path(part.staged))
        except (OSError, ValueError) as error:
            logger.warning("temporary file %s was not removed: %s", part.staged, error)


def _unlink(root: Path, path: Path) -> None:
    """Unlink one file. Raising means it is still there."""

    with _folder(root, path.parent) as folder:
        os.unlink(path.name, dir_fd=folder)
        try:
            fsync_where_supported(folder)
        except OSError as error:
            logger.warning("removal of %s may not be on disk yet: %s", path, error)


def _discard(entry: JournalEntry) -> None:
    """Delete an entry's temporary files, which nothing else can be named.

    Every one is tried; the first failure is then raised.
    """

    root = Path(entry.root_path)
    failure: OSError | ValueError | None = None
    for part in entry.parts:
        try:
            _unlink(root, Path(part.staged))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            failure = failure or error
    if failure is not None:
        raise failure
