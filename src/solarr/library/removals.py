"""Library removals that run in the background and can be followed (ADR-0088).

Deleting a long series' files takes longer than a browser or a proxy waits for
an answer, so a removal is started and then followed. One worker takes them in
order: each title is a sequence of host writes, and two at once would only wait
for each other.

They live in memory. A restart ends the work itself, and what it left is in the
library to be removed again; a stored copy would say no more than that, and
storing one would make starting a removal wait for the write the removal before
it holds.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from threading import Event, Lock
from uuid import uuid4

from solarr.library.target_removal import FileRemovalOutcome, TargetRemovalService
from solarr.log_text import counted, strip_urls
from solarr.media import LibraryTarget
from solarr.queue import ImportUnfinishedError

logger = logging.getLogger(__name__)


#: A finished removal stays at least this long, however many follow it: whoever
#: follows one that disappears can only take it for ended by a restart.
_KEEP_FINISHED_FOR = timedelta(hours=1)


class RemovalTitleState(StrEnum):
    PENDING = "pending"
    REMOVING = "removing"
    REMOVED = "removed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RemovalTitle:
    """One title of a removal: where it stands, and what could not be deleted."""

    target: LibraryTarget
    #: Read when the removal started: nothing can name the title afterwards.
    title: str
    state: RemovalTitleState = RemovalTitleState.PENDING
    files_done: int = 0
    #: Zero until its files are counted, and when they are to stay on disk.
    files_total: int = 0
    failed_files: tuple[FileRemovalOutcome, ...] = ()
    error: str | None = None


@dataclass(frozen=True, slots=True)
class LibraryRemoval:
    """One removal as it stood when it was read."""

    id: str
    created: datetime
    delete_files: bool
    titles: tuple[RemovalTitle, ...]
    ended: datetime | None = None

    def count(self, state: RemovalTitleState) -> int:
        return sum(title.state is state for title in self.titles)


def listed_removals(
    removals: Sequence[LibraryRemoval], excluding: Collection[str]
) -> tuple[LibraryRemoval, ...]:
    """``removals`` as a list names them while the owners in ``excluding`` are off.

    A finished one says nothing of their titles, and is left out if it had no
    other. A running one was started and stays whole until it ends.
    """

    if not excluding:
        return tuple(removals)
    listed: list[LibraryRemoval] = []
    for removal in removals:
        if removal.ended is None:
            listed.append(removal)
            continue
        titles = tuple(title for title in removal.titles if title.target.owner not in excluding)
        if titles:
            listed.append(replace(removal, titles=titles))
    return tuple(listed)


class _Stopped(Exception):
    """The host is shutting down: leave the rest of this removal undone."""


class LibraryRemovalRunner:
    """Runs removals one after another and answers where each one stands."""

    def __init__(
        self,
        removals: TargetRemovalService,
        *,
        keep_finished: int = 20,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._removals = removals
        self._keep_finished = keep_finished
        self._clock = clock
        self._lock = Lock()
        #: By id, oldest first.
        self._known: dict[str, LibraryRemoval] = {}
        self._closing = Event()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="solarr-removal")

    def start(
        self, targets: Sequence[LibraryTarget], *, delete_files: bool = False
    ) -> LibraryRemoval:
        """Queue a removal and answer it at once, before any of its work."""

        if not targets:
            raise ValueError("a removal needs at least one target")
        if len(set(targets)) != len(targets):
            raise ValueError("a removal names a target twice")
        removal = LibraryRemoval(
            uuid4().hex,
            self._clock(),
            delete_files,
            tuple(RemovalTitle(target, self._removals.title_of(target)) for target in targets),
        )
        with self._lock:
            if self._closing.is_set():
                raise RuntimeError("the host is shutting down")
            self._known[removal.id] = removal
            self._executor.submit(self._run, removal)
        return removal

    def get(self, removal_id: str) -> LibraryRemoval:
        with self._lock:
            removal = self._known.get(removal_id)
        if removal is None:
            raise LookupError(f"unknown removal: {removal_id!r}")
        return removal

    def list(self) -> tuple[LibraryRemoval, ...]:
        """Every removal still running and the recently finished ones, oldest first."""

        with self._lock:
            return tuple(self._known.values())

    def waiting(self) -> frozenset[LibraryTarget]:
        """The titles a running or queued removal has yet to finish."""

        with self._lock:
            return frozenset(
                title.target
                for removal in self._known.values()
                if removal.ended is None
                for title in removal.titles
                if title.state in (RemovalTitleState.PENDING, RemovalTitleState.REMOVING)
            )

    def shutdown(self) -> None:
        """Refuse new removals, and stop the running one at its next file."""

        with self._lock:
            self._closing.set()
        self._executor.shutdown(wait=True, cancel_futures=True)

    def _run(self, removal: LibraryRemoval) -> None:
        logger.info(
            "removal %s started: %s, files %s",
            removal.id,
            counted(len(removal.titles), "title"),
            "deleted" if removal.delete_files else "kept",
        )
        try:
            for index, title in enumerate(removal.titles):
                self._remove(removal, index, title.target)
        except _Stopped:
            logger.warning("removal %s stopped by shutdown; what is left stays", removal.id)
            return
        ended = self._finish(removal.id)
        logger.info(
            "removal %s finished: %d removed, %d failed",
            removal.id,
            ended.count(RemovalTitleState.REMOVED),
            ended.count(RemovalTitleState.FAILED),
        )

    def _remove(self, removal: LibraryRemoval, index: int, target: LibraryTarget) -> None:
        def update(change: Callable[[RemovalTitle], RemovalTitle]) -> None:
            self._change(
                removal.id,
                lambda known: replace(
                    known,
                    titles=tuple(
                        change(title) if position == index else title
                        for position, title in enumerate(known.titles)
                    ),
                ),
            )

        def on_file(done: int, total: int) -> None:
            self._stop_if_closing()
            update(lambda title: replace(title, files_done=done, files_total=total))

        def fail(error: str, failed: tuple[FileRemovalOutcome, ...] = ()) -> None:
            update(
                lambda title: replace(
                    title, state=RemovalTitleState.FAILED, error=error, failed_files=failed
                )
            )

        self._stop_if_closing()
        update(lambda title: replace(title, state=RemovalTitleState.REMOVING))
        subject = f"{target.owner}/{target.key}"
        try:
            outcome = self._removals.remove_owned(
                target, delete_files=removal.delete_files, on_file=on_file
            )
        except _Stopped:
            raise
        except (LookupError, OSError, ValueError, ImportUnfinishedError) as error:
            logger.warning("removal %s: %s was not removed: %s", removal.id, subject, error)
            fail(str(error))
        except Exception as error:
            # A host bug or a storage failure: this title failed, the others may not.
            logger.exception("removal %s: %s failed unexpectedly", removal.id, subject)
            fail(f"{type(error).__name__}: {strip_urls(str(error))}")
        else:
            if outcome.removed:
                update(lambda title: replace(title, state=RemovalTitleState.REMOVED))
                return
            failed = tuple(file for file in outcome.files if file.status == "failed")
            logger.warning(
                "removal %s: %s was not removed: %s%s",
                removal.id,
                subject,
                outcome.error,
                "".join(f"; {file.path}: {file.error}" for file in failed),
            )
            fail(outcome.error or "", failed)

    def _stop_if_closing(self) -> None:
        if self._closing.is_set():
            raise _Stopped

    def _change(self, removal_id: str, change: Callable[[LibraryRemoval], LibraryRemoval]) -> None:
        with self._lock:
            self._known[removal_id] = change(self._known[removal_id])

    def _finish(self, removal_id: str) -> LibraryRemoval:
        """End a removal and forget the oldest finished ones."""

        with self._lock:
            now, known = self._clock(), self._known[removal_id]
            # Never before its start, should the clock have stepped back since.
            ended = replace(known, ended=max(now, known.created))
            self._known[removal_id] = ended
            finished = [one for one in self._known.values() if one.ended is not None]
            for surplus in finished[: max(0, len(finished) - self._keep_finished)]:
                if surplus.ended is not None and surplus.ended < now - _KEEP_FINISHED_FOR:
                    del self._known[surplus.id]
            return ended
