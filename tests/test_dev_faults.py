"""Fault injection retains an undo path and cannot overwrite replacement media."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from docker.dev import faults


def prepare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    library = tmp_path / "library"
    library.mkdir()
    monkeypatch.setattr(faults, "LIBRARY", library)
    monkeypatch.setattr(faults, "STATE", tmp_path / "fault.json")
    return library


def test_read_only_restores_original_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = prepare(tmp_path, monkeypatch)
    child = library / "movie"
    child.mkdir(mode=0o750)
    original = {path: path.stat().st_mode for path in (library, child)}
    faults.inject("read-only")
    assert all(path.stat().st_mode & 0o222 == 0 for path in original)
    with pytest.raises(ValueError, match="already active"):
        faults.inject("read-only")
    faults.restore()
    assert {path: path.stat().st_mode for path in original} == original
    assert not faults.STATE.exists()


def test_missing_restore_refuses_to_overwrite_new_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = prepare(tmp_path, monkeypatch)
    path = library / "movie.mkv"
    hidden = library / "movie.mkv.lab-missing"
    hidden.write_bytes(b"original")
    faults.save({"kind": "missing-file", "path": str(path), "hidden": str(hidden)})
    path.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="replacement exists"):
        faults.restore()
    assert hidden.read_bytes() == b"original"
    assert path.read_bytes() == b"replacement"
    assert json.loads(faults.STATE.read_text())["kind"] == "missing-file"
    path.unlink()
    faults.restore()
    assert path.read_bytes() == b"original"


def test_symlink_cannot_change_external_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = prepare(tmp_path, monkeypatch)
    outside = tmp_path / "external"
    outside.mkdir(mode=0o750)
    (library / "linked").symlink_to(outside, target_is_directory=True)
    before = outside.stat().st_mode
    with pytest.raises(ValueError, match="outside"):
        faults.inject("read-only")
    assert outside.stat().st_mode == before
    assert not faults.STATE.exists()


def test_bad_login_retains_password_and_restores_original_username(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(tmp_path, monkeypatch)
    client: dict[str, Any] = {
        "key": "lab-qbt",
        "name": "My renamed client",
        "plugin_id": "org.solarr.qbittorrent",
        "enabled": True,
        "configuration": {"url": "http://qbittorrent:8080", "username": "custom", "password": ""},
    }
    writes: list[dict[str, Any]] = []

    def api(method: str, path: str, body: Any = None) -> Any:
        assert path == "/download-clients/lab-qbt"
        if method == "PUT":
            writes.append(deepcopy(body))
            client.update(body)
        return deepcopy(client)

    monkeypatch.setattr(faults, "api", api)
    faults.inject("bad-login")
    assert client["configuration"]["username"] == "invalid-lab-user"
    faults.restore()
    assert client["configuration"]["username"] == "custom"
    assert client["name"] == "My renamed client"
    assert all("password" not in write["configuration"] for write in writes)
    assert all(write["retain_secret_fields"] == ["password"] for write in writes)

    faults.inject("bad-login")
    client["configuration"]["url"] = "https://another-client.example"
    before_writes = len(writes)
    with pytest.raises(ValueError, match="outside the lab"):
        faults.restore()
    assert len(writes) == before_writes
    assert faults.STATE.exists()
