"""Folders made in the library, readable by whoever the operator's umask allows.

``serve`` runs under umask 077 so the database, logs and their siblings stay
private. Library folders are for other programs too: a media server
running as another user must be able to enter them. They take the
umask the host was started with, or ``SOLARR_LIBRARY_UMASK``.

Files need nothing here: an imported file is a hard link to the download or a
copy that takes its mode.
"""

from __future__ import annotations

import logging
import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

#: None leaves new folders to the process's own umask. Process-wide, as the
#: umask it stands in for is.
_umask: int | None = None


@contextmanager
def library_umask(mask: int) -> Generator[None]:
    """Make library folders under ``mask`` for as long as the host runs."""

    global _umask
    previous, _umask = _umask, mask
    try:
        yield
    finally:
        _umask = previous


def open_to_readers(folder: int | Path) -> None:
    """Give a folder just made the access the library umask allows.

    Only adds access, so a set-group-ID bit inherited from its parent stays. A
    folder that inherited a default ACL keeps what that gives: the kernel lets
    it stand in for the umask. A filesystem that refuses the change keeps the
    folder as it is, since the import itself can still go on.
    """

    if _umask is None or _has_default_acl(folder):
        return
    try:
        held = stat.S_IMODE(os.stat(folder).st_mode)
        wanted = held | (0o777 & ~_umask)
        if wanted != held:
            os.chmod(folder, wanted)
    except OSError as error:
        logger.warning("a new library folder kept its private mode: %s", error)


def _has_default_acl(folder: int | Path) -> bool:
    if not hasattr(os, "getxattr"):
        return False
    try:
        return bool(os.getxattr(folder, "system.posix_acl_default"))
    except OSError:
        return False


def make_folders(folder: Path) -> list[Path]:
    """Make ``folder`` and its missing parents; return those made, deepest first."""

    missing: list[Path] = []
    current = folder
    while not current.exists() and current != current.parent:
        missing.append(current)
        current = current.parent
    made: list[Path] = []
    for path in reversed(missing):
        try:
            path.mkdir()
        except FileExistsError:
            if not path.is_dir():
                raise
            continue
        open_to_readers(path)
        made.insert(0, path)
    if not missing and not folder.is_dir():
        raise FileExistsError(f"{folder} is not a folder")
    return made
