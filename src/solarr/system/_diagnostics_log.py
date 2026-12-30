"""Redaction, in-memory diagnostic log, rotating log files, and log settings (ADR-0049)."""

from __future__ import annotations

import logging
import re
import sys
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Protocol, Self, override

from solarr.log_text import REMOVED, redact_credentials, strip_urls
from solarr.timestamps import format_instant

# Keep the diagnostics component name for log records emitted by log-file errors and level changes.
logger = logging.getLogger("solarr.system.diagnostics")

ENTRY_CAPACITY = 1000
ENTRY_MESSAGE_LIMIT = 2000

LOG_FILE_NAME = "solarr.txt"
DEBUG_LOG_FILE_NAME = "solarr.debug.txt"
LOG_FILE_BYTES = 1024**2
LOG_FILE_BACKUPS = 5
LOG_LEVEL_SETTING = "log_level"


def bounded(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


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
    return bounded(redact(message), ENTRY_MESSAGE_LIMIT)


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
