"""Durable indexer resources owned by one compatibility surface."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, Engine, delete, func, select
from sqlalchemy.orm import Session

from solarr.transaction import store_session

from .schema import CompatibilityIndexerRow


@dataclass(frozen=True, slots=True)
class CompatibilityIndexer:
    surface: str
    remote_id: int
    instance_key: str
    document: str


class CompatibilityIndexerStore:
    """Resources of exactly one surface, numbered independently per surface."""

    def __init__(self, engine: Engine, *, surface: str) -> None:
        if not surface.strip():
            raise ValueError("compatibility surface must be non-blank")
        self._engine = engine
        self._surface = surface

    def add(self, document: str, instance_key: Callable[[int], str]) -> CompatibilityIndexer:
        """Number a new resource for this surface and name it from that number.

        Numbering is ``max + 1`` per surface, so deleting the highest resource
        and creating another reuses its ID, where an upstream identity column
        would not. A syncing client keys off the ID it is handed back, so the
        reuse is unobservable to it; a client that cached IDs across a delete
        would need a per-surface counter here instead.
        """

        with store_session(self._engine) as session, session.begin():
            highest = session.scalar(
                select(func.max(CompatibilityIndexerRow.remote_id)).where(
                    CompatibilityIndexerRow.surface == self._surface
                )
            )
            remote_id = (highest or 0) + 1
            row = CompatibilityIndexerRow(
                surface=self._surface,
                remote_id=remote_id,
                instance_key=instance_key(remote_id),
                document_json=document,
            )
            session.add(row)
            session.flush()
            return self._value(row)

    def replace(self, remote_id: int, document: str) -> CompatibilityIndexer:
        with store_session(self._engine) as session, session.begin():
            row = self._row(session, remote_id)
            row.document_json = document
            session.flush()
            return self._value(row)

    def remove(self, remote_id: int) -> None:
        with store_session(self._engine) as session, session.begin():
            deleted = cast(
                "CursorResult[Any]",
                session.execute(delete(CompatibilityIndexerRow).where(*self._match(remote_id))),
            )
            if deleted.rowcount == 0:
                raise self._missing(remote_id)

    def get(self, remote_id: int) -> CompatibilityIndexer:
        with store_session(self._engine) as session:
            return self._value(self._row(session, remote_id))

    def list(self) -> tuple[CompatibilityIndexer, ...]:
        with store_session(self._engine) as session:
            rows = session.scalars(
                select(CompatibilityIndexerRow)
                .where(CompatibilityIndexerRow.surface == self._surface)
                .order_by(CompatibilityIndexerRow.remote_id)
            ).all()
            return tuple(self._value(row) for row in rows)

    def _row(self, session: Session, remote_id: int) -> CompatibilityIndexerRow:
        row = session.scalar(select(CompatibilityIndexerRow).where(*self._match(remote_id)))
        if row is None:
            raise self._missing(remote_id)
        return row

    @staticmethod
    def _missing(remote_id: int) -> LookupError:
        return LookupError(f"unknown compatibility indexer: {remote_id}")

    def _match(self, remote_id: int) -> tuple[ColumnElement[bool], ...]:
        return (
            CompatibilityIndexerRow.surface == self._surface,
            CompatibilityIndexerRow.remote_id == remote_id,
        )

    @staticmethod
    def _value(row: CompatibilityIndexerRow) -> CompatibilityIndexer:
        return CompatibilityIndexer(row.surface, row.remote_id, row.instance_key, row.document_json)
