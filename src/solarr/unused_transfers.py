"""Finished downloads no library file uses, and their removal (ADR-0071 Decision 6).

A transfer is used while a recorded library file is one of its files by path,
or links the same bytes: the same ``(st_dev, st_ino)``, as an import's hardlink
does. Everything else a client holds in its own category, finished, is unused:
a release an upgrade replaced or a block rejected, a copy-imported release
whose library file is its own copy, or one Solarr never imported.

Computed on demand, never stored: one listing per client, one status read per
finished transfer for its files (a few in flight at once), and one stat per
recorded library file. A transfer whose files the host cannot see is unknown,
not unused, and is left out with a count in the client's note.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Protocol

from solarr.log_text import strip_urls
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus

__all__ = ["TransferRemoval", "UnlistedClient", "UnusedTransfer", "UnusedTransfers"]

logger = logging.getLogger(__name__)

#: How long one client call may take; the list waits on every client in turn.
CALL_TIMEOUT = 30.0
UNSCOPED = "no category is set, so Solarr cannot tell which of its downloads are its own"
NOT_OWN = "it is not one of this client's own downloads"
UNSEEN = "Solarr cannot see its files, so cannot tell whether the library uses them"
#: Status reads in flight at once while the list resolves transfers' files.
_READS = 4
_UNSEEN = object()


def _unseen(count: int) -> str:
    return (
        f"{count} finished download{'' if count == 1 else 's'} left out: Solarr cannot"
        " see their files, so cannot tell whether the library uses them"
    )


@dataclass(frozen=True, slots=True)
class UnusedTransfer:
    client: str
    handle: str
    name: str | None
    size: int | None
    ratio: float | None
    seed_goal_met: bool | None
    #: The newest queue entry bound to it, when one is.
    acquisition: str | None


@dataclass(frozen=True, slots=True)
class UnlistedClient:
    """A client whose transfers are not in the list, and why."""

    client: str
    reason: str


@dataclass(frozen=True, slots=True)
class UnusedListing:
    transfers: tuple[UnusedTransfer, ...]
    unlisted: tuple[UnlistedClient, ...]


@dataclass(frozen=True, slots=True)
class TransferRemoval:
    client: str
    handle: str
    #: Why it was left in the client; empty once removed with its data.
    error: str = ""


class Clients(Protocol):
    def capable_keys(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None = None
    ) -> tuple[str, ...]: ...

    def transfers_with_timeout(
        self, key: str, *, timeout: float
    ) -> tuple[DownloadStatus, ...] | None: ...

    def download_status_with_timeout(
        self, key: str, handle: DownloadHandle, *, details: bool = False, timeout: float
    ) -> DownloadStatus: ...


class Acquisitions(Protocol):
    def bound_entries(self, client: str, handle: str) -> tuple[AcquisitionRecord, ...]: ...

    def remove_finished_transfer(
        self, client: str, handle: str, *, require_imported: bool = False
    ) -> str: ...


class LibraryPaths(Protocol):
    def library_paths(self) -> Iterable[str]: ...


class UnusedTransfers:
    def __init__(self, clients: Clients, acquisitions: Acquisitions, library: LibraryPaths) -> None:
        self._clients = clients
        self._acquisitions = acquisitions
        self._library = library

    def list(self) -> UnusedListing:
        links = _LibraryLinks(self._library.library_paths())
        found: list[UnusedTransfer] = []
        unlisted: list[UnlistedClient] = []
        for client in self._clients.capable_keys(frozenset()):
            listed, refusal = self._own(client)
            if listed is None:
                unlisted.append(UnlistedClient(client, refusal))
                continue
            finished = [status for status in listed if status.state is DownloadState.COMPLETED]
            # One status read per transfer whose listing left out its files;
            # a few at a time, as a category can hold hundreds.
            with ThreadPoolExecutor(max_workers=_READS) as reads:
                verdicts = list(reads.map(partial(self._unused, client, links=links), finished))
            found.extend(verdict for verdict in verdicts if isinstance(verdict, UnusedTransfer))
            unseen = sum(verdict is _UNSEEN for verdict in verdicts)
            if unseen:
                unlisted.append(UnlistedClient(client, _unseen(unseen)))
        return UnusedListing(tuple(found), tuple(unlisted))

    def remove(self, transfers: Sequence[tuple[str, str]]) -> tuple[TransferRemoval, ...]:
        """Remove each with its data, re-checked first; every one is answered.

        Only a transfer the client lists as its own can be removed: the host may
        never be handed another application's downloads (ADR-0071 Decision 2),
        whatever a caller names.
        """

        if not transfers:
            raise ValueError("at least one transfer is required")
        if len(set(transfers)) != len(transfers):
            raise ValueError("transfers must be unique")
        links = _LibraryLinks(self._library.library_paths())
        owned: dict[str, tuple[frozenset[str] | None, str]] = {}
        for client in dict.fromkeys(client for client, _ in transfers):
            listed, refusal = self._own(client)
            owned[client] = (
                None if listed is None else frozenset(item.handle.id for item in listed),
                refusal,
            )
        answers: list[TransferRemoval] = []
        for client, handle in transfers:
            handles, refusal = owned[client]
            if handles is None:
                answers.append(TransferRemoval(client, handle, refusal))
            elif handle not in handles:
                answers.append(TransferRemoval(client, handle, NOT_OWN))
            else:
                answers.append(self._remove_one(client, handle, links))
        return tuple(answers)

    def _own(self, client: str) -> tuple[tuple[DownloadStatus, ...] | None, str]:
        """The client's own transfers, or None and why not."""

        try:
            listed = self._clients.transfers_with_timeout(client, timeout=CALL_TIMEOUT)
        except Exception as error:  # noqa: BLE001 -- one client never hides the others
            return None, _said(error)
        if listed is None:
            return None, UNSCOPED
        return listed, ""

    def _remove_one(self, client: str, handle: str, links: _LibraryLinks) -> TransferRemoval:
        try:
            current = self._clients.download_status_with_timeout(
                client, DownloadHandle(handle), timeout=CALL_TIMEOUT
            )
        except Exception as error:  # noqa: BLE001 -- answered per transfer
            return TransferRemoval(client, handle, _said(error))
        if current.state is not DownloadState.COMPLETED:
            return TransferRemoval(client, handle, f"it is not finished ({current.message})")
        used = links.uses(current.files)
        if used is None:
            return TransferRemoval(client, handle, UNSEEN)
        if used:
            return TransferRemoval(client, handle, "a library file uses it")
        reason = self._acquisitions.remove_finished_transfer(client, handle)
        if reason:
            return TransferRemoval(client, handle, reason)
        logger.info("removed unused download %s from client %s with its data", handle, client)
        return TransferRemoval(client, handle)

    def _unused(
        self, client: str, listed: DownloadStatus, links: _LibraryLinks
    ) -> UnusedTransfer | object | None:
        """The row, None when it is in use, or `_UNSEEN` when that cannot be told."""

        handle = listed.handle.id
        bound = self._acquisitions.bound_entries(client, handle)
        if any(record.state is AcquisitionState.GRABBED for record in bound):
            # Still to import: its files are about to become the library's.
            return None
        files = listed.files
        if not files:
            try:
                files = self._clients.download_status_with_timeout(
                    client, listed.handle, timeout=CALL_TIMEOUT
                ).files
            except Exception as error:  # noqa: BLE001 -- unknown files are not evidence of use
                logger.warning(
                    "could not read the files of download %s on client %s: %s",
                    handle,
                    client,
                    _said(error),
                )
                return _UNSEEN
        used = links.uses(files)
        if used is None:
            return _UNSEEN
        if used:
            return None
        telemetry = listed.telemetry
        return UnusedTransfer(
            client,
            handle,
            None if telemetry is None else telemetry.name,
            None if telemetry is None else telemetry.total_bytes,
            None if telemetry is None else telemetry.ratio,
            listed.seed_goal_met,
            bound[-1].id if bound else None,
        )


class _LibraryLinks:
    """Every recorded library file, by path and by the bytes it names."""

    def __init__(self, paths: Iterable[str]) -> None:
        self._paths: set[str] = set()
        self._entries: set[tuple[int, int]] = set()
        #: Where the library files that cannot be seen now would be.
        self._absent: set[str] = set()
        for path in paths:
            self._paths.add(path)
            try:
                found = os.stat(path)
            except OSError:
                self._absent.add(os.path.realpath(path))
                continue
            self._entries.add((found.st_dev, found.st_ino))

    def uses(self, files: Iterable[str]) -> bool | None:
        """Whether a library file uses any of them; None when that cannot be told.

        No files, or a file the host cannot see, is unknown rather than unused:
        a client whose save path is mounted elsewhere would otherwise make every
        download, hardlinked or not, look unused. A link without a target tells
        nothing, so the other files decide, unless a library file that is not
        there either leads to the same place: a mount that is away hides both.
        """

        seen = False
        for path in files:
            if path in self._paths:
                return True
            try:
                found = os.stat(path)
            except OSError:
                if not os.path.islink(path):
                    return None
                if os.path.realpath(path) in self._absent:
                    return True
                continue
            seen = True
            if (found.st_dev, found.st_ino) in self._entries:
                return True
        return False if seen else None


def _said(error: Exception) -> str:
    return strip_urls(str(error)) or type(error).__name__
