"""Reading managed files with ffprobe and keeping what was read (ADR-0070).

A file is read again when it changed since its last reading (size or
modification time), when what is stored changed shape, or a day after a read
that failed. Reads never run inside a host write: imports and file changes
queue the file for one background worker, and an hourly pass queues whatever
the worker missed. Nothing here knows a media kind.
"""

from __future__ import annotations

import logging
import os
import subprocess
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
from typing import Literal, Protocol

from solarr.events import EventBus, EventSubscription, ImportCompleted, ItemFileChanged
from solarr.files.subtitle_files import SettingValues
from solarr.log_text import counted
from solarr.media import LibraryTarget
from solarr.media.info import (
    MEDIA_INFO_REVISION,
    PROBE_TIMEOUT,
    FfprobeReader,
    MediaFacts,
    UnreadableVideo,
    find_ffprobe,
)
from solarr.storage.media_info import MediaInfoReading
from solarr.system.scheduler import ScheduledTask, StopSignal

__all__ = [
    "MEDIA_ANALYSIS_TASK",
    "MediaAnalysisService",
    "MediaAnalysisSettings",
]

logger = logging.getLogger(__name__)

ENABLED_SETTING = "media_info.enabled"
MEDIA_ANALYSIS_TASK = "media.analyse"
MEDIA_ANALYSIS_INTERVAL = timedelta(hours=1)
#: A file whose read failed is tried again no sooner than this, unless it changes.
RETRY_AFTER = timedelta(days=1)
#: Initial backoff before ``read_source`` retries an unchanged file that failed;
#: further failures multiply the wait until it reaches ``RETRY_AFTER``.
SOURCE_RETRY_INITIAL = timedelta(minutes=5)
_SOURCE_RETRY_FACTOR = 4
_SOURCE_FAILURE_LIMIT = 512
#: How much of a failure is kept and shown.
_ERROR_LIMIT = 500
#: Upstream's ``DiskExtensions`` and ``StreamingExtensions``, and Nero's disc
#: image: never probed.
SKIPPED_SUFFIXES = frozenset({".img", ".iso", ".nrg", ".vob", ".m3u", ".strm"})

#: Where one file stands, for a reader deciding whether to look again:
#: ``pending`` is the only state that changes without the file changing.
type FileState = Literal["pending", "analysed", "failed", "skipped", "missing", "off"]
type _FileStamp = tuple[int, int, int]
type _ProbeIdentity = tuple[str, _FileStamp | None]


@dataclass(frozen=True, slots=True)
class _SourceFailure:
    file_stamp: _FileStamp
    probe: _ProbeIdentity
    error: str
    retry_at: datetime
    delay: timedelta


def _file_stamp(path: Path) -> _FileStamp | None:
    try:
        status = os.stat(path)
    except OSError:
        return None
    return status.st_size, status.st_mtime_ns, status.st_ctime_ns


class Reader(Protocol):
    def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts: ...


class Readings(Protocol):
    def get_many(self, paths: Iterable[str]) -> Mapping[str, MediaInfoReading]: ...

    def index(self) -> Mapping[str, MediaInfoReading]: ...

    def save(self, reading: MediaInfoReading) -> None: ...

    def forget(self, paths: Iterable[str]) -> int: ...


def _decodes(reading: MediaInfoReading) -> bool:
    """Whether a stored reading says something: a failure, or facts that
    still decode. Damaged facts are as good as none and are read again."""

    return reading.facts_json is None or MediaFacts.from_stored(reading.facts_json) is not None


class MediaAnalysisSettings:
    """*Analyse video files*; on unless saved off, as upstream's default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def enabled(self) -> bool:
        return self._settings.get(ENABLED_SETTING) != "false"

    def set_enabled(self, enabled: bool) -> bool:
        self._settings.set(ENABLED_SETTING, "true" if enabled else "false")
        logger.info("file analysis %s", "on" if enabled else "off")
        return enabled


class MediaAnalysisService:
    def __init__(
        self,
        readings: Readings,
        managed_paths: Callable[[], Iterable[str]],
        target_paths: Callable[[LibraryTarget, Iterable[str]], Iterable[str]],
        settings: MediaAnalysisSettings,
        *,
        ffprobe: Callable[[], str | None] = find_ffprobe,
        reader: Callable[[str], Reader] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._readings = readings
        self._managed_paths = managed_paths
        self._target_paths = target_paths
        self._settings = settings
        self._ffprobe = ffprobe
        self._reader = reader or (lambda executable: FfprobeReader(executable, stop=self._stopped))
        self._clock = clock
        self._queue: SimpleQueue[str | None] = SimpleQueue()
        # Paths waiting in the queue, so an import's two events and an hourly
        # pass over a backlog never queue one file twice.
        self._queued: set[str] = set()
        self._queued_lock = Lock()
        self._stopped = Event()
        self._lifecycle = Lock()
        self._thread: Thread | None = None
        # One read at a time, including explicit reads from other callers.
        self._reading = Lock()
        # Recent pre-import failures backed off per unchanged file + ffprobe.
        self._source_failures: dict[str, _SourceFailure] = {}
        self._source_epoch = 0
        self._source_failures_lock = Lock()

    @property
    def settings(self) -> MediaAnalysisSettings:
        return self._settings

    def ffprobe_path(self) -> str | None:
        return self._ffprobe()

    def task(self) -> ScheduledTask:
        return ScheduledTask(
            MEDIA_ANALYSIS_TASK,
            lambda: MEDIA_ANALYSIS_INTERVAL,
            self._settings.enabled,
            self.run_scheduled,
        )

    def facts(self, paths: Iterable[str]) -> Mapping[str, MediaInfoReading]:
        """The stored reading of each path that has one.

        One from an older revision is still served while the worker reads the
        file again: what it says stays true, and a whole library's facts must
        not vanish for the days a re-read can take. One that no longer decodes
        counts as none wherever it is read.
        """

        return self._readings.get_many(paths)

    def states(
        self, paths: Iterable[str]
    ) -> Mapping[str, tuple[FileState, MediaInfoReading | None]]:
        """Each file's state, with its reading where that reading still
        describes the file on disk (same size and modification time).

        While no reading can come (analysis off, no ffprobe) nothing is
        ``stat``-ed: what is stored is answered as ``off``, unchecked, so a
        page of a title on a slow mount costs no file system work.
        """

        wanted = list(dict.fromkeys(paths))
        readings = {
            path: reading for path, reading in self.facts(wanted).items() if _decodes(reading)
        }
        reading_possible = self._settings.enabled() and self._ffprobe() is not None
        answers: dict[str, tuple[FileState, MediaInfoReading | None]] = {}
        for path in wanted:
            if Path(path).suffix.casefold() in SKIPPED_SUFFIXES:
                answers[path] = ("skipped", None)
                continue
            if not reading_possible:
                answers[path] = ("off", readings.get(path))
                continue
            try:
                status = os.stat(path)
            except OSError:
                answers[path] = ("missing", None)
                continue
            reading = readings.get(path)
            if (
                reading is not None
                and reading.size == status.st_size
                and reading.mtime_ns == status.st_mtime_ns
            ):
                state: FileState = "analysed" if reading.facts_json is not None else "failed"
                answers[path] = (state, reading)
            else:
                answers[path] = ("pending", None)
        return answers

    def stored_facts(self, path: str) -> MediaFacts | None:
        """What a stored reading says of the file on disk, for naming it."""

        _state, reading = self.states((path,))[path]
        return None if reading is None else MediaFacts.from_stored(reading.facts_json)

    def awaits_reading(self, path: str) -> bool:
        """Whether a reading of this file is still to come."""

        return self.states((path,))[path][0] == "pending"

    def read_source(self, path: Path, *, timeout: float | None = None) -> MediaFacts | None:
        """Read a file about to be imported; None when that gave no answer.

        Raises ``UnreadableVideo`` when ffprobe finds no media in the file.
        Upstream reads a file as it imports it. This runs before the host
        write, so the write never waits on ffprobe, and beside the worker
        rather than behind it, so an import never waits for a backlog. What
        it reads is not stored: the placed file's reading is the worker's.
        ``timeout`` shortens the read for a caller with a deadline.
        """

        if not self._settings.enabled() or path.suffix.casefold() in SKIPPED_SUFFIXES:
            return None
        ffprobe = self._ffprobe()
        if ffprobe is None:
            return None
        key = str(path)
        file_stamp = _file_stamp(path)
        probe: _ProbeIdentity = (ffprobe, _file_stamp(Path(ffprobe)))
        now = self._clock()
        previous: _SourceFailure | None = None
        with self._source_failures_lock:
            cached = self._source_failures.get(key)
            if (
                cached is not None
                and file_stamp is not None
                and cached.file_stamp == file_stamp
                and cached.probe == probe
            ):
                if now < cached.retry_at:
                    return None
                previous = cached
            started_epoch = self._source_epoch
        try:
            facts = self._reader(ffprobe).read(path, timeout=timeout)
        except (InterruptedError, UnreadableVideo):
            # Shutting down says nothing of the file: the import must wait for
            # the next start, not take a name with its media facts missing.
            with self._source_failures_lock:
                self._source_failures.pop(key, None)
                self._source_epoch += 1
            raise
        except (OSError, ValueError, subprocess.SubprocessError) as failure:
            message = (str(failure) or type(failure).__name__)[:_ERROR_LIMIT]
            # Do not back off a caller-shortened timeout: a later poll may have
            # the full budget. Also skip caching if the file changed during read.
            short_timeout = (
                isinstance(failure, subprocess.TimeoutExpired)
                and timeout is not None
                and timeout < PROBE_TIMEOUT
            )
            if previous is not None and previous.error == message:
                logger.debug("could not read %s before its import: %s", path, message)
            else:
                logger.warning("could not read %s before its import: %s", path, message)
            if not short_timeout and file_stamp is not None and _file_stamp(path) == file_stamp:
                delay = (
                    min(previous.delay * _SOURCE_RETRY_FACTOR, RETRY_AFTER)
                    if previous is not None
                    else SOURCE_RETRY_INITIAL
                )
                recorded = _SourceFailure(
                    file_stamp=file_stamp,
                    probe=probe,
                    error=message,
                    retry_at=self._clock() + delay,
                    delay=delay,
                )
                with self._source_failures_lock:
                    if self._source_epoch == started_epoch:
                        self._source_failures.pop(key, None)
                        self._source_failures[key] = recorded
                        self._source_epoch += 1
                        while len(self._source_failures) > _SOURCE_FAILURE_LIMIT:
                            self._source_failures.pop(next(iter(self._source_failures)))
            return None
        with self._source_failures_lock:
            self._source_failures.pop(key, None)
            self._source_epoch += 1
        return facts

    def _due(self, path: str, reading: MediaInfoReading | None) -> os.stat_result | None:
        """The file's stat when it should be read now; None when not."""

        if Path(path).suffix.casefold() in SKIPPED_SUFFIXES:
            return None
        try:
            status = os.stat(path)
        except OSError:
            return None
        if reading is None or reading.revision != MEDIA_INFO_REVISION or not _decodes(reading):
            return status
        if reading.size != status.st_size or reading.mtime_ns != status.st_mtime_ns:
            return status
        if reading.error is not None and self._clock() - reading.analysed_at >= RETRY_AFTER:
            return status
        return None

    def analyse(self, path: str, reader: Reader | None = None) -> bool | None:
        """Read one file when it is due: whether the read succeeded, or None
        when the file was not due or no ffprobe was found."""

        with self._reading:
            status = self._due(path, self._readings.get_many((path,)).get(path))
            if status is None:
                return None
            if reader is None:
                ffprobe = self._ffprobe()
                if ffprobe is None:
                    return None
                reader = self._reader(ffprobe)
            facts_json: str | None = None
            error: str | None = None
            try:
                facts_json = reader.read(Path(path)).to_json()
            except (OSError, ValueError, subprocess.SubprocessError) as failure:
                error = (str(failure) or type(failure).__name__)[:_ERROR_LIMIT]
                logger.warning("could not analyse %s: %s", path, error)
            if self._stopped.is_set():
                return None
            self._readings.save(
                MediaInfoReading(
                    path,
                    status.st_size,
                    status.st_mtime_ns,
                    MEDIA_INFO_REVISION,
                    self._clock(),
                    facts_json,
                    error,
                )
            )
            return error is None

    def run_scheduled(self, stop: StopSignal) -> str:
        """Forget unmanaged readings and queue every managed file for a check.

        Whether a file is due needs its ``stat``, and a library on a slow or
        hung mount must not hold the shared scheduler while that runs, so the
        worker decides; a file still queued from the last pass is not queued
        again.
        """

        stored = self._readings.index()
        managed = set(self._managed_paths())
        forgotten = self._readings.forget(path for path in stored if path not in managed)
        if self._ffprobe() is None:
            return "ffprobe was not found; no file was analysed"
        queued = 0
        for path in sorted(managed):
            if stop.is_set() or self._stopped.is_set():
                break
            if Path(path).suffix.casefold() not in SKIPPED_SUFFIXES and self._enqueue(path):
                queued += 1
        summary = f"queued {counted(queued, 'file')} for a check"
        if forgotten:
            summary += f", forgot {forgotten} unmanaged"
        return summary

    # The import-time worker.

    def subscribe(self, events: EventBus) -> tuple[EventSubscription, ...]:
        """Queue files as imports and file records change them."""

        def imported(event: ImportCompleted) -> None:
            self.submit(self._target_paths(event.record.target, event.record.item_keys))

        def changed(event: ItemFileChanged) -> None:
            self.submit(self._target_paths(event.target, (event.item_key,)))

        return (
            events.subscribe(ImportCompleted, imported),
            events.subscribe(ItemFileChanged, changed),
        )

    def submit(self, paths: Iterable[str]) -> None:
        if not self._settings.enabled():
            return
        for path in paths:
            self._enqueue(path)

    def _enqueue(self, path: str) -> bool:
        """Queue one path unless it is already waiting; whether it was queued."""

        with self._queued_lock:
            if path in self._queued:
                return False
            self._queued.add(path)
        self._queue.put(path)
        return True

    def start(self) -> None:
        with self._lifecycle:
            if self._thread is not None:
                return
            self._stopped.clear()
            self._thread = Thread(target=self._work, name="solarr-media-analysis", daemon=True)
            self._thread.start()

    def shutdown(self) -> None:
        with self._lifecycle:
            thread, self._thread = self._thread, None
            if thread is None:
                return
            self._stopped.set()
            self._queue.put(None)
        thread.join(timeout=5)

    def _work(self) -> None:
        while not self._stopped.is_set():
            try:
                path = self._queue.get(timeout=1.0)
            except Empty:
                continue
            if path is None:
                continue
            with self._queued_lock:
                self._queued.discard(path)
            if not self._settings.enabled():
                continue
            try:
                self.analyse(path)
            except Exception:
                logger.exception("analysing %s failed", path)
