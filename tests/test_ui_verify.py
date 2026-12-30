"""Focused contracts for the local UI verification launcher."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import BinaryIO, Self

import pytest
from tools import ui_verify


@pytest.mark.parametrize(
    "route",
    [
        pytest.param("https://staging.example/library", id="external-url"),
        pytest.param("//staging.example/library", id="scheme-relative-url"),
        pytest.param("library", id="relative-path"),
        pytest.param("/library/../settings", id="parent-traversal"),
        pytest.param("/library/%2e%2e/settings", id="encoded-parent-traversal"),
        pytest.param(r"/library\..\settings", id="backslash-traversal"),
        pytest.param("/library?host=staging", id="query"),
    ],
)
def test_parser_rejects_routes_that_can_escape_the_local_host(route: str) -> None:
    with pytest.raises(SystemExit):
        ui_verify._parser().parse_args(["--route", route])


def test_viewer_role_parses_and_is_sent_when_creating_the_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert ui_verify._parser().parse_args(["--role", "viewer"]).role == "viewer"
    assert ui_verify._parser().parse_args(["--role", "requester"]).role == "requester"
    assert ui_verify._parser().parse_args([]).role == "admin"
    posts: list[tuple[str, object]] = []

    def fake_request(url: str, body: object, headers: dict[str, str]) -> tuple[int, str]:
        del headers
        posts.append((url, body))
        return (201, "") if url.endswith("/users") else (200, "solarr_session=x")

    monkeypatch.setattr(ui_verify, "_json_request", fake_request)

    username, _ = ui_verify._create_account("http://host", "key", "viewer")

    assert username == "ui-verify-viewer"
    created = posts[0][1]
    assert isinstance(created, dict) and created["role"] == "viewer"


def test_parser_rejects_an_empty_check() -> None:
    with pytest.raises(SystemExit):
        ui_verify._parser().parse_args(["--check", ""])


def test_child_environment_drops_every_external_target_namespace() -> None:
    inherited = {
        "HOME": "/safe/home",
        "PATH": "/safe/bin",
        "LANG": "C.UTF-8",
        "SOLARR_URL": "https://staging.example",
        "SOLARR_API_KEY": "staging-secret",
        "WEB_VERIFY_OUT": "/staging/evidence.json",
        "FIXTURE_API_TOKEN": "fixture-secret",
        "QBITTORRENT_PASSWORD": "download-secret",
    }

    clean = ui_verify._safe_environment(inherited)

    assert clean == {"HOME": "/safe/home", "PATH": "/safe/bin", "LANG": "C.UTF-8"}


def test_failed_command_keeps_result_and_logs_without_environment_secrets(tmp_path: Path) -> None:
    manifest: dict[str, object] = {"commands": []}
    manifest_path = tmp_path / "manifest.json"
    secret = "must-not-be-recorded"
    command = (
        sys.executable,
        "-c",
        "import sys; print('runner output'); print('runner failure', file=sys.stderr); sys.exit(7)",
    )

    with pytest.raises(ui_verify.VerifyError, match="status 7"):
        ui_verify._record_command(
            manifest,
            manifest_path,
            "browser",
            command,
            environment={"PATH": os.environ["PATH"], "SOLARR_API_KEY": secret},
            output=tmp_path,
            timeout=5,
        )

    written = json.loads(manifest_path.read_text())
    assert written["commands"] == [
        {
            "command": list(command),
            "duration_seconds": written["commands"][0]["duration_seconds"],
            "returncode": 7,
            "stderr": "browser.stderr.log",
            "stdout": "browser.stdout.log",
            "timed_out": False,
        }
    ]
    assert (tmp_path / "browser.stdout.log").read_text() == "runner output\n"
    assert (tmp_path / "browser.stderr.log").read_text() == "runner failure\n"
    assert secret not in manifest_path.read_text()


def test_timed_out_command_terminates_its_spawned_process(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    # A shell starts in milliseconds and the timeout leaves it seconds, so the process
    # has written its pid by then even on a saturated machine.
    result = ui_verify._run_command(
        "stalled",
        ("sh", "-c", 'echo $$ > "$PID_FILE"; exec sleep 60'),
        environment={"PATH": os.environ["PATH"], "PID_FILE": str(pid_file)},
        output=tmp_path,
        timeout=2,
    )

    assert result["timed_out"] is True
    assert result["returncode"] == -15
    pid = int(pid_file.read_text())
    for _ in range(1000):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.01)
    else:
        pytest.fail(f"timed out process {pid} is still running")


def test_interrupt_during_spawn_still_cleans_up_owned_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spawned: list[subprocess.Popen[bytes]] = []
    original_spawn = ui_verify._spawn_process

    def interrupting_spawn(
        command: Sequence[str],
        environment: Mapping[str, str],
        stdout: BinaryIO,
        stderr: BinaryIO,
        child_signal_mask: Iterable[int],
    ) -> subprocess.Popen[bytes]:
        process = original_spawn(command, environment, stdout, stderr, child_signal_mask)
        spawned.append(process)
        os.kill(os.getpid(), signal.SIGINT)
        return process

    monkeypatch.setattr(ui_verify, "_spawn_process", interrupting_spawn)
    try:
        with pytest.raises(KeyboardInterrupt):
            ui_verify._run_command(
                "interrupted",
                (sys.executable, "-c", "import time; time.sleep(60)"),
                environment={"PATH": os.environ["PATH"]},
                output=tmp_path,
                timeout=5,
            )
    finally:
        for process in spawned:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)

    assert len(spawned) == 1
    assert spawned[0].poll() is not None


def test_failed_parent_cleans_up_its_process_group_descendant(tmp_path: Path) -> None:
    ready = tmp_path / "descendant-ready"
    stopped = tmp_path / "descendant-stopped"
    child_code = """
import signal
import sys
import time
from pathlib import Path

stopped = Path(sys.argv[1])
def stop(_signum, _frame):
    stopped.write_text("stopped")
    raise SystemExit(0)
signal.signal(signal.SIGTERM, stop)
Path(sys.argv[2]).write_text("ready")
time.sleep(60)
"""
    parent_code = """
import subprocess
import sys
import time
from pathlib import Path

subprocess.Popen([sys.executable, "-c", sys.argv[1], sys.argv[2], sys.argv[3]])
ready = Path(sys.argv[3])
while not ready.exists():
    time.sleep(0.01)
raise SystemExit(7)
"""

    result = ui_verify._run_command(
        "failed-tree",
        (sys.executable, "-c", parent_code, child_code, str(stopped), str(ready)),
        environment={"PATH": os.environ["PATH"]},
        output=tmp_path,
        timeout=5,
    )

    assert result["returncode"] == 7
    for _ in range(100):
        if stopped.is_file():
            break
        time.sleep(0.01)
    assert stopped.read_text() == "stopped"


def test_browser_evidence_must_cover_every_selected_route_and_check(tmp_path: Path) -> None:
    evidence = tmp_path / "browser.json"
    evidence.write_text(
        json.dumps(
            {
                "browser": "chromium",
                "mode": "smoke",
                "steps": {"signIn": {"ok": True}, "runtime": {"ok": True}},
                "viewport": {"name": "desktop"},
            }
        )
    )

    with pytest.raises(ui_verify.VerifyError, match="incomplete"):
        ui_verify._validate_browser_evidence(
            evidence,
            checks=["titles"],
            routes=["/library"],
            browser="chromium",
            viewport="desktop",
        )


def test_isolated_host_gets_an_admin_that_signs_in_with_a_password(tmp_path: Path) -> None:
    """The browser signs in with an account, never the API key (ADR-0054)."""

    library = tmp_path / "library"
    library.mkdir()
    port = ui_verify._free_port()
    url = f"http://127.0.0.1:{port}"
    process, stdout, stderr = ui_verify._start_host(
        tmp_path / "library.db",
        tmp_path / "frontend",
        library,
        "verify-key",
        port,
        {"PATH": os.environ["PATH"], "PYTHONPATH": os.environ["PYTHONPATH"]},
        tmp_path,
        (),
    )
    try:
        ui_verify._wait_for_health(url, "verify-key", process)
        username, password = ui_verify._create_account(url, "verify-key", "admin")
        viewer, viewer_password = ui_verify._create_account(url, "verify-key", "viewer")
        key_status, _ = ui_verify._json_request(
            f"{url}/api/v1/session", {"api_key": "verify-key"}, {}
        )
    finally:
        ui_verify._terminate(process)
        stdout.close()
        stderr.close()

    assert username == "ui-verify" and len(password) >= 8
    assert viewer == "ui-verify-viewer" and viewer_password != password
    # The key never opens a browser session (ADR-0066): the body is refused.
    assert key_status == 422


def test_a_health_probe_answered_late_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """A busy machine accepts the connection, then answers after the probe gave up."""

    class Answer:
        status = 200

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_error: object) -> None:
            return None

    probes = iter((TimeoutError("timed out"), Answer()))

    def probe(_request: object, *, timeout: float) -> Answer:
        del timeout
        answer = next(probes)
        if isinstance(answer, TimeoutError):
            raise answer
        return answer

    monkeypatch.setattr(ui_verify, "urlopen", probe)
    process = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        ui_verify._wait_for_health("http://127.0.0.1:1", "key", process)
    finally:
        process.communicate()
    assert next(probes, None) is None
