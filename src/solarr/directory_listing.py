"""Read-only directory discovery for server-side path selection."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "DirectoryBrowser",
    "DirectoryEntry",
    "DirectoryListing",
    "InvalidDirectoryPath",
]


class InvalidDirectoryPath(ValueError):
    """The requested path cannot name an absolute server filesystem path."""


@dataclass(frozen=True, slots=True)
class DirectoryEntry:
    """One directory visible immediately below a listed path."""

    name: str
    path: str


@dataclass(frozen=True, slots=True)
class DirectoryListing:
    """A bounded view of one directory on the server filesystem."""

    path: str
    parent: str | None
    directories: tuple[DirectoryEntry, ...]
    writable: bool
    truncated: bool


class DirectoryBrowser:
    """List directories without reading file contents or changing the filesystem."""

    def __init__(self, default: Path | None = None, *, limit: int = 1_000) -> None:
        if limit < 1:
            raise ValueError("directory listing limit must be positive")
        if default is not None and not self._json_text(str(default)):
            raise InvalidDirectoryPath
        self._default = self._absolute(default) if default is not None else Path(Path.cwd().anchor)
        self._limit = limit

    def list(self, path: str | None = None) -> DirectoryListing:
        requested = self._starting_point() if path is None else self._requested(path)
        try:
            if not requested.exists():
                raise FileNotFoundError
            if not requested.is_dir():
                raise NotADirectoryError

            directories: list[DirectoryEntry] = []
            truncated = False
            with os.scandir(requested) as entries:
                for entry in entries:
                    try:
                        is_directory = entry.is_dir(follow_symlinks=True)
                    except OSError:
                        # A broken link or an entry that disappears while the
                        # directory is being read does not invalidate its peers.
                        continue
                    if not is_directory:
                        continue
                    if not self._json_text(entry.name) or not self._json_text(entry.path):
                        # POSIX permits byte names that are not UTF-8. Python
                        # exposes those with surrogate escapes, which JSON
                        # cannot carry; report the view as partial instead of
                        # making one such entry break every valid sibling.
                        truncated = True
                        continue
                    if len(directories) == self._limit:
                        truncated = True
                        break
                    directories.append(DirectoryEntry(entry.name, entry.path))
        except (FileNotFoundError, NotADirectoryError, PermissionError):
            raise
        except ValueError as error:
            raise InvalidDirectoryPath from error
        except OSError as error:
            # Other OS failures (for example an unreadable mount) reveal no
            # host details through the API and have the same meaning to a user.
            raise PermissionError from error

        directories.sort(key=lambda entry: (entry.name.casefold(), entry.name))
        parent_path = requested.parent
        parent = None if parent_path == requested else str(parent_path)
        return DirectoryListing(
            path=str(requested),
            parent=parent,
            directories=tuple(directories),
            writable=os.access(requested, os.W_OK | os.X_OK),
            truncated=truncated,
        )

    def _starting_point(self) -> Path:
        """Where a browse with no path opens: the default, or what is left of it.

        The default is the configured library root, which may have been
        removed since the host started (a host whose content moved under root
        folders elsewhere). Opening on a missing directory would make the very
        first view an error with nowhere to go, so the nearest ancestor that
        still exists answers instead. An explicitly requested path gets no such
        help: a path someone typed that does not exist is reported as missing.
        """

        for candidate in (self._default, *self._default.parents):
            if candidate.is_dir():
                return candidate
        return self._default

    @staticmethod
    def _requested(path: str) -> Path:
        if not path or "\x00" in path or not DirectoryBrowser._json_text(path):
            raise InvalidDirectoryPath
        candidate = Path(path)
        if not candidate.is_absolute():
            raise InvalidDirectoryPath
        return DirectoryBrowser._absolute(candidate)

    @staticmethod
    def _absolute(path: Path) -> Path:
        return Path(os.path.abspath(path))

    @staticmethod
    def _json_text(value: str) -> bool:
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return True
