#!/usr/bin/env python3
"""Manage the persistent, checkout-local Solarr development lab."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final, NoReturn, cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
DEV_DIR: Final = REPO_ROOT / "docker" / "dev"
COMPOSE_FILE: Final = DEV_DIR / "compose.yaml"
RUNTIME_DIR: Final = DEV_DIR / "runtime"
MARKER_NAME: Final = ".solarr-dev-lab.json"
MODE_NAME: Final = ".mode"
SOLARR_API_KEY: Final = "lab-key"
PROWLARR_API_KEY: Final = "a" * 32
SAB_API_KEY: Final = "d05a1e2f3c4b5a69788796a5b4c3d2e1"
LAB_ACCOUNT_PASSWORD: Final = "lab-password"
ACCOUNT_ROLES: Final = ("admin", "editor", "viewer")
QBITTORRENT_USER: Final = "admin"
QBITTORRENT_PASSWORD: Final = "solarr-tracer"


def project_name(repo_root: Path = REPO_ROOT) -> str:
    """Return a stable, Compose-safe project name unique to this checkout."""
    identity = str(repo_root.resolve()).encode()
    suffix = hashlib.sha256(identity).hexdigest()[:10]
    return f"solarr-dev-{suffix}"


def lab_environment(runtime: Path = RUNTIME_DIR) -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "COMPOSE_PROJECT_NAME": project_name(),
            "FIXTURE_API_KEY": "fixture-key",
            "FIXTURE_TMDB_TOKEN": "fixture-tmdb-token",
            "FIXTURE_TVDB_API_KEY": "fixture-tvdb-key",
            "LAB_GID": str(os.getgid()),
            "LAB_UID": str(os.getuid()),
            "PROWLARR_API_KEY": PROWLARR_API_KEY,
            "SOLARR_API_KEY": SOLARR_API_KEY,
            "SOLARR_LAB_RUNTIME": str(runtime.resolve()),
        }
    )
    return environment


def compose_command(*arguments: str, development: bool = False) -> list[str]:
    command = [
        "docker",
        "compose",
        "--project-name",
        project_name(),
        "--file",
        str(COMPOSE_FILE),
    ]
    if development:
        command.extend(("--file", str(DEV_DIR / "compose.dev.yaml")))
    return [*command, *arguments]


def run(
    command: Sequence[str],
    *,
    check: bool = True,
    capture_output: bool = False,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=environment or lab_environment(),
        check=check,
        capture_output=capture_output,
        text=True,
    )


def _marker_payload() -> dict[str, str]:
    return {"project": project_name(), "repository": str(REPO_ROOT.resolve())}


def _write_marker() -> None:
    marker = RUNTIME_DIR / MARKER_NAME
    if marker.exists() and marker.is_symlink():
        raise RuntimeError(f"refusing symlinked lab marker: {marker}")
    if marker.exists():
        try:
            payload = json.loads(marker.read_text())
        except (json.JSONDecodeError, OSError) as error:
            raise RuntimeError(f"invalid lab ownership marker: {marker}") from error
        if payload != _marker_payload():
            raise RuntimeError(f"lab ownership marker does not match this checkout: {marker}")
        return
    marker.write_text(json.dumps(_marker_payload(), indent=2) + "\n")


def _seed_from_helper(helper: Path, target: Path, expected: Path) -> None:
    if expected.exists():
        return
    run([sys.executable, str(helper), str(target)])


def _replace_download_root(path: Path) -> None:
    contents = path.read_text()
    updated = contents.replace("/downloads", "/data/downloads")
    if updated == contents:
        raise RuntimeError(f"download path was not found in generated config: {path}")
    path.write_text(updated)


def _seed_configs() -> None:
    qbt_config = RUNTIME_DIR / "qbt-config"
    qbt_file = qbt_config / "qBittorrent" / "qBittorrent.conf"
    _refuse_symlink(qbt_file)
    if not qbt_file.exists():
        _seed_from_helper(REPO_ROOT / "docker" / "qbt_conf.py", qbt_config, qbt_file)
        _replace_download_root(qbt_file)
        qbt_file.write_text(
            qbt_file.read_text()
            .replace(
                "[BitTorrent]\n",
                "[BitTorrent]\nSession\\DHTEnabled=false\nSession\\PeXEnabled=false\n"
                "Session\\LSDEnabled=false\n",
            )
            .replace("[Preferences]\n", "[Preferences]\nConnection\\UPnP=false\n")
        )

    sab_config = RUNTIME_DIR / "sab-config"
    sab_file = sab_config / "sabnzbd.ini"
    _refuse_symlink(sab_file)
    if not sab_file.exists():
        _seed_from_helper(REPO_ROOT / "docker" / "exit" / "sab_conf.py", sab_config, sab_file)
        _replace_download_root(sab_file)

    prowlarr_file = RUNTIME_DIR / "prowlarr" / "config.xml"
    _refuse_symlink(prowlarr_file)
    if not prowlarr_file.exists():
        environment = lab_environment()
        environment["PROWLARR_API_KEY"] = PROWLARR_API_KEY
        run(
            [
                sys.executable,
                str(REPO_ROOT / "docker" / "capture" / "arr_conf.py"),
                str(RUNTIME_DIR),
                "prowlarr",
            ],
            environment=environment,
        )


def _certificate_is_current(certificate: Path) -> bool:
    if not certificate.is_file() or certificate.is_symlink():
        return False
    result = run(
        ["openssl", "x509", "-checkend", str(7 * 24 * 60 * 60), "-noout", "-in", str(certificate)],
        check=False,
        capture_output=True,
    )
    return result.returncode == 0


def _ensure_tls() -> None:
    tls_dir = RUNTIME_DIR / "tls"
    certificate = tls_dir / "fixture.crt"
    key = tls_dir / "fixture.key"
    if _certificate_is_current(certificate) and key.is_file() and not key.is_symlink():
        return
    if certificate.is_symlink() or key.is_symlink():
        raise RuntimeError(f"refusing symlinked TLS material under {tls_dir}")
    for old_file in (certificate, key):
        old_file.unlink(missing_ok=True)
    run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "30",
            "-keyout",
            str(key),
            "-out",
            str(certificate),
            "-subj",
            "/CN=solarr-fixture",
            "-addext",
            "subjectAltName=DNS:fixture,DNS:localhost,IP:127.0.0.1",
        ],
        capture_output=True,
    )
    key.chmod(0o644)
    certificate.chmod(0o644)


def _refuse_symlink(path: Path) -> None:
    try:
        relative = path.relative_to(RUNTIME_DIR)
    except ValueError as error:
        raise RuntimeError(f"lab path is outside the owned runtime: {path}") from error
    current = RUNTIME_DIR
    if current.is_symlink():
        raise RuntimeError(f"refusing symlinked lab path: {current}")
    for component in relative.parts:
        current /= component
        if current.is_symlink():
            raise RuntimeError(f"refusing symlinked lab path: {current}")


def prepare_runtime() -> None:
    directories = (
        "catalogue/torrent",
        "catalogue/usenet",
        "control",
        "data",
        "data/downloads",
        "data/library/movies",
        "data/library/shows",
        "fixture-content",
        "frontend",
        "frontend/corepack",
        "frontend/home",
        "frontend/node-modules",
        "frontend/node-modules-app",
        "frontend/pnpm-store",
        "prowlarr",
        "qbt-config",
        "sab-config",
        "solarr",
        "tls",
    )
    protected_files = (
        "control/delay-seconds",
        "fixture",
        "fixture-content/blade-runner.mkv",
        "fixture-content/embedded.srt",
        "prowlarr/config.xml",
        "qbt-config/qBittorrent/qBittorrent.conf",
        "sab-config/sabnzbd.ini",
        "tls/fixture.crt",
        "tls/fixture.key",
        MODE_NAME,
    )
    if RUNTIME_DIR.exists() and RUNTIME_DIR.is_symlink():
        raise RuntimeError(f"refusing symlinked runtime directory: {RUNTIME_DIR}")
    if RUNTIME_DIR.exists() and any(RUNTIME_DIR.iterdir()):
        _validate_reset_target()
    for relative in (*directories, *protected_files):
        _refuse_symlink(RUNTIME_DIR / relative)
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    _write_marker()
    for relative in directories:
        directory = RUNTIME_DIR / relative
        _refuse_symlink(directory)
        directory.mkdir(parents=True, exist_ok=True)
    delay_file = RUNTIME_DIR / "control" / "delay-seconds"
    _refuse_symlink(delay_file)
    if not delay_file.exists():
        delay_file.write_text("0\n")
    _seed_configs()
    media_file = RUNTIME_DIR / "fixture-content" / "blade-runner.mkv"
    _refuse_symlink(media_file)
    if not media_file.exists():
        generated_dir = RUNTIME_DIR / "fixture"
        if generated_dir.exists() or generated_dir.is_symlink():
            raise RuntimeError(f"refusing unexpected media generation path: {generated_dir}")
        run(
            [
                sys.executable,
                str(REPO_ROOT / "docker" / "compat-verify" / "make_media.py"),
                str(RUNTIME_DIR),
            ]
        )
        for generated in generated_dir.iterdir():
            generated.replace(RUNTIME_DIR / "fixture-content" / generated.name)
        generated_dir.rmdir()
    _ensure_tls()


def _request_ready(url: str, *, api_key: str | None = None) -> bool:
    headers = {"X-Api-Key": api_key} if api_key else {}
    try:
        with urlopen(Request(url, headers=headers), timeout=3) as response:
            return response.status < 500
    except HTTPError as error:
        return error.code < 500
    except (OSError, URLError):
        return False


DEFAULT_PORTS = {
    "fixture": "19080",
    "prowlarr": "19696",
    "qbittorrent": "18080",
    "sabnzbd": "18081",
    "solarr": "18989",
    "vite": "13000",
}


def wait_for_services(timeout: float = 180.0, services: set[str] | None = None) -> None:
    ports = {
        name: int(os.environ.get(f"{name.upper()}_PORT", default))
        for name, default in DEFAULT_PORTS.items()
    }
    checks = {
        "fixture": (
            f"http://127.0.0.1:{ports['fixture']}/torznab/api?t=caps&apikey=fixture-key",
            None,
        ),
        "prowlarr": (f"http://127.0.0.1:{ports['prowlarr']}/api/v1/health", PROWLARR_API_KEY),
        "qbittorrent": (f"http://127.0.0.1:{ports['qbittorrent']}/api/v2/app/version", None),
        "sabnzbd": (
            f"http://127.0.0.1:{ports['sabnzbd']}/api?mode=version&output=json&apikey={SAB_API_KEY}",
            None,
        ),
        "solarr": (f"http://127.0.0.1:{ports['solarr']}/api/v1/health", SOLARR_API_KEY),
        "vite": (f"http://127.0.0.1:{ports['vite']}/", None),
    }
    selected = services or (set(checks) - {"vite"})
    deadline = time.monotonic() + timeout
    pending = set(selected)
    while pending and time.monotonic() < deadline:
        pending = {
            name for name in pending if not _request_ready(checks[name][0], api_key=checks[name][1])
        }
        if pending:
            time.sleep(1)
    if pending:
        names = ", ".join(sorted(pending))
        raise RuntimeError(f"timed out waiting for lab services: {names}")


def _compose_exec(script_name: str) -> None:
    script = DEV_DIR / script_name
    if not script.is_file():
        raise RuntimeError(f"lab script is missing: {script}")
    run(compose_command("exec", "-T", "solarr", "python", f"/lab/{script_name}"))


def print_access(*, development: bool = False) -> None:
    ports = {
        "Prowlarr": os.environ.get("PROWLARR_PORT", "19696"),
        "qBittorrent": os.environ.get("QBITTORRENT_PORT", "18080"),
        "SABnzbd": os.environ.get("SABNZBD_PORT", "18081"),
    }
    print("\nSolarr development lab is ready:")
    for service, port in ports.items():
        print(f"  {service}: http://127.0.0.1:{port}")
    if development:
        print(f"  Solarr dev UI: http://127.0.0.1:{os.environ.get('VITE_PORT', '13000')}")
        print(f"  Solarr API/built UI: http://127.0.0.1:{os.environ.get('SOLARR_PORT', '18989')}")
    else:
        print(f"  Solarr: http://127.0.0.1:{os.environ.get('SOLARR_PORT', '18989')}")
    print(f"  Solarr API key: {SOLARR_API_KEY}")
    print("  Solarr sign-in account: python tools/dev_env.py account --role admin|editor|viewer")
    print(f"  qBittorrent: {QBITTORRENT_USER} / {QBITTORRENT_PASSWORD}")
    print(f"  SABnzbd API key: {SAB_API_KEY}")
    print(f"  Prowlarr API key: {PROWLARR_API_KEY}")


def _lab_users(method: str, path: str, body: object = None) -> object:
    """Call the lab host's user API with its key; answer the decoded JSON."""
    port = os.environ.get("SOLARR_PORT", "18989")
    request = Request(
        f"http://127.0.0.1:{port}/api/v1/users{path}",
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"X-Api-Key": SOLARR_API_KEY, "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            payload = response.read()
    except HTTPError as error:
        raise RuntimeError(f"{method} /api/v1/users{path} failed (HTTP {error.code})") from None
    except (OSError, URLError) as error:
        raise RuntimeError(f"the lab host is not reachable: {error}") from None
    return json.loads(payload) if payload else None


def command_account(role: str, username: str | None) -> None:
    """Create (or reset to the lab password and role) a sign-in account; print it."""
    name = username or f"lab-{role}"
    listed = _lab_users("GET", "")
    accounts = cast(list[dict[str, Any]], listed if isinstance(listed, list) else [])
    existing = [
        entry for entry in accounts if str(entry.get("username", "")).casefold() == name.casefold()
    ]
    if existing:
        _lab_users("PUT", f"/{existing[0]['id']}", {"password": LAB_ACCOUNT_PASSWORD, "role": role})
    else:
        _lab_users("POST", "", {"username": name, "password": LAB_ACCOUNT_PASSWORD, "role": role})
    print(f"Solarr {role} account: {name} / {LAB_ACCOUNT_PASSWORD}")


def ensure_first_admin() -> None:
    """Create the lab administrator on a host without accounts; print its sign-in."""
    listed = _lab_users("GET", "")
    if isinstance(listed, list) and listed:
        return
    command_account("admin", None)


def command_up(*, development: bool = False, bootstrap: bool = True) -> None:
    prepare_runtime()
    run(compose_command("up", "-d", "--build", "--remove-orphans", development=development))
    expected = {"fixture", "prowlarr", "qbittorrent", "sabnzbd", "solarr"}
    if development:
        expected.add("vite")
    set_development_mode(development)
    wait_for_services(services=expected)
    if bootstrap:
        _compose_exec("bootstrap.py")
        ensure_first_admin()
    print_access(development=development)


def command_down() -> None:
    run(compose_command("down", "--remove-orphans"))


def command_status() -> None:
    run(compose_command("ps", development=development_mode_active()))


def command_logs(service: str | None, follow: bool, tail: int) -> None:
    arguments = ["logs", "--tail", str(tail)]
    if follow:
        arguments.append("--follow")
    if service:
        arguments.append(service)
    run(compose_command(*arguments, development=development_mode_active()))


def _validate_reset_target(runtime: Path | None = None) -> None:
    runtime = runtime or RUNTIME_DIR
    if runtime.is_symlink():
        raise RuntimeError(f"refusing to reset symlinked runtime directory: {runtime}")
    if runtime.resolve().parent != DEV_DIR.resolve():
        raise RuntimeError(f"runtime directory is outside docker/dev: {runtime}")
    marker = runtime / MARKER_NAME
    if not marker.is_file() or marker.is_symlink():
        raise RuntimeError(f"refusing reset without a regular ownership marker: {marker}")
    try:
        payload = json.loads(marker.read_text())
    except (json.JSONDecodeError, OSError) as error:
        raise RuntimeError(f"invalid lab ownership marker: {marker}") from error
    if payload != _marker_payload():
        raise RuntimeError(f"lab ownership marker does not match this checkout: {marker}")


def command_reset() -> None:
    exists = RUNTIME_DIR.exists() or RUNTIME_DIR.is_symlink()
    if exists:
        _validate_reset_target()
    command_down()
    if not exists:
        print("Lab state is already absent.")
        return
    _make_runtime_removable(RUNTIME_DIR)
    shutil.rmtree(RUNTIME_DIR)
    print(f"Removed lab-owned state: {RUNTIME_DIR}")


def _make_runtime_removable(runtime: Path) -> None:
    for directory, child_directories, _files in os.walk(runtime, topdown=True, followlinks=False):
        current = Path(directory)
        if not current.is_symlink():
            mode = stat.S_IMODE(current.stat().st_mode)
            current.chmod(mode | stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
        child_directories[:] = [
            name for name in child_directories if not (current / name).is_symlink()
        ]


def command_verify(*, upgrade: bool = False) -> None:
    wait_for_services()
    if upgrade:
        _compose_exec_with_arguments("verify.py", "--upgrade")
    else:
        _compose_exec("verify.py")


def command_rebuild() -> None:
    prepare_runtime()
    development = development_mode_active()
    run(compose_command("build", "solarr", development=development))
    services = ("solarr", "frontend") if development else ("solarr",)
    run(compose_command("up", "-d", "--no-deps", *services, development=development))
    expected = {"solarr", "vite"} if development else {"solarr"}
    wait_for_services(services=expected)
    print_access(development=development)


def command_restart() -> None:
    development = development_mode_active()
    run(compose_command("restart", "solarr", development=development))
    if development:
        run(compose_command("restart", "frontend", development=True))
    expected = {"solarr", "vite"} if development else {"solarr"}
    wait_for_services(services=expected)


def development_mode_active() -> bool:
    mode = RUNTIME_DIR / MODE_NAME
    return mode.is_file() and not mode.is_symlink() and mode.read_text().strip() == "dev"


def set_development_mode(development: bool) -> None:
    mode = RUNTIME_DIR / MODE_NAME
    _refuse_symlink(mode)
    mode.write_text("dev\n" if development else "image\n")


def command_scenario(action: str, target: str | None) -> None:
    fault_actions = {"missing-file", "read-only", "bad-login", "restore"}
    if action in fault_actions:
        prepare_runtime()
        _compose_exec_with_arguments("faults.py", action)
        return
    if action in {"slow", "normal"}:
        prepare_runtime()
        seconds = "10" if action == "slow" else "0"
        (RUNTIME_DIR / "control" / "delay-seconds").write_text(f"{seconds}\n")
        print(f"Fixture payload delay set to {seconds} seconds.")
        return
    if target is None:
        raise RuntimeError(f"scenario {action} requires a target")
    services_by_target = {
        "client": ("qbittorrent", "sabnzbd"),
        "indexer": ("prowlarr",),
        "torrent": ("qbittorrent",),
        "usenet": ("sabnzbd",),
    }
    services = services_by_target[target]
    compose_action = "stop" if action == "stop" else "start"
    run(compose_command(compose_action, *services))
    if action == "start":
        wait_for_services(services=set(services))


def _compose_exec_with_arguments(script_name: str, *arguments: str) -> None:
    script = DEV_DIR / script_name
    if not script.is_file():
        raise RuntimeError(f"lab script is missing: {script}")
    run(compose_command("exec", "-T", "solarr", "python", f"/lab/{script_name}", *arguments))


def parser() -> argparse.ArgumentParser:
    argument_parser = argparse.ArgumentParser(description=__doc__)
    subparsers = argument_parser.add_subparsers(dest="command", required=True)
    up_parser = subparsers.add_parser("up", help="build, start, and bootstrap the persistent lab")
    up_parser.add_argument(
        "--dev", action="store_true", help="mount Python sources and start Vite on port 13000"
    )
    up_parser.add_argument(
        "--empty", action="store_true", help="start without creating lab configuration records"
    )
    subparsers.add_parser("down", help="stop the lab while preserving its state")
    subparsers.add_parser("status", help="show lab container status")
    subparsers.add_parser("reset", help="stop the lab and remove only its owned state")
    verify_parser = subparsers.add_parser("verify", help="run the end-to-end lab verification")
    verify_parser.add_argument(
        "--upgrade", action="store_true", help="also prove a lower-quality file is upgraded"
    )
    account_parser = subparsers.add_parser(
        "account", help="create or reset a lab sign-in account and print its credentials"
    )
    account_parser.add_argument("--role", choices=ACCOUNT_ROLES, default="admin")
    account_parser.add_argument("--username", help="default: lab-<role>")
    subparsers.add_parser("rebuild", help="rebuild and restart Solarr without resetting state")
    subparsers.add_parser("restart", help="restart the source-mounted Solarr backend")
    logs_parser = subparsers.add_parser("logs", help="show service logs")
    logs_parser.add_argument("service", nargs="?")
    logs_parser.add_argument("--follow", action="store_true")
    logs_parser.add_argument("--tail", type=int, default=100)
    scenario_parser = subparsers.add_parser("scenario", help="control a bounded failure scenario")
    scenario_parser.add_argument(
        "action",
        choices=(
            "stop",
            "start",
            "slow",
            "normal",
            "missing-file",
            "read-only",
            "bad-login",
            "restore",
        ),
    )
    scenario_parser.add_argument(
        "target", nargs="?", choices=("client", "indexer", "torrent", "usenet")
    )
    return argument_parser


def _fail(message: str) -> NoReturn:
    print(f"dev-env: {message}", file=sys.stderr)
    raise SystemExit(1)


def main(arguments: Sequence[str] | None = None) -> int:
    options = parser().parse_args(arguments)
    try:
        if options.command == "up":
            command_up(development=options.dev, bootstrap=not options.empty)
        elif options.command == "down":
            command_down()
        elif options.command == "status":
            command_status()
        elif options.command == "logs":
            command_logs(options.service, options.follow, options.tail)
        elif options.command == "reset":
            command_reset()
        elif options.command == "verify":
            command_verify(upgrade=options.upgrade)
        elif options.command == "account":
            command_account(options.role, options.username)
        elif options.command == "rebuild":
            command_rebuild()
        elif options.command == "restart":
            command_restart()
        elif options.command == "scenario":
            command_scenario(options.action, options.target)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        _fail(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
