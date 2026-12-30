"""Exercise the real hook with cheap stand-ins for its external gates."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "tools/git-hooks/pre-push"


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Git exports repository-local variables when invoking hooks. Temporary
    # repositories must not inherit the pushing worktree's paths or lock.
    git_variables = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], check=True, capture_output=True, text=True
    )
    for name in git_variables.stdout.splitlines():
        monkeypatch.delenv(name, raising=False)
    repository = tmp_path / "checkout"
    repository.mkdir()
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    shutil.copyfile(HOOK, repository / "pre-push")
    commands = repository / "bin"
    commands.mkdir()
    runner = commands / "uv"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import os, signal, sys\n"
        "from pathlib import Path\n"
        "root = Path.cwd()\n"
        "if Path(sys.argv[0]).name == 'uv':\n"
        "    assert os.environ.get('PYTHONFAULTHANDLER') == '1'\n"
        "command = Path(sys.argv[0]).name + ' ' + ' '.join(sys.argv[1:])\n"
        "with (root / 'calls').open('a') as log:\n"
        "    log.write(command + '\\n')\n"
        "print(command, flush=True)\n"
        "failure = root / 'fail'\n"
        "if failure.exists() and failure.read_text() in command:\n"
        "    if (root / 'signal').exists():\n"
        "        os.kill(os.getpid(), signal.SIGTERM)\n"
        "    sys.exit(23)\n"
        "crash = root / 'crash'\n"
        "if crash.exists() and 'pytest' in command and 'tests/test_x.py' not in command:\n"
        "    print(crash.read_text(), flush=True)\n"
        "    sys.exit(1)\n"
        "if 'pytest' in command and not (root / 'built').exists():\n"
        "    sys.exit('Python tests ran before the frontend existed')\n"
        "if command == 'vp -C frontend run build':\n"
        "    (root / 'built').touch()\n"
    )
    runner.chmod(0o755)
    (commands / "pnpm").symlink_to(runner)
    set_cores(repository, 16)
    frontend_bin = repository / "node_modules/.bin"
    frontend_bin.mkdir(parents=True)
    (frontend_bin / "vp").symlink_to(runner)
    return repository


def set_cores(checkout: Path, count: int) -> None:
    nproc = checkout / "bin/nproc"
    nproc.write_text(f"#!/bin/sh\necho {count}\n")
    nproc.chmod(0o755)


def run_hook(
    checkout: Path, *, full: bool = True, refs: str = "", **overrides: str
) -> subprocess.CompletedProcess[str]:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("SOLARR_")}
    environment.update(overrides)
    environment["PATH"] = f"{checkout / 'bin'}{os.pathsep}{os.environ['PATH']}"
    return subprocess.run(
        ["bash", "pre-push", *(["--full"] if full else ["origin", "local"])],
        input=refs,
        cwd=checkout,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )


@pytest.mark.parametrize("full", [False, True])
def test_hook_runs_selected_gates_in_order(checkout: Path, full: bool) -> None:
    result = run_hook(checkout, full=full)
    assert result.returncode == 0, result.stdout + result.stderr
    expected = [
        "uv sync --locked",
        "uv run --no-sync ruff format --check .",
        "uv run --no-sync ruff check .",
        "uv run --no-sync ty check",
        "pnpm install --frozen-lockfile",
        "uv run --no-sync python tools/export_native_openapi.py --check",
        "uv run --no-sync python tools/check_frontend_generated.py",
        "uv run --no-sync python tools/generate_python_sdk.py --check",
        "uv run --no-sync python tools/check_web_verify_labels.py",
        "vp -C frontend run check",
    ]
    if full:
        expected += [
            "vp -C frontend run test",
            "vp -C frontend run build",
            "uv run --no-sync python tools/check_frontend_artifact.py",
            "uv run --no-sync pytest -q -n 8",
            "uv build --wheel",
        ]
    assert (checkout / "calls").read_text().splitlines() == expected
    assert ("all gates passed" if full else "fast checks passed") in result.stdout


@pytest.mark.parametrize(
    ("failure", "signalled"),
    [
        pytest.param("sync", False, id="False-sync"),
        pytest.param("run build", True, id="True-run build"),
        pytest.param("pytest", False, id="False-pytest"),
    ],
)
def test_hook_stops_at_failed_gate(checkout: Path, failure: str, signalled: bool) -> None:
    (checkout / "fail").write_text(failure)
    if signalled:
        (checkout / "signal").touch()
    result = run_hook(checkout)
    assert result.returncode == (143 if signalled else 23)
    assert failure in (checkout / "calls").read_text().splitlines()[-1]
    assert "pre-push FAILED:" in result.stdout
    assert "all gates passed" not in result.stdout


def test_hook_can_split_parallel_tests_across_runners(checkout: Path) -> None:
    for shard in ("0", "1"):
        log = checkout / "calls"
        log.write_text("")
        result = run_hook(checkout, SOLARR_HOOK_PYTEST_WORKERS="2", SOLARR_HOOK_PYTEST_SHARD=shard)
        assert result.returncode == 0, result.stdout + result.stderr
        calls = log.read_text().splitlines()
        assert [call for call in calls if "pytest" in call] == [
            f"uv run --no-sync pytest -q -n 2 --solarr-shard {shard}"
        ]
        # CI runs the frontend check and tests in their own job.
        assert [call for call in calls if call.startswith("vp ")] == ["vp -C frontend run build"]
        if shard == "0":
            assert "uv run --no-sync ty check" in calls
            assert calls[-1] == "uv build --wheel"
        else:
            assert calls[:-1] == [
                "uv sync --locked",
                "pnpm install --frozen-lockfile",
                "vp -C frontend run build",
                "uv run --no-sync python tools/check_frontend_artifact.py",
            ]


def test_hook_runs_only_the_docs_tests_when_the_rest_already_passed(checkout: Path) -> None:
    result = run_hook(checkout, SOLARR_HOOK_PYTEST_DOCS_ONLY="1", SOLARR_HOOK_PYTEST_SHARD="0")
    assert result.returncode == 0, result.stdout + result.stderr
    calls = (checkout / "calls").read_text().splitlines()
    assert [call for call in calls if "pytest" in call] == [
        "uv run --no-sync pytest -q -n 8 -m reads_docs"
    ]
    assert "only the tests that read documentation" in result.stdout


CRASH = (
    "worker 'gw0' crashed while running 'tests/test_x.py::test_x'\n"
    "FAILED tests/test_x.py::test_x - worker 'gw0' crashed while running 'tests/test_x.py::test_x'\n"
)


def test_hook_reruns_only_the_crashed_tests_serially(checkout: Path) -> None:
    (checkout / "crash").write_text(CRASH)
    result = run_hook(checkout)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = (checkout / "calls").read_text().splitlines()
    assert calls[-3:] == [
        "uv run --no-sync pytest -q -n 8",
        "uv run --no-sync pytest -q -n 0 tests/test_x.py::test_x",
        "uv build --wheel",
    ]
    assert "a pytest worker crashed" in result.stdout

    # A subtest can fail before that same worker crashes, without a second
    # FAILED line from its parent. Retrying just the crash would hide it.
    (checkout / "crash").write_text(CRASH + "SUBFAILED[route] tests/test_x.py::test_x - assert 0\n")
    result = run_hook(checkout)
    assert result.returncode == 1
    assert "rerunning" not in result.stdout


def test_hook_fails_when_the_serial_rerun_fails(checkout: Path) -> None:
    (checkout / "crash").write_text(CRASH)
    (checkout / "fail").write_text("tests/test_x.py")
    result = run_hook(checkout)
    assert result.returncode == 23
    assert (checkout / "calls").read_text().splitlines()[-1].endswith("tests/test_x.py::test_x")
    assert "pre-push FAILED: pytest" in result.stdout


@pytest.mark.parametrize(
    ("output", "workers"),
    [
        pytest.param(CRASH, "0", id="serial"),
        pytest.param(CRASH + "FAILED tests/test_y.py::test_y - assert 1 == 2\n", "8", id="failure"),
        pytest.param(CRASH + "maximum crashed workers reached: 32\n", "8", id="restart-limit"),
        pytest.param(
            "E   worker 'gw0' crashed while running 'tests/test_x.py::test_x'\n", "8", id="quoted"
        ),
    ],
)
def test_hook_does_not_rerun_unless_every_failure_is_a_crash(
    checkout: Path, output: str, workers: str
) -> None:
    (checkout / "crash").write_text(output)
    result = run_hook(checkout, SOLARR_HOOK_PYTEST_WORKERS=workers)
    assert result.returncode == 1
    assert (checkout / "calls").read_text().splitlines()[
        -1
    ] == f"uv run --no-sync pytest -q -n {workers}"
    assert "pre-push FAILED: pytest" in result.stdout


def test_hook_rejects_invalid_parallel_settings_before_running_gates(checkout: Path) -> None:
    workers = run_hook(checkout, SOLARR_HOOK_PYTEST_WORKERS="auto")
    assert workers.returncode != 0
    assert "SOLARR_HOOK_PYTEST_WORKERS" in workers.stderr
    shard = run_hook(checkout, SOLARR_HOOK_PYTEST_SHARD="2")
    assert shard.returncode != 0
    assert "SOLARR_HOOK_PYTEST_SHARD" in shard.stderr
    assert not (checkout / "calls").exists()


def test_hook_retains_explicit_bypass(checkout: Path) -> None:
    result = run_hook(checkout, full=False, SOLARR_SKIP_HOOKS="1")
    assert result.returncode == 0
    assert "skipped" in result.stdout
    assert not (checkout / "calls").exists()


def test_hook_refuses_overlapping_invocations(checkout: Path) -> None:
    import fcntl

    with (checkout / ".git/solarr-pre-push.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = run_hook(checkout)
    assert result.returncode != 0
    assert "already running" in result.stderr
    assert not (checkout / "calls").exists()


@pytest.mark.parametrize("scanner_status", [0, 3, 127])
def test_push_scans_added_lines_and_requires_scanner(checkout: Path, scanner_status: int) -> None:
    scanner = checkout / "tools/gitleaks.sh"
    scanner.parent.mkdir()
    scanner.write_text(f"#!/bin/sh\ncat > scanned\nexit {scanner_status}\n")
    scanner.chmod(0o755)
    (checkout / "sample").write_text("new content\n")
    subprocess.run(["git", "add", "sample"], cwd=checkout, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            # The person running the tests may sign their commits; this one needs no key.
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "sample",
        ],
        cwd=checkout,
        check=True,
    )
    subprocess.run(
        ["git", "update-ref", "refs/remotes/other/main", "HEAD"], cwd=checkout, check=True
    )
    result = run_hook(
        checkout, full=False, refs=f"refs/heads/main HEAD refs/heads/main {'0' * 40}\n"
    )
    assert result.returncode == scanner_status
    assert "+new content" in (checkout / "scanned").read_text()
    assert (checkout / "calls").exists() == (scanner_status == 0)


def test_a_full_run_scans_the_commits_after_the_base_it_is_given(checkout: Path) -> None:
    """How CI covers a push from a clone without the hook."""

    scanner = checkout / "tools/gitleaks.sh"
    scanner.parent.mkdir()
    scanner.write_text("#!/bin/sh\ncat > scanned\nexit 3\n")
    scanner.chmod(0o755)
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.org")
    unsigned = ("-c", "commit.gpgsign=false")
    for content in ("old content", "new content"):
        (checkout / "sample").write_text(f"{content}\n")
        subprocess.run(["git", "add", "sample"], cwd=checkout, check=True)
        subprocess.run(
            ["git", *identity, *unsigned, "commit", "-qm", content], cwd=checkout, check=True
        )

    result = run_hook(checkout, refs="ci HEAD ci HEAD~1\n")

    assert result.returncode == 3
    assert "FAILED: secret scan" in result.stdout
    scanned = (checkout / "scanned").read_text()
    assert "+new content" in scanned
    assert "+old content" not in scanned
    assert not (checkout / "calls").exists()


def test_push_rejects_unreadable_range(checkout: Path) -> None:
    scanner = checkout / "tools/gitleaks.sh"
    scanner.parent.mkdir()
    scanner.write_text("#!/bin/sh\ncat >/dev/null\n")
    scanner.chmod(0o755)
    result = run_hook(checkout, full=False, refs="refs/heads/main missing refs/heads/main absent\n")
    assert result.returncode != 0
    assert "FAILED: secret scan" in result.stdout
    assert not (checkout / "calls").exists()


def test_pytest_never_gets_more_workers_than_the_machine_has_cores(checkout: Path) -> None:
    set_cores(checkout, 2)
    assert run_hook(checkout).returncode == 0
    assert "pytest -q -n 2\n" in (checkout / "calls").read_text()
