"""Rotating, redacted log files and the saved log level (ADR-0049)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.log_text import REMOVED
from solarr.system.diagnostics import (
    DiagnosticLog,
    HeldRecords,
    LogFiles,
    LogLevel,
    LogSettings,
    Redactor,
)

SECRET = "sk-9f8e7d6c5b4a"
HEADERS = {"X-Api-Key": "api-secret"}
host_logger = logging.getLogger("solarr.test_log_files")


class _Settings:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value


@pytest.fixture
def files(tmp_path: Path) -> Iterator[LogFiles]:
    written = LogFiles(tmp_path / "logs", Redactor(lambda: (SECRET,)), max_bytes=400, backups=2)
    written.attach(logging.getLogger("solarr"), LogLevel.INFO)
    try:
        yield written
    finally:
        written.detach()


def _lines(files: LogFiles, name: str = "solarr.txt") -> list[str]:
    return (files.directory / name).read_text(encoding="utf-8").splitlines()


def test_a_line_is_time_level_component_and_redacted_message(files: LogFiles) -> None:
    try:
        raise ValueError(f"refused for http://host/api?apikey={SECRET}")
    except ValueError:
        host_logger.exception("indexer said\nno\x1b[2J with key %s", SECRET)
    host_logger.debug("not at info")

    (line,) = _lines(files)
    time, level, component, message = line.split("|", 3)
    assert time.endswith("Z")
    assert (level, component) == ("Error", "test_log_files")
    assert message == f"indexer said no [2J with key {REMOVED} (ValueError: refused for (url))"


def test_the_debug_level_reaches_the_file_but_not_the_ring_buffer(
    tmp_path: Path, files: LogFiles
) -> None:
    ring = DiagnosticLog(lambda text: text)
    ring.attach(logging.getLogger("solarr"))
    settings = LogSettings(_Settings(), files)
    try:
        settings.set_level(LogLevel.DEBUG)
        host_logger.debug("release X rejected: wrong quality")
        settings.set_level(LogLevel.INFO)
        host_logger.debug("dropped again")
    finally:
        ring.detach()

    assert settings.level() is LogLevel.INFO
    # Upstream's split: the activity file never takes debug detail, so a
    # flood of it cannot rotate the history away.
    assert [line.split("|", 3)[1:] for line in _lines(files)] == [
        ["Info", "system.diagnostics", "log level set to debug"],
        ["Info", "system.diagnostics", "log level set to info"],
    ]
    assert [line.split("|", 3)[1:] for line in _lines(files, "solarr.debug.txt")] == [
        ["Info", "system.diagnostics", "log level set to debug"],
        ["Debug", "test_log_files", "release X rejected: wrong quality"],
    ]
    assert [entry.name for entry in files.files()] == ["solarr.txt", "solarr.debug.txt"]
    assert files.path("solarr.debug.txt").is_file()
    assert "release X rejected: wrong quality" not in [
        entry.message for entry in ring.page(page_size=100).items
    ]


def test_files_rotate_and_only_their_own_names_are_served(files: LogFiles) -> None:
    for index in range(40):
        host_logger.info("line %02d %s", index, "x" * 40)

    assert [entry.name for entry in files.files()] == [
        "solarr.txt",
        "solarr.txt.1",
        "solarr.txt.2",
    ]
    assert files.path("solarr.txt.2").is_file()
    (files.directory.parent / "library.db").write_text("not a log")
    for name in ("../library.db", "solarr.txt.3", "solarr.txt.9", "/etc/passwd", ""):
        with pytest.raises(LookupError):
            files.path(name)
    (files.directory / "solarr.txt.1").unlink()
    (files.directory / "solarr.txt.1").symlink_to(files.directory.parent / "library.db")
    with pytest.raises(LookupError):
        files.path("solarr.txt.1")


def test_a_write_failure_after_startup_is_one_warning(files: LogFiles) -> None:
    ring = DiagnosticLog(lambda text: text)
    ring.attach(logging.getLogger("solarr"))
    handler = next(
        h for h in logging.getLogger("solarr").handlers if isinstance(h, RotatingFileHandler)
    )

    try:
        for index in range(3):
            # What a handler sees when a write fails: the error being handled.
            try:
                raise OSError(28, "No space left on device")
            except OSError:
                handler.handleError(logging.makeLogRecord({"msg": f"line {index}"}))
    finally:
        ring.detach()

    assert [entry.message for entry in ring.page(component="system.diagnostics").items] == [
        "log file writes are failing: OSError"
    ]


def test_a_directory_that_cannot_be_written_is_a_warning_not_a_failure(tmp_path: Path) -> None:
    blocker = tmp_path / "logs"
    blocker.write_text("a file where the directory should be")
    ring = DiagnosticLog(lambda text: text)
    ring.attach(logging.getLogger("solarr"))
    unwritable = LogFiles(blocker / "nested", lambda text: text)
    try:
        unwritable.attach(logging.getLogger("solarr"), LogLevel.DEBUG)
        assert unwritable.files() == ()
    finally:
        unwritable.detach()
        ring.detach()

    (entry,) = ring.page(component="system.diagnostics").items
    assert entry.message.startswith("log files are off: ")
    assert logging.getLogger("solarr").level != logging.DEBUG


def test_the_host_serves_its_files_and_keeps_the_level_across_restarts(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    logs = tmp_path / "logs"

    with TestClient(create_app(database, "api-secret", log_directory=logs)) as client:
        first = client.get("/api/v1/diagnostics/logging", headers=HEADERS).json()
        changed = client.put(
            "/api/v1/diagnostics/logging", headers=HEADERS, json={"level": "debug"}
        ).json()
        download = client.get("/api/v1/diagnostics/log-files/solarr.txt", headers=HEADERS)
        missing = client.get("/api/v1/diagnostics/log-files/library.db", headers=HEADERS)
        refused = client.put(
            "/api/v1/diagnostics/logging", headers=HEADERS, json={"level": "trace"}
        )
        anonymous = client.get("/api/v1/diagnostics/log-files/solarr.txt")

    assert first["level"] == "info"
    assert [entry["name"] for entry in first["files"]] == ["solarr.txt"]
    assert changed["level"] == "debug"
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/plain")
    assert 'filename="solarr.txt"' in download.headers["content-disposition"]
    assert "|Info|api|Solarr " in download.text
    assert "api-secret" not in download.text
    assert missing.status_code == 404
    assert refused.status_code == 422
    assert anonymous.status_code == 401

    with TestClient(create_app(database, "api-secret", log_directory=logs)) as client:
        assert client.get("/api/v1/diagnostics/logging", headers=HEADERS).json()["level"] == (
            "debug"
        )
    assert logging.getLogger("solarr").level != logging.DEBUG


def test_held_records_reach_handlers_attached_later_redacted(tmp_path: Path) -> None:
    target = logging.getLogger("solarr")
    held = HeldRecords(target)
    with held:
        host_logger.info("rebuilt with key %s", SECRET)
    written = LogFiles(tmp_path / "logs", Redactor(lambda: (SECRET,)))
    written.attach(target, LogLevel.INFO)
    try:
        assert not (tmp_path / "logs" / "solarr.txt").read_text(encoding="utf-8")
        held.replay()
        held.replay()  # each record once
    finally:
        written.detach()

    (line,) = (tmp_path / "logs" / "solarr.txt").read_text(encoding="utf-8").splitlines()
    assert "rebuilt with key" in line
    assert SECRET not in line
    assert target.propagate
    assert held not in target.handlers


def test_a_host_without_a_log_directory_writes_and_serves_no_file(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        answer = client.get("/api/v1/diagnostics/logging", headers=HEADERS).json()
        download = client.get("/api/v1/diagnostics/log-files/solarr.txt", headers=HEADERS)

    assert answer == {"level": "info", "files": []}
    assert download.status_code == 404
    assert not (tmp_path / "logs").exists()
