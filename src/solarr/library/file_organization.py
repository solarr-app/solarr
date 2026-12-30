"""Durable, recoverable organization of existing managed files (ADR-0052)."""

from __future__ import annotations

import errno
import logging
import os
import stat
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol

from solarr.files.library_folders import open_to_readers
from solarr.files.records import ItemFile
from solarr.files.subtitle_files import renamed_subtitle, subtitles_of
from solarr.host import WriteCoordinator
from solarr.managed_paths import open_directory_no_follow
from solarr.media import (
    FileFacts,
    ImportUnit,
    LibraryTarget,
    MediaItem,
    TargetPresentation,
    UnitPart,
    classifier_for,
    states_media,
)
from solarr.queue import ImportUnfinishedError, UnfinishedImport
from solarr.system.jobs import JobService
from solarr.transaction import commit_pending

OperationState = Literal["previewed", "queued", "running", "completed", "partial", "interrupted"]
EntryStatus = Literal["ready", "unchanged", "blocked", "moved", "failed"]
#: How far one entry's publication got (ADR-0052): ``publishing`` is written
#: before the link, ``recorded`` with the record's repath, ``completed`` once the
#: old name is gone. Crash recovery reads it to choose what to repeat; the store
#: refuses a move out of this order.
EntryPhase = Literal["planned", "publishing", "recorded", "completed"]
logger = logging.getLogger(__name__)


class OrganizableModule(Protocol):
    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]: ...
    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath: ...
    def presentation(self, target: LibraryTarget) -> TargetPresentation: ...


@dataclass(frozen=True, slots=True)
class FileIdentity:
    device: int
    inode: int
    size: int
    mtime_ns: int

    def same_file(self, other: FileIdentity) -> bool:
        """Whether both name one file, whatever was written to it since.

        Once the destination is published, it and the old name are two links
        to one inode: a tag editor or ``touch`` changes the size or mtime of
        both, and unlinking the old name loses nothing while the destination
        still names that inode. Before publication the whole identity is
        compared, since only it tells a replaced source from the previewed one.
        """

        return (self.device, self.inode) == (other.device, other.inode)


@dataclass(frozen=True, slots=True)
class ManagedLocation:
    path: str
    root_key: str
    root_path: str


@dataclass(frozen=True, slots=True)
class OrganizationEntry:
    id: str
    item_keys: tuple[str, ...]
    item_labels: tuple[str, ...]
    source: str
    destination: str | None
    status: EntryStatus
    message: str
    item_file_ids: tuple[int, ...] = ()
    records: tuple[Mapping[str, object], ...] = ()
    identity: FileIdentity | None = None
    phase: EntryPhase = "planned"


@dataclass(frozen=True, slots=True)
class OrganizationOperation:
    id: str
    target: LibraryTarget
    state: OperationState
    job_id: int | None
    created: datetime
    selected_entry_ids: tuple[str, ...]
    entries: tuple[OrganizationEntry, ...]
    target_path: str
    root_key: str
    root_path: str


class OrganizationPersistence(Protocol):
    def create(
        self,
        target: LibraryTarget,
        location: ManagedLocation,
        entries: Sequence[OrganizationEntry],
    ) -> OrganizationOperation: ...
    def get(self, operation_id: str) -> OrganizationOperation: ...
    def list_target(
        self, target: LibraryTarget, limit: int
    ) -> tuple[OrganizationOperation, ...]: ...
    def accept(
        self, operation_id: str, entry_ids: tuple[str, ...], *, retry: bool = False
    ) -> tuple[OrganizationOperation, bool]: ...
    def mark_running(self, operation_id: str) -> None: ...
    def mark_publishing(self, operation_id: str, entry_id: str) -> None: ...
    def validate_entry(self, operation_id: str, entry_id: str) -> None: ...
    def commit_repath(self, operation_id: str, entry_id: str) -> None: ...
    def fail_entry(self, operation_id: str, entry_id: str, message: str) -> None: ...
    def complete_entry(self, operation_id: str, entry_id: str, message: str) -> None: ...
    def finish(self, operation_id: str, state: OperationState) -> None: ...
    def interrupt(self, operation_id: str, message: str) -> None: ...
    def active(self) -> tuple[OrganizationOperation, ...]: ...
    def paths_at(self, path: str) -> tuple[LibraryTarget, ...]: ...


class FileOrganizationConflictError(ValueError):
    pass


class FileOrganizationService:
    def __init__(
        self,
        store: OrganizationPersistence,
        jobs: JobService,
        writes: WriteCoordinator,
        module_for: Callable[[str], OrganizableModule | None],
        files_for: Callable[[LibraryTarget], tuple[ItemFile, ...]],
        location_for: Callable[[LibraryTarget], ManagedLocation | None],
        destination_for: Callable[[LibraryTarget, PurePosixPath, str, tuple[str, ...], int], Path],
        item_changed: Callable[[LibraryTarget, str], None] = lambda _target, _item: None,
        facts_for: Callable[[ItemFile], FileFacts | None] = lambda _file: None,
        awaits_reading: Callable[[str], bool] = lambda _path: False,
        importing: Callable[[LibraryTarget], UnfinishedImport | None] = lambda _target: None,
    ) -> None:
        self._store = store
        self._jobs = jobs
        self._writes = writes
        self._module_for = module_for
        self._files_for = files_for
        self._location_for = location_for
        self._destination_for = destination_for
        self._item_changed = item_changed
        # What a file name may say about a recorded file (ADR-0050 Decision 9).
        self._facts_for = facts_for
        self._awaits_reading = awaits_reading
        # Whether an import of the title is unfinished (ADR-0091).
        self._importing = importing
        self._reconcile_startup()

    def preview(self, target: LibraryTarget) -> OrganizationOperation:
        return self._writes.run(lambda: self._preview_locked(target))

    def _require_no_import(self, target: LibraryTarget) -> None:
        """Refuse while an import of the title is unfinished; called under the
        host write, which one begins under."""

        if unfinished := self._importing(target):
            raise ImportUnfinishedError(unfinished.refusal("organize it once that has finished"))

    def _accept(
        self, operation_id: str, selected: tuple[str, ...], *, retry: bool = False
    ) -> tuple[OrganizationOperation, bool]:
        self._require_no_import(self._store.get(operation_id).target)
        return self._store.accept(operation_id, selected, retry=retry)

    def _preview_locked(self, target: LibraryTarget) -> OrganizationOperation:
        self._require_no_import(target)
        module = self._module_for(target.owner)
        if module is None:
            raise LookupError(f"no media module owns {target.owner} titles")
        location = self._location_for(target)
        if location is None:
            raise ValueError("target has no managed library path and root folder")
        _at_or_below(Path(location.path), Path(location.root_path))
        target_path = location.path
        expanded = {item.key: item for item in module.expand(target)}
        labels = {row.item.key: row.label for row in module.presentation(target).items}
        grouped: dict[str, list[ItemFile]] = {}
        for item_file in self._files_for(target):
            grouped.setdefault(item_file.path, []).append(item_file)
        entries: list[OrganizationEntry] = []
        destinations: dict[str, list[int]] = {}
        for position, (source, records) in enumerate(grouped.items()):
            entry = self._preview_entry(
                target, target_path, module, expanded, labels, source, records
            )
            entries.append(entry)
            if entry.status == "ready" and entry.destination is not None:
                destinations.setdefault(entry.destination, []).append(position)
        for indexes in destinations.values():
            if len(indexes) < 2:
                continue
            for index in indexes:
                entry = entries[index]
                entries[index] = OrganizationEntry(
                    entry.id,
                    entry.item_keys,
                    entry.item_labels,
                    entry.source,
                    entry.destination,
                    "blocked",
                    "another selected managed file has the same destination",
                    entry.item_file_ids,
                    entry.records,
                    entry.identity,
                    entry.phase,
                )
        return self._writes.run(lambda: self._store.create(target, location, entries))

    def get(self, operation_id: str) -> OrganizationOperation:
        return self._store.get(operation_id)

    def list_target(
        self, target: LibraryTarget, limit: int = 10
    ) -> tuple[OrganizationOperation, ...]:
        return self._store.list_target(target, limit)

    def apply(self, operation_id: str, entry_ids: Sequence[str]) -> OrganizationOperation:
        selected = tuple(sorted(set(entry_ids)))
        if not selected or len(selected) != len(entry_ids):
            raise ValueError("choose one or more unique organization entries")
        operation, scheduled = self._writes.run(lambda: self._accept(operation_id, selected))
        if scheduled:
            assert operation.job_id is not None
            self._jobs.schedule_stored(operation.job_id, lambda: self._execute(operation.id))
        return self._store.get(operation_id)

    def retry(self, operation_id: str) -> OrganizationOperation:
        operation, scheduled = self._writes.run(lambda: self._accept(operation_id, (), retry=True))
        if scheduled:
            assert operation.job_id is not None
            self._jobs.schedule_stored(operation.job_id, lambda: self._execute(operation.id))
        return self._store.get(operation_id)

    def _preview_entry(
        self,
        target: LibraryTarget,
        target_path: str,
        module: OrganizableModule,
        expanded: Mapping[str, MediaItem],
        labels: Mapping[str, str],
        source: str,
        records: Sequence[ItemFile],
    ) -> OrganizationEntry:
        from uuid import uuid4

        entry_id = uuid4().hex
        item_keys = tuple(record.item_key for record in records)
        item_labels = tuple(labels.get(key, key) for key in item_keys)
        snapshot = tuple(_record_snapshot(record) for record in records)
        ids = tuple(record.id for record in records if record.id is not None)
        destination: Path | None = None
        try:
            # Moving one name of several would leave the others behind (ADR-0091).
            if any(len(record.all_paths) > 1 for record in records):
                raise ValueError("organizing an item of several files is not supported yet")
            source_path = Path(source)
            _relative_below(source_path, Path(target_path))
            identity = _identity(source_path)
            items = tuple(expanded[key] for key in item_keys)
            facts = self._facts_for(records[0])
            classifier = classifier_for(module)
            unit = ImportUnit((UnitPart(source_path, "primary"),))

            def layout_path(file: FileFacts | None) -> PurePosixPath:
                unit_layout = classifier.unit_layout(items, unit, file)
                (relative,) = unit_layout.relative_files
                return unit_layout.target_folder / relative

            if (
                facts is not None
                and facts.media is None
                and self._awaits_reading(source)
                and states_media(layout_path, facts)
            ):
                # Renaming now would take the media facts out of a name only
                # to put them back once the reading lands.
                raise ValueError("file analysis has not read this file yet; try again later")
            layout = classifier.unit_layout(items, unit, facts)
            (relative,) = layout.relative_files
            destination = self._destination_for(
                target,
                layout.target_folder / relative,
                source_path.suffix,
                item_keys,
                len(layout.target_folder.parts),
            )
            _relative_below(destination, Path(target_path))
            if source == str(destination):
                return OrganizationEntry(
                    entry_id,
                    item_keys,
                    item_labels,
                    source,
                    str(destination),
                    "unchanged",
                    "already uses the configured name",
                    ids,
                    snapshot,
                    identity,
                )
            if os.path.lexists(destination):
                try:
                    if os.path.samefile(source_path, destination):
                        raise ValueError(
                            "case-only or aliased destination resolves to the source; refusing"
                        )
                except OSError:
                    pass
                raise ValueError("destination already exists; refusing to overwrite it")
            owners = self._store.paths_at(source)
            if any(owner != target for owner in owners):
                raise ValueError("source path is recorded by another target")
            if _existing_parent_device(destination.parent) != identity.device:
                raise ValueError("destination is on another filesystem; original was not changed")
            return OrganizationEntry(
                entry_id,
                item_keys,
                item_labels,
                source,
                str(destination),
                "ready",
                "ready to organize",
                ids,
                snapshot,
                identity,
            )
        except (KeyError, LookupError, OSError, ValueError) as error:
            return OrganizationEntry(
                entry_id,
                item_keys,
                item_labels,
                source,
                None if destination is None else str(destination),
                "blocked",
                str(error),
                ids,
                snapshot,
            )

    def _execute(self, operation_id: str) -> Mapping[str, object]:
        try:
            return self._execute_operation(operation_id)
        except Exception as error:
            try:
                self._writes.run(
                    partial(
                        self._store.interrupt,
                        operation_id,
                        str(error) or type(error).__name__,
                    )
                )
            except Exception as interrupt_error:  # noqa: BLE001 -- best-effort terminalization
                logger.warning(
                    "file organization %s could not persist interruption: %s",
                    operation_id,
                    interrupt_error,
                )
            raise

    def _execute_operation(self, operation_id: str) -> Mapping[str, object]:
        self._writes.run(lambda: self._store.mark_running(operation_id))
        operation = self._store.get(operation_id)
        for entry in operation.entries:
            if entry.id not in operation.selected_entry_ids or entry.status == "moved":
                continue
            try:
                action = self._retry_action(operation, entry)
                self._writes.run(lambda entry=entry, action=action: action(operation, entry))
            except (LookupError, OSError, ValueError) as error:
                # The entry keeps the phase it reached, which a retry resumes.
                self._writes.run(
                    partial(self._store.fail_entry, operation.id, entry.id, str(error))
                )
        current = self._store.get(operation_id)
        selected = [entry for entry in current.entries if entry.id in current.selected_entry_ids]
        state: OperationState = (
            "completed" if all(entry.status == "moved" for entry in selected) else "partial"
        )
        self._writes.run(lambda: self._store.finish(operation_id, state))
        return {"operation": operation_id, "state": state}

    def _move(self, operation: OrganizationOperation, entry: OrganizationEntry) -> None:
        if entry.destination is None or entry.identity is None:
            raise ValueError("organization entry has no approved destination")
        source = Path(entry.source)
        destination = Path(entry.destination)
        current = _identity(source)
        if current != entry.identity:
            raise ValueError("managed source changed after preview; create a new preview")
        self._require_frozen_location(operation)
        target_path = operation.target_path
        _relative_below(source, Path(target_path))
        _relative_below(destination, Path(target_path))
        self._store.validate_entry(operation.id, entry.id)
        if self._store.paths_at(entry.destination):
            raise ValueError("destination is already recorded by a managed file")
        self._store.mark_publishing(operation.id, entry.id)
        try:
            _link_no_follow(source, destination, Path(operation.target_path), entry.identity)
        except FileExistsError:
            if _identity(destination) != entry.identity:
                raise ValueError(
                    "destination appeared after preview; refusing to overwrite it"
                ) from None
        except OSError as error:
            if error.errno == errno.EXDEV:
                raise ValueError(
                    "destination is on another filesystem; original was not changed"
                ) from None
            raise
        self._commit_repath(operation, entry)
        # The repath stands whatever the source cleanup decides (ADR-0052).
        commit_pending()
        self._cleanup_source(operation, entry)

    def _commit_repath(self, operation: OrganizationOperation, entry: OrganizationEntry) -> None:
        """Move the record to the new path and say so, whichever path got here."""

        self._store.commit_repath(operation.id, entry.id)
        for item_key in entry.item_keys:
            self._item_changed(operation.target, item_key)

    def _cleanup_source(self, operation: OrganizationOperation, entry: OrganizationEntry) -> None:
        assert entry.identity is not None
        if self._store.paths_at(entry.source):
            raise ValueError("managed source path is still recorded; old name was preserved")
        destination = Path(entry.destination or "")
        if not destination or not _identity(destination).same_file(entry.identity):
            raise ValueError("published destination changed before cleanup; old name was preserved")
        with suppress(FileNotFoundError):
            _unlink_no_follow(Path(entry.source), entry.identity)
        # Before the entry is done, so a retry or reconciliation of an
        # interrupted entry finishes the subtitles too (ADR-0069 Decision 5).
        notes = _rename_subtitles(Path(entry.source), destination)
        self._store.complete_entry(operation.id, entry.id, "; ".join(("organized", *notes)))

    def _reconcile_startup(self) -> None:
        for operation in self._store.active():
            for entry in operation.entries:
                if entry.id not in operation.selected_entry_ids or entry.status == "moved":
                    continue
                try:
                    self._writes.run(
                        lambda entry=entry, operation=operation: self._reconcile(operation, entry)
                    )
                except (LookupError, OSError, ValueError) as error:
                    # The stored phase, not the one read before reconciling:
                    # a repath committed just now stays committed.
                    self._writes.run(
                        partial(self._store.fail_entry, operation.id, entry.id, str(error))
                    )
            current = self._store.get(operation.id)
            selected = [
                entry for entry in current.entries if entry.id in current.selected_entry_ids
            ]
            operation_identifier = operation.id
            final_state: OperationState = (
                "completed"
                if selected and all(entry.status == "moved" for entry in selected)
                else "interrupted"
            )
            self._writes.run(partial(self._store.finish, operation_identifier, final_state))

    def _reconcile(self, operation: OrganizationOperation, entry: OrganizationEntry) -> None:
        if entry.destination is None or entry.identity is None:
            return
        self._require_frozen_location(operation)
        _relative_below(Path(entry.source), Path(operation.target_path))
        _relative_below(Path(entry.destination), Path(operation.target_path))
        self._store.validate_entry(operation.id, entry.id)
        source_exists = os.path.lexists(entry.source)
        destination_exists = os.path.lexists(entry.destination)
        paths = {
            record.path
            for record in self._files_for(operation.target)
            if record.id in entry.item_file_ids
        }
        if paths == {entry.source} and source_exists and not destination_exists:
            return
        if destination_exists and _identity(Path(entry.destination)).same_file(entry.identity):
            if (
                paths == {entry.source}
                and source_exists
                and _identity(Path(entry.source)).same_file(entry.identity)
            ):
                self._commit_repath(operation, entry)
            elif paths != {entry.destination}:
                raise ValueError("managed file records are mixed after interruption")
            elif entry.phase == "publishing":
                # Records at the destination under a journal still publishing:
                # an earlier version's recovery wrote the phase back. The commit's
                # repeat branch records it before any cleanup effect.
                self._store.commit_repath(operation.id, entry.id)
            self._cleanup_source(operation, entry)
            return
        raise ValueError("published file evidence is incomplete or changed")

    def _retry_action(
        self, operation: OrganizationOperation, entry: OrganizationEntry
    ) -> Callable[[OrganizationOperation, OrganizationEntry], None]:
        if entry.phase == "planned":
            return self._move
        if entry.phase == "publishing" and entry.destination is not None:
            source_only = os.path.lexists(entry.source) and not os.path.lexists(entry.destination)
            recorded = {
                record.path
                for record in self._files_for(operation.target)
                if record.id in entry.item_file_ids
            }
            if source_only and recorded == {entry.source}:
                return self._move
        return self._reconcile

    def _require_frozen_location(self, operation: OrganizationOperation) -> None:
        current = self._location_for(operation.target)
        frozen = ManagedLocation(operation.target_path, operation.root_key, operation.root_path)
        if current != frozen:
            raise ValueError("target folder or root changed after preview; create a new preview")
        _at_or_below(Path(frozen.path), Path(frozen.root_path))


def _rename_subtitles(old: Path, new: Path) -> list[str]:
    """Give each subtitle file of the video at ``old`` the name of ``new``.

    Linked to its new name and then unlinked, so an existing file is never
    replaced; one that cannot be renamed keeps its name and is noted.
    """
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    notes: list[str] = []
    for subtitle in subtitles_of(old):
        renamed = renamed_subtitle(old, new, subtitle)
        if renamed == subtitle:
            continue
        if (
            renamed.parent == subtitle.parent
            and renamed.name.casefold() == subtitle.name.casefold()
        ):
            # As a video's case-only rename is refused: on a case-insensitive
            # mount both names are one entry, and dropping the old drops it.
            notes.append(f"subtitle {subtitle.name} kept its name: only its case would change")
            continue
        try:
            try:
                os.link(subtitle, renamed, follow_symlinks=False)
            except FileExistsError:
                first, second = os.lstat(subtitle), os.lstat(renamed)
                if (first.st_dev, first.st_ino) != (second.st_dev, second.st_ino):
                    notes.append(
                        f"subtitle {subtitle.name} kept its name: {renamed.name} already exists"
                    )
                    continue
                # Linked before an interruption: only the old name is left to drop.
            subtitle.unlink(missing_ok=True)
        except OSError as error:
            # Never fails the entry: its video has already moved.
            logger.warning("subtitle file %s was not renamed: %s", subtitle, error)
            notes.append(f"subtitle {subtitle.name} kept its name: {error.strerror or error}")
    return notes


def _record_snapshot(record: ItemFile) -> Mapping[str, object]:
    return {
        "id": record.id,
        "owner": record.target.owner,
        "target": record.target.key,
        "item": record.item_key,
        "path": record.path,
        "quality": record.quality,
        "revision": [record.revision.version, record.revision.real, record.revision.is_repack],
        "size": record.size,
        "format_score": record.format_score,
        "release_title": record.release_title,
        "acquisition_id": record.acquisition_id,
    }


def _identity(path: Path) -> FileIdentity:
    directory = open_directory_no_follow(path.parent)
    try:
        descriptor = os.open(
            path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
        )
        try:
            value = os.fstat(descriptor)
            if not stat.S_ISREG(value.st_mode):
                raise ValueError(f"managed path is not a regular file: {path}")
            return FileIdentity(value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
        finally:
            os.close(descriptor)
    finally:
        os.close(directory)


def _relative_below(path: Path, parent: Path) -> tuple[str, ...]:
    if not path.is_absolute() or not parent.is_absolute():
        raise ValueError("managed library paths must be absolute")
    try:
        parts = path.relative_to(parent).parts
    except ValueError:
        raise ValueError(f"managed file is outside the target folder: {path}") from None
    if not parts or ".." in parts:
        raise ValueError(f"managed file is outside the target folder: {path}")
    return parts


def _at_or_below(path: Path, parent: Path) -> tuple[str, ...]:
    return () if path == parent else _relative_below(path, parent)


def _existing_parent_device(path: Path) -> int:
    current = path
    while not os.path.lexists(current):
        if current.parent == current:
            raise ValueError(f"no existing parent for managed destination: {path}")
        current = current.parent
    return os.stat(current, follow_symlinks=False).st_dev


def _ensure_directory(path: Path, root: Path) -> int:
    if path == root:
        parts: tuple[str, ...] = ()
    else:
        parts = _relative_below(path, root)
    descriptor = open_directory_no_follow(root)
    try:
        for part in parts:
            made = False
            with suppress(FileExistsError):
                os.mkdir(part, dir_fd=descriptor)
                made = True
            next_descriptor = os.open(
                part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor
            )
            os.close(descriptor)
            descriptor = next_descriptor
            if made:
                open_to_readers(descriptor)
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _link_no_follow(
    source: Path, destination: Path, target_root: Path, identity: FileIdentity
) -> None:
    # Stored state that precedes this effect is durable before it.
    commit_pending()
    source_dir = open_directory_no_follow(source.parent)
    try:
        destination_dir = _ensure_directory(destination.parent, target_root)
        try:
            os.link(
                source.name,
                destination.name,
                src_dir_fd=source_dir,
                dst_dir_fd=destination_dir,
                follow_symlinks=False,
            )
            linked = os.stat(destination.name, dir_fd=destination_dir, follow_symlinks=False)
            if (linked.st_dev, linked.st_ino, linked.st_size, linked.st_mtime_ns) != (
                identity.device,
                identity.inode,
                identity.size,
                identity.mtime_ns,
            ):
                raise ValueError(
                    "published destination identity is uncertain; files were preserved"
                )
            os.fsync(destination_dir)
        finally:
            os.close(destination_dir)
    finally:
        os.close(source_dir)


def _unlink_no_follow(path: Path, identity: FileIdentity) -> None:
    """Unlink the old name only while it names the published file (``same_file``)."""

    # Stored state that precedes this effect is durable before it.
    commit_pending()
    directory = open_directory_no_follow(path.parent)
    try:
        current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != (identity.device, identity.inode):
            raise ValueError("managed source changed before cleanup; old name was preserved")
        os.unlink(path.name, dir_fd=directory)
        os.fsync(directory)
    finally:
        os.close(directory)
