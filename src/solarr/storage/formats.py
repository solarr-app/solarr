"""Durable custom formats and their typed specifications."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, cast

from sqlalchemy import CursorResult, Engine, delete, select
from sqlalchemy.orm import Session

from solarr.policy.formats import CustomFormat, Specification, SpecificationKind, specification
from solarr.transaction import store_session

from .projection import (
    move_custom_format_id,
    project_custom_format,
    retire_custom_format,
    retire_custom_format_on,
)
from .schema import CustomFormatRow, CustomFormatSpecificationRow, QualityProfileFormatScoreRow
from .snapshot import read_snapshot


def _kinds_text(kinds: frozenset[str]) -> str:
    return ",".join(sorted(kinds))


def _kinds(text: str) -> frozenset[str]:
    return frozenset(kind for kind in text.split(",") if kind)


def _parameters(raw_json: str) -> Mapping[str, str]:
    raw: object = json.loads(raw_json)
    if not isinstance(raw, dict):
        raise TypeError("stored specification parameters are malformed")
    mapping = cast(dict[object, object], raw)
    if any(
        not isinstance(key, str) or not isinstance(value, str) for key, value in mapping.items()
    ):
        raise ValueError("stored specification parameters are malformed")
    return cast(dict[str, str], mapping)


class CustomFormatStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, item: CustomFormat) -> CustomFormat:
        """Store one format and project the id both surfaces address it by.

        A format is configuration rather than a library record, so it belongs to
        both surfaces at once and is numbered independently on each (ADR-0025
        Decision 2, ADR-0028 Decision 5). Allocated here, inside the write
        transaction, because a compatibility read may never allocate — and every
        profile a surface answers names its formats by these integers.
        """

        with store_session(self._engine) as session, session.begin():
            existing = session.scalar(
                select(CustomFormatRow.id).where(CustomFormatRow.format_key == item.key)
            )
            if existing is not None:
                raise FileExistsError(f"custom format already exists: {item.key!r}")
            stored = self._insert(session, item)
            project_custom_format(session, item.key, media_kinds=item.media_kinds)
            return stored

    def replace(self, item: CustomFormat) -> CustomFormat:
        """Rewrite one format whole, keeping — or earning — its projected ids.

        Editing is not deleting, so the format keeps the integers it had;
        ``project_custom_format`` allocates only for one that has none, which
        makes an edit the repair path for a format written before the projection
        existed.

        The parent row is updated in place rather than deleted and re-inserted,
        for the reason ``QualityProfileStore.replace`` is: ``custom_formats.id``
        is this database's only record of the order formats were added in,
        SQLite hands a re-inserted row ``max(rowid) + 1``, and the 0014 backfill
        numbers an upgraded host's formats by that order. An edit that moved a
        format to the end of it would make the same integer mean two different
        formats depending on whether the host upgraded or started fresh.
        """

        with store_session(self._engine) as session, session.begin():
            row = session.scalar(
                select(CustomFormatRow).where(CustomFormatRow.format_key == item.key)
            )
            if row is None:
                raise LookupError(f"unknown custom format: {item.key!r}")
            # The specification list is one ordered value, replaced whole. The
            # delete is a Core bulk delete, so what removes nothing else is that
            # it names the specifications alone.
            session.execute(
                delete(CustomFormatSpecificationRow).where(
                    CustomFormatSpecificationRow.format_id == row.id
                )
            )
            session.flush()
            stored = self._write(session, row, item)
            project_custom_format(session, item.key, media_kinds=item.media_kinds)
            return stored

    def fork(
        self, key: str, remaining: frozenset[str], item: CustomFormat, addressed_on: str | None
    ) -> CustomFormat:
        """Give ``item.media_kinds`` their own copy of format ``key``, in one transaction.

        The original keeps judging ``remaining``; ``item``, a new key, judges
        the kinds it names, from every profile's score of the original. The id
        ``addressed_on`` knew the original by moves to the copy, so a client of
        that surface keeps addressing what it wrote, and the original is one
        that surface no longer lists. A native fork names no surface.
        """

        with store_session(self._engine) as session, session.begin():
            row = session.scalar(select(CustomFormatRow).where(CustomFormatRow.format_key == key))
            if row is None:
                raise LookupError(f"unknown custom format: {key!r}")
            taken = session.scalar(
                select(CustomFormatRow.id).where(CustomFormatRow.format_key == item.key)
            )
            if taken is not None:
                raise FileExistsError(f"custom format already exists: {item.key!r}")
            row.media_kinds = _kinds_text(remaining)
            stored = self._insert(session, item)
            scores = session.execute(
                select(
                    QualityProfileFormatScoreRow.profile_id, QualityProfileFormatScoreRow.score
                ).where(QualityProfileFormatScoreRow.format_key == key)
            ).all()
            session.add_all(
                QualityProfileFormatScoreRow(
                    profile_id=profile_id, format_key=item.key, score=score
                )
                for profile_id, score in scores
            )
            if addressed_on is not None:
                move_custom_format_id(session, addressed_on, key, item.key)
            project_custom_format(session, item.key, media_kinds=item.media_kinds)
            return stored

    def narrow(self, key: str, remaining: frozenset[str], addressed_on: str) -> None:
        """Stop format ``key`` judging the kinds outside ``remaining``.

        The id ``addressed_on`` knew it by is retired: that surface's client
        removed the format from its own view, and the other kinds keep it.
        """

        with store_session(self._engine) as session, session.begin():
            row = session.scalar(select(CustomFormatRow).where(CustomFormatRow.format_key == key))
            if row is None:
                raise LookupError(f"unknown custom format: {key!r}")
            row.media_kinds = _kinds_text(remaining)
            retire_custom_format_on(session, addressed_on, key)

    def remove(self, key: str) -> None:
        with store_session(self._engine) as session, session.begin():
            deleted = cast(
                "CursorResult[Any]",
                session.execute(delete(CustomFormatRow).where(CustomFormatRow.format_key == key)),
            )
            if deleted.rowcount == 0:
                raise LookupError(f"unknown custom format: {key!r}")
            retire_custom_format(session, key)

    def get(self, key: str) -> CustomFormat:
        with read_snapshot(self._engine) as session:
            row = session.scalar(select(CustomFormatRow).where(CustomFormatRow.format_key == key))
            if row is None:
                raise LookupError(f"unknown custom format: {key!r}")
            return self._values(session, (row,))[0]

    def list(self) -> tuple[CustomFormat, ...]:
        with read_snapshot(self._engine) as session:
            rows = session.scalars(select(CustomFormatRow).order_by(CustomFormatRow.id)).all()
            return self._values(session, rows)

    @staticmethod
    def _insert(session: Session, item: CustomFormat) -> CustomFormat:
        row = CustomFormatRow(format_key=item.key)
        session.add(row)
        return CustomFormatStore._write(session, row, item)

    @staticmethod
    def _write(session: Session, row: CustomFormatRow, item: CustomFormat) -> CustomFormat:
        """Write a format's fields and specifications onto a parent row.

        The row is either brand new or the one the format already had; the flush
        allocates an id only in the first case, which is what keeps an edit from
        moving the format to the end of the id order.
        """

        row.name = item.name
        row.enabled = item.enabled
        row.include_when_renaming = item.include_when_renaming
        row.media_kinds = _kinds_text(item.media_kinds)
        session.flush()
        session.add_all(
            CustomFormatSpecificationRow(
                format_id=row.id,
                kind=entry.kind.value,
                parameters_json=json.dumps(dict(entry.parameters()), sort_keys=True),
                negate=entry.negate,
                required=entry.required,
                label=entry.label,
                position=position,
            )
            for position, entry in enumerate(item.specifications)
        )
        return CustomFormat(
            row.id,
            item.key,
            item.name,
            item.specifications,
            item.enabled,
            item.include_when_renaming,
            item.media_kinds,
        )

    @staticmethod
    def _values(session: Session, rows: Sequence[CustomFormatRow]) -> tuple[CustomFormat, ...]:
        """The formats of ``rows``, their specifications read in one statement.

        Every decision policy reads every format, so a read per format was a
        statement per format per policy.
        """

        specifications: dict[int, list[Specification]] = {row.id: [] for row in rows}
        # One IN list of ids, unbatched: formats, profiles and their groups
        # number in the hundreds, far below SQLite's 32,766 bound parameters.
        for entry in session.scalars(
            select(CustomFormatSpecificationRow)
            .where(CustomFormatSpecificationRow.format_id.in_(specifications))
            .order_by(CustomFormatSpecificationRow.format_id, CustomFormatSpecificationRow.position)
        ).all():
            specifications[entry.format_id].append(
                specification(
                    SpecificationKind(entry.kind),
                    _parameters(entry.parameters_json),
                    negate=entry.negate,
                    required=entry.required,
                    label=entry.label,
                )
            )
        return tuple(
            CustomFormat(
                row.id,
                row.format_key,
                row.name,
                tuple(specifications[row.id]),
                row.enabled,
                row.include_when_renaming,
                _kinds(row.media_kinds),
            )
            for row in rows
        )
