"""The host's API key and the configuration file that keeps it (ADR-0066).

The host generates its API key on first start and keeps it in
``config.toml`` beside the library database, consistent with the *arr
applications. ``SOLARR_API_KEY`` still wins
when it is set, and is then never written to the file.

The file is the host's own: it is created with mode 0600 and replaced
whole, never edited in place, so a crash never leaves half a key on disk.
"""

from __future__ import annotations

import errno
import logging
import os
import secrets
import stat
import tomllib
from pathlib import Path
from threading import Lock
from typing import Literal

__all__ = ["CONFIG_FILE_NAME", "ApiKeySource", "HostApiKey", "generate_api_key"]

logger = logging.getLogger(__name__)

CONFIG_FILE_NAME = "config.toml"

#: ``environment`` when ``SOLARR_API_KEY`` set the key, ``generated`` when the
#: host generated it and keeps it in its configuration file.
ApiKeySource = Literal["environment", "generated"]

_HEADER = (
    "# Solarr host configuration. Solarr writes this file; keep it private (mode 0600)\n"
    "# and include it in backups. Settings > General shows and regenerates the key.\n"
)


def generate_api_key() -> str:
    """32 lowercase hex characters, the usual shape of an *arr API key."""

    return secrets.token_hex(16)


def _render(api_key: str) -> bytes:
    # A generated key is hex, so it needs no TOML escaping.
    return f'{_HEADER}api_key = "{api_key}"\n'.encode()


def _write(path: Path, api_key: str, *, replace: bool) -> bool:
    """Write the file through a private temporary one; False if it already existed.

    A first write links the finished file into place, which fails rather than
    overwrites when another start got there first; a regeneration replaces it.
    Either way the file at ``path`` is never readable by others, and whole
    unless the filesystem refuses hard links: then it is created directly, and
    a crash mid-write leaves a file the next start refuses by name.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(_render(api_key))
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            try:
                os.link(temporary, path)
            except FileExistsError:
                return False
            except OSError:
                # Some filesystems (CIFS, FUSE, Docker Desktop mounts) refuse
                # hard links; an exclusive create still never overwrites.
                if not _create_exclusive(path, api_key):
                    return False
    finally:
        temporary.unlink(missing_ok=True)
    _sync_directory(path.parent)
    return True


def _create_exclusive(path: Path, api_key: str) -> bool:
    """Create ``path`` directly, private and whole once fsynced; False if it existed."""

    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(_render(api_key))
        stream.flush()
        os.fsync(stream.fileno())
    return True


def _sync_directory(directory: Path) -> None:
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError as error:
        # Directories on some network filesystems cannot be fsynced.
        if error.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
            raise
    finally:
        os.close(descriptor)


def _keep_private(path: Path) -> None:
    """Narrow a key file an operator left readable by others back to 0600."""

    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077 == 0:
        return
    try:
        os.chmod(path, 0o600)
    except OSError as error:
        logger.warning(
            "%s is readable by other users (mode %o) and could not be narrowed to 0600: %s",
            path,
            mode,
            error.strerror,
        )
    else:
        logger.warning("%s was readable by other users (mode %o); narrowed it to 0600", path, mode)


def _read(path: Path) -> str | None:
    """The key the file holds, None when it holds none; a broken file is refused."""

    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ValueError(
            f"{path} is not valid TOML ({error}); fix it, or delete it to generate a new API key"
        ) from None
    value = document.get("api_key")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: api_key must be non-blank text")
    return value


class HostApiKey:
    """The key every API-key surface checks, read on each request.

    Regenerating replaces the file first and the key in memory second, so the
    new key works the moment the call returns and the old one does not.
    """

    def __init__(self, directory: Path, override: str | None = None) -> None:
        self.path = directory / CONFIG_FILE_NAME
        self._lock = Lock()
        if override is not None:
            if not override.strip():
                raise ValueError("API key must be non-blank")
            self._value = override
            self._source: ApiKeySource = "environment"
            return
        self._source = "generated"
        self._value = self._load_or_create()

    def _load_or_create(self) -> str:
        for _ in range(2):
            try:
                stored = _read(self.path)
            except FileNotFoundError:
                generated = generate_api_key()
                if _write(self.path, generated, replace=False):
                    return generated
                continue  # another start wrote it first: read theirs
            if stored is not None:
                _keep_private(self.path)
                return stored
            # A file without a key (an operator emptied it) gets a fresh one.
            generated = generate_api_key()
            _write(self.path, generated, replace=True)
            return generated
        raise RuntimeError(f"could not read or create {self.path}")

    @property
    def value(self) -> str:
        return self._value

    @property
    def source(self) -> ApiKeySource:
        return self._source

    def regenerate(self) -> str:
        """A new key, in force at once; refused when the environment sets it."""

        if self._source == "environment":
            raise PermissionError(
                "SOLARR_API_KEY sets this host's API key; change it where the host is started"
            )
        with self._lock:
            generated = generate_api_key()
            _write(self.path, generated, replace=True)
            self._value = generated
        return generated
