"""What every part of the acquisition pipeline shares: the media module
contract it reads and the per-transfer locks it holds.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import PurePosixPath
from threading import Lock, RLock
from typing import Protocol

from solarr.media import CleanupModule, FileFacts, MediaItem, MediaTypeModule, PresentableModule
from solarr.queue import AcquisitionRecord
from solarr_plugin_api import IndexerQuery, MetadataResult


@dataclass
class _HeldTransfer:
    lock: RLock
    waiters: int = 0


class TransferLifecycle:
    """Per-transfer serialization without coupling unrelated client handles."""

    def __init__(self) -> None:
        self._guard = Lock()
        self._locks: dict[tuple[str, str], _HeldTransfer] = {}

    @contextmanager
    def lock(self, client: str, handle: str, *, timeout: float | None = None) -> Generator[None]:
        key = (client, handle)
        with self._guard:
            entry = self._locks.get(key)
            if entry is None:
                entry = _HeldTransfer(RLock())
                self._locks[key] = entry
            entry.waiters += 1
        acquired = False
        try:
            acquired = entry.lock.acquire(timeout=-1 if timeout is None else timeout)
            if not acquired:
                raise TimeoutError("active transfer is busy")
            yield
        finally:
            if acquired:
                entry.lock.release()
            with self._guard:
                entry.waiters -= 1
                if entry.waiters == 0 and self._locks.get(key) is entry:
                    del self._locks[key]

    @contextmanager
    def for_record(
        self, record: AcquisitionRecord, *, timeout: float | None = None
    ) -> Generator[None]:
        """Hold the lock of the transfer ``record`` names, or of the record before it has one."""

        with self.lock(
            record.download_client or "acquisition",
            record.handle or record.id,
            timeout=timeout,
        ):
            yield


class MediaNaming(Protocol):
    """Naming operations a media module owns (PLAN §4.2, ADR-0021 Decision 4)."""

    def search_query(self, items: tuple[MediaItem, ...]) -> str: ...

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]: ...

    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath: ...


class MediaRuntime(Protocol):
    """How long a set of items runs, from recorded metadata (ADR-0048 Decision 2)."""

    def runtime_minutes(
        self, items: tuple[MediaItem, ...], metadata: MetadataResult | None
    ) -> int | None: ...


class MediaFeed(Protocol):
    """Where a module's releases are posted in an indexer's feed (ADR-0057)."""

    @property
    def feed_categories(self) -> tuple[int, ...]:
        """The Newznab category families this module's releases are posted under."""
        ...

    @property
    def feed_kinds(self) -> tuple[str, ...]:
        """The search kinds (``IndexerQuery.kind``) this module's queries state."""
        ...


class AcquirableModule(MediaTypeModule, MediaNaming, MediaRuntime, MediaFeed, Protocol):
    """A media module that can claim releases, name imports, state runtime and
    say where its releases are posted."""


class HostMediaModule(AcquirableModule, PresentableModule, CleanupModule, Protocol):
    """Combined module protocol satisfied by every built-in host media module."""

    @property
    def cleanup_kind(self) -> str:
        """The ``external_kind`` of its cleanup descriptors, known without any title."""
        ...
