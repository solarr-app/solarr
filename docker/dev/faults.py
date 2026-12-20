"""Reversible failures for the private development lab, one at a time."""

from __future__ import annotations

import argparse
import json
import os
import stat
from pathlib import Path
from typing import Any, cast
from urllib.request import Request, urlopen

LIBRARY = Path("/data/library")
STATE = Path("/config/lab-fault.json")


def api(method: str, path: str, body: object | None = None) -> Any:
    request = Request(
        "http://127.0.0.1:8989/api/v1" + path,
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={
            "Content-Type": "application/json",
            "X-Api-Key": os.environ.get("SOLARR_API_KEY", "lab-key"),
        },
    )
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def library_path(value: str) -> Path:
    path = Path(value)
    if path.is_symlink() or not path.resolve().is_relative_to(LIBRARY.resolve()):
        raise ValueError(f"Refusing path outside the lab library: {path}")
    return path


def save(record: dict[str, object]) -> None:
    # Save recovery information before changing anything.
    with STATE.open("x") as handle:
        json.dump(record, handle)


def set_username(username: str) -> None:
    current = cast(dict[str, Any], api("GET", "/download-clients/lab-qbt"))
    if current["plugin_id"] != "org.solarr.qbittorrent":
        raise ValueError("The qbt entry is no longer the lab qBittorrent client")
    configuration = cast(dict[str, str], current["configuration"])
    if configuration.get("url") != "http://qbittorrent:8080":
        raise ValueError("Refusing to alter a client connected outside the lab")
    configuration.pop("password", None)
    configuration["username"] = username
    body = {key: current[key] for key in ("key", "name", "plugin_id", "enabled")}
    body.update(configuration=configuration, retain_secret_fields=["password"])
    api("PUT", "/download-clients/lab-qbt", body)


def restore() -> None:
    if not STATE.exists():
        print("No file or login fault to restore.")
        return
    record = cast(dict[str, Any], json.loads(STATE.read_text()))
    kind = record["kind"]
    if kind == "bad-login":
        set_username(str(record["username"]))
    elif kind == "missing-file":
        path = library_path(str(record["path"]))
        hidden = library_path(str(record["hidden"]))
        if hidden.exists():
            if path.exists():
                raise ValueError(f"A replacement exists at {path}; recovery copy kept at {hidden}")
            hidden.rename(path)
        elif not path.exists():
            raise ValueError("Neither original nor recovery file exists; retaining recovery record")
    elif kind == "read-only":
        for entry in cast(list[dict[str, Any]], record["directories"]):
            library_path(str(entry["path"])).chmod(int(entry["mode"]))
    else:
        raise ValueError(f"Unknown recovery record: {kind}")
    STATE.unlink()
    print(f"Restored {kind}.")


def inject(kind: str) -> None:
    if STATE.exists():
        raise ValueError("A fault is already active; run scenario restore first")
    if kind == "bad-login":
        current = cast(dict[str, Any], api("GET", "/download-clients/lab-qbt"))
        configuration = cast(dict[str, str], current["configuration"])
        if configuration.get("url") != "http://qbittorrent:8080":
            raise ValueError("Refusing to alter a client connected outside the lab")
        save({"kind": kind, "username": configuration.get("username", "admin")})
        set_username("invalid-lab-user")
    elif kind == "missing-file":
        files = cast(list[dict[str, Any]], api("GET", "/item-files"))
        paths = [library_path(str(entry["path"])) for entry in files]
        path = next((candidate for candidate in paths if candidate.is_file()), None)
        if path is None:
            raise ValueError("No imported file exists; grab a release or run verify first")
        hidden = path.with_name(path.name + ".lab-missing")
        if hidden.exists():
            raise ValueError(f"Recovery destination already exists: {hidden}")
        save({"kind": kind, "path": str(path), "hidden": str(hidden)})
        path.rename(hidden)
    elif kind == "read-only":
        directories = [LIBRARY, *(path for path in LIBRARY.rglob("*") if path.is_dir())]
        entries = [
            {"path": str(library_path(str(path))), "mode": stat.S_IMODE(path.stat().st_mode)}
            for path in directories
        ]
        save({"kind": kind, "directories": entries})
        for path in directories:
            path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)
    else:
        raise ValueError(f"Unknown fault: {kind}")
    print(f"Enabled {kind}; undo with: python tools/dev_env.py scenario restore")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["missing-file", "read-only", "bad-login", "restore"])
    arguments = parser.parse_args()
    if arguments.scenario == "restore":
        restore()
    else:
        inject(str(arguments.scenario))


if __name__ == "__main__":
    main()
