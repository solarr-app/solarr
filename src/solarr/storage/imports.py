"""What an upstream row became here (ADR-0022 Decision 6).

The table is the whole of the importer's idempotence: nothing is matched by
title, year, or path, because both sides let a user rename those. The one
exception is the importer's recovery of records whose mapping was lost, which
only adopts a record no mapping claims.
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, Engine, select

from solarr.transaction import store_session

from .schema import ImportMappingRow


class ImportMappingStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def resolve(self, source: str, kind: str, source_id: int) -> str | None:
        with store_session(self._engine) as session:
            return session.scalar(
                select(ImportMappingRow.native_key).where(*self._match(source, kind, source_id))
            )

    def remember(self, source: str, kind: str, source_id: int, native_key: str) -> None:
        with store_session(self._engine) as session, session.begin():
            row = session.scalar(
                select(ImportMappingRow).where(*self._match(source, kind, source_id))
            )
            if row is None:
                row = ImportMappingRow(
                    source=source, source_kind=kind, source_id=source_id, native_key=native_key
                )
                session.add(row)
            else:
                row.native_key = native_key

    def claimed(self, kind: str, native_key: str) -> bool:
        """Whether any source's row of this kind is mapped onto the native key."""

        with store_session(self._engine) as session:
            return (
                session.scalar(
                    select(ImportMappingRow.id)
                    .where(
                        ImportMappingRow.source_kind == kind,
                        ImportMappingRow.native_key == native_key,
                    )
                    .limit(1)
                )
                is not None
            )

    def forget(self, source: str) -> None:
        """Drop one source's mappings, so a re-import starts from nothing."""

        with store_session(self._engine) as session, session.begin():
            for row in session.scalars(
                select(ImportMappingRow).where(ImportMappingRow.source == source)
            ).all():
                session.delete(row)

    @staticmethod
    def _match(source: str, kind: str, source_id: int) -> tuple[ColumnElement[bool], ...]:
        return (
            ImportMappingRow.source == source,
            ImportMappingRow.source_kind == kind,
            ImportMappingRow.source_id == source_id,
        )
