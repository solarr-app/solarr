"""The durable release blocklist (ADR-0046)."""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import UTC
from typing import cast

from sqlalchemy import Engine, delete, select

from solarr.acquisition.blocklist import BlocklistEntry, ReleaseIdentity, same_release
from solarr.media import LibraryTarget
from solarr.transaction import store_session

from .schema import ReleaseBlocklistRow

__all__ = ["BlocklistStore"]


def _key(entry_id: str) -> int | None:
    try:
        value = int(entry_id)
    except ValueError:
        return None
    return value if value > 0 else None


class BlocklistStore:
    """Blocklist entries as values; no row leaves the adapter."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def block(self, entry: BlocklistEntry) -> tuple[BlocklistEntry, bool]:
        """Record an entry, or return the one that already blocks this release.

        The duplicate check and the insert share one transaction, so two
        concurrent blocks of one release cannot both create an entry.
        """

        with store_session(self._engine) as session, session.begin():
            existing = session.scalars(
                select(ReleaseBlocklistRow)
                .where(
                    ReleaseBlocklistRow.owner == entry.target.owner,
                    ReleaseBlocklistRow.target_key == entry.target.key,
                )
                .order_by(ReleaseBlocklistRow.id)
            ).all()
            for row in existing:
                value = self._value(row)
                if same_release(value.release, entry.release):
                    return value, False
            release = entry.release
            row = ReleaseBlocklistRow(
                owner=entry.target.owner,
                target_key=entry.target.key,
                item_keys_json=json.dumps(list(entry.item_keys)),
                title=release.title,
                protocol=release.protocol,
                indexer_key=release.indexer,
                size=release.size,
                info_hash=release.info_hash,
                quality_definition_id=entry.quality,
                reason=entry.reason,
                acquisition_id=None if entry.acquisition_id is None else _key(entry.acquisition_id),
                # Stored naive in UTC, as every instant in this schema is.
                created=entry.created.astimezone(UTC).replace(tzinfo=None),
            )
            session.add(row)
            session.flush()
            return replace(entry, id=str(row.id)), True

    def get(self, entry_id: str) -> BlocklistEntry:
        key = _key(entry_id)
        with store_session(self._engine) as session:
            row = None if key is None else session.get(ReleaseBlocklistRow, key)
            if row is None:
                raise LookupError(f"unknown blocklist entry: {entry_id!r}")
            return self._value(row)

    def list(
        self, target: LibraryTarget | None = None, *, excluding: Collection[str] = ()
    ) -> tuple[BlocklistEntry, ...]:
        """Every entry, newest first, optionally for one target or leaving owners out."""

        statement = select(ReleaseBlocklistRow).order_by(ReleaseBlocklistRow.id.desc())
        if excluding:
            statement = statement.where(ReleaseBlocklistRow.owner.not_in(sorted(excluding)))
        if target is not None:
            statement = statement.where(
                ReleaseBlocklistRow.owner == target.owner,
                ReleaseBlocklistRow.target_key == target.key,
            )
        with store_session(self._engine) as session:
            return tuple(self._value(row) for row in session.scalars(statement))

    def for_target(self, target: LibraryTarget) -> tuple[BlocklistEntry, ...]:
        """One target's entries, oldest first: the order matching reports."""

        return tuple(reversed(self.list(target)))

    def remove(self, entry_ids: Sequence[str]) -> tuple[BlocklistEntry, ...]:
        keys = [key for key in (_key(entry_id) for entry_id in entry_ids) if key is not None]
        with store_session(self._engine) as session, session.begin():
            rows = session.scalars(
                select(ReleaseBlocklistRow).where(ReleaseBlocklistRow.id.in_(keys))
            ).all()
            removed = tuple(self._value(row) for row in rows)
            if rows:
                session.execute(
                    delete(ReleaseBlocklistRow).where(
                        ReleaseBlocklistRow.id.in_([row.id for row in rows])
                    )
                )
            return removed

    @staticmethod
    def _value(row: ReleaseBlocklistRow) -> BlocklistEntry:
        items = json.loads(row.item_keys_json)
        assert isinstance(items, list)
        return BlocklistEntry(
            str(row.id),
            LibraryTarget(row.owner, row.target_key),
            tuple(str(item) for item in cast("list[object]", items)),
            ReleaseIdentity(row.title, row.protocol, row.indexer_key, row.size, row.info_hash),
            row.reason,
            row.created.replace(tzinfo=UTC),
            row.quality_definition_id,
            None if row.acquisition_id is None else str(row.acquisition_id),
        )
