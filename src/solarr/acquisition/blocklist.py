"""The durable, target-scoped release blocklist (ADR-0046).

A release a person refused is remembered per library target, so the next
automatic search, retry or upgrade does not choose it again. The identity is
derived from what the host already holds for a release — its title, protocol,
indexer, size and any magnet info hash — because the plugin ``Release`` has no
GUID. Matching lives here as a pure function so the acquisition decision path
only has to ask one question per candidate.
"""

from __future__ import annotations

import base64
import binascii
import logging
from collections.abc import Callable, Collection, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol
from urllib.parse import parse_qs, urlsplit

from sqlalchemy.exc import SQLAlchemyError

from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState, QueueEntryNotDropped
from solarr_plugin_api import Release

if TYPE_CHECKING:
    from solarr.acquisition.search_operations import SearchOperation
    from solarr.imports.removal import RemovedAcquisition

__all__ = [
    "BLOCK_NOT_SAVED",
    "LIVE_TRANSFER",
    "MANUAL_REASON",
    "REMOVAL_NOT_SAVED",
    "REMOVAL_NOT_SAVED_CLIENT_TOLD",
    "REMOVAL_NOT_SAVED_DATA_DELETED",
    "SEARCH_NOT_SAVED",
    "BlockOutcome",
    "BlocklistEntry",
    "BlocklistPersistence",
    "BlocklistService",
    "ReleaseIdentity",
    "entry_for",
    "info_hash",
    "matching_entry",
    "release_identity",
]

#: What a native block records when the person gave no reason of their own.
IMPORT_FAILURE_PREFIX = "Import failed: "
MANUAL_REASON = "Manually blocklisted"
LIVE_TRANSFER = "the blocked download is still in Downloads; remove it to search again"
#: The download client refused or could not be told to remove the transfer, so
#: it may still be downloading: a search now could start a second one.
CLIENT_KEPT_TRANSFER = (
    "the download client may still have the blocked download; remove it there to search again"
)
#: A grabbed entry moved to another transfer while its lock was awaited.
ENTRY_CHANGED = "the download changed while it was being blocked; try again"
#: The compatibility queue's removal of an entry that is no longer queued.
NOT_QUEUED = "no queue entry has this id"
BLOCK_NOT_SAVED = "the block could not be saved; try again"
#: Why a blocked download is still in Downloads, by what its client was asked.
REMOVAL_NOT_SAVED = "it is still listed in Downloads; remove it again"
REMOVAL_NOT_SAVED_CLIENT_TOLD = (
    "the download client was asked to remove it, but it is still listed in Downloads;"
    " remove it again"
)
REMOVAL_NOT_SAVED_DATA_DELETED = (
    "the download client removed it and deleted its data, but it is still listed in"
    " Downloads; remove it again"
)
SEARCH_NOT_SAVED = "the replacement search could not be saved; search again"

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ReleaseIdentity:
    """What the host can say about which release this is.

    ``indexer`` and ``size`` may be unknown; ``info_hash`` is present only for
    a magnet download URL. The download URL itself is never kept, because an
    indexer's URL carries its API key.
    """

    title: str
    protocol: str
    indexer: str | None = None
    size: int | None = None
    info_hash: str | None = None


@dataclass(frozen=True, slots=True)
class BlocklistEntry:
    """One refused release for one target, and why and when it was refused."""

    id: str
    target: LibraryTarget
    item_keys: tuple[str, ...]
    release: ReleaseIdentity
    reason: str
    created: datetime
    quality: str | None = None
    acquisition_id: str | None = None


def info_hash(download_url: str) -> str | None:
    """The BitTorrent info hash a magnet link names, as lowercase hex.

    A base32 hash is converted, so the same torrent is one identity whichever
    encoding an indexer chose. Anything else — an HTTP ``.torrent`` link, a
    malformed hash — is no hash at all rather than a guess.
    """

    parts = urlsplit(download_url)
    if parts.scheme.lower() != "magnet":
        return None
    for topic in parse_qs(parts.query).get("xt", []):
        prefix = "urn:btih:"
        if not topic.lower().startswith(prefix):
            continue
        value = topic[len(prefix) :].strip()
        if len(value) == 40:
            try:
                return bytes.fromhex(value).hex()
            except ValueError:
                return None
        if len(value) == 32:
            try:
                return base64.b32decode(value.upper()).hex()
            except (binascii.Error, ValueError):
                return None
    return None


def release_identity(release: Release, indexer: str | None) -> ReleaseIdentity:
    return ReleaseIdentity(
        release.title,
        release.protocol,
        indexer,
        release.size,
        info_hash(release.download_url),
    )


def entry_for(record: AcquisitionRecord, reason: str) -> BlocklistEntry:
    """A new, unsaved entry blocking one acquisition's release for its target."""

    release = record.release
    if release is None:
        raise ValueError("this download has no release to block")
    return BlocklistEntry(
        "",
        record.target,
        record.item_keys,
        release_identity(release, record.indexer),
        reason.strip() or MANUAL_REASON,
        datetime.now(UTC),
        record.quality,
        record.id or None,
    )


def _title_key(title: str) -> str:
    return title.strip().casefold()


def same_release(blocked: ReleaseIdentity, candidate: ReleaseIdentity) -> bool:
    """Whether a candidate is the blocked release, under ADR-0046 Decision 2."""

    if blocked.protocol.casefold() != candidate.protocol.casefold():
        return False
    if blocked.info_hash is not None and candidate.info_hash is not None:
        return blocked.info_hash == candidate.info_hash
    if _title_key(blocked.title) != _title_key(candidate.title):
        return False
    if blocked.indexer is None and blocked.size is None:
        return True
    if blocked.indexer is not None and blocked.indexer == candidate.indexer:
        return True
    return blocked.size is not None and blocked.size == candidate.size


def matching_entry(
    entries: Sequence[BlocklistEntry], release: Release, indexer: str
) -> BlocklistEntry | None:
    """The oldest entry that blocks this candidate, if one does."""

    candidate = release_identity(release, indexer)
    return next((entry for entry in entries if same_release(entry.release, candidate)), None)


class BlocklistPersistence(Protocol):
    def block(self, entry: BlocklistEntry) -> tuple[BlocklistEntry, bool]: ...
    def get(self, entry_id: str) -> BlocklistEntry: ...
    def list(
        self, target: LibraryTarget | None = None, *, excluding: Collection[str] = ()
    ) -> tuple[BlocklistEntry, ...]: ...
    def for_target(self, target: LibraryTarget) -> tuple[BlocklistEntry, ...]: ...
    def remove(self, entry_ids: Sequence[str]) -> tuple[BlocklistEntry, ...]: ...


class _Acquisitions(Protocol):
    def get(self, acquisition_id: str) -> AcquisitionRecord: ...


class _Removal(Protocol):
    def remove(
        self,
        acquisition_id: str,
        *,
        delete_data: bool = False,
        notify_client: bool = True,
        settled_transfer: bool = False,
    ) -> RemovedAcquisition: ...
    def refusal(self, acquisition_id: str) -> str: ...
    def transfer_held(
        self, acquisition_id: str, client: str, handle: str
    ) -> AbstractContextManager[bool]: ...


type SubmitSearch = Callable[[LibraryTarget, tuple[str, ...], str], SearchOperation]


@dataclass(frozen=True, slots=True)
class BlockOutcome:
    """What blocking one acquisition's release did, step by step.

    ``error`` means nothing was blocked and nothing else was attempted.
    Removal and search are reported separately because each is its own
    external effect: "blocked, but the entry could not be removed" and
    "blocked and removed, but the search was busy" are different recoveries.
    """

    acquisition_id: str
    entry: BlocklistEntry | None = None
    created: bool = False
    error: str = ""
    removal: RemovedAcquisition | None = None
    removal_error: str = ""
    search: SearchOperation | None = None
    search_error: str = ""


def _not_dropped(error: QueueEntryNotDropped) -> str:
    if error.deleted_data:
        return REMOVAL_NOT_SAVED_DATA_DELETED
    return REMOVAL_NOT_SAVED_CLIENT_TOLD if error.client_told else REMOVAL_NOT_SAVED


class BlocklistService:
    def __init__(
        self,
        store: BlocklistPersistence,
        writes: WriteCoordinator,
        acquisitions: _Acquisitions,
        removal: _Removal,
        submit_search: SubmitSearch,
    ) -> None:
        self._store = store
        self._writes = writes
        self._acquisitions = acquisitions
        self._removal = removal
        self._submit_search = submit_search

    def list(
        self, target: LibraryTarget | None = None, *, excluding: Collection[str] = ()
    ) -> tuple[BlocklistEntry, ...]:
        return self._store.list(target, excluding=excluding)

    def get(self, entry_id: str) -> BlocklistEntry:
        return self._store.get(entry_id)

    def block(self, record: AcquisitionRecord, reason: str) -> tuple[BlocklistEntry, bool]:
        """Block one acquisition's release for its target, idempotently."""

        entry = entry_for(record, reason)
        return self._writes.run(lambda: self._store.block(entry))

    def block_acquisitions(
        self,
        acquisition_ids: Sequence[str],
        *,
        reason: str = "",
        remove: bool = False,
        delete_data: bool = False,
        search: bool = False,
        category: str = "",
        settled_transfer: bool = False,
    ) -> tuple[BlockOutcome, ...]:
        """Block each selected acquisition's release, then act as asked.

        ``settled_transfer`` lets a removal with ``delete_data`` reach the
        transfer of an imported or failed entry (ADR-0071 Decision 3); the
        native surface asks for it, the compatibility queue does not.

        Per acquisition the order is block, then removal, then search, and a
        step only runs when the one before it held: a search after a removal
        that failed could start a second transfer beside a live one. Every
        acquisition is attempted and reported, whatever happened to the others.
        """

        if not acquisition_ids:
            raise ValueError("at least one acquisition is required")
        if len(set(acquisition_ids)) != len(acquisition_ids):
            raise ValueError("acquisition ids must be unique")
        if delete_data and not remove:
            raise ValueError("deleting downloaded data requires removing the entry")
        return tuple(
            self._block_one(
                acquisition_id,
                reason=reason,
                remove=remove,
                delete_data=delete_data,
                search=search,
                category=category,
                settled_transfer=settled_transfer,
            )
            for acquisition_id in acquisition_ids
        )

    def _block_one(
        self,
        acquisition_id: str,
        *,
        reason: str,
        remove: bool,
        delete_data: bool,
        search: bool,
        category: str,
        notify_client: bool = True,
        report_storage_errors: bool = True,
        settled_transfer: bool = False,
        queued_only: bool = False,
    ) -> BlockOutcome:
        """One acquisition's block, removal and search, each step reported.

        ``queued_only`` refuses, with ``NOT_QUEUED`` and nothing done, an entry
        that is not a live queue entry once its lock is held: the compatibility
        queue's contract, where only queued downloads have ids.

        ``report_storage_errors`` turns a database failure in the block or the
        removal into this acquisition's reported outcome, so a batch goes on to
        the next selection. Without it the failure is raised, as the
        compatibility queue needs for upstream's 500. Either way its text,
        which carries SQL and parameters, is logged and never reported.
        """

        try:
            initial = self._acquisitions.get(acquisition_id)
        except LookupError as error:
            return BlockOutcome(acquisition_id, error=str(error))
        # Block and removal act on the entry as read under its transfer's
        # lock, which import and the monitor take too: a read before it could
        # block a release imported meanwhile, or remove an entry that had
        # already left the queue. Terminal states never revert, so an
        # entry not grabbed when first read needs no lock.
        with self._held(initial) as same:
            try:
                record = self._acquisitions.get(acquisition_id)
            except LookupError as error:
                return BlockOutcome(acquisition_id, error=str(error))
            if record.state is AcquisitionState.GRABBED and not same:
                # Still grabbed but no longer on the transfer whose lock is
                # held: nothing rebinds a grabbed entry today, but acting on it
                # here would be outside its lock.
                return BlockOutcome(acquisition_id, error=ENTRY_CHANGED)
            if queued_only and (
                record.state is not AcquisitionState.GRABBED or record.superseded_by is not None
            ):
                return BlockOutcome(acquisition_id, error=NOT_QUEUED)
            # Before the block: blocking a release whose import then finishes
            # would block what was imported.
            if remove:
                if refused := self._removal.refusal(acquisition_id):
                    return BlockOutcome(acquisition_id, error=refused)
                # Asking may have finished the import.
                record = self._acquisitions.get(acquisition_id)
                if queued_only and record.state is not AcquisitionState.GRABBED:
                    return BlockOutcome(acquisition_id, error=NOT_QUEUED)
            try:
                entry, created = self.block(record, reason)
            except ValueError as error:
                return BlockOutcome(acquisition_id, error=str(error))
            except SQLAlchemyError:
                if not report_storage_errors:
                    raise
                logger.exception("blocking acquisition %s was not saved", acquisition_id)
                return BlockOutcome(acquisition_id, error=BLOCK_NOT_SAVED)
            removal: RemovedAcquisition | None = None
            if remove:
                try:
                    removal = self._removal.remove(
                        acquisition_id,
                        delete_data=delete_data,
                        notify_client=notify_client,
                        settled_transfer=settled_transfer,
                    )
                except (LookupError, RuntimeError) as error:
                    return BlockOutcome(
                        acquisition_id,
                        entry,
                        created,
                        removal_error=str(error) or type(error).__name__,
                    )
                except QueueEntryNotDropped as error:
                    if not report_storage_errors:
                        raise
                    logger.exception("blocked acquisition %s was not removed", acquisition_id)
                    return BlockOutcome(
                        acquisition_id, entry, created, removal_error=_not_dropped(error)
                    )
        if not search:
            return BlockOutcome(acquisition_id, entry, created, removal=removal)
        if record.state is AcquisitionState.GRABBED and (removal is None or removal.detached):
            # The blocked transfer may still be running: kept by request, or
            # its client refused or never heard the removal. A
            # replacement search would start a second download beside it.
            return BlockOutcome(
                acquisition_id,
                entry,
                created,
                removal=removal,
                search_error=LIVE_TRANSFER if removal is None else CLIENT_KEPT_TRANSFER,
            )
        try:
            operation = self._submit_search(record.target, record.item_keys, category)
        except (LookupError, RuntimeError, TypeError, ValueError) as error:
            return BlockOutcome(
                acquisition_id, entry, created, removal=removal, search_error=str(error)
            )
        except SQLAlchemyError:
            # The block and removal already held, so this is only the search's
            # failure. The error's own text carries SQL and its parameters.
            logger.exception("the search replacing acquisition %s was not saved", acquisition_id)
            return BlockOutcome(
                acquisition_id, entry, created, removal=removal, search_error=SEARCH_NOT_SAVED
            )
        return BlockOutcome(acquisition_id, entry, created, removal=removal, search=operation)

    def mark_failed(
        self,
        acquisition_id: str,
        *,
        remove_from_client: bool,
        search: bool,
    ) -> BlockOutcome:
        """Upstream's queue ``blocklist=true``: block, forget the entry, maybe search.

        The compatibility queue removal always drops the tracked entry; whether
        the client is told (and loses the data, as upstream's removal does) is
        ``remove_from_client``.
        """

        return self._block_one(
            acquisition_id,
            reason="Manually marked as failed",
            remove=True,
            delete_data=remove_from_client,
            search=search,
            category="",
            notify_client=remove_from_client,
            report_storage_errors=False,
            queued_only=True,
        )

    def _held(self, record: AcquisitionRecord) -> AbstractContextManager[bool]:
        if (
            record.state is AcquisitionState.GRABBED
            and record.download_client is not None
            and record.handle is not None
        ):
            return self._removal.transfer_held(record.id, record.download_client, record.handle)
        return nullcontext(False)

    def unblock(self, entry_ids: Sequence[str]) -> tuple[BlocklistEntry, ...]:
        """Forget entries; the next assessment reads only what remains."""

        unique = tuple(dict.fromkeys(entry_ids))
        return self._writes.run(lambda: self._store.remove(unique))
