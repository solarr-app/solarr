"""Descriptor-relative access to managed library directories."""

from __future__ import annotations

import errno
import os
import re
import shutil
import stat
import sys
from pathlib import Path
from uuid import uuid4

__all__ = [
    "STAGED_SUFFIX",
    "copy_regular",
    "fsync_where_supported",
    "open_directory_no_follow",
    "staged_name",
    "unavailable_root",
]

# Ancestors are only traversed, so they need search permission, not read. Shared
# hosts commonly mark a parent such as `/home10` `--x` for other users; opening
# it for reading would refuse a library the process can otherwise reach. Other
# platforms lack a portable search-only open and keep requiring read access.
_TRAVERSE = os.O_PATH if sys.platform == "linux" else os.O_RDONLY


#: What ``staged_name`` adds to a destination's name.
STAGED_SUFFIX = re.compile(r"\.[0-9a-f]{32}\.solarr-import")
#: Its length, for a name that has to leave room for it.
STAGED_SUFFIX_BYTES = len(f".{uuid4().hex}.solarr-import")


def staged_name(destination: Path) -> Path:
    """A new temporary name beside ``destination``, matched by ``STAGED_SUFFIX``."""

    return destination.with_name(f"{destination.name}.{uuid4().hex}.solarr-import")


def open_directory_no_follow(path: Path) -> int:
    """Open an absolute directory from the filesystem root without following links.

    Only the returned directory is opened for reading, because callers fsync it
    and use it for effects that a path-only descriptor cannot carry.
    """

    if not path.is_absolute():
        raise ValueError(f"managed directory must be absolute: {path}")
    parts = path.parts[1:]
    descriptor = os.open("/", (_TRAVERSE if parts else os.O_RDONLY) | os.O_DIRECTORY)
    try:
        for index, part in enumerate(parts):
            access = os.O_RDONLY if index == len(parts) - 1 else _TRAVERSE
            next_descriptor = os.open(
                part, access | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor
            )
            os.close(descriptor)
            descriptor = next_descriptor
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def fsync_where_supported(descriptor: int) -> None:
    """``fsync``, passing where the filesystem cannot, as some network mounts
    cannot for a folder. A failure to write is still raised."""

    try:
        os.fsync(descriptor)
    except OSError as error:
        if error.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
            raise


def unavailable_root(root: Path) -> str | None:
    """Why a root folder looks unmounted, as upstream's scan checks it."""

    try:
        with os.scandir(root) as entries:
            if next(entries, None) is None:
                return f"its root folder {root} is empty"
    except (FileNotFoundError, NotADirectoryError):
        return f"its root folder {root} does not exist"
    except OSError as error:
        return f"its root folder {root} cannot be read: {error.strerror or error}"
    return None


def copy_regular(source: Path, staged: Path) -> None:
    """Copy a regular ``source`` file to ``staged`` without following symlinks."""

    if not stat.S_ISREG(os.lstat(source).st_mode):
        raise ValueError("not a regular file")
    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as reader:
        if not stat.S_ISREG(os.fstat(reader.fileno()).st_mode):
            raise ValueError("not a regular file")
        with open(staged, "xb") as writer:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
    shutil.copystat(source, staged, follow_symlinks=False)
    if not stat.S_ISREG(os.lstat(staged).st_mode):
        raise ValueError("not a regular file")
