"""The update check: which releases a host is told about, and when it asks (ADR-0087)."""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from solarr import __version__
from solarr.api.app import create_app
from solarr.bounded_fetch import FetchError
from solarr.system.update_check import RETRY_AFTER, REUSE_FOR, UpdateChecker, UpdateCheckSettings

API_KEY = "api-secret"
HEADERS = {"X-Api-Key": API_KEY}


class MemorySettings:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value


def release(tag: str, **extra: object) -> dict[str, object]:
    return {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "published_at": "2026-12-26T10:00:00Z",
        "html_url": "https://evil.example/",
        "body": f"### Added\n\n- Notes of {tag}\n",
        **extra,
    }


# Out of order, and mixed with what is not an application release.
RELEASES = json.dumps(
    [
        release("v0.4.0"),
        release("v0.10.0"),
        release("v0.5.0"),
        release("parser-v9.0.0"),
        release("v0.11.0rc1", prerelease=True),
        release("v0.12.0", draft=True),
        release("v0.4.1"),
        release("vnext"),
    ]
).encode()


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


class Source:
    """GitHub's answer, counted."""

    def __init__(self, answer: bytes = RELEASES) -> None:
        self.answer = answer
        self.failing = False
        self.asked = 0

    def __call__(self) -> bytes:
        self.asked += 1
        if self.failing:
            raise FetchError("request failed: no route to host")
        return self.answer


def checker(
    version: str, source: Callable[[], bytes], clock: Callable[[], float] | None = None
) -> UpdateChecker:
    return UpdateChecker(
        UpdateCheckSettings(MemorySettings()),
        version=version,
        fetch=source,
        clock=Clock() if clock is None else clock,
    )


@pytest.mark.parametrize(
    ("version", "status", "listed"),
    [
        # Behind: everything missed, newest first, by version and not by text.
        ("0.4.0", "available", ["0.10.0", "0.5.0", "0.4.1"]),
        ("0.5.0rc1", "available", ["0.10.0", "0.5.0"]),
        ("0.5.1.dev3+g1a2b3c4", "available", ["0.10.0"]),
        # Up to date: the notes of what is running, or of what it was built after.
        ("0.10.0", "current", ["0.10.0"]),
        ("0.10.1.dev3+g1a2b3c4", "current", ["0.10.0"]),
        # A build that cannot know its version is not called behind.
        ("0.0.0", "unknown", ["0.10.0"]),
        ("0.1.dev1+g1a2b3c4", "unknown", ["0.10.0"]),
        ("not a version", "unknown", ["0.10.0"]),
    ],
)
def test_the_releases_a_version_is_told_about(version: str, status: str, listed: list[str]) -> None:
    report = checker(version, Source()).report()

    assert report.status == status
    assert [entry.version for entry in report.releases] == listed
    assert report.latest is not None
    assert report.latest.version == "0.10.0"
    # Built from the tag: an address in the answer is never handed on.
    assert report.latest.url == "https://github.com/solarr-app/solarr/releases/tag/v0.10.0"


@pytest.mark.parametrize(
    ("version", "development"),
    [
        ("0.5.0", False),
        ("0.5.0rc1", False),
        ("0.5.1.dev3+g1a2b3c4", True),
        ("0.5.0+d20261227", True),
    ],
)
def test_a_build_between_releases_is_a_development_build(version: str, development: bool) -> None:
    assert checker(version, Source()).development is development


def test_an_answer_is_reused_and_a_failure_keeps_it_and_backs_off() -> None:
    clock, source = Clock(), Source()
    updates = checker("0.4.0", source, clock)

    first = updates.report()
    assert updates.report() == first
    assert source.asked == 1

    clock.now += REUSE_FOR.total_seconds()
    source.failing = True
    failed = updates.report()
    assert source.asked == 2
    # What was known is still shown, marked as not confirmed.
    assert failed.failed
    assert (failed.status, failed.releases) == (first.status, first.releases)
    assert failed.checked_at == first.checked_at
    updates.report()
    assert source.asked == 2

    clock.now += RETRY_AFTER.total_seconds()
    source.failing = False
    assert not updates.report().failed
    assert source.asked == 3


@pytest.mark.parametrize(
    "answer",
    [b"<html>", b"{}", b"[]", b"[1, null]", b"\xff", b"[" * 100_000],
)
def test_an_unusable_answer_is_a_failed_check(answer: bytes) -> None:
    report = checker("0.4.0", Source(answer)).report()

    assert (report.status, report.failed, report.releases) == ("unknown", True, ())


def test_simultaneous_readers_share_one_request() -> None:
    entered, proceed = Event(), Event()
    source = Source()

    def slow() -> bytes:
        entered.set()
        assert proceed.wait(10)
        return source()

    updates = checker("0.4.0", slow)
    with ThreadPoolExecutor(4) as pool:
        reads = [pool.submit(updates.report) for _ in range(4)]
        assert entered.wait(10)
        proceed.set()
        assert {read.result(10).status for read in reads} == {"available"}
    assert source.asked == 1


def test_the_route_answers_and_turning_it_off_stops_the_requests(tmp_path: Path) -> None:
    source = Source()
    app = create_app(tmp_path / "library.db", API_KEY, update_fetch=source)
    with TestClient(app, headers=HEADERS) as client:
        assert source.asked == 0
        shown = client.get("/api/v1/diagnostics/updates").json()
        assert shown["current_version"] == __version__
        assert shown["latest_version"] == "0.10.0"
        assert shown["releases"][0] == {
            "version": "0.10.0",
            "published_at": "2026-12-26T10:00:00Z",
            "url": "https://github.com/solarr-app/solarr/releases/tag/v0.10.0",
            "notes": "### Added\n\n- Notes of v0.10.0\n",
        }
        assert source.asked == 1

        path = "/api/v1/settings/update-check"
        assert client.get(path).json() == {"enabled": True}
        assert client.put(path, json={"enabled": False}).json() == {"enabled": False}
        off = client.get("/api/v1/diagnostics/updates").json()
        assert (off["status"], off["latest_version"], off["releases"]) == ("off", None, [])
        assert off["current_version"] == __version__

    # Saved: a restart, whose memory is empty, still does not ask.
    restarted = create_app(tmp_path / "library.db", API_KEY, update_fetch=source)
    with TestClient(restarted, headers=HEADERS) as client:
        assert client.get("/api/v1/diagnostics/updates").json()["status"] == "off"
    assert source.asked == 1
