"""Import units published through the journal, and what an unfinished one holds
(ADR-0091 section 4).

``ImportPublisher`` moves the files. This says what an import records when a
unit is published, for a download or for an import a person starts, finishes
what an earlier attempt left open, and answers whether a title, an item, a path
or a download is held by an unfinished import.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from uuid import uuid4

from solarr.acquisition.contract import TransferLifecycle
from solarr.events import EventBus, ImportCompleted, ItemFileChanged
from solarr.files.publication import ImportPublisher, PlannedPart, Settlement, left_behind
from solarr.files.records import VIDEO_SUFFIXES, ItemFile, ItemFilePart, header_of
from solarr.host import WriteCoordinator
from solarr.managed_paths import unavailable_root
from solarr.media import LibraryTarget
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    ImportUnfinishedError,
    UnfinishedImport,
)
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.files import ItemFileStore
from solarr.storage.import_journal import (
    ImportJournalStore,
    JournalEntry,
    JournalPhase,
    ManualInventory,
    decode_inventory,
    path_key,
)
from solarr.transaction import after_commit
from solarr_parser import Revision

__all__ = [
    "ManualPublication",
    "UnitImports",
    "UnitPlan",
    "manual_item_files",
    "refusal_message",
    "refusal_note",
    "unfinished_import",
    "unresolved_items",
    "waiting",
]

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.acquisition")

#: The lock namespace of manual entries, beside the download clients' ids.
_MANUAL = "manual-import"

#: The quality of a file whose download states none.
_UNKNOWN_QUALITY = "unknown"

_RUNNING = "an import of this title is running just now; try again shortly"


def waiting(entry: JournalEntry) -> str:
    """Why an open entry is still open, as a person reads it."""

    if entry.phase == "unresolved" and entry.inventory_json is not None:
        try:
            decode_inventory(entry.inventory_json)
        except ValueError:
            way_out = "Remove the title without its files, then import it again"
        else:
            way_out = (
                "Clear that, then repeat the manual import, or remove the title without its files"
            )
        return f"the import needs a person: {entry.message}. {way_out}"
    if entry.phase == "unresolved":
        return (
            f"the import needs a person: {entry.message}; "
            "to give up on the import, remove its queue entry"
        )
    unfinished = (
        "the files it replaces are not yet removed"
        if entry.phase == "retiring"
        else "it has not finished publishing"
    )
    stopped = unavailable_root(Path(entry.root_path)) or entry.message
    if stopped and entry.is_manual and entry.phase != "retiring":
        # Nothing but startup and a repeat takes it up again.
        return f"{stopped}; repeat the manual import to finish it"
    return stopped or unfinished


def unfinished_import(
    journal: ImportJournalStore, target: LibraryTarget
) -> UnfinishedImport | None:
    """Why an import of the title is unfinished; None when none is."""

    found = [
        UnfinishedImport(
            waiting(entry),
            entry.phase != "unresolved"
            and bool(entry.message or unavailable_root(Path(entry.root_path))),
            entry.phase == "unresolved",
        )
        for entry in journal.open_entries()
        if entry.target == target
    ]
    return max(found, key=lambda one: one.stuck, default=None)


def unresolved_items(journal: ImportJournalStore) -> set[tuple[LibraryTarget, str]]:
    """The items of imports that stopped and need a person, of every title."""

    return {
        (entry.target, item_key)
        for entry in journal.open_entries()
        if entry.phase == "unresolved"
        for item_key in entry.item_keys
    }


def refusal_message(refused: Mapping[str, str]) -> str:
    # Item keys are opaque identities, not words a person reads; the reasons
    # already name the qualities that decided.
    return "; ".join(dict.fromkeys(refused.values()))


def refusal_note(missed: int, requested: int, refused: Mapping[str, str]) -> str:
    """What a finished import says of the requested items it was not taken for."""

    return f"refused for {missed} of {requested} items: {refusal_message(refused)}"


def _file_parts(entry: JournalEntry) -> tuple[ItemFilePart, ...]:
    return tuple(
        ItemFilePart(
            part.destination,
            part.role,
            None if part.identity is None else part.identity.size,
            part.position,
        )
        for part in entry.parts
    )


def manual_item_files(
    target: LibraryTarget,
    item_keys: Sequence[str],
    parts: tuple[ItemFilePart, ...],
    inventory: ManualInventory,
) -> Iterator[ItemFile]:
    """The record each item takes of a manual import's files, made as it is
    asked for."""

    path, size = header_of(parts)
    for item_key in item_keys:
        yield ItemFile(
            None,
            target,
            item_key,
            path,
            inventory.quality,
            inventory.revision,
            size,
            inventory.format_score,
            inventory.release_title,
            None,
            datetime.now(UTC),
            parts=parts,
        )


@dataclass(frozen=True, slots=True)
class UnitPlan:
    """Where one unit's files go, for the items that take them."""

    target: LibraryTarget
    item_keys: tuple[str, ...]
    root: Path
    parts: tuple[PlannedPart, ...]


@dataclass(frozen=True, slots=True)
class ManualPublication:
    """Where a manual import's entry got to, and what it left undone."""

    entry: JournalEntry
    notes: tuple[str, ...] = ()


class UnitImports:
    def __init__(
        self,
        *,
        journal: ImportJournalStore,
        files: ItemFileStore,
        store: AcquisitionStore,
        writes: WriteCoordinator,
        transfer_lifecycle: TransferLifecycle,
        events: EventBus | None,
        target_exists: Callable[[LibraryTarget], bool],
        busy: Callable[[LibraryTarget], str | None],
        revision_of: Callable[[AcquisitionRecord], Revision],
        refusals: Callable[[AcquisitionRecord], Mapping[str, str]],
        remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None,
    ) -> None:
        """
        ``busy`` says why a title's files may not be replaced just now.
        ``refusals`` gives each requested item the download does not upgrade.
        """

        self._journal = journal
        self._files = files
        self._store = store
        self._writes = writes
        self._lifecycle = transfer_lifecycle
        self._events = events
        #: Why a title's files may not be changed just now.
        self.busy = busy
        self._revision_of = revision_of
        self._refusals = refusals
        self._remove_subtitles = remove_subtitles
        self._publisher = ImportPublisher(journal, files, writes, target_exists, busy)

    # -- publishing ---------------------------------------------------------

    def publish(
        self,
        record: AcquisitionRecord,
        plan: UnitPlan,
        check: Callable[[JournalEntry], None],
    ) -> JournalEntry:
        """Publish one unit; the entry as published, ``unresolved`` if it could not be.

        Called under the transfer's lock and outside the host write. ``check``
        runs under it before the first destination is replaced.
        """

        entry = self._publisher.begin(plan.target, plan.item_keys, record.id, plan.root, plan.parts)
        entry = self._publisher.stage(entry)
        entry = self._publisher.publish(entry, self._commit, check)
        if entry.phase != "unresolved":
            self._after(entry, self._publisher.retire(entry))
        return entry

    def publish_manual(
        self,
        plan: UnitPlan,
        inventory: ManualInventory,
        check: Callable[[JournalEntry], None],
    ) -> ManualPublication:
        """Publish one unit a person imports, which has no acquisition.

        Called outside the host write. ``check`` runs under it before the first
        destination is published. Raises only when nothing was imported or
        published and no entry is left open by this call. Otherwise the entry
        says how far it got: ``done``, ``retiring`` (imported, with replaced
        files still to remove), or unfinished, and then ``waiting`` says why.
        """

        key = f"manual:{uuid4().hex}"
        # Held from before the entry exists, so nothing else takes it up.
        with self._lifecycle.lock(_MANUAL, key):
            entry = self._publisher.begin(
                plan.target, plan.item_keys, key, plan.root, plan.parts, inventory
            )
            notes: tuple[str, ...] = ()
            try:
                entry = self._publisher.stage(entry)
                entry = self._publisher.publish(entry, self._commit, check)
                if entry.phase != "unresolved":
                    settlement = self._publisher.retire(entry)
                    notes = self._after(entry, settlement)
                    entry = settlement.entry
            except Exception:
                entry = self._journal.get(entry.id)
                if entry.phase == "rolled_back":
                    raise
                logger.exception("the manual import %s did not finish cleanly", key)
            return ManualPublication(entry, notes)

    def _commit(self, entry: JournalEntry) -> None:
        """The records, and for a download its acquisition's state.

        Only from what is stored, so recovery after a restart records what the
        attempt that published would have.
        """

        if entry.inventory_json is None:
            self._commit_download(entry)
        else:
            self._commit_manual(entry, decode_inventory(entry.inventory_json))

    def _commit_manual(self, entry: JournalEntry, inventory: ManualInventory) -> None:
        for file in manual_item_files(entry.target, entry.item_keys, _file_parts(entry), inventory):
            self._files.record(file)
            if self._events is not None:
                changed = ItemFileChanged(entry.target, file.item_key)
                after_commit(partial(self._events.publish, changed))

    def _commit_download(self, entry: JournalEntry) -> None:
        record, _layout = self._store.get(entry.acquisition_id)
        release = record.release
        parts = _file_parts(entry)
        path, size = header_of(parts)
        replaced = any(self._files.get(entry.target, key) is not None for key in entry.item_keys)
        missed = [key for key in record.item_keys if key not in entry.item_keys]
        # Asked before the files are recorded, which changes the answer.
        refused = self._refusals(record) if missed else {}
        revision = self._revision_of(record)
        for item_key in entry.item_keys:
            self._files.record(
                ItemFile(
                    None,
                    entry.target,
                    item_key,
                    path,
                    record.quality or _UNKNOWN_QUALITY,
                    revision,
                    size,
                    record.format_score,
                    "" if release is None else release.title,
                    record.id,
                    datetime.now(UTC),
                    parts=parts,
                )
            )
        notes = ["import complete"]
        if missed:
            reasons = {key: reason for key, reason in refused.items() if key in missed}
            notes.append(refusal_note(len(missed), len(record.item_keys), reasons))
        imported = self._store.update(
            replace(
                record,
                state=AcquisitionState.IMPORTED,
                import_failures=(),
                message="; ".join(notes),
                files=tuple(part.path for part in parts),
            ),
            committing_import=True,
        )
        if self._events is not None:
            # Once the records are committed, and only by the attempt that
            # commits them: a process that dies before delivering it announces
            # nothing, and nothing later announces it twice.
            after_commit(
                partial(
                    self._events.publish,
                    ImportCompleted(
                        replace(imported, item_keys=entry.item_keys),
                        replaced,
                        entry.parts[0].source,
                    ),
                )
            )

    def _after(self, entry: JournalEntry, settlement: Settlement) -> tuple[str, ...]:
        """Drop the subtitles of videos the unit replaced, and say what was left.

        What is left goes to the acquisition's message; a manual entry has
        none, so it is logged and returned.

        ``entry`` is the open one, whose parts a closed entry no longer has.
        ``settlement.removed`` is not the whole of what an interrupted
        retirement unlinked, so a video replaced under its own name is found
        from the entry.
        """

        if settlement.entry.phase != "done":
            return ()
        left: list[str] = []
        old = {path_key(superseded.path) for superseded in entry.superseded}
        videos = [
            part.destination for part in entry.parts if path_key(part.destination) in old
        ] + list(settlement.removed)
        videos = [path for path in videos if Path(path).suffix.lower() in VIDEO_SUFFIXES]

        def run() -> None:
            problems = list(settlement.problems)
            if self._remove_subtitles is not None:
                for path in videos:
                    problems.extend(self._remove_subtitles(entry.target, path))
            if not problems:
                return
            if not entry.is_manual:
                self.note(entry.acquisition_id, problems)
                return
            logger.info("manual import %s: %s", entry.acquisition_id, "; ".join(problems))
            left.extend(problems)

        if videos or settlement.problems:
            self._writes.run(run)
        return tuple(left)

    def note(self, acquisition_id: str, problems: Sequence[str]) -> AcquisitionRecord:
        """Add what an import left undone to its acquisition's message."""

        record, _layout = self._store.get(acquisition_id)
        return self._store.update(replace(record, message="; ".join((record.message, *problems))))

    # -- what is unfinished ---------------------------------------------------

    def _held(
        self, entry: JournalEntry, *, timeout: float | None = None
    ) -> AbstractContextManager[None]:
        """The lock that lets one caller at a time work on ``entry``: its
        transfer's, or for a manual entry, which has none, one of its own."""

        if entry.is_manual:
            return self._lifecycle.lock(_MANUAL, entry.acquisition_id, timeout=timeout)
        record, _layout = self._store.get(entry.acquisition_id)
        return self._lifecycle.for_record(record, timeout=timeout)

    def open_entry(self, acquisition_id: str) -> JournalEntry | None:
        return self._journal.open_entry(acquisition_id)

    def reconcile_manual(
        self, target: LibraryTarget, item_keys: Sequence[str]
    ) -> JournalEntry | None:
        """Take up the unfinished manual imports of these items, which repeating
        the import does first; one still open afterwards, or None."""

        wanted = set(item_keys)
        left: JournalEntry | None = None
        for entry in self._journal.open_entries():
            if entry.is_manual and entry.target == target and wanted & set(entry.item_keys):
                left = self.finish(entry.acquisition_id) or left
        return left

    def finish(self, acquisition_id: str) -> JournalEntry | None:
        """Reconcile one open entry, a download's or a manual import's; what is
        still open, if anything.

        A failure is logged and kept on the entry, not raised: the caller says
        why the entry is still open.
        """

        found = self._journal.open_entry(acquisition_id)
        if found is None:
            return None
        with self._held(found):
            entry = self._journal.open_entry(acquisition_id)
            if entry is None:
                return None
            try:
                self._after(entry, self._publisher.reconcile(entry, self._commit))
            except Exception:
                logger.exception("the unfinished import %s was not reconciled", acquisition_id)
            return self._journal.open_entry(acquisition_id)

    def finish_all(self, only: JournalPhase | None = None) -> None:
        """Reconcile every open entry, at startup; one failing stops no other.

        ``only`` leaves out the entries in other phases. The monitor finishes
        the ``retiring`` ones: their records are written, so no import attempt
        will.
        """

        for entry in self._journal.open_entries():
            if only is not None and entry.phase != only:
                continue
            try:
                self.finish(entry.acquisition_id)
            except Exception:
                logger.exception(
                    "the unfinished import %s was not reconciled", entry.acquisition_id
                )

    def refuse_held(
        self, target: LibraryTarget, item_keys: Sequence[str] = (), path: str | None = None
    ) -> None:
        """Refuse another import of an item or a name an open entry holds."""

        entry = self._journal.holding(target, item_keys, path)
        if entry is not None:
            raise ImportUnfinishedError(
                f"an earlier import of these files is unfinished ({waiting(entry)})"
            )

    def any_open(self) -> bool:
        """Whether :meth:`refuse_held` can refuse anything at all."""

        return bool(self._journal.open_entries())

    def waiting_manual(self) -> tuple[LibraryTarget, ...]:
        """Each title whose manual import stopped; such an entry has no queue
        entry to say it."""

        return tuple(
            entry.target
            for entry in self._journal.open_entries()
            # One running just now has no message yet.
            if entry.is_manual and (entry.phase == "unresolved" or entry.message)
        )

    def open_entries(self) -> tuple[JournalEntry, ...]:
        return self._journal.open_entries()

    def protected_paths(self) -> frozenset[str]:
        return self._journal.protected_paths()

    # -- giving up on one -----------------------------------------------------

    def drop_unresolved(self, entry: JournalEntry) -> str:
        """Forget an ``unresolved`` entry whose download is being removed.

        The records stay, since they still own every path. Says what is left of
        the two releases, empty when nothing is.
        """

        published, temporary = self._log_left_behind(entry)
        recorded = any(self._files.get(entry.target, key) is not None for key in entry.item_keys)
        left: list[str] = []
        if published and recorded:
            left.append("this title may now hold files of two releases")
        if temporary:
            left.append("temporary files were left in its folder")
        self._journal.delete(entry.id)
        return ", and ".join(left)

    @contextmanager
    def releasing(self, target: LibraryTarget) -> Generator[Callable[[], None]]:
        """Hold the lock of each of the title's unfinished imports, so none
        runs, and give the call that drops them.

        For a title removed without its files; the call belongs in the write
        that removes it. Refuses with ``ImportUnfinishedError`` while one runs.
        """

        with ExitStack() as locks:
            held: set[str] = set()
            for entry in self._journal.open_entries():
                if entry.target != target:
                    continue
                try:
                    locks.enter_context(self._held(entry, timeout=0))
                except TimeoutError:
                    raise ImportUnfinishedError(_RUNNING) from None
                held.add(entry.acquisition_id)

            def drop() -> None:
                for entry in self._journal.open_entries():
                    if entry.target != target:
                        continue
                    # One begun since the locks were taken.
                    if entry.acquisition_id not in held:
                        raise ImportUnfinishedError(_RUNNING)
                    self._log_left_behind(entry)
                    self._journal.delete(entry.id, title_removed=True)

            yield drop

    def _log_left_behind(self, entry: JournalEntry) -> tuple[tuple[str, ...], tuple[str, ...]]:
        published, temporary = left_behind(entry)
        logger.info(
            "dropping the unfinished import %s; published: %s; temporary files: %s",
            entry.acquisition_id,
            ", ".join(published) or "none",
            ", ".join(temporary) or "none",
        )
        return published, temporary
