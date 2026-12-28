"""Host, storage and provider health checks, and the bounded diagnostic log.

ADR-0049 owns the contract: what is checked and how long each check may take,
what "stale" and "unknown" mean, how text is redacted before it is kept, and
how long diagnostic entries are retained. Nothing here reads a media kind.
"""

from __future__ import annotations

import logging
import os
import platform
import re
import shutil
import sqlite3
import sys
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from logging.handlers import RotatingFileHandler
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock, Thread
from time import monotonic
from typing import Protocol, Self, cast, override

from solarr.jobs import TERMINAL_JOB_STATES, Job, JobService, JobState
from solarr.lifecycle import InstanceStatus
from solarr.log_text import REMOVED, counted, redact_credentials, strip_urls
from solarr.native import format_instant
from solarr.plugin_channel import PluginStarting
from solarr.plugins import PluginDiagnostic
from solarr_plugin_api import ProbeResult

logger = logging.getLogger(__name__)

HEALTH_JOB_KIND = "diagnostics.health"
DEFAULT_HEALTH_CHECK_INTERVAL = 6 * 60 * 60.0
DEFAULT_STALE_AFTER = timedelta(hours=12)
PROVIDER_CHECK_TIMEOUT = 15.0
LOCAL_CHECK_TIMEOUT = 5.0
CHECK_CONCURRENCY = 4
LOW_SPACE_WARNING = 1024**3
LOW_SPACE_ERROR = 100 * 1024**2
MESSAGE_LIMIT = 500
ENTRY_CAPACITY = 1000
ENTRY_MESSAGE_LIMIT = 2000


# --- redaction ---------------------------------------------------------------


class Redactor:
    """Removes credentials from diagnostic text before anything keeps it.

    Stored secret values are substituted first and longest first, so a secret
    that contains another is removed whole. Without ``generation`` they are
    read on every call. With it, the set read last is reused while
    ``generation()`` returns the value it returned for that read and the read
    is younger than ``max_age`` seconds: the host bumps the generation on
    every stored configuration write and it includes the API key, so a secret
    saved a moment ago is already one the log cannot keep, and ``max_age``
    bounds how long a write by another process over the same database can go
    unseen. When a read fails (a locked database), the last set that was read
    is used, so a failure never removes a secret from redaction.
    """

    def __init__(
        self,
        secrets: Callable[[], Iterable[str]],
        generation: Callable[[], object] | None = None,
        *,
        max_age: float = 30.0,
    ) -> None:
        self._secrets = secrets
        self._generation = generation
        self._max_age = max_age
        # One immutable (values, generation, read_at) snapshot, replaced in a
        # single assignment so concurrent callers never pair one read's values
        # with another's generation. A fresh sentinel generation equals no
        # real one, so the first call always reads.
        self._cache: tuple[list[str], object, float] = ([], object(), 0.0)

    def __call__(self, text: str) -> str:
        redacted = text
        for value in self._values():
            redacted = redacted.replace(value, REMOVED)
        return redact_credentials(redacted)

    def _values(self) -> list[str]:
        cached, seen, read_at = self._cache
        try:
            if self._generation is None:
                current: object = None
            else:
                current = self._generation()
                if current == seen and monotonic() - read_at < self._max_age:
                    return cached
            started = monotonic()
            values = sorted({value for value in self._secrets() if value}, key=len, reverse=True)
        except Exception:  # noqa: BLE001 -- redaction must never fail the caller
            return cached
        self._cache = (values, current, started)
        return values


def _bounded(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


# --- diagnostic entries ------------------------------------------------------


class EntryLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


_LEVEL_RANK = {EntryLevel.INFO: 0, EntryLevel.WARNING: 1, EntryLevel.ERROR: 2}


@dataclass(frozen=True, slots=True)
class DiagnosticEntry:
    id: int
    time: datetime
    level: EntryLevel
    component: str
    message: str


@dataclass(frozen=True, slots=True)
class EntryPage:
    items: tuple[DiagnosticEntry, ...]
    page: int
    page_size: int
    total: int
    components: tuple[str, ...]
    capacity: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.page_size))


def _entry_level(levelno: int) -> EntryLevel:
    if levelno >= logging.ERROR:
        return EntryLevel.ERROR
    if levelno >= logging.WARNING:
        return EntryLevel.WARNING
    return EntryLevel.INFO


def _rendered(record: logging.LogRecord, redact: Callable[[str], str]) -> str:
    """One record's message as every diagnostic store keeps it (ADR-0049).

    An exception is reduced to its type and message, never a traceback, and
    the text is redacted before anything holds it.
    """

    message = record.getMessage()
    if record.exc_info and record.exc_info[1] is not None:
        error = record.exc_info[1]
        # An exception's own words can quote a URL whose query is a signed
        # link no configured secret covers.
        message = f"{message} ({type(error).__name__}: {strip_urls(str(error))})"
    return _bounded(redact(message), ENTRY_MESSAGE_LIMIT)


def _component(name: str) -> str:
    if name == "solarr":
        return "host"
    return name.removeprefix("solarr.")


class DiagnosticLog(logging.Handler):
    """The newest ``capacity`` INFO-and-above host records, redacted at capture.

    Process-lifetime only (ADR-0049): the durable evidence of what the host did
    lives in queue, history and job records, not in log text.
    """

    def __init__(self, redact: Callable[[str], str], *, capacity: int = ENTRY_CAPACITY) -> None:
        if capacity <= 0:
            raise ValueError("diagnostic log capacity must be positive")
        super().__init__(logging.INFO)
        self._redact = redact
        self._capacity = capacity
        self._entries: deque[DiagnosticEntry] = deque(maxlen=capacity)
        self._entries_lock = Lock()
        self._sequence = 0
        self._attached: tuple[logging.Logger, int] | None = None

    def attach(self, target: logging.Logger) -> None:
        """Receive ``target``'s records, lowering it to INFO only if unset."""

        previous = target.level
        if previous == logging.NOTSET:
            target.setLevel(logging.INFO)
        target.addHandler(self)
        self._attached = (target, previous)

    def detach(self) -> None:
        attached = self._attached
        if attached is None:
            return
        target, previous = attached
        target.removeHandler(self)
        target.setLevel(previous)
        self._attached = None

    @override
    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = _rendered(record, self._redact)
            with self._entries_lock:
                self._sequence += 1
                self._entries.append(
                    DiagnosticEntry(
                        self._sequence,
                        datetime.fromtimestamp(record.created, UTC),
                        _entry_level(record.levelno),
                        _component(record.name),
                        text,
                    )
                )
        except Exception:  # noqa: BLE001 -- a log handler must never fail the logging caller
            return

    def page(
        self,
        *,
        level: EntryLevel = EntryLevel.INFO,
        component: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> EntryPage:
        """Newest first, at or above ``level``, optionally one component only."""

        if page < 1 or page_size < 1:
            raise ValueError("page and page size must be positive")
        with self._entries_lock:
            snapshot = tuple(reversed(self._entries))
        components = tuple(sorted({entry.component for entry in snapshot}))
        minimum = _LEVEL_RANK[level]
        matching = [
            entry
            for entry in snapshot
            if _LEVEL_RANK[entry.level] >= minimum
            and (component is None or entry.component == component)
        ]
        start = (page - 1) * page_size
        return EntryPage(
            tuple(matching[start : start + page_size]),
            page,
            page_size,
            len(matching),
            components,
            self._capacity,
        )


def entry_payload(entry: DiagnosticEntry) -> dict[str, object]:
    return {
        "id": entry.id,
        "time": format_instant(entry.time),
        "level": entry.level.value,
        "component": entry.component,
        "message": entry.message,
    }


def entry_page_payload(page: EntryPage) -> dict[str, object]:
    return {
        "items": [entry_payload(entry) for entry in page.items],
        "page": page.page,
        "page_size": page.page_size,
        "pages": page.pages,
        "total": page.total,
        "components": list(page.components),
        "capacity": page.capacity,
    }


# --- log files ---------------------------------------------------------------

LOG_FILE_NAME = "solarr.txt"
DEBUG_LOG_FILE_NAME = "solarr.debug.txt"
LOG_FILE_BYTES = 1024**2
LOG_FILE_BACKUPS = 5


class LogLevel(StrEnum):
    INFO = "info"
    DEBUG = "debug"


_LOGGING_LEVEL = {LogLevel.INFO: logging.INFO, LogLevel.DEBUG: logging.DEBUG}
_LINE_LEVEL = {
    logging.DEBUG: "Debug",
    logging.INFO: "Info",
    logging.WARNING: "Warn",
    logging.ERROR: "Error",
    logging.CRITICAL: "Fatal",
}


@dataclass(frozen=True, slots=True)
class LogFile:
    name: str
    size: int
    modified: datetime


_CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")


class _LogFileHandler(RotatingFileHandler):
    """A rotating file that reports a write failure once, through the log.

    The default prints a traceback with the record's raw, unredacted
    arguments to stderr for every record while the disk stays full.
    """

    _reported = False

    @override
    def handleError(self, record: logging.LogRecord) -> None:
        if self._reported:
            return
        self._reported = True
        error = sys.exc_info()[1]
        logger.warning("log file writes are failing: %s", type(error).__name__)


class _LineFormatter(logging.Formatter):
    def __init__(self, redact: Callable[[str], str]) -> None:
        super().__init__()
        self._redact = redact

    @override
    def format(self, record: logging.LogRecord) -> str:
        level = _LINE_LEVEL.get(record.levelno, record.levelname.title())
        time = format_instant(datetime.fromtimestamp(record.created, UTC))
        # One record, one line, no terminal escapes: a release title is
        # outsiders' text, and a reader may ``tail`` the file.
        text = _CONTROL.sub(" ", _rendered(record, self._redact))
        return f"{time}|{level}|{_component(record.name)}|{text}"


class HeldRecords(logging.Handler):
    """A logger's records kept until the host's own handlers are attached, then replayed.

    Preparing managed plugins runs before the redactor exists, since it is built
    from the plugins preparation loads. Its records are kept here, held back from
    every other handler, and handed to the handlers attached since, which redact
    them as they do any other record.
    """

    def __init__(self, target: logging.Logger) -> None:
        super().__init__(logging.DEBUG)
        self._target = target
        self._records: list[logging.LogRecord] = []
        self._saved: tuple[int, bool] | None = None

    def __enter__(self) -> Self:
        target = self._target
        self._saved = (target.level, target.propagate)
        target.addHandler(self)
        target.setLevel(logging.DEBUG)  # the level is not known yet: replaying applies it
        target.propagate = False
        return self

    def __exit__(self, *_: object) -> None:
        saved, self._saved = self._saved, None
        if saved is None:
            return
        target = self._target
        target.removeHandler(self)
        target.setLevel(saved[0])
        target.propagate = saved[1]

    @override
    def emit(self, record: logging.LogRecord) -> None:
        self._records.append(record)

    def replay(self) -> None:
        """Hand each kept record, once, to the handlers its logger has now, at its level now."""
        records, self._records = self._records, []
        for record in records:
            source = logging.getLogger(record.name)
            if source.isEnabledFor(record.levelno):
                source.handle(record)


class LogFiles:
    """The host's rotating, redacted log files in one directory (ADR-0049).

    ``solarr.txt`` always holds INFO and above; while the level is debug,
    ``solarr.debug.txt`` holds DEBUG and above as well, so a flood of detail
    never rotates the activity history away, as upstream splits its info
    and debug files. Each keeps up to five rotated
    predecessors, and each line carries the text the ring buffer would, so a
    file never holds what an entry may not. The ring buffer keeps filtering
    at INFO itself.
    """

    def __init__(
        self,
        directory: Path,
        redact: Callable[[str], str],
        *,
        max_bytes: int = LOG_FILE_BYTES,
        backups: int = LOG_FILE_BACKUPS,
    ) -> None:
        self._directory = directory
        self._redact = redact
        self._max_bytes = max_bytes
        self._backups = backups
        self._handler: RotatingFileHandler | None = None
        self._debug: RotatingFileHandler | None = None
        self._attached: tuple[logging.Logger, int] | None = None

    @property
    def directory(self) -> Path:
        return self._directory

    def attach(self, target: logging.Logger, level: LogLevel) -> None:
        """Start writing ``target``'s records; a directory that refuses is a warning.

        A host that cannot write its log still serves: the failure is the
        first thing the ring buffer says, never a refused start.
        """

        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            handler = self._open(LOG_FILE_NAME, logging.INFO)
        except OSError as error:
            logger.warning("log files are off: %s", error)
            return
        self._handler = handler
        self._attached = (target, target.level)
        target.addHandler(handler)
        self.set_level(level)

    def set_level(self, level: LogLevel) -> None:
        attached = self._attached
        if attached is None:
            return
        target = attached[0]
        if level is LogLevel.DEBUG and self._debug is None:
            try:
                self._debug = self._open(DEBUG_LOG_FILE_NAME, logging.DEBUG)
            except OSError as error:
                logger.warning("the debug log file is off: %s", error)
                return
            target.addHandler(self._debug)
        elif level is LogLevel.INFO and self._debug is not None:
            self._close_debug(target)
        target.setLevel(_LOGGING_LEVEL[level])

    def detach(self) -> None:
        attached, handler = self._attached, self._handler
        if attached is None or handler is None:
            return
        target, previous = attached
        self._close_debug(target)
        target.removeHandler(handler)
        target.setLevel(previous)
        handler.close()
        self._attached = None
        self._handler = None

    def files(self) -> tuple[LogFile, ...]:
        """Each log's current file first, then its rotated ones newest first."""

        found: list[LogFile] = []
        for name in self._names():
            try:
                stat = (self._directory / name).stat()
            except OSError:
                continue
            found.append(LogFile(name, stat.st_size, datetime.fromtimestamp(stat.st_mtime, UTC)))
        return tuple(found)

    def path(self, name: str) -> Path:
        """One current file by name; anything else is unknown.

        Only names this host writes are answered, so a request cannot reach
        another file in or beside the directory.
        """

        if name not in self._names():
            raise LookupError(f"no log file named {name!r}")
        path = self._directory / name
        # A link planted in the directory would serve whatever it names.
        if path.is_symlink() or not path.is_file():
            raise LookupError(f"no log file named {name!r}")
        return path

    def _open(self, name: str, level: int) -> RotatingFileHandler:
        handler = _LogFileHandler(
            self._directory / name,
            maxBytes=self._max_bytes,
            backupCount=self._backups,
            encoding="utf-8",
        )
        handler.setLevel(level)
        handler.setFormatter(_LineFormatter(self._redact))
        return handler

    def _close_debug(self, target: logging.Logger) -> None:
        debug, self._debug = self._debug, None
        if debug is not None:
            target.removeHandler(debug)
            debug.close()

    def _names(self) -> tuple[str, ...]:
        return tuple(
            name
            for base in (LOG_FILE_NAME, DEBUG_LOG_FILE_NAME)
            for name in (base, *(f"{base}.{index}" for index in range(1, self._backups + 1)))
        )


class SettingValues(Protocol):
    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str) -> None: ...


LOG_LEVEL_SETTING = "log_level"


class LogSettings:
    """The saved log level and the files it governs (ADR-0049).

    ``files`` is None on a host started without a log directory: the level is
    still saved and applies once a host with files starts.
    """

    def __init__(self, settings: SettingValues, files: LogFiles | None) -> None:
        self._settings = settings
        self._files = files

    def level(self) -> LogLevel:
        saved = self._settings.get(LOG_LEVEL_SETTING)
        try:
            return LogLevel(saved) if saved is not None else LogLevel.INFO
        except ValueError:
            return LogLevel.INFO

    def set_level(self, level: LogLevel) -> None:
        self._settings.set(LOG_LEVEL_SETTING, level.value)
        if self._files is not None:
            self._files.set_level(level)
        logger.info("log level set to %s", level.value)

    def files(self) -> tuple[LogFile, ...]:
        return () if self._files is None else self._files.files()

    def path(self, name: str) -> Path:
        if self._files is None:
            raise LookupError(f"no log file named {name!r}")
        return self._files.path(name)


def log_settings_payload(settings: LogSettings) -> dict[str, object]:
    return {
        "level": settings.level().value,
        "files": [log_file_payload(entry) for entry in settings.files()],
    }


def log_file_payload(entry: LogFile) -> dict[str, object]:
    return {"name": entry.name, "size": entry.size, "modified": format_instant(entry.modified)}


# --- health checks -----------------------------------------------------------


class CheckStatus(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    DISABLED = "disabled"
    UNKNOWN = "unknown"


class CheckCategory(StrEnum):
    HOST = "host"
    STORAGE = "storage"
    PROVIDER = "provider"


_CATEGORY_ORDER = {CheckCategory.HOST: 0, CheckCategory.STORAGE: 1, CheckCategory.PROVIDER: 2}


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One component's latest observed state.

    ``kind`` and ``key`` address the configuration record a provider or root
    folder result is about, so a client can link to the page that fixes it.
    """

    id: str
    category: CheckCategory
    component: str
    kind: str | None
    key: str | None
    status: CheckStatus
    message: str
    guidance: str | None
    checked_at: datetime | None
    duration_ms: int | None
    stale: bool = False


@dataclass(frozen=True, slots=True)
class HealthReport:
    checks: tuple[CheckResult, ...]
    run: Job | None
    checked_at: datetime | None
    stale_after: timedelta


type Outcome = tuple[CheckStatus, str, str | None]


@dataclass(frozen=True, slots=True)
class _Plan:
    """One check to run, and the guidance a missed deadline means for it."""

    identity: CheckResult
    run: Callable[[], Outcome]
    timeout: float
    timeout_guidance: str


class ProviderSource(Protocol):
    """A plugin instance service, as health checks read it."""

    def list(self) -> tuple[InstanceStatus, ...]: ...

    def probe(self, key: str) -> ProbeResult: ...

    def answer_limit(self, key: str, usual: float) -> float: ...

    def secret_values(self) -> tuple[str, ...]: ...

    @property
    def discovery_diagnostics(self) -> tuple[PluginDiagnostic, ...]: ...


class RootFolderView(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def path(self) -> str: ...


def _gib(size: int) -> str:
    return f"{size / 1024**3:.1f} GiB"


def _space_outcome(path: Path, *, guidance: str, error_below: int | None) -> Outcome:
    free = shutil.disk_usage(path).free
    if error_below is not None and free < error_below:
        return CheckStatus.ERROR, f"Only {_gib(free)} free on {path}", guidance
    if free < LOW_SPACE_WARNING:
        return CheckStatus.WARNING, f"Only {_gib(free)} free on {path}", guidance
    return CheckStatus.OK, f"{_gib(free)} free", None


def _folder_outcome(path: str) -> Outcome:
    folder = Path(path)
    if not folder.exists():
        return CheckStatus.ERROR, f"Root folder does not exist: {path}", "storage-missing"
    if not folder.is_dir():
        return CheckStatus.ERROR, f"Root folder is not a directory: {path}", "storage-missing"
    if not os.access(folder, os.R_OK | os.W_OK | os.X_OK):
        return (
            CheckStatus.ERROR,
            f"Solarr cannot read and write the root folder: {path}",
            "storage-permissions",
        )
    return _space_outcome(folder, guidance="storage-space", error_below=None)


def _indexer_backoff_outcome(
    enabled: int, backed_off: Sequence[str], shared_source: bool
) -> Outcome:
    """Upstream's ``IndexerStatusCheck``: an error when every indexer is backed off.

    The message stays upstream's; a source several of them share is guidance.
    """

    if not backed_off:
        return CheckStatus.OK, "No indexer is backed off after failures", None
    guidance = "indexers-shared-source" if shared_source else "provider-unreachable"
    if len(backed_off) >= enabled:
        return (
            CheckStatus.ERROR,
            "All indexers are unavailable due to failures",
            guidance,
        )
    return (
        CheckStatus.WARNING,
        f"Indexers unavailable due to failures: {', '.join(backed_off)}",
        guidance,
    )


def _stuck_imports_outcome(stuck: Sequence[tuple[str, str]], manual: Sequence[str] = ()) -> Outcome:
    """Imports that keep failing to place a file, each by acquisition, and
    manual imports that stopped, each by title."""

    said: list[str] = []
    if stuck:
        named = "; ".join(f"download {identifier}: {reason}" for identifier, reason in stuck)
        said.append(f"Imports retrying for over an hour: {named}")
    if len(manual) == 1:
        said.append(
            f"The manual import of {manual[0]} is unfinished; repeat it to finish or see why"
        )
    elif manual:
        said.append(
            f"Manual imports of {', '.join(manual)} are unfinished; repeat them to finish or see why"
        )
    if not said:
        return CheckStatus.OK, "No import is stuck retrying", None
    return CheckStatus.WARNING, ". ".join(said), None


def _file_analysis_outcome(enabled: bool, ffprobe: str | None) -> Outcome:
    """ADR-0070: analysis that is on needs an ffprobe to run."""

    if not enabled:
        return CheckStatus.DISABLED, "File analysis is turned off", None
    if ffprobe is None:
        return (
            CheckStatus.WARNING,
            "ffprobe was not found, so files are not analysed",
            "host-ffprobe",
        )
    return CheckStatus.OK, f"Files are analysed with {ffprobe}", None


def _probe_outcome(source: ProviderSource, key: str) -> Outcome:
    try:
        result = source.probe(key)
    except PluginStarting:
        return CheckStatus.UNKNOWN, "Plugin instance starting", None
    except LookupError as error:
        return CheckStatus.ERROR, str(error), "provider-unavailable"
    except RuntimeError as error:
        return CheckStatus.ERROR, str(error), "provider-unavailable"
    if result.ok:
        return CheckStatus.OK, result.message or "Connected", None
    return (
        CheckStatus.ERROR,
        result.message or "The provider did not answer",
        "provider-unreachable",
    )


def _run_plans(
    plans: Sequence[_Plan], now: Callable[[], datetime], redact: Callable[[str], str]
) -> list[CheckResult]:
    """Run every plan on its own thread, at most ``CHECK_CONCURRENCY`` at once.

    Each check has a hard deadline measured from its batch's start. A check
    that misses it is recorded as timed out and its thread is abandoned: it is a
    daemon, and the answer it may still produce is simply never read. The
    shortest deadlines go first, so no check is waited on past its own, and
    slow ones share a batch.
    """

    plans = sorted(plans, key=lambda plan: plan.timeout)
    results: list[CheckResult] = []
    for start in range(0, len(plans), CHECK_CONCURRENCY):
        batch = plans[start : start + CHECK_CONCURRENCY]
        answers: list[Queue[tuple[Outcome, float]]] = []
        began = monotonic()
        for plan in batch:
            answer: Queue[tuple[Outcome, float]] = Queue(maxsize=1)
            answers.append(answer)
            Thread(
                target=_attempt,
                args=(plan.run, answer),
                name="solarr-health-check",
                daemon=True,
            ).start()
        for plan, answer in zip(batch, answers, strict=True):
            try:
                outcome, elapsed = answer.get(timeout=max(0.0, began + plan.timeout - monotonic()))
            except Empty:
                outcome = (
                    CheckStatus.ERROR,
                    f"No answer within {plan.timeout:g} seconds",
                    plan.timeout_guidance,
                )
                elapsed = plan.timeout
            status, message, guidance = outcome
            results.append(
                replace(
                    plan.identity,
                    status=status,
                    message=_bounded(redact(message), MESSAGE_LIMIT),
                    guidance=guidance,
                    checked_at=now(),
                    duration_ms=round(elapsed * 1000),
                )
            )
    return results


def _attempt(run: Callable[[], Outcome], answer: Queue[tuple[Outcome, float]]) -> None:
    began = monotonic()
    try:
        outcome = run()
    except Exception as error:  # noqa: BLE001 -- one failed check must not fail the run
        outcome = (
            CheckStatus.ERROR,
            f"The check itself failed: {type(error).__name__}: {error}",
            "check-failed",
        )
    answer.put((outcome, monotonic() - began))


class DiskLocationKind(StrEnum):
    DATA_DIRECTORY = "data-directory"
    ROOT_FOLDER = "root-folder"


@dataclass(frozen=True, slots=True)
class DiskLocation:
    """A configured place the host stores files: its data directory or a root folder."""

    kind: DiskLocationKind
    key: str | None
    path: str


@dataclass(frozen=True, slots=True)
class DiskSpace:
    """One filesystem and every configured location on it.

    One row per filesystem rather than per folder, so four folders on one
    volume are one fact (ADR-0049 records the upstream reference). The row
    names the configured locations instead of the mount point, because those
    are what the operator set up. A location that could not be read in time is
    its own row with no figures.
    """

    locations: tuple[DiskLocation, ...]
    free_bytes: int | None
    total_bytes: int | None


class _DiskRead:
    """One in-flight ``stat`` of a path, shared by every caller that asks meanwhile."""

    def __init__(self) -> None:
        self.done = Event()
        self.reading: tuple[int, int, int] | None = None


def _read_disk(path: str, read: _DiskRead) -> None:
    try:
        device = os.stat(path).st_dev
        usage = shutil.disk_usage(path)
        read.reading = (device, usage.total, usage.free)
    except Exception:  # noqa: BLE001 -- any failure is an unreadable location
        read.reading = None
    finally:
        read.done.set()


def _identity(
    check_id: str,
    category: CheckCategory,
    component: str,
    *,
    kind: str | None = None,
    key: str | None = None,
    status: CheckStatus = CheckStatus.UNKNOWN,
    message: str = "",
    guidance: str | None = None,
    checked_at: datetime | None = None,
) -> CheckResult:
    return CheckResult(
        check_id, category, component, kind, key, status, message, guidance, checked_at, None
    )


class DiagnosticsService:
    """Runs health checks as jobs and answers the latest state of each component.

    The component list is read live from configuration on every report, so a
    removed provider disappears and a new one shows as unknown until checked.
    """

    def __init__(
        self,
        jobs: JobService,
        providers: Mapping[str, ProviderSource],
        folders: Callable[[], Sequence[RootFolderView]],
        database_check: Callable[[], None],
        app_data: Path,
        redact: Callable[[str], str],
        *,
        plugin_problems: Sequence[PluginDiagnostic] = (),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        provider_timeout: float = PROVIDER_CHECK_TIMEOUT,
        local_timeout: float = LOCAL_CHECK_TIMEOUT,
        stale_after: timedelta = DEFAULT_STALE_AFTER,
        indexer_backoff: Callable[[], tuple[int, tuple[str, ...], bool]] | None = None,
        file_analysis: Callable[[], tuple[bool, str | None]] | None = None,
        stuck_imports: Callable[[], Sequence[tuple[str, str]]] | None = None,
        manual_imports: Callable[[], Sequence[str]] = tuple,
    ) -> None:
        self._jobs = jobs
        self._stuck_imports = stuck_imports
        self._manual_imports = manual_imports
        self._indexer_backoff = indexer_backoff
        self._file_analysis = file_analysis
        self._providers = providers
        self._plugin_problems = tuple(plugin_problems)
        self._folders = folders
        self._database_check = database_check
        self._app_data = app_data
        self._redact = redact
        self._now = now
        self._provider_timeout = provider_timeout
        self._local_timeout = local_timeout
        self._stale_after = stale_after
        self._lock = Lock()
        self._latest: dict[str, CheckResult] = {}
        # The latest disk-space read per path, so a stuck one is not repeated.
        self._disk_reads: dict[str, _DiskRead] = {}
        self._checked_at: datetime | None = None
        self._run_id: int | str | None = None
        self._restore()

    @property
    def stale_after(self) -> timedelta:
        return self._stale_after

    def run(self) -> Job:
        """Start a health run, or return the one already queued or running."""

        with self._lock:
            current = self._job(self._run_id)
            if current is not None and current.state not in TERMINAL_JOB_STATES:
                return current
            job = self._jobs.submit(HEALTH_JOB_KIND, {}, self._evaluate)
            self._run_id = job.id
            return job

    def report(self) -> HealthReport:
        now = self._now()
        with self._lock:
            latest = dict(self._latest)
            checked_at = self._checked_at
            run_id = self._run_id
        run = self._job(run_id)
        checks: list[CheckResult] = []
        for identity, live in self._components(now):
            if live:
                checks.append(identity)
                continue
            known = latest.get(identity.id)
            if known is None:
                checks.append(identity)
                continue
            checks.append(
                replace(
                    known,
                    component=identity.component,
                    stale=known.checked_at is None or now - known.checked_at > self._stale_after,
                )
            )
        return HealthReport(tuple(checks), run, checked_at, self._stale_after)

    def disk_space(self) -> tuple[DiskSpace, ...]:
        """Free and total space of the data directory and every root folder.

        Read live, one filesystem per row in first-seen order, under the local
        check deadline: a ``stat`` on a dead network mount can block forever,
        so each path is read on its own daemon thread and a late one is
        reported unreadable. A path has at most one read in flight: a caller
        that finds one waits on it, under its own deadline, instead of
        starting another, so concurrent viewers share a read and a page
        polling a dead mount holds one thread for it, not one per request.
        """

        locations = [
            DiskLocation(DiskLocationKind.DATA_DIRECTORY, None, str(self._app_data)),
            *(
                DiskLocation(DiskLocationKind.ROOT_FOLDER, folder.key, folder.path)
                for folder in self._folders()
            ),
        ]
        paths = list(dict.fromkeys(location.path for location in locations))
        with self._lock:
            # Forget finished reads and paths no longer configured; a read still
            # in flight is kept so no second thread is started for its path.
            self._disk_reads = {
                path: read
                for path, read in self._disk_reads.items()
                if path in paths and not read.done.is_set()
            }
            reads: dict[str, _DiskRead] = {}
            for path in paths:
                read = self._disk_reads.get(path)
                if read is None:
                    read = _DiskRead()
                    self._disk_reads[path] = read
                    Thread(
                        target=_read_disk,
                        args=(path, read),
                        name="solarr-disk-space",
                        daemon=True,
                    ).start()
                reads[path] = read
        deadline = monotonic() + self._local_timeout
        readings: dict[str, tuple[int, int, int] | None] = {}
        for path, read in reads.items():
            answered = read.done.wait(timeout=max(0.0, deadline - monotonic()))
            readings[path] = read.reading if answered else None
        with self._lock:
            for path, read in reads.items():
                if read.done.is_set() and self._disk_reads.get(path) is read:
                    del self._disk_reads[path]
        rows: dict[tuple[str, object], tuple[list[DiskLocation], int | None, int | None]] = {}
        for location in locations:
            reading = readings[location.path]
            if reading is None:
                rows.setdefault(("unread", location.path), ([], None, None))[0].append(location)
                continue
            device, total, free = reading
            rows.setdefault(("device", device), ([], free, total))[0].append(location)
        return tuple(
            DiskSpace(tuple(members), free, total) for members, free, total in rows.values()
        )

    def _components(self, now: datetime) -> list[tuple[CheckResult, bool]]:
        """Every component to report, and whether its state is a live fact.

        A disabled or unactivated provider is known from configuration alone,
        so it is reported as it is now rather than as of the last run.
        """

        components: list[tuple[CheckResult, bool]] = [
            (_identity("host:database", CheckCategory.HOST, "Database"), False),
            (_identity("host:app-data", CheckCategory.HOST, "App data storage"), False),
            (_identity("host:plugins", CheckCategory.HOST, "Plugins"), False),
        ]
        if self._indexer_backoff is not None:
            # Read from the back-off itself, so it is a live fact like a
            # disabled provider rather than the result of a run.
            status, message, guidance = _indexer_backoff_outcome(*self._indexer_backoff())
            components.append(
                (
                    replace(
                        _identity(
                            "host:indexer-status", CheckCategory.HOST, "Indexer availability"
                        ),
                        status=status,
                        message=_bounded(self._redact(message), MESSAGE_LIMIT),
                        guidance=guidance,
                        checked_at=now,
                    ),
                    True,
                )
            )
        if self._file_analysis is not None:
            # Read from the setting and PATH, so it is a live fact too.
            status, message, guidance = _file_analysis_outcome(*self._file_analysis())
            components.append(
                (
                    replace(
                        _identity("host:file-analysis", CheckCategory.HOST, "File analysis"),
                        status=status,
                        message=_bounded(self._redact(message), MESSAGE_LIMIT),
                        guidance=guidance,
                        checked_at=now,
                    ),
                    True,
                )
            )
        if self._stuck_imports is not None:
            # Read from the import service, so it is a live fact too.
            status, message, guidance = _stuck_imports_outcome(
                self._stuck_imports(), self._manual_imports()
            )
            components.append(
                (
                    replace(
                        _identity("host:imports", CheckCategory.HOST, "Imports"),
                        status=status,
                        message=_bounded(self._redact(message), MESSAGE_LIMIT),
                        guidance=guidance,
                        checked_at=now,
                    ),
                    True,
                )
            )
        for folder in self._folders():
            components.append(
                (
                    _identity(
                        f"storage:{folder.key}",
                        CheckCategory.STORAGE,
                        folder.path,
                        kind="root-folder",
                        key=folder.key,
                    ),
                    False,
                )
            )
        for kind, source in self._providers.items():
            for view in source.list():
                instance = view.instance
                identity = _identity(
                    f"{kind}:{instance.key}",
                    CheckCategory.PROVIDER,
                    instance.name,
                    kind=kind,
                    key=instance.key,
                )
                if view.status == "disabled":
                    components.append(
                        (replace(identity, status=CheckStatus.DISABLED, message=view.message), True)
                    )
                elif view.status == "starting":
                    components.append(
                        (replace(identity, status=CheckStatus.UNKNOWN, message=view.message), True)
                    )
                elif view.status == "unavailable":
                    components.append(
                        (
                            replace(
                                identity,
                                status=CheckStatus.ERROR,
                                message=_bounded(self._redact(view.message), MESSAGE_LIMIT),
                                guidance="provider-unavailable",
                                checked_at=now,
                            ),
                            True,
                        )
                    )
                else:
                    components.append((identity, False))
        return components

    def _plans(self) -> list[_Plan]:
        local = self._local_timeout
        plans: list[_Plan] = []
        for identity, live in self._components(self._now()):
            if live:
                continue
            if identity.id == "host:database":
                plans.append(_Plan(identity, self._database_outcome, local, "host-database"))
            elif identity.id == "host:app-data":
                plans.append(_Plan(identity, self._app_data_outcome, local, "host-space"))
            elif identity.id == "host:plugins":
                plans.append(_Plan(identity, self._plugins_outcome, local, "host-plugins"))
            elif identity.category is CheckCategory.STORAGE:
                path = identity.component
                plans.append(
                    _Plan(
                        identity, lambda path=path: _folder_outcome(path), local, "storage-missing"
                    )
                )
            elif identity.kind is not None and identity.key is not None:
                source = self._providers[identity.kind]
                key = identity.key
                plans.append(
                    _Plan(
                        identity,
                        lambda source=source, key=key: _probe_outcome(source, key),
                        source.answer_limit(key, self._provider_timeout),
                        "provider-timeout",
                    )
                )
        return plans

    def _database_outcome(self) -> Outcome:
        try:
            self._database_check()
        except Exception as error:  # noqa: BLE001 -- the check reports, never raises
            return CheckStatus.ERROR, f"The database did not answer: {error}", "host-database"
        return CheckStatus.OK, "The database answers", None

    def _app_data_outcome(self) -> Outcome:
        return _space_outcome(self._app_data, guidance="host-space", error_below=LOW_SPACE_ERROR)

    def _plugins_outcome(self) -> Outcome:
        # Discovery records loaded plugins too; each duplicate source is its own
        # diagnostic, but they name one plugin. An ignored copy is named by its
        # source, since the plugin itself works.
        failed: dict[tuple[str, str], None] = {}
        outdated: dict[tuple[str, str], None] = {}
        for source in self._providers.values():
            for diagnostic in source.discovery_diagnostics:
                if diagnostic.status in _PLUGIN_FAILURES:
                    plugin = None if diagnostic.status == "shadowed" else diagnostic.plugin_id
                    failed[plugin or diagnostic.source, diagnostic.message] = None
                elif diagnostic.status == "deprecated":
                    outdated[diagnostic.plugin_id or diagnostic.source, diagnostic.message] = None
        # A managed plugin's problem kept it from discovery, so it is stated first.
        parts = [f"{problem.source}: {problem.message}" for problem in self._plugin_problems]
        if failed:
            named = ", ".join(f"{name} ({message})" for name, message in failed)
            parts.append(f"{counted(len(failed), 'plugin')} could not be loaded: {named}")
        # Loaded plugins on the previous contract work; they only need updating.
        parts += (f"{plugin} {message}; update it" for plugin, message in outdated)
        if not parts:
            return CheckStatus.OK, "Every installed plugin loaded", None
        # The guidance says to reinstall what failed, which an old contract did not.
        broken = bool(failed or self._plugin_problems)
        return CheckStatus.WARNING, "; ".join(parts), "host-plugins" if broken else None

    def _job(self, job_id: int | str | None) -> Job | None:
        """The addressed run, or none when there is none or its row is gone."""

        if job_id is None:
            return None
        try:
            return self._jobs.get(job_id)
        except LookupError:
            return None

    def _evaluate(self) -> Mapping[str, object]:
        try:
            plans = self._plans()
        except Exception as error:  # noqa: BLE001 -- re-raised, only redacted
            # The job keeps this text as its message, which the report returns:
            # it is captured here, so it is redacted here (ADR-0049).
            raise RuntimeError(self._redact(str(error) or type(error).__name__)) from None
        results = _run_plans(plans, self._now, self._redact)
        finished = self._now()
        with self._lock:
            previous = self._latest
            self._latest = {result.id: result for result in results}
            self._checked_at = finished
        _log_run(previous, results)
        return {
            "checked_at": finished.isoformat(),
            "checks": [_stored(result) for result in results],
        }

    def _restore(self) -> None:
        """Adopt the latest completed run, so a restart keeps what was known.

        The latest run of any outcome is still the one reported, so a failed or
        interrupted run after the last completed one is not hidden.
        """

        runs = [job for job in self._jobs.list() if job.kind == HEALTH_JOB_KIND]
        if not runs:
            return
        self._run_id = max(runs, key=lambda job: job.created).id
        completed = [job for job in runs if job.state is JobState.COMPLETED]
        if not completed:
            return
        latest = max(completed, key=lambda job: job.ended or job.created)
        try:
            checks = [_restored(item) for item in cast(list[object], latest.result["checks"])]
            checked_at = datetime.fromisoformat(cast(str, latest.result["checked_at"]))
        except (KeyError, TypeError, ValueError):
            logger.warning("could not restore health check results from job %s", latest.id)
            return
        self._latest = {check.id: check for check in checks}
        self._checked_at = checked_at


_PROBLEMS = frozenset((CheckStatus.ERROR, CheckStatus.WARNING))
# Discovery statuses that mean a plugin, or a copy of one, did not load;
# "available" is a success.
_PLUGIN_FAILURES = frozenset(("broken", "incompatible", "duplicate", "shadowed"))


# A low-space message states the free amount, which moves on every run while
# a disk fills; the fault is the same until its status or guidance changes.
_MEASURED = frozenset(("host-space", "storage-space"))


def _fault(result: CheckResult | None) -> tuple[CheckStatus, str, str | None] | None:
    if result is None or result.status not in _PROBLEMS:
        return None
    message = "" if result.guidance in _MEASURED else result.message
    return result.status, message, result.guidance


def _grouped(
    results: Iterable[CheckResult], identity: Callable[[CheckResult], object]
) -> list[list[CheckResult]]:
    groups: dict[object, list[CheckResult]] = {}
    for result in results:
        groups.setdefault(identity(result), []).append(result)
    return list(groups.values())


def _fault_identity(result: CheckResult) -> object:
    # The System view's distinct faults: provider instances reporting
    # the same fault under one name are one; host and storage never merge.
    if result.category is CheckCategory.PROVIDER:
        return (result.kind, result.component, *(_fault(result) or ()))
    return result.id


def _named(group: Sequence[CheckResult]) -> str:
    # A provider's name need not be unique, so its instance keys say which.
    first = group[0]
    keys = [result.key for result in group if result.key is not None]
    if first.category is not CheckCategory.PROVIDER or not keys:
        return first.component
    return f"{first.component} ({', '.join(keys)})"


def _log_run(previous: Mapping[str, CheckResult], results: Sequence[CheckResult]) -> None:
    """Log what changed since the last known run, then the run's summary.

    ``previous`` is the last run's results, restored at startup, so a fault
    that outlived a restart is no transition. A fault is logged when it starts
    or changes and a check when it recovers; an unchanged fault is counted in
    the summary only (ADR-0049).
    """

    faults = _grouped((result for result in results if result.status in _PROBLEMS), _fault_identity)
    for group in faults:
        current = _fault(group[0])
        before = {_fault(previous.get(result.id)) for result in group}
        if before == {current}:
            continue
        first = group[0]
        log = logger.error if first.status is CheckStatus.ERROR else logger.warning
        log(
            "%s check %s for %s: %s",
            first.category.value,
            # An instance joining a fault others already had is still a start.
            "started failing" if before <= {None, current} else "failure changed",
            _named(group),
            first.message,
        )
    recovered = [
        result
        for result in results
        if result.status is CheckStatus.OK and _fault(previous.get(result.id)) is not None
    ]
    for group in _grouped(recovered, _fault_identity):
        logger.info(
            "%s check recovered for %s: %s",
            group[0].category.value,
            _named(group),
            group[0].message,
        )
    logger.info("health checks finished: %d checked, %d with problems", len(results), len(faults))


def _stored(result: CheckResult) -> dict[str, object]:
    return {
        "id": result.id,
        "category": result.category.value,
        "component": result.component,
        "kind": result.kind,
        "key": result.key,
        "status": result.status.value,
        "message": result.message,
        "guidance": result.guidance,
        "checked_at": None if result.checked_at is None else result.checked_at.isoformat(),
        "duration_ms": result.duration_ms,
    }


def _restored(value: object) -> CheckResult:
    if not isinstance(value, dict):
        raise TypeError("stored check must be an object")
    item = cast(dict[str, object], value)
    checked_at = item["checked_at"]
    duration = item["duration_ms"]
    return CheckResult(
        cast(str, item["id"]),
        CheckCategory(cast(str, item["category"])),
        cast(str, item["component"]),
        cast("str | None", item["kind"]),
        cast("str | None", item["key"]),
        CheckStatus(cast(str, item["status"])),
        cast(str, item["message"]),
        cast("str | None", item["guidance"]),
        None if checked_at is None else datetime.fromisoformat(cast(str, checked_at)),
        None if duration is None else cast(int, duration),
    )


def check_payload(result: CheckResult) -> dict[str, object]:
    return {
        "id": result.id,
        "category": result.category.value,
        "component": result.component,
        "kind": result.kind,
        "key": result.key,
        "status": result.status.value,
        "stale": result.stale,
        "message": result.message,
        "guidance": result.guidance,
        "checked_at": None if result.checked_at is None else format_instant(result.checked_at),
        "duration_ms": result.duration_ms,
    }


def health_run_payload(job: Job) -> dict[str, object]:
    return {
        "id": str(job.id),
        "state": job.state.value,
        "created": format_instant(job.created),
        "started": None if job.started is None else format_instant(job.started),
        "ended": None if job.ended is None else format_instant(job.ended),
        "message": job.message,
    }


def health_report_payload(report: HealthReport) -> dict[str, object]:
    return {
        "checks": [check_payload(check) for check in report.checks],
        "run": None if report.run is None else health_run_payload(report.run),
        "running": report.run is not None and report.run.state not in TERMINAL_JOB_STATES,
        "checked_at": None if report.checked_at is None else format_instant(report.checked_at),
        "stale_after_seconds": int(report.stale_after.total_seconds()),
    }


def disk_space_payload(disk: DiskSpace) -> dict[str, object]:
    return {
        "locations": [
            {"kind": location.kind.value, "key": location.key, "path": location.path}
            for location in disk.locations
        ],
        "free_bytes": disk.free_bytes,
        "total_bytes": disk.total_bytes,
    }


def host_status_payload(
    *,
    version: str,
    started: datetime,
    data_directory: Path,
    disks: Iterable[DiskSpace],
    now: datetime | None = None,
) -> dict[str, object]:
    """What the host is and where it keeps its files, for the System status page.

    Uptime is counted here, on the host's clock, so a browser whose clock
    differs cannot show a wrong one.
    """

    current = datetime.now(UTC) if now is None else now
    return {
        "version": version,
        "started_at": format_instant(started),
        "uptime_seconds": max(0, int((current - started).total_seconds())),
        "data_directory": str(data_directory),
        "python_version": platform.python_version(),
        "sqlite_version": sqlite3.sqlite_version,
        "disks": [disk_space_payload(disk) for disk in disks],
    }


class HealthCheckMonitor:
    """Starts a health run at startup and then at a fixed interval."""

    def __init__(self, service: DiagnosticsService, *, interval: float) -> None:
        if interval <= 0:
            raise ValueError("health check interval must be positive")
        self._service = service
        self._interval = interval
        self._stopped = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("health check monitor is already started")
        self._thread = Thread(target=self._loop, name="solarr-health-monitor", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        thread = self._thread
        if thread is None:
            return
        self._stopped.set()
        thread.join()

    def _loop(self) -> None:
        while not self._stopped.is_set():
            try:
                self._service.run()
            except RuntimeError:
                # The job service is shutting down with the host.
                return
            if self._stopped.wait(self._interval):
                return
