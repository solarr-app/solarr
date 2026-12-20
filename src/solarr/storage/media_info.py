"""Stored ffprobe readings, one per managed file path (ADR-0070)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import CursorResult, Engine, delete, select

from solarr.transaction import store_session

from .schema import MediaInfoRow

__all__ = ["MediaInfoReading", "MediaInfoStore"]


@dataclass(frozen=True, slots=True)
class MediaInfoReading:
    """One stored reading: the facts as JSON, or why the read failed."""

    path: str
    size: int
    mtime_ns: int
    revision: int
    analysed_at: datetime
    facts_json: str | None
    error: str | None


def _reading(row: MediaInfoRow) -> MediaInfoReading:
    return MediaInfoReading(
        row.path,
        row.size,
        row.mtime_ns,
        row.revision,
        row.analysed_at.replace(tzinfo=UTC),
        row.facts_json,
        row.error,
    )


class MediaInfoStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_many(self, paths: Iterable[str]) -> Mapping[str, MediaInfoReading]:
        wanted = sorted(set(paths))
        found: dict[str, MediaInfoReading] = {}
        with store_session(self._engine) as session:
            # SQLite bounds the variables in one statement.
            for start in range(0, len(wanted), 500):
                rows = session.scalars(
                    select(MediaInfoRow).where(MediaInfoRow.path.in_(wanted[start : start + 500]))
                )
                found.update((row.path, _reading(row)) for row in rows)
        return found

    def all(self) -> Mapping[str, MediaInfoReading]:
        with store_session(self._engine) as session:
            return {row.path: _reading(row) for row in session.scalars(select(MediaInfoRow))}

    def index(self) -> Mapping[str, MediaInfoReading]:
        """Every reading without its facts: what a pass compares and prunes by."""

        columns = (
            MediaInfoRow.path,
            MediaInfoRow.size,
            MediaInfoRow.mtime_ns,
            MediaInfoRow.revision,
            MediaInfoRow.analysed_at,
            MediaInfoRow.error,
        )
        with store_session(self._engine) as session:
            rows = session.execute(select(*columns))
            return {
                path: MediaInfoReading(
                    path, size, mtime_ns, revision, analysed_at.replace(tzinfo=UTC), None, error
                )
                for path, size, mtime_ns, revision, analysed_at, error in rows
            }

    def save(self, reading: MediaInfoReading) -> None:
        with store_session(self._engine) as session, session.begin():
            session.merge(
                MediaInfoRow(
                    path=reading.path,
                    size=reading.size,
                    mtime_ns=reading.mtime_ns,
                    revision=reading.revision,
                    analysed_at=reading.analysed_at.astimezone(UTC).replace(tzinfo=None),
                    facts_json=reading.facts_json,
                    error=reading.error,
                )
            )

    def forget(self, paths: Iterable[str]) -> int:
        doomed = sorted(set(paths))
        removed = 0
        with store_session(self._engine) as session, session.begin():
            for start in range(0, len(doomed), 500):
                result = cast(
                    "CursorResult[Any]",
                    session.execute(
                        delete(MediaInfoRow).where(
                            MediaInfoRow.path.in_(doomed[start : start + 500])
                        )
                    ),
                )
                removed += result.rowcount
        return removed
