"""Descriptor-relative access to managed library directories."""

from __future__ import annotations

import os
import sys
from pathlib import Path

__all__ = ["open_directory_no_follow"]

# Ancestors are only traversed, so they need search permission, not read. Shared
# hosts commonly mark a parent such as `/home10` `--x` for other users; opening
# it for reading would refuse a library the process can otherwise reach. Other
# platforms lack a portable search-only open and keep requiring read access.
_TRAVERSE = os.O_PATH if sys.platform == "linux" else os.O_RDONLY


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
