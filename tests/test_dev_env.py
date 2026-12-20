"""Contracts for the persistent local development lab lifecycle."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from tools import dev_env


def _point_at_runtime(monkeypatch: pytest.MonkeyPatch, runtime: Path) -> None:
    monkeypatch.setattr(dev_env, "RUNTIME_DIR", runtime)
    monkeypatch.setattr(dev_env, "DEV_DIR", runtime.parent)


def test_project_name_is_stable_and_unique_per_checkout(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"

    assert dev_env.project_name(first) == dev_env.project_name(first)
    assert dev_env.project_name(first) != dev_env.project_name(second)
    assert dev_env.project_name(first).startswith("solarr-dev-")


def test_initial_client_config_disables_public_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _point_at_runtime(monkeypatch, tmp_path / "runtime")
    dev_env._seed_configs()
    config = (dev_env.RUNTIME_DIR / "qbt-config/qBittorrent/qBittorrent.conf").read_text()
    assert "Session\\DefaultSavePath=/data/downloads" in config
    for key in ("DHTEnabled", "PeXEnabled", "LSDEnabled"):
        assert f"Session\\{key}=false" in config
    assert "Connection\\UPnP=false" in config


def test_prepare_runtime_is_idempotent_and_preserves_manual_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    qbt = runtime / "qbt-config" / "qBittorrent" / "qBittorrent.conf"
    sab = runtime / "sab-config" / "sabnzbd.ini"
    prowlarr = runtime / "prowlarr" / "config.xml"
    media = runtime / "fixture-content" / "blade-runner.mkv"
    for path, contents in (
        (qbt, "manual qbt"),
        (sab, "manual sab"),
        (prowlarr, "manual prowlarr"),
        (media, "media"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
    (runtime / dev_env.MARKER_NAME).write_text(json.dumps(dev_env._marker_payload()))
    monkeypatch.setattr(dev_env, "_ensure_tls", lambda: None)

    dev_env.prepare_runtime()
    (runtime / "control" / "delay-seconds").write_text("7\n")
    dev_env.prepare_runtime()

    assert qbt.read_text() == "manual qbt"
    assert sab.read_text() == "manual sab"
    assert prowlarr.read_text() == "manual prowlarr"
    assert media.read_text() == "media"
    assert (runtime / "control" / "delay-seconds").read_text() == "7\n"
    assert json.loads((runtime / dev_env.MARKER_NAME).read_text()) == dev_env._marker_payload()
    assert (runtime / "data" / "library" / "movies").is_dir()
    assert (runtime / "data" / "library" / "shows").is_dir()


def test_prepare_refuses_to_claim_an_unmarked_nonempty_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    runtime.mkdir()
    existing = runtime / "someone-elses-file"
    existing.write_text("keep")

    with pytest.raises(RuntimeError, match="without a regular ownership marker"):
        dev_env.prepare_runtime()

    assert existing.read_text() == "keep"


def test_prepare_refuses_symlinked_bind_root_before_creating_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    runtime.mkdir()
    (runtime / dev_env.MARKER_NAME).write_text(json.dumps(dev_env._marker_payload()))
    outside = tmp_path / "outside"
    outside.mkdir()
    (runtime / "data").symlink_to(outside, target_is_directory=True)

    with pytest.raises(RuntimeError, match="symlinked lab path"):
        dev_env.prepare_runtime()

    assert not (runtime / "catalogue").exists()
    assert outside.is_dir()


def test_prepare_refuses_symlinked_media_generation_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    runtime.mkdir()
    (runtime / dev_env.MARKER_NAME).write_text(json.dumps(dev_env._marker_payload()))
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "keep"
    sentinel.write_text("safe")
    (runtime / "fixture").symlink_to(outside, target_is_directory=True)

    with pytest.raises(RuntimeError, match="symlinked lab path"):
        dev_env.prepare_runtime()

    assert sentinel.read_text() == "safe"


def test_prepare_refuses_symlinked_intermediate_config_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    qbt = runtime / "qbt-config"
    qbt.mkdir(parents=True)
    (runtime / dev_env.MARKER_NAME).write_text(json.dumps(dev_env._marker_payload()))
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "keep"
    sentinel.write_text("safe")
    (qbt / "qBittorrent").symlink_to(outside, target_is_directory=True)

    with pytest.raises(RuntimeError, match="symlinked lab path"):
        dev_env.prepare_runtime()

    assert sentinel.read_text() == "safe"


def test_reset_removes_only_a_marked_checkout_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    runtime.mkdir()
    (runtime / dev_env.MARKER_NAME).write_text(json.dumps(dev_env._marker_payload()))
    (runtime / "state").write_text("owned")
    down_calls: list[bool] = []
    monkeypatch.setattr(dev_env, "command_down", lambda: down_calls.append(True))

    dev_env.command_reset()

    assert down_calls == [True]
    assert not runtime.exists()
    assert tmp_path.exists()


def test_reset_refuses_runtime_without_matching_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    runtime.mkdir()
    marker = runtime / dev_env.MARKER_NAME
    marker.write_text(json.dumps({"project": "someone-else", "repository": "/other"}))
    monkeypatch.setattr(dev_env, "command_down", lambda: None)

    with pytest.raises(RuntimeError, match="does not match"):
        dev_env.command_reset()

    assert runtime.is_dir()
    assert marker.is_file()


def test_reset_refuses_symlinked_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "unrelated"
    target.mkdir()
    (target / "keep").write_text("safe")
    runtime = tmp_path / "runtime"
    runtime.symlink_to(target, target_is_directory=True)
    _point_at_runtime(monkeypatch, runtime)
    monkeypatch.setattr(dev_env, "command_down", lambda: None)

    with pytest.raises(RuntimeError, match="symlinked"):
        dev_env.command_reset()

    assert (target / "keep").read_text() == "safe"


def test_reset_removes_nested_package_symlink_without_following_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    runtime.mkdir()
    (runtime / dev_env.MARKER_NAME).write_text(json.dumps(dev_env._marker_payload()))
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("safe")
    modules = runtime / "frontend" / "node-modules"
    modules.mkdir(parents=True)
    (modules / "package").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(dev_env, "command_down", lambda: None)

    dev_env.command_reset()

    assert not runtime.exists()
    assert (outside / "keep").read_text() == "safe"


def test_reset_repairs_owned_read_only_directories_without_following_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    nested = runtime / "data" / "library" / "movies"
    nested.mkdir(parents=True)
    (runtime / dev_env.MARKER_NAME).write_text(json.dumps(dev_env._marker_payload()))
    (nested / "movie.mkv").write_text("owned")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("safe")
    (nested / "external").symlink_to(outside, target_is_directory=True)
    nested.chmod(0o500)
    nested.parent.chmod(0o500)
    monkeypatch.setattr(dev_env, "command_down", lambda: None)

    dev_env.command_reset()

    assert not runtime.exists()
    assert (outside / "keep").read_text() == "safe"


def test_up_prepares_starts_waits_and_bootstraps(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []

    def record_command(command: list[str]) -> None:
        calls.append(command)

    def record_script(script: str) -> None:
        calls.append(script)

    def record_ready(*, services: set[str] | None = None) -> None:
        calls.append(("ready", services))

    def record_mode(development: bool) -> None:
        calls.append(("mode", development))

    monkeypatch.setattr(dev_env, "prepare_runtime", lambda: calls.append("prepare"))
    monkeypatch.setattr(dev_env, "run", record_command)
    monkeypatch.setattr(dev_env, "wait_for_services", record_ready)
    monkeypatch.setattr(dev_env, "_compose_exec", record_script)
    monkeypatch.setattr(dev_env, "ensure_first_admin", lambda: calls.append("admin"))
    monkeypatch.setattr(dev_env, "set_development_mode", record_mode)
    monkeypatch.setattr(
        dev_env, "print_access", lambda *, development=False: calls.append(("access", development))
    )

    dev_env.command_up()

    assert calls[0] == "prepare"
    assert calls[2:] == [
        ("mode", False),
        ("ready", {"fixture", "prowlarr", "qbittorrent", "sabnzbd", "solarr"}),
        "bootstrap.py",
        "admin",
        ("access", False),
    ]
    command = calls[1]
    assert isinstance(command, list)
    assert command[-4:] == ["up", "-d", "--build", "--remove-orphans"]


def test_empty_up_skips_bootstrap(monkeypatch: pytest.MonkeyPatch) -> None:
    scripts: list[str] = []

    def discard_command(_command: list[str]) -> None:
        pass

    def discard_ready(*, services: set[str] | None = None) -> None:
        del services

    def discard_mode(_development: bool) -> None:
        pass

    monkeypatch.setattr(dev_env, "prepare_runtime", lambda: None)
    monkeypatch.setattr(dev_env, "run", discard_command)
    monkeypatch.setattr(dev_env, "wait_for_services", discard_ready)
    monkeypatch.setattr(dev_env, "set_development_mode", discard_mode)
    monkeypatch.setattr(dev_env, "_compose_exec", scripts.append)
    monkeypatch.setattr(dev_env, "ensure_first_admin", lambda: scripts.append("admin"))
    monkeypatch.setattr(dev_env, "print_access", lambda *, development=False: None)

    dev_env.command_up(bootstrap=False)

    assert scripts == []


def test_rebuild_preserves_configuration_without_bootstrap(monkeypatch: pytest.MonkeyPatch) -> None:
    scripts: list[str] = []

    def discard_command(_command: list[str]) -> None:
        pass

    def discard_ready(*, services: set[str] | None = None) -> None:
        del services

    monkeypatch.setattr(dev_env, "prepare_runtime", lambda: None)
    monkeypatch.setattr(dev_env, "development_mode_active", lambda: False)
    monkeypatch.setattr(dev_env, "run", discard_command)
    monkeypatch.setattr(dev_env, "wait_for_services", discard_ready)
    monkeypatch.setattr(dev_env, "_compose_exec", scripts.append)
    monkeypatch.setattr(dev_env, "print_access", lambda *, development=False: None)

    dev_env.command_rebuild()

    assert scripts == []


def test_dev_restart_rejoins_frontend_to_solarr_network(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    readiness: list[set[str] | None] = []

    def record_command(command: list[str]) -> None:
        commands.append(command)

    def record_ready(*, services: set[str] | None = None) -> None:
        readiness.append(services)

    monkeypatch.setattr(dev_env, "development_mode_active", lambda: True)
    monkeypatch.setattr(dev_env, "run", record_command)
    monkeypatch.setattr(dev_env, "wait_for_services", record_ready)

    dev_env.command_restart()

    assert commands[0][-2:] == ["restart", "solarr"]
    assert commands[1][-2:] == ["restart", "frontend"]
    assert readiness == [{"solarr", "vite"}]


def test_down_preserves_bind_mounted_state(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def record_command(command: list[str]) -> None:
        commands.append(command)

    monkeypatch.setattr(dev_env, "run", record_command)

    dev_env.command_down()

    assert commands[0][-2:] == ["down", "--remove-orphans"]
    assert "--volumes" not in commands[0]
    assert "-v" not in commands[0]


def test_status_and_logs_keep_development_override(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def record_command(command: list[str]) -> None:
        commands.append(command)

    monkeypatch.setattr(dev_env, "run", record_command)
    monkeypatch.setattr(dev_env, "development_mode_active", lambda: True)

    dev_env.command_status()
    dev_env.command_logs("frontend", False, 5)

    override = str(dev_env.DEV_DIR / "compose.dev.yaml")
    assert all(override in command for command in commands)
    assert commands[1][-4:] == ["logs", "--tail", "5", "frontend"]


def test_startup_failure_is_reported_as_a_failed_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_startup(*, development: bool = False, bootstrap: bool = True) -> None:
        del development, bootstrap
        raise RuntimeError("fixture never became ready")

    monkeypatch.setattr(dev_env, "command_up", fail_startup)

    with pytest.raises(SystemExit, match="1"):
        dev_env.main(["up"])

    assert "fixture never became ready" in capsys.readouterr().err


def test_slow_and_normal_scenarios_persist_transfer_delay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    _point_at_runtime(monkeypatch, runtime)
    control = runtime / "control"
    control.mkdir(parents=True)
    monkeypatch.setattr(dev_env, "prepare_runtime", lambda: None)

    dev_env.command_scenario("slow", None)
    assert (control / "delay-seconds").read_text() == "10\n"
    dev_env.command_scenario("normal", None)
    assert (control / "delay-seconds").read_text() == "0\n"


def test_compose_uses_pinned_images_shared_data_and_loopback_ports() -> None:
    compose = yaml.safe_load((dev_env.REPO_ROOT / "docker" / "dev" / "compose.yaml").read_text())
    services: dict[str, dict[str, Any]] = compose["services"]

    images = [service["image"] for service in services.values() if "image" in service]
    assert images and all("@sha256:" in image for image in images)
    published = [port for service in services.values() for port in service.get("ports", ())]
    assert published and all(port.startswith("127.0.0.1:") for port in published)
    # The health wait polls what compose publishes; Vite's port is in the override.
    for name, default in dev_env.DEFAULT_PORTS.items():
        if name != "vite":
            assert any(f"{name.upper()}_PORT:-{default}}}" in port for port in published), name
    # Hardlinks need the app and both download clients on one filesystem.
    assert all(
        any(volume.endswith("/data:/data") for volume in services[name]["volumes"])
        for name in ("solarr", "qbittorrent", "sabnzbd")
    )


def test_development_override_mounts_sources_and_shares_solarr_network() -> None:
    compose = (dev_env.REPO_ROOT / "docker" / "dev" / "compose.dev.yaml").read_text()

    assert "../..:/workspace:ro" in compose
    assert "PYTHONPATH:" in compose
    assert "network_mode: service:solarr" in compose
    assert f"${{VITE_PORT:-{dev_env.DEFAULT_PORTS['vite']}}}:3000" in compose
    assert "/frontend/pnpm-store:/workspace/.pnpm-store" in compose
    assert ":latest" not in compose


def test_verify_upgrade_is_forwarded_to_container_script(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []

    def record_exec(script: str, *arguments: str) -> None:
        calls.append((script, *arguments))

    monkeypatch.setattr(dev_env, "wait_for_services", lambda: None)
    monkeypatch.setattr(dev_env, "_compose_exec_with_arguments", record_exec)

    dev_env.command_verify(upgrade=True)

    assert calls == [("verify.py", "--upgrade")]


def test_account_creates_then_resets_a_lab_sign_in(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[str, str, object]] = []
    listing: list[object] = []

    def record(method: str, path: str, body: object = None) -> object:
        calls.append((method, path, body))
        return listing if method == "GET" else None

    monkeypatch.setattr(dev_env, "_lab_users", record)

    dev_env.command_account("viewer", None)
    listing.append({"id": 7, "username": "Lab-Viewer"})
    dev_env.command_account("editor", "lab-viewer")

    credentials = dev_env.LAB_ACCOUNT_PASSWORD
    assert calls == [
        ("GET", "", None),
        ("POST", "", {"username": "lab-viewer", "password": credentials, "role": "viewer"}),
        ("GET", "", None),
        ("PUT", "/7", {"password": credentials, "role": "editor"}),
    ]
    assert f"lab-viewer / {credentials}" in capsys.readouterr().out


def test_up_creates_the_first_admin_only_on_a_host_without_accounts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[str, str, object]] = []
    listing: list[object] = []

    def record(method: str, path: str, body: object = None) -> object:
        calls.append((method, path, body))
        return listing if method == "GET" else None

    monkeypatch.setattr(dev_env, "_lab_users", record)

    dev_env.ensure_first_admin()
    listing.append({"id": 1, "username": "someone"})
    dev_env.ensure_first_admin()

    credentials = dev_env.LAB_ACCOUNT_PASSWORD
    assert [call for call in calls if call[0] != "GET"] == [
        ("POST", "", {"username": "lab-admin", "password": credentials, "role": "admin"}),
    ]
    assert capsys.readouterr().out == f"Solarr admin account: lab-admin / {credentials}\n"
