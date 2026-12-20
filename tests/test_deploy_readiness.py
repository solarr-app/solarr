from __future__ import annotations

import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import override

import pytest
from tools import deploy_readiness


@pytest.mark.parametrize("value", ["inf", "nan", "0", "-1"])
def test_cli_refuses_unbounded_or_nonpositive_budgets(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setattr(sys, "argv", ["deploy_readiness.py", "--budget", value])
    with pytest.raises(SystemExit) as error:
        deploy_readiness.main()
    assert error.value.code == 2


@pytest.mark.parametrize(
    "status,body,expected",
    [
        (200, b"{}", 0),
        (200, b"[]", 1),
        (200, b"invalid", 1),
        (200, b" " * (1024 * 1024 + 1), 1),
        (401, b"", 2),
        (403, b"", 2),
        (302, b"", 1),
    ],
)
def test_probe_requires_authenticated_json(
    monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, expected: int
) -> None:
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            paths.append(self.path)
            assert self.headers["X-Api-Key"] == "test-key"
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/must-not-follow")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    monkeypatch.setenv("SOLARR_API_KEY", "test-key")
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            assert (
                deploy_readiness.probe(
                    f"http://127.0.0.1:{server.server_port}/prefix", "overview", 2
                )
                == expected
            )
        finally:
            server.shutdown()
            thread.join()
    assert paths == ["/prefix/api/v1/overview"]


def test_a_stalled_body_cannot_outlive_the_total_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    release = Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            release.wait(3)

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    monkeypatch.setenv("SOLARR_API_KEY", "test-key")
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            started = deploy_readiness.monotonic()
            assert not deploy_readiness.wait_for_readiness(
                f"http://127.0.0.1:{server.server_port}",
                budget=0.5,
                request_timeout=0.2,
                interval=0.01,
            )
            assert deploy_readiness.monotonic() - started < 2
        finally:
            release.set()
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("recovers", [True, False])
def test_overview_startup_timeout_retries_but_a_persistent_failure_is_bounded(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], recovers: bool
) -> None:
    now = [0.0]
    endpoints: list[str] = []

    def run(
        command: list[str], *, capture_output: bool, text: bool, timeout: float, check: bool
    ) -> subprocess.CompletedProcess[str]:
        endpoint = command[command.index("--probe") + 1]
        endpoints.append(endpoint)
        assert timeout <= 15
        assert "private-key" not in command
        if endpoint == "overview" and (not recovers or endpoints.count(endpoint) == 1):
            now[0] += timeout
            raise subprocess.TimeoutExpired(command, timeout)
        now[0] += 0.1
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setenv("SOLARR_API_KEY", "private-key")
    monkeypatch.setattr(deploy_readiness.subprocess, "run", run)
    monkeypatch.setattr(deploy_readiness, "monotonic", lambda: now[0])

    def advance(seconds: float) -> None:
        now[0] += seconds

    monkeypatch.setattr(deploy_readiness, "sleep", advance)
    assert deploy_readiness.wait_for_readiness("http://127.0.0.1:18989", budget=35) is recovers
    output = capsys.readouterr().out
    assert "endpoint=overview elapsed=15.00s FAIL deadline exceeded" in output
    assert "private-key" not in output
    assert now[0] <= 35
    if recovers:
        assert endpoints == ["health", "overview", "health", "overview", "diagnostics/status"]
    else:
        assert "readiness FAILED: startup budget exhausted" in output


def test_authentication_failure_is_not_retried(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[list[str]] = []

    def run(
        command: list[str], *, capture_output: bool, text: bool, timeout: float, check: bool
    ) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 2, stdout="HTTP 401", stderr="")

    monkeypatch.setattr(deploy_readiness.subprocess, "run", run)
    assert not deploy_readiness.wait_for_readiness("http://127.0.0.1:18989")
    assert len(calls) == 1
    assert "authentication refused" in capsys.readouterr().out
