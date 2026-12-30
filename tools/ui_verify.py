"""Run a bounded UI verification against a fresh local Solarr host."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable, Mapping, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any, BinaryIO, NoReturn, TextIO, cast
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

REPOSITORY = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = REPOSITORY / ".omc" / "ui-verify"
DEFAULT_ROUTES = ("/library", "/library/tv/bounded-series")
DEFAULT_CHECKS = ("titles", "accessibility", "layout", "keyboard")
#: A Requester has no library page and no root-folder form (the keyboard check).
REQUESTER_ROUTES = ("/requests",)
REQUESTER_CHECKS = ("titles", "accessibility", "layout")
#: Checks that run against the made-up household of requester-fixture.mjs, whose
#: stubbed image host the verified host must trust.
HOUSEHOLD_CHECKS = (
    "requests",
    "request-title",
    "request-calendar",
    "requester-library-link",
    "requester-form",
    "requests-admin",
    "requests-off",
)
CHECKS = (
    "titles",
    "identifiers",
    "accessibility",
    "layout",
    "keyboard",
    "loading",
    "alignment",
    "notifier-events",
    "monitoring",
    "cutoff-filter",
    "tags",
    "queue-selection",
    "selection-layout",
    "row-geometry",
    "sidebar-pinned",
    "shell-layout",
    "library-removal",
    "manual-import",
    "file-organization",
    "audiobooks",
    "cleanup-review",
    "role-access",
    "health-grouping",
    "loading-language",
    "remembered-views",
    "activity-tabs",
    "aliases",
    "search-outcome",
    "hand-search",
    "quality-sizes",
    "held-controls",
    "settings-keyboard",
    "name-refusal",
    "library-options",
    "background-activity",
    *HOUSEHOLD_CHECKS,
)
ROLES = ("admin", "editor", "viewer", "requester")
BROWSERS = ("chromium", "firefox", "webkit")
VIEWPORTS = ("desktop", "phone390x844", "phone320x568")
SECRET_PREFIXES = ("SOLARR_", "WEB_VERIFY_", "FIXTURE_", "QBITTORRENT_")
# Patience, not a budget: an exit ends the wait at once, and a saturated machine starts slowly.
STARTUP_TIMEOUT_SECONDS = 60.0
COMMAND_TIMEOUT_SECONDS = 600.0
STEP_TIMEOUT_MILLISECONDS = 60_000
#: A household check seeds titles, files and requests before its first page.
HOUSEHOLD_STEP_TIMEOUT_MILLISECONDS = 240_000
BLOCKED_SIGNALS = {signal.SIGINT, signal.SIGTERM}
CHILD_EXEC = (
    "import os, signal, sys; "
    "mask={int(value) for value in sys.argv[1].split(',') if value}; "
    "signal.pthread_sigmask(signal.SIG_SETMASK, mask); "
    "os.execvpe(sys.argv[2], sys.argv[2:], os.environ)"
)


class VerifyError(RuntimeError):
    """A focused verification stage failed with evidence already recorded."""


def _route(value: str) -> str:
    decoded = unquote(value)
    parsed = urlsplit(value)
    if (
        not value
        or not value.startswith("/")
        or value.startswith("//")
        or parsed.scheme
        or parsed.netloc
        or parsed.query
        or parsed.fragment
        or "\\" in decoded
        or any(part in {".", ".."} for part in decoded.split("/"))
    ):
        raise argparse.ArgumentTypeError(
            "route must be a local absolute path without a host, query, fragment, or traversal"
        )
    return value


def _check(value: str) -> str:
    if not value:
        raise argparse.ArgumentTypeError("check must not be empty")
    if value not in CHECKS:
        raise argparse.ArgumentTypeError(f"check must be one of: {', '.join(CHECKS)}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", action="append", type=_route)
    parser.add_argument("--check", action="append", type=_check)
    parser.add_argument("--browser", choices=BROWSERS, default="chromium")
    parser.add_argument("--viewport", choices=VIEWPORTS, default="desktop")
    parser.add_argument("--role", choices=ROLES, default="admin")
    return parser


def _deduplicate(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _safe_environment(source: Mapping[str, str]) -> dict[str, str]:
    """Remove every inherited target/config namespace used by verification."""
    return {
        name: value
        for name, value in source.items()
        if not any(name.startswith(prefix) for prefix in SECRET_PREFIXES)
    }


def _git(*arguments: str) -> str:
    result = subprocess.run(
        ("git", *arguments),
        cwd=REPOSITORY,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.stdout.strip()


def _new_output_directory() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    output = OUTPUT_ROOT / f"{stamp}-{os.getpid()}-{secrets.token_hex(4)}"
    output.mkdir(parents=True)
    return output


def _write_manifest(path: Path, manifest: Mapping[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(f"{json.dumps(manifest, indent=2, sort_keys=True)}\n")
    temporary.replace(path)


def _command_text(command: Sequence[str]) -> list[str]:
    return [str(part) for part in command]


def _terminate(process: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        process.wait()
        return
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=5)


def _spawn_process(
    command: Sequence[str],
    environment: Mapping[str, str],
    stdout: BinaryIO,
    stderr: BinaryIO,
    child_signal_mask: Iterable[int],
) -> subprocess.Popen[bytes]:
    mask = ",".join(str(int(value)) for value in child_signal_mask)
    return subprocess.Popen(
        (sys.executable, "-c", CHILD_EXEC, mask, *command),
        cwd=REPOSITORY,
        env=dict(environment),
        stdout=stdout,
        stderr=stderr,
        start_new_session=True,
    )


def _run_command(
    name: str,
    command: Sequence[str],
    *,
    environment: Mapping[str, str],
    output: Path,
    timeout: float,
) -> dict[str, Any]:
    stdout_path = output / f"{name}.stdout.log"
    stderr_path = output / f"{name}.stderr.log"
    started = time.monotonic()
    timed_out = False
    process: subprocess.Popen[bytes] | None = None
    previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, BLOCKED_SIGNALS)
    try:
        with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
            process = _spawn_process(command, environment, stdout, stderr, previous_mask)
            signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
    finally:
        signal.pthread_sigmask(signal.SIG_BLOCK, BLOCKED_SIGNALS)
        try:
            if process is not None:
                _terminate(process)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
    if process is None:
        raise RuntimeError("process spawn returned without a process")
    result: dict[str, Any] = {
        "command": _command_text(command),
        "duration_seconds": round(time.monotonic() - started, 3),
        "returncode": cast(int, process.returncode),
        "stderr": stderr_path.name,
        "stdout": stdout_path.name,
        "timed_out": timed_out,
    }
    return result


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return cast(int, listener.getsockname()[1])


def _wait_for_health(url: str, api_key: str, process: subprocess.Popen[bytes]) -> None:
    request = Request(f"{url}/api/v1/health", headers={"X-Api-Key": api_key})
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise VerifyError(f"host exited during startup with status {process.returncode}")
        try:
            with urlopen(request, timeout=0.5) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            # A host still finishing its startup may accept a probe and answer late.
            time.sleep(0.05)
    raise VerifyError(f"host did not become healthy within {STARTUP_TIMEOUT_SECONDS:g} seconds")


#: The isolated host's accounts. The browser signs in as one with a password
#: (ADR-0054); the API key stays with the seeding scripts.
VERIFY_USERNAME = "ui-verify"


def _account_name(role: str) -> str:
    """The admin keeps the historical name; other roles are named after themselves."""
    return VERIFY_USERNAME if role == "admin" else f"{VERIFY_USERNAME}-{role}"


def _json_request(
    url: str, body: object, headers: Mapping[str, str], *, method: str = "POST"
) -> tuple[int, str]:
    request = Request(
        url,
        data=json.dumps(body).encode(),
        method=method,
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urlopen(request, timeout=10) as response:
            return cast(int, response.status), response.headers.get("Set-Cookie", "")
    except HTTPError as error:
        return error.code, ""


def _create_account(url: str, api_key: str, role: str) -> tuple[str, str]:
    """Create a fixture account of ``role``, prove it signs in; answer its credentials."""

    if role == "requester":
        enabled, _ = _json_request(
            f"{url}/api/v1/requests/enabled",
            {"enabled": True},
            {"X-Api-Key": api_key},
            method="PUT",
        )
        if enabled != 200:
            raise VerifyError(f"could not switch requests on (HTTP {enabled})")
    username = _account_name(role)
    password = secrets.token_urlsafe(24)
    created, _ = _json_request(
        f"{url}/api/v1/users",
        {"username": username, "password": password, "role": role},
        {"X-Api-Key": api_key},
    )
    if created != 201:
        raise VerifyError(f"could not create the {role} verification account (HTTP {created})")
    signed_in, cookie = _json_request(
        f"{url}/api/v1/session", {"username": username, "password": password}, {}
    )
    if signed_in != 200 or "solarr_session=" not in cookie:
        raise VerifyError(f"the {role} verification account could not sign in (HTTP {signed_in})")
    return username, password


def _make_certificate(
    workspace: Path,
    manifest: dict[str, Any],
    manifest_path: Path,
    output: Path,
    env: dict[str, str],
) -> tuple[Path, Path]:
    """One throwaway certificate: the host fetches cover art over HTTPS only."""
    certificate, key = workspace / "stub.crt", workspace / "stub.key"
    _record_command(
        manifest,
        manifest_path,
        "stub-certificate",
        (
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "2",
            "-keyout",
            str(key),
            "-out",
            str(certificate),
            "-subj",
            "/CN=solarr-ui-verify",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
        ),
        environment=env,
        output=output,
        timeout=60,
    )
    return certificate, key


def _tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix().encode()
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        with path.open("rb") as source:
            while block := source.read(1024 * 1024):
                digest.update(block)
    return digest.hexdigest()


def _worktree_sha256() -> str:
    listed = subprocess.run(
        ("git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"),
        cwd=REPOSITORY,
        check=True,
        capture_output=True,
        timeout=30,
    ).stdout
    digest = hashlib.sha256()
    for encoded in sorted(path for path in listed.split(b"\0") if path):
        path = REPOSITORY / os.fsdecode(encoded)
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            digest.update(b"missing")
            continue
        digest.update((metadata.st_mode & 0o777).to_bytes(2, "big"))
        if path.is_symlink():
            digest.update(os.readlink(path).encode())
        elif path.is_file():
            with path.open("rb") as source:
                while block := source.read(1024 * 1024):
                    digest.update(block)
    return digest.hexdigest()


def _repository_identity() -> dict[str, Any]:
    dirty = _git("status", "--short").splitlines()
    return {
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(dirty),
        "status": dirty,
        "worktree_sha256": _worktree_sha256(),
    }


def _lock_path() -> Path:
    path = Path(_git("rev-parse", "--git-path", "solarr-pre-push.lock"))
    return path if path.is_absolute() else REPOSITORY / path


def _acquire_lock() -> TextIO:
    path = _lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise VerifyError(
            "another pre-push or focused UI verification is already running"
        ) from None
    return lock


def _start_host(
    database: Path,
    frontend: Path,
    library: Path,
    api_key: str,
    port: int,
    environment: Mapping[str, str],
    output: Path,
    child_signal_mask: Iterable[int],
) -> tuple[subprocess.Popen[bytes], BinaryIO, BinaryIO]:
    # Served as ``solarr serve`` does, ending the browser's change feed as the
    # host stops, so a stop is never held until the kill.
    program = (
        "import os; from pathlib import Path; from uvicorn import Config; "
        "from solarr.api.app import create_app; from solarr.server import HostServer; "
        "app = create_app(Path(os.environ['UI_VERIFY_DATABASE']), "
        "os.environ['UI_VERIFY_API_KEY'], library_root=Path(os.environ['UI_VERIFY_LIBRARY']), "
        "frontend_root=Path(os.environ['UI_VERIFY_FRONTEND'])); "
        "HostServer(Config(app, host='127.0.0.1', port=int(os.environ['UI_VERIFY_PORT']), "
        "workers=1, server_header=False), app.state.change_feed).run()"
    )
    host_environment = dict(environment)
    host_environment.update(
        {
            "UI_VERIFY_API_KEY": api_key,
            "UI_VERIFY_DATABASE": str(database),
            "UI_VERIFY_FRONTEND": str(frontend),
            "UI_VERIFY_LIBRARY": str(library),
            "UI_VERIFY_PORT": str(port),
        }
    )
    stdout = (output / "host.stdout.log").open("w+b")
    stderr = (output / "host.stderr.log").open("w+b")
    try:
        process = _spawn_process(
            (sys.executable, "-c", program),
            host_environment,
            stdout,
            stderr,
            child_signal_mask,
        )
    except BaseException:
        stdout.close()
        stderr.close()
        raise
    return process, stdout, stderr


def _record_command(
    manifest: dict[str, Any],
    manifest_path: Path,
    name: str,
    command: Sequence[str],
    *,
    environment: Mapping[str, str],
    output: Path,
    timeout: float = COMMAND_TIMEOUT_SECONDS,
) -> None:
    try:
        result = _run_command(
            name, command, environment=environment, output=output, timeout=timeout
        )
    except OSError as error:
        result = {
            "command": _command_text(command),
            "error": str(error),
            "stderr": f"{name}.stderr.log",
            "stdout": f"{name}.stdout.log",
        }
        manifest["commands"].append(result)
        _write_manifest(manifest_path, manifest)
        raise
    manifest["commands"].append(result)
    _write_manifest(manifest_path, manifest)
    if result["timed_out"]:
        raise VerifyError(f"{name} timed out after {timeout:g} seconds")
    if result["returncode"] != 0:
        raise VerifyError(f"{name} exited with status {result['returncode']}")


def _validate_browser_evidence(
    path: Path,
    *,
    checks: Sequence[str],
    routes: Sequence[str],
    browser: str,
    viewport: str,
) -> None:
    try:
        document = cast(dict[str, Any], json.loads(path.read_text()))
        steps_value = document["steps"]
        if not isinstance(steps_value, dict):
            raise TypeError("steps must be an object")
        steps = cast(dict[str, dict[str, object]], steps_value)
        required = ["signIn", "runtime", *checks, *(f"route:{route}" for route in routes)]
        if (
            document["browser"] != browser
            or document["mode"] != "smoke"
            or document["viewport"]["name"] != viewport
            or any(steps.get(name, {}).get("ok") is not True for name in required)
        ):
            raise ValueError("selected smoke evidence is incomplete or failed")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise VerifyError(f"invalid browser evidence: {error}") from None


def _interrupt(_signum: int, _frame: FrameType | None) -> NoReturn:
    raise KeyboardInterrupt


def _verify_isolated(
    workspace: Path,
    frontend: Path,
    output: Path,
    manifest: dict[str, Any],
    manifest_path: Path,
    environment: Mapping[str, str],
    *,
    routes: Sequence[str],
    checks: Sequence[str],
    browser: str,
    viewport: str,
    role: str,
) -> int | None:
    library = workspace / "library"
    (library / "keyboard-only").mkdir(parents=True)
    household = not set(checks).isdisjoint(HOUSEHOLD_CHECKS)
    host_environment = dict(environment)
    stub_environment: dict[str, str] = {}
    if household:
        certificate, certificate_key = _make_certificate(
            workspace, manifest, manifest_path, output, host_environment
        )
        # The host trusts the stubbed image host. The certificate replaces the
        # default certificate file, so this run does not trust what that file lists.
        host_environment["SSL_CERT_FILE"] = str(certificate)
        stub_environment = {
            "WEB_VERIFY_TLS_CERT": str(certificate),
            "WEB_VERIFY_TLS_KEY": str(certificate_key),
        }
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    api_key = secrets.token_urlsafe(32)
    host: subprocess.Popen[bytes] | None = None
    host_stdout: BinaryIO | None = None
    host_stderr: BinaryIO | None = None
    previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, BLOCKED_SIGNALS)
    try:
        host, host_stdout, host_stderr = _start_host(
            workspace / "library.db",
            frontend,
            library,
            api_key,
            port,
            host_environment,
            output,
            previous_mask,
        )
        signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
        _wait_for_health(url, api_key, host)
        child_environment = dict(environment)
        # The first account must be the admin; another role signs in beside it.
        username, password = _create_account(url, api_key, "admin")
        if role != "admin":
            username, password = _create_account(url, api_key, role)
        child_environment.update(
            {
                "SOLARR_API_KEY": api_key,
                "SOLARR_PASSWORD": password,
                "SOLARR_URL": url,
                "SOLARR_USERNAME": username,
            }
        )
        seed = (sys.executable, str(REPOSITORY / "docker" / "web-verify" / "seed_scale.py"))
        _record_command(
            manifest,
            manifest_path,
            "seed-20",
            (*seed, "20"),
            environment=child_environment,
            output=output,
            timeout=120,
        )
        _record_command(
            manifest,
            manifest_path,
            "seed-large-target",
            (*seed, "--large-target"),
            environment=child_environment,
            output=output,
            timeout=120,
        )
        browser_environment = dict(child_environment)
        browser_environment.update(
            {
                "WEB_VERIFY_AXE": str(
                    (REPOSITORY / "frontend" / "node_modules" / "axe-core" / "axe.min.js").resolve()
                ),
                "WEB_VERIFY_BROWSER": browser,
                "WEB_VERIFY_CHECKS": ",".join(checks),
                "WEB_VERIFY_LIBRARY": str(library),
                "WEB_VERIFY_MODE": "smoke",
                "WEB_VERIFY_OUT": str(output / "browser.json"),
                "WEB_VERIFY_ROLE": role,
                "WEB_VERIFY_PLAYWRIGHT": str(
                    (
                        REPOSITORY / "frontend" / "node_modules" / "playwright" / "index.mjs"
                    ).resolve()
                ),
                "WEB_VERIFY_ROUTES": json.dumps(routes),
                "WEB_VERIFY_STEP_DEADLINE_MS": str(
                    HOUSEHOLD_STEP_TIMEOUT_MILLISECONDS if household else STEP_TIMEOUT_MILLISECONDS
                ),
                "WEB_VERIFY_TRACE": str(output / "trace.zip"),
                "WEB_VERIFY_VIEWPORT": viewport,
                **stub_environment,
            }
        )
        _record_command(
            manifest,
            manifest_path,
            "browser",
            ("node", str(REPOSITORY / "docker" / "web-verify" / "specs" / "run.mjs")),
            environment=browser_environment,
            output=output,
        )
        missing = [
            path.name
            for path in (output / "browser.json", output / "trace.zip")
            if not path.is_file()
        ]
        if missing:
            raise VerifyError(f"browser did not produce required evidence: {', '.join(missing)}")
        _validate_browser_evidence(
            output / "browser.json",
            checks=checks,
            routes=routes,
            browser=browser,
            viewport=viewport,
        )
    finally:
        signal.pthread_sigmask(signal.SIG_BLOCK, BLOCKED_SIGNALS)
        try:
            if host is not None:
                _terminate(host)
            if host_stdout is not None:
                host_stdout.close()
            if host_stderr is not None:
                host_stderr.close()
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
    if host is None:
        raise RuntimeError("host spawn returned without a process")
    return host.returncode


def run(arguments: argparse.Namespace) -> tuple[int, Path]:
    output = _new_output_directory()
    manifest_path = output / "manifest.json"
    requester = arguments.role == "requester"
    routes = _deduplicate(arguments.route or (REQUESTER_ROUTES if requester else DEFAULT_ROUTES))
    checks = _deduplicate(arguments.check or (REQUESTER_CHECKS if requester else DEFAULT_CHECKS))
    manifest: dict[str, Any] = {
        "browser": arguments.browser,
        "checks": checks,
        "commands": [],
        "finished_at": None,
        "frontend_tree_sha256": None,
        "host_logs": {"stderr": "host.stderr.log", "stdout": "host.stdout.log"},
        "repository": _repository_identity(),
        "role": arguments.role,
        "routes": routes,
        "started_at": datetime.now(UTC).isoformat(),
        "status": "running",
        "viewport": arguments.viewport,
    }
    _write_manifest(manifest_path, manifest)
    lock: TextIO | None = None
    previous_sigterm = signal.signal(signal.SIGTERM, _interrupt)
    try:
        lock = _acquire_lock()
        clean_environment = _safe_environment(os.environ)
        build = (str(REPOSITORY / "node_modules" / ".bin" / "vp"), "-C", "frontend", "run", "build")
        _record_command(
            manifest,
            manifest_path,
            "frontend-build",
            build,
            environment=clean_environment,
            output=output,
        )
        _record_command(
            manifest,
            manifest_path,
            "frontend-artifact",
            (sys.executable, str(REPOSITORY / "tools" / "check_frontend_artifact.py")),
            environment=clean_environment,
            output=output,
            timeout=30,
        )

        with tempfile.TemporaryDirectory(prefix="solarr-ui-verify-") as temporary:
            workspace = Path(temporary)
            frontend = workspace / "frontend"
            shutil.copytree(REPOSITORY / "src" / "solarr" / "web" / "client", frontend)
            manifest["frontend_tree_sha256"] = _tree_sha256(frontend)
            _write_manifest(manifest_path, manifest)
            manifest["host_returncode"] = _verify_isolated(
                workspace,
                frontend,
                output,
                manifest,
                manifest_path,
                clean_environment,
                checks=checks,
                routes=routes,
                browser=arguments.browser,
                viewport=arguments.viewport,
                role=arguments.role,
            )
        manifest["status"] = "passed"
        return 0, output
    except (OSError, subprocess.SubprocessError, VerifyError) as error:
        manifest["status"] = "failed"
        manifest["error"] = str(error)
        return 1, output
    except KeyboardInterrupt:
        manifest["status"] = "interrupted"
        manifest["error"] = "interrupted"
        return 130, output
    finally:
        if lock is not None:
            lock.close()
        signal.signal(signal.SIGTERM, previous_sigterm)
        manifest["finished_at"] = datetime.now(UTC).isoformat()
        _write_manifest(manifest_path, manifest)


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    returncode, output = run(arguments)
    print(f"focused UI verification {('passed' if returncode == 0 else 'failed')}: {output}")
    return returncode


if __name__ == "__main__":
    raise SystemExit(main())
