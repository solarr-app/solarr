"""Removing an acquisition and releasing its transfer (ADR-0071).

A library file a transfer still links is never deleted with the transfer's
data.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from solarr.acquisition.contract import TransferLifecycle
from solarr.events import AcquisitionRemoved, AcquisitionUpdated, EventBus
from solarr.files.records import paths_of
from solarr.host import WriteCoordinator
from solarr.imports.placement import same_entry
from solarr.imports.unit import UnitImports, waiting
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.registry import ActivationError
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    ImportUnfinishedError,
    QueueEntryNotDropped,
)
from solarr.storage.acquisitions import AcquisitionStore, SupersededAcquisitionError
from solarr.storage.files import ItemFileStore
from solarr.storage.import_journal import JournalEntry
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.acquisition")


@dataclass(frozen=True, slots=True)
class RemovedAcquisition:
    """What clearing one queue entry did, including what it could not do."""

    record: AcquisitionRecord
    #: Whether downloaded data was actually deleted, not whether that was asked.
    deleted_data: bool
    #: Why the download client was not told, when it was not. Empty otherwise.
    detached: str = ""
    #: What an import given up on may have left in the title's folder.
    left_behind: str = ""


def _said(error: BaseException) -> str:
    """Why a client call failed, never empty: an empty reason reads as success."""

    return str(error) or type(error).__name__


#: Said of an unresolved import's download, whose data was asked to be deleted.
_KEPT_UNRESOLVED = (
    "left in the download client: an import of it is unresolved, so its files are kept"
)


def _same_directory(first: Path, second: Path) -> bool:
    try:
        return first.samefile(second)
    except OSError:
        return False


def _file_among(protected: Iterable[str], transfer_files: Iterable[str]) -> str | None:
    """The first transfer file that is one of ``protected``, by any name for it."""

    named: dict[str, list[str]] = {}
    for held in protected:
        named.setdefault(Path(held).name.casefold(), []).append(held)
    for path in transfer_files:
        for candidate in named.get(Path(path).name.casefold(), ()):
            if candidate == path or (
                same_entry(Path(candidate), Path(path))
                and _same_directory(Path(candidate).parent, Path(path).parent)
            ):
                return path
    return None


class AcquisitionRemoval:
    """Remove acquisitions and finished transfers, and answer what a transfer is bound to.

    A transfer is acted on only under its lifecycle lock, which import shares.
    """

    def __init__(
        self,
        *,
        download_clients: DownloadClientService,
        events: EventBus | None,
        files: ItemFileStore,
        store: AcquisitionStore,
        transfer_lifecycle: TransferLifecycle,
        writes: WriteCoordinator,
        imports: UnitImports,
    ) -> None:
        self._imports = imports
        self._download_clients = download_clients
        self._events = events
        self._files = files
        self._store = store
        self._transfer_lifecycle = transfer_lifecycle
        self._writes = writes

    def remove(
        self,
        acquisition_id: str,
        *,
        delete_data: bool = False,
        notify_client: bool = True,
        settled_transfer: bool = False,
        queued_only: bool = False,
    ) -> RemovedAcquisition:
        """Clear one entry under its transfer's lock; see `_remove`.

        ``queued_only`` raises LookupError, removing nothing, when the entry is
        no longer grabbed once the lock is held: the compatibility queue's
        contract, where imported and failed entries have no queue id.

        An unfinished import is taken up first (ADR-0091): one still publishing
        refuses the removal with ``ImportUnfinishedError``, and one that is
        ``unresolved`` is forgotten, its files and the download's data left
        where they are.
        """

        initial, _ = self._store.get(acquisition_id)
        lock = self._transfer_lifecycle.for_record(initial)
        with lock:
            self._store.require_canonical(acquisition_id)
            unfinished = self._imports.finish(acquisition_id)
            current, _ = self._store.get(acquisition_id)
            if queued_only and current.state is not AcquisitionState.GRABBED:
                raise LookupError(f"acquisition {acquisition_id} is no longer queued")
            if unfinished is not None and unfinished.phase != "unresolved":
                raise ImportUnfinishedError(self._refusing(unfinished))
            return self._remove(
                acquisition_id,
                unresolved=unfinished,
                delete_data=delete_data,
                notify_client=notify_client,
                settled_transfer=settled_transfer,
            )

    def refusal(self, acquisition_id: str) -> str:
        """Why the entry cannot be removed just now; empty when it can.

        Called under its transfer's lock, before anything is done on the way
        to removing it.
        """

        entry = self._imports.finish(acquisition_id)
        if entry is None or entry.phase == "unresolved":
            return ""
        return self._refusing(entry)

    def _refusing(self, entry: JournalEntry) -> str:
        return (
            f"an import of this download is unfinished ({waiting(entry)}); "
            "it cannot be removed until that finishes"
        )

    def _remove(
        self,
        acquisition_id: str,
        *,
        unresolved: JournalEntry | None,
        delete_data: bool,
        notify_client: bool = True,
        settled_transfer: bool = False,
    ) -> RemovedAcquisition:
        """Clear one queue entry, cancelling its transfer first when it has one.

        The record is deleted whether or not the download client accepted the
        cancellation. A client that is unreachable, or that has already
        forgotten the transfer, must not leave a queue entry a person can never
        clear; what it said instead becomes part of the answer, so "removed,
        and the client could not be told" is distinguishable from "removed".

        `deleted_data` reports what happened, not what was asked for: an entry
        with no live transfer, or one whose client refused, had no downloaded
        data deleted, and saying otherwise would tell a person their disk is
        free when it is not.

        ``notify_client=False`` forgets the entry and leaves the transfer to the
        client, which is the compatibility queue's ``removeFromClient=false``.

        ``settled_transfer`` lets ``delete_data`` reach the transfer of an entry
        that is no longer downloading, imported or failed, too (ADR-0071
        Decision 3), behind the guards of `_release_transfer`. Only the native
        surface asks for it: the compatibility queue gives neither an id, so it
        does not.
        """

        record, _ = self._store.get(acquisition_id)
        detached = ""
        deleted_data = False
        # Nothing may delete the data of an import no one has resolved.
        kept = unresolved is not None and delete_data
        client_told = (
            not kept
            and notify_client
            and record.state is AcquisitionState.GRABBED
            and record.download_client is not None
            and record.handle is not None
        )
        if (
            settled_transfer
            and notify_client
            and delete_data
            and record.state is not AcquisitionState.GRABBED
            and record.download_client is not None
            and record.handle is not None
        ):
            detached, client_told = self._release_transfer(
                record.download_client,
                record.handle,
                failed=record.state is AcquisitionState.FAILED,
            )
            deleted_data = not detached
        elif client_told:
            assert record.download_client is not None and record.handle is not None
            refused = (
                self._library_data_refusal(record.download_client, record.handle, record.id)
                if delete_data
                else ""
            )
            if refused:
                detached, client_told = refused, False
            else:
                try:
                    self._download_clients.remove_download_with_timeout(
                        record.download_client,
                        DownloadHandle(record.handle),
                        delete_data=delete_data,
                        timeout=30.0,
                    )
                except (ActivationError, LookupError, TimeoutError) as error:
                    detached = _said(error)
                else:
                    deleted_data = delete_data
        if kept:
            detached = _KEPT_UNRESOLVED
        left = ""

        def drop() -> AcquisitionRecord:
            nonlocal left
            if unresolved is not None:
                left = self._imports.drop_unresolved(unresolved)
            return self._store.remove(acquisition_id)

        try:
            removed = self._writes.run(drop)
        except SQLAlchemyError as error:
            raise QueueEntryNotDropped(
                acquisition_id, client_told=client_told, deleted_data=deleted_data
            ) from error
        if self._events is not None:
            self._events.publish(AcquisitionRemoved(removed))
        return RemovedAcquisition(removed, deleted_data, detached, left)

    def remove_finished_transfer(
        self, client: str, handle: str, *, require_imported: bool = False
    ) -> str:
        """Remove one finished transfer with its data, under the guards; why not, if not.

        ``require_imported`` is the automatic removal's re-check under the lock:
        an entry cleared or unbound since the pass listed it is no longer an
        imported transfer, and is left to a person (ADR-0071 Decision 5).
        """

        with self._transfer_lifecycle.lock(client, handle):
            if require_imported and not any(
                record.state is AcquisitionState.IMPORTED
                for record in self._store.sharing(client, handle)
            ):
                return "left in the download client: no imported entry is bound to it"
            return self._release_transfer(client, handle)[0]

    def _release_transfer(
        self, client: str, handle: str, *, failed: bool = False
    ) -> tuple[str, bool]:
        """Remove one finished transfer with its data; why not, when it was not.

        Called under the transfer's lifecycle lock, which every acquisition
        bound to it shares. Answers why the transfer was left, empty once the
        client removed it, and whether the client was asked to remove it at all.
        A refusal leaves the transfer as it was and says why, in the words
        `RemovedAcquisition.detached` carries (ADR-0071 Decision 4):

        - another entry bound to the same transfer is still downloading it, so
          its data is that entry's import to come;
        - the client does not report it finished, so its files are not known.
          A ``failed`` entry's transfer may have failed in the client, which is
          when its data is wanted gone: it goes unless a library file came from
          it;
        - one of its files is a recorded library file under the same name,
          which deleting the data would delete. A hardlink elsewhere is a
          separate name and is safe to remove.

        Every entry bound to the transfer is unbound once it is gone, each with
        a history line, so nothing later acts on a handle the client no longer
        has, or on a re-added torrent with the same hash.
        """

        sharing = self._store.sharing(client, handle)
        if any(record.state is AcquisitionState.GRABBED for record in sharing):
            return "left in the download client: another queue entry is still downloading it", False
        for record in sharing:
            if (entry := self._imports.open_entry(record.id)) is not None:
                reason = waiting(entry)
                return (
                    f"left in the download client: an import of it is unfinished ({reason})",
                    False,
                )
        try:
            current = self._download_clients.download_status_with_timeout(
                client, DownloadHandle(handle), details=failed, timeout=30.0
            )
        except (ActivationError, LookupError, TimeoutError) as error:
            return _said(error), False
        if failed:
            if current.missing:
                return "the download client no longer has it", False
            sharing = self._store.sharing(client, handle)
            if refused := self._data_refusal(current, {record.id for record in sharing}, sharing):
                return refused, False
        elif current.state is not DownloadState.COMPLETED:
            return f"left in the download client: it is not finished ({current.message})", False
        elif needed := self._unfinished_refusal(current.files):
            return needed, False
        elif (linked := self._library_file_among(current.files)) is not None:
            return f"left in the download client: its file {linked} is a library file", False
        try:
            self._download_clients.remove_download_with_timeout(
                client, DownloadHandle(handle), delete_data=True, timeout=30.0
            )
        except (ActivationError, LookupError, TimeoutError) as error:
            return _said(error), True
        # Read again: the entries may have changed during the client calls.
        for record in self._store.sharing(client, handle):
            try:
                self._writes.run(
                    lambda record=record: self._store.unbind(
                        record.id, "removed from the download client with its data"
                    )
                )
                unbound, _layout = self._store.get(record.id)
            except (LookupError, SQLAlchemyError):
                # The transfer is gone either way; a stale handle on a finished
                # entry is only a name the client no longer knows.
                logger.exception("acquisition %s was not unbound from its transfer", record.id)
                continue
            if self._events is not None:
                # Open views refetch the entry and its new history line.
                self._events.publish(AcquisitionUpdated(unbound))
        return "", True

    def _library_data_refusal(self, client: str, handle: str, acquisition_id: str) -> str:
        """Why a grabbed transfer's data may not be deleted; empty when it may.

        A pack imported in part, from a client that saves inside a library
        root, holds files ``item_files`` records under the same names, and
        deleting its data would delete them. The transfer is left in the
        client, as an imported one is (`_release_transfer`). A client that
        cannot say which files the transfer holds is not risked either.
        """

        try:
            current = self._download_clients.download_status_with_timeout(
                client, DownloadHandle(handle), details=True, timeout=30.0
            )
        except (ActivationError, LookupError, TimeoutError) as error:
            return _said(error)
        return self._data_refusal(current, {acquisition_id})

    def _data_refusal(
        self,
        current: DownloadStatus,
        acquisition_ids: Collection[str],
        settled: Collection[AcquisitionRecord] = (),
    ) -> str:
        """Why a transfer's data may not be deleted for these entries; empty when it may.

        ``settled`` are the entries of a transfer that is over. A person may
        have imported its files by hand since, or cleared an entry that did, so
        no entry's id leads to them: where the client names no file at all, any
        library file for the same items may be one of the transfer's.
        """

        if needed := self._unfinished_refusal(current.files):
            return needed
        if current.state is not DownloadState.COMPLETED or not current.files:
            # Paths are known only for a completed transfer that lists them
            # (qBittorrent's missingFiles, a failed SABnzbd job list none).
            recorded = self._files.list()
            if any(row.acquisition_id in acquisition_ids for row in recorded):
                return (
                    "left in the download client: it does not list its files,"
                    " and some of them were imported"
                )
            names = () if current.telemetry is None else current.telemetry.file_names
            endings = tuple(f"/{name.lstrip('/')}".casefold() for name in names)
            named = "" if current.telemetry is None or names else current.telemetry.name
            for recorded_path in (path for row in recorded for path in row.all_paths):
                path = recorded_path.casefold()
                if (endings and path.endswith(endings)) or (
                    # Without file names, the transfer's own file or folder.
                    named and f"/{named}/".casefold() in f"{path}/"
                ):
                    return (
                        f"left in the download client: its file {recorded_path} is a library file"
                    )
            items = {(record.target, key) for record in settled for key in record.item_keys}
            if not names and any((row.target, row.item_key) in items for row in recorded):
                return (
                    "left in the download client: it does not list its files,"
                    " and the library has a file for the same item"
                )
            return ""
        if (linked := self._library_file_among(current.files)) is not None:
            return f"left in the download client: its file {linked} is a library file"
        return ""

    def _unfinished_refusal(self, transfer_files: Iterable[str]) -> str:
        """Why a transfer holds files an unfinished import still needs; empty if none."""

        files = tuple(transfer_files)
        for entry in self._imports.open_entries():
            held = (path for part in entry.parts for path in (part.source, part.staged))
            if (needed := _file_among(held, files)) is not None:
                return (
                    f"left in the download client: an unfinished import needs its file {needed} "
                    f"({waiting(entry)})"
                )
        return ""

    def _library_file_among(self, transfer_files: Iterable[str]) -> str | None:
        """The first transfer file that is itself a recorded library file, if any.

        The same name, or another path to it: one a case-insensitive mount
        spells differently, or one through a symlink or a second mount. It is
        the same entry only in the same directory: a hardlink elsewhere is a
        name of its own, whatever it is called. Only files of that name are
        looked at on disk.
        """

        return _file_among(paths_of(self._files.list()), transfer_files)

    def bound_entries(self, client: str, handle: str) -> tuple[AcquisitionRecord, ...]:
        """Every live entry bound to one transfer, oldest first."""

        return self._store.sharing(client, handle)

    def library_paths(self) -> tuple[str, ...]:
        """Every path whose bytes no transfer's removal may take: each recorded
        library file once, and what an unfinished import has yet to publish."""

        return (*paths_of(self._files.list()), *sorted(self._imports.protected_paths()))

    def imported_transfer_keys(self) -> tuple[tuple[str, str], ...]:
        """Each (client, handle) an imported entry is still bound to."""

        return self._store.transfer_keys(AcquisitionState.IMPORTED)

    def client_transfers(self, client: str) -> tuple[DownloadStatus, ...] | None:
        """One client's own transfers, or None when it cannot say which are its own."""

        return self._download_clients.transfers_with_timeout(client, timeout=30.0)

    @contextmanager
    def transfer_held(self, acquisition_id: str, client: str, handle: str) -> Generator[bool]:
        """Hold one transfer's lifecycle lock, answering whether the entry is still it.

        True only while the canonical entry is grabbed on that client and
        handle. Import and removal take the same reentrant lock, so an action
        taken inside (such as a removal) acts on the transfer as checked.
        """

        with self._transfer_lifecycle.lock(client, handle):
            try:
                self._store.require_canonical(acquisition_id)
                record, _ = self._store.get(acquisition_id)
            except (LookupError, SupersededAcquisitionError):
                same = False
            else:
                same = record.state is AcquisitionState.GRABBED and (
                    record.download_client,
                    record.handle,
                ) == (client, handle)
            yield same
