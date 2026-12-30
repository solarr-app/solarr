"""The managed-plugin list (`plugins.json`), its lock and install folder names.

The list is the only record of what is installed. It is replaced atomically and
carries a format version, so a reader never sees a half-written file.
"""

import fcntl
import hashlib
import json
import os
import tempfile
import time
from collections.abc import Generator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import asdict, dataclass, fields
from pathlib import Path, PurePosixPath

LIST_NAME = "plugins.json"
LOCK_NAME = ".lock"
FORMAT = 1
_LOCK_POLL_SECONDS = 0.05


@dataclass(frozen=True, slots=True)
class Install:
    source: str  # location plus any "#subdirectory=PATH" fragment, without the ref
    ref: str | None
    version: str
    identity: str  # git commit, or "sha256:<hex>" for a local folder
    folder: str  # relative to the root
    python: str  # "cp312"
    platform: str  # sysconfig.get_platform()
    compiled: bool
    lock: str  # requirements text with hashes


@dataclass(frozen=True, slots=True)
class ManagedPlugin:
    name: str  # normalized distribution name
    current: Install
    previous: Install | None = None


class PluginListError(ValueError):
    """The list cannot be read, written or locked."""


def plugins_root(environment: Mapping[str, str]) -> Path | None:
    """The plugin folder from `SOLARR_PLUGINS_DIR`, or None when managed plugins are off.

    Raises ValueError for a relative path: the server and a command started in
    different folders would each use a folder of their own.
    """
    value = environment.get("SOLARR_PLUGINS_DIR", "").strip()
    if not value:
        return None
    root = Path(value)
    if not root.is_absolute():
        raise ValueError(f"SOLARR_PLUGINS_DIR must be an absolute path, not {value!r}")
    return root


def folder_name(version: str, identity: str, python: str, platform: str, lock: str) -> str:
    """`<version>-<16 hex digits>`, a digest over everything that shapes the install."""
    digest = hashlib.sha256()
    for part in (version, identity, python, platform, lock):
        data = part.encode()
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return f"{version}-{digest.hexdigest()[:16]}"


def site(root: Path, install: Install) -> Path:
    """The folder that goes on the plugin's import path."""
    return root / install.folder / "site"


def _check_folder(folder: str, path: Path) -> None:
    pure = PurePosixPath(folder)
    canonical = bool(pure.parts) and str(pure) == folder and not pure.is_absolute()
    if not canonical or ".." in pure.parts or "." in pure.parts or "\\" in folder or "\0" in folder:
        raise PluginListError(
            f"{path}: install folder {folder!r} is not a relative path inside the root"
        )


def _install_from(raw: object, path: Path) -> Install:
    names = {field.name for field in fields(Install)}
    if not isinstance(raw, dict) or set(raw) != names:
        raise PluginListError(f"{path}: an install record is malformed")
    for key in names - {"ref", "compiled"}:
        if not isinstance(raw[key], str):
            raise PluginListError(f"{path}: install field {key!r} must be text")
    if raw["ref"] is not None and not isinstance(raw["ref"], str):
        raise PluginListError(f"{path}: install field 'ref' must be text or null")
    if not isinstance(raw["compiled"], bool):
        raise PluginListError(f"{path}: install field 'compiled' must be true or false")
    _check_folder(raw["folder"], path)
    return Install(**raw)


def read_install(folder: Path) -> Install:
    """The record a published install keeps in its folder (`install.json`)."""
    path = folder / "install.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise PluginListError(f"{path}: cannot be read: {error}") from error
    return _install_from(raw, path)


def read_list(root: Path) -> dict[str, ManagedPlugin]:
    """The recorded plugins by name; empty when there is no list yet."""
    path = root / LIST_NAME
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError as error:
        raise PluginListError(f"{path}: is not valid UTF-8: {error}") from error
    except OSError as error:
        raise PluginListError(f"{path}: cannot be read: {error}") from error
    try:
        document = json.loads(text)
    except ValueError as error:
        raise PluginListError(f"{path}: is not valid JSON: {error}") from error
    except RecursionError as error:
        raise PluginListError(f"{path}: is nested too deeply") from error
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise PluginListError(f"{path}: unsupported format; expected format {FORMAT}")
    entries = document.get("plugins")
    if not isinstance(entries, dict):
        raise PluginListError(f"{path}: 'plugins' must be an object")
    plugins: dict[str, ManagedPlugin] = {}
    for name, entry in entries.items():
        if (
            not isinstance(entry, dict)
            or set(entry) - {"current", "previous"}
            or "current" not in entry
        ):
            raise PluginListError(f"{path}: record for {name!r} is malformed")
        previous = entry.get("previous")
        plugins[name] = ManagedPlugin(
            name=name,
            current=_install_from(entry["current"], path),
            previous=None if previous is None else _install_from(previous, path),
        )
    return plugins


def write_list(root: Path, plugins: Mapping[str, ManagedPlugin]) -> None:
    """Replace the list atomically (mode 0600), then sync the folder."""
    path = root / LIST_NAME
    for plugin in plugins.values():
        for install in (plugin.current, plugin.previous):
            if install is not None:
                _check_folder(install.folder, path)
    document = {
        "format": FORMAT,
        "plugins": {
            name: {
                "current": asdict(plugin.current),
                "previous": None if plugin.previous is None else asdict(plugin.previous),
            }
            for name, plugin in sorted(plugins.items())
        },
    }
    root.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=root, prefix=f".{LIST_NAME}.")
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    sync_path(root)


def sync_path(path: Path) -> None:
    """Write a file's contents, or a folder's list of names, through to the disk."""
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def locked(root: Path, *, wait: float = 0.0) -> AbstractContextManager[None]:
    """Hold the plugin lock; raise PluginListError if it stays taken for `wait` seconds."""
    return _locked(root, wait)


@contextmanager
def _locked(root: Path, wait: float) -> Generator[None]:
    root.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait
    with open(root / LOCK_NAME, "a") as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise PluginListError("another plugin command is running") from None
                time.sleep(_LOCK_POLL_SECONDS)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
