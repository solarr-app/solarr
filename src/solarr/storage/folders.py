"""Durable root folder records (ADR-0026 Decision 1, as amended)."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from solarr.transaction import store_session

from .projection import retire_root_folder
from .schema import RootFolderRow


def normalize_root_path(path: str) -> str:
    """The one spelling a directory is stored and addressed under.

    Surrounding whitespace and trailing separators are typing, not meaning:
    ``/media/tv/`` and ``/media/tv`` are one directory and must be one folder.
    The filesystem root keeps its only separator.
    """

    stripped = path.strip()
    if not stripped:
        return ""
    return stripped.rstrip("/") or "/"


def stored_root_key(session: Session, key: str) -> str | None:
    """The key a folder is stored under, given its path as typed, or None.

    Exact first, so a folder migrated with a path that could not be normalized
    without colliding stays addressable; then the normal spelling, so
    ``/media/tv/`` finds ``/media/tv``.
    """

    for candidate in dict.fromkeys((key, normalize_root_path(key))):
        stored = session.scalar(
            select(RootFolderRow.folder_key).where(RootFolderRow.folder_key == candidate)
        )
        if stored is not None:
            return stored
    return None


@dataclass(frozen=True, slots=True)
class RootFolder:
    """One directory library content sits under.

    The path is the identity; ``name`` is an optional label people choose and
    may change. Nothing stores the name as a reference.
    """

    id: int | None
    path: str
    name: str | None = None

    @property
    def key(self) -> str:
        """The folder's stable key: a folder is addressed by where it is."""

        return self.path


class RootFolderStore:
    """Root folders as values; no row ever leaves this adapter."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, folder: RootFolder) -> RootFolder:
        """Store one root folder under its normalized path.

        No compatibility id is allocated here. Which surface addresses a folder
        follows from what is stored in it, which nothing knows yet at the
        moment the folder is created; ``project_root_folder`` is called instead
        when a target is recorded under it, in that write's own transaction
        (ADR-0025 Decision 4).
        """

        path = normalize_root_path(folder.path)
        if not path:
            raise ValueError("root folder path must be non-blank")
        with store_session(self._engine) as session, session.begin():
            # Every stored spelling is compared normalized, so a folder left
            # unnormalized by migration 0042 still claims its directory.
            stored = session.scalars(select(RootFolderRow.path)).all()
            if any(normalize_root_path(other) == path for other in stored):
                raise FileExistsError(f"root folder already exists: {path!r}")
            row = RootFolderRow(folder_key=path, path=path, name=_label(folder.name))
            session.add(row)
            session.flush()
            return self._value(row)

    def rename(self, key: str, name: str | None) -> RootFolder:
        """Give a folder a label, or clear it; its path and references stay."""

        with store_session(self._engine) as session, session.begin():
            row = self._row(session, key)
            if row is None:
                raise LookupError(f"unknown root folder: {key!r}")
            row.name = _label(name)
            session.flush()
            return self._value(row)

    def remove(self, key: str) -> str:
        """Forget one folder; answers the key it was stored under."""

        with store_session(self._engine) as session, session.begin():
            row = self._row(session, key)
            if row is None:
                raise LookupError(f"unknown root folder: {key!r}")
            stored = row.folder_key
            session.execute(delete(RootFolderRow).where(RootFolderRow.id == row.id))
            retire_root_folder(session, stored)
            return stored

    def get(self, key: str) -> RootFolder:
        with store_session(self._engine) as session:
            row = self._row(session, key)
            if row is None:
                raise LookupError(f"unknown root folder: {key!r}")
            return self._value(row)

    def list(self) -> tuple[RootFolder, ...]:
        with store_session(self._engine) as session:
            rows = session.scalars(select(RootFolderRow).order_by(RootFolderRow.id)).all()
            return tuple(self._value(row) for row in rows)

    def covering(self, path: str) -> str | None:
        """The key (path) of the longest stored root folder this path sits under.

        Longest wins because roots nest: ``/media/tv/anime`` under ``/media/tv``
        is the more specific answer, and the shallower root would be true but
        useless.
        """

        best: tuple[int, str] | None = None
        for folder in self.list():
            prefix = folder.path.rstrip("/")
            covers = path == prefix or path.startswith(f"{prefix}/")
            if covers and (best is None or len(prefix) > best[0]):
                best = (len(prefix), folder.key)
        return None if best is None else best[1]

    @staticmethod
    def _row(session: Session, key: str) -> RootFolderRow | None:
        stored = stored_root_key(session, key)
        if stored is None:
            return None
        return session.scalar(select(RootFolderRow).where(RootFolderRow.folder_key == stored))

    @staticmethod
    def _value(row: RootFolderRow) -> RootFolder:
        return RootFolder(row.id, row.path, row.name)


def _label(name: str | None) -> str | None:
    if name is None:
        return None
    return name.strip() or None
