"""Durable item file state (ADR-0022 Decision 5)."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import groupby
from operator import attrgetter
from types import MappingProxyType
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, Engine, delete, select
from sqlalchemy.orm import Session, aliased

from solarr.files.records import ItemFile, ItemFilePart, PartRole, header_of
from solarr.media import LibraryTarget
from solarr.transaction import store_session
from solarr_parser import Revision

from .generation import ITEM_FILES, HeldByTarget, target_conditions
from .projection import (
    native_target_key,
    project_item_file,
    retire_item_file,
    retire_item_files,
)
from .schema import ItemFilePartRow, ItemFileRow


@dataclass(frozen=True, slots=True)
class _HeldFiles:
    files: tuple[ItemFile, ...]
    by_target: Mapping[LibraryTarget, Mapping[str, ItemFile]]


def _read_present(
    session: Session, targets: Collection[LibraryTarget] | None
) -> dict[LibraryTarget, tuple[int, Mapping[str, ItemFile]]]:
    """Each target's files by item, and its first file's id."""

    by_target: dict[LibraryTarget, tuple[int, dict[str, ItemFile]]] = {}
    for where in target_conditions(targets, ItemFileRow.owner, ItemFileRow.target_key):
        for item_file in _read_files(session, *where):
            by_target.setdefault(item_file.target, (_stored_id(item_file), {}))[1][
                item_file.item_key
            ] = item_file
    # Shared by every caller, so read-only at run time as well as in type.
    return {
        target: (first, MappingProxyType(items)) for target, (first, items) in by_target.items()
    }


def _stored_id(item_file: ItemFile) -> int:
    """The row id of a file read back from the store, which always has one."""

    if item_file.id is None:
        raise RuntimeError("a stored item file has no id")
    return item_file.id


def _assembled(entries: Sequence[tuple[LibraryTarget, Mapping[str, ItemFile]]]) -> _HeldFiles:
    by_target = dict(entries)
    files = sorted(
        (item_file for items in by_target.values() for item_file in items.values()),
        key=_stored_id,
    )
    return _HeldFiles(tuple(files), MappingProxyType(by_target))


def read_parts(session: Session, *where: ColumnElement[bool]) -> dict[int, list[ItemFilePart]]:
    """The parts of every file matching ``where``, by file id, in position order."""

    statement = (
        select(
            ItemFilePartRow.item_file_id,
            ItemFilePartRow.path,
            ItemFilePartRow.role,
            ItemFilePartRow.size,
            ItemFilePartRow.position,
            ItemFilePartRow.missing,
            ItemFilePartRow.missing_since,
        )
        .join(ItemFileRow, ItemFileRow.id == ItemFilePartRow.item_file_id)
        .where(*where)
        .order_by(ItemFilePartRow.item_file_id, ItemFilePartRow.position)
    )
    parts: dict[int, list[ItemFilePart]] = {}
    for row in session.execute(statement).all():
        # The column is written only from ``PartRole`` values.
        parts.setdefault(row.item_file_id, []).append(
            ItemFilePart(
                row.path,
                cast(PartRole, row.role),
                row.size,
                row.position,
                row.missing,
                _utc(row.missing_since),
            )
        )
    return parts


def _utc(stored: datetime | None) -> datetime | None:
    return None if stored is None else stored.replace(tzinfo=UTC)


def _naive(moment: datetime | None) -> datetime | None:
    return None if moment is None else moment.astimezone(UTC).replace(tzinfo=None)


def holds_path(path: str) -> ColumnElement[bool]:
    """Whether an item file has a part at ``path``."""

    # Aliased so a query that already reads the parts does not correlate it.
    part = aliased(ItemFilePartRow)
    return ItemFileRow.id.in_(select(part.item_file_id).where(part.path == path))


def _read_files(session: Session, *where: ColumnElement[bool]) -> tuple[ItemFile, ...]:
    """Files as columns rather than mapped rows, each with its parts.

    Every whole-library list reads every file; hydrating a row object for
    each was most of that read on a large library. One statement, so a file
    and its parts are of the same moment without a transaction around them.
    """

    statement = (
        select(
            ItemFileRow.id,
            ItemFileRow.owner,
            ItemFileRow.target_key,
            ItemFileRow.item_key,
            ItemFileRow.path,
            ItemFileRow.quality_definition_id,
            ItemFileRow.revision_version,
            ItemFileRow.revision_real,
            ItemFileRow.revision_is_repack,
            ItemFileRow.size,
            ItemFileRow.format_score,
            ItemFileRow.release_title,
            ItemFileRow.acquisition_id,
            ItemFileRow.added,
            ItemFilePartRow.path.label("part_path"),
            ItemFilePartRow.role.label("part_role"),
            ItemFilePartRow.size.label("part_size"),
            ItemFilePartRow.position.label("part_position"),
            ItemFilePartRow.missing.label("part_missing"),
            ItemFilePartRow.missing_since.label("part_missing_since"),
        )
        .outerjoin(ItemFilePartRow, ItemFilePartRow.item_file_id == ItemFileRow.id)
        .where(*where)
        .order_by(ItemFileRow.id, ItemFilePartRow.position)
    )
    targets: dict[tuple[str, str], LibraryTarget] = {}
    files: list[ItemFile] = []
    for _, rows in groupby(session.execute(statement), key=attrgetter("id")):
        held = list(rows)
        row = held[0]
        files.append(
            ItemFile(
                row.id,
                targets.get((row.owner, row.target_key))
                or targets.setdefault(
                    (row.owner, row.target_key), LibraryTarget(row.owner, row.target_key)
                ),
                row.item_key,
                row.path,
                row.quality_definition_id,
                Revision(row.revision_version, row.revision_real, row.revision_is_repack),
                row.size,
                row.format_score,
                row.release_title,
                row.acquisition_id,
                _utc(row.added),
                tuple(
                    # The column is written only from ``PartRole`` values.
                    ItemFilePart(
                        part.part_path,
                        cast(PartRole, part.part_role),
                        part.part_size,
                        part.part_position,
                        part.part_missing,
                        _utc(part.part_missing_since),
                    )
                    for part in held
                    if part.part_path is not None
                ),
            )
        )
    return tuple(files)


class ItemFileStore:
    """One present file per item, keyed on opaque owner/target/item strings."""

    def __init__(
        self, engine: Engine, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._engine = engine
        self._clock = clock
        # Every file, reused until a write to ``item_files`` moves its counter.
        self._held = HeldByTarget(engine, ITEM_FILES, _read_present, _assembled)

    def record(self, item_file: ItemFile) -> ItemFile:
        """Write the present file, replacing whatever the item had before.

        Its parts replace the stored ones where they differ. Without parts,
        ``path`` and ``size`` are the one primary part.

        An import is the item's new truth rather than an addition to it, so
        this is one operation instead of an add-or-replace pair the callers
        would each have to choose between.

        The file's compatibility id is projected in the same transaction
        (ADR-0025 Decision 4). Replacing a file keeps that id: upstream numbers
        the file of an episode, and a tool that cached the id is still looking
        at the same episode's file.
        """

        parts = tuple(sorted(item_file.parts, key=lambda part: part.position)) or (
            ItemFilePart(item_file.path, "primary", item_file.size),
        )
        path, size = header_of(parts)
        with store_session(self._engine) as session, session.begin():
            row = session.scalar(
                select(ItemFileRow).where(*self._match(item_file.target, item_file.item_key))
            )
            if row is None:
                row = ItemFileRow(
                    owner=item_file.target.owner,
                    target_key=item_file.target.key,
                    item_key=item_file.item_key,
                )
                session.add(row)
            row.path = path
            row.quality_definition_id = item_file.quality
            row.revision_version = item_file.revision.version
            row.revision_real = item_file.revision.real
            row.revision_is_repack = item_file.revision.is_repack
            row.size = size
            row.format_score = item_file.format_score
            row.release_title = item_file.release_title
            row.acquisition_id = item_file.acquisition_id
            if item_file.added is not None:
                row.added = _naive(item_file.added)
            session.flush()
            # Rewriting equal parts would move the change counters, and a
            # repeated import would make every reader read every target again.
            stored = read_parts(session, ItemFileRow.id == row.id).get(row.id, [])
            if tuple(stored) != parts:
                session.execute(
                    delete(ItemFilePartRow).where(ItemFilePartRow.item_file_id == row.id)
                )
                session.add_all(
                    ItemFilePartRow(
                        item_file_id=row.id,
                        position=part.position,
                        path=part.path,
                        role=part.role,
                        size=part.size,
                        missing=part.missing,
                        missing_since=_naive(part.missing_since),
                    )
                    for part in parts
                )
                session.flush()
            project_item_file(
                session,
                native_target_key(item_file.target.owner, item_file.target.key),
                item_file.item_key,
            )
            return _read_files(session, ItemFileRow.id == row.id)[0]

    def mark_parts_missing(
        self,
        target: LibraryTarget,
        item_key: str,
        missing_paths: Collection[str],
        *,
        lost: bool = True,
    ) -> bool:
        """Flag the parts at ``missing_paths`` and clear every other part's flag.

        Only a flag that differs is written, since any write makes readers read
        the target again. A part newly flagged keeps the time of it, unless it was
        not ``lost`` but deleted on request: with no time it is never due a
        repair. The header keeps its path and size. Returns whether a flag changed.
        """

        with store_session(self._engine) as session, session.begin():
            row = session.scalar(select(ItemFileRow).where(*self._match(target, item_key)))
            if row is None:
                raise LookupError("no file is recorded for this item")
            changed = False
            for part in session.scalars(
                select(ItemFilePartRow).where(ItemFilePartRow.item_file_id == row.id)
            ):
                missing = part.path in missing_paths
                if part.missing != missing:
                    part.missing = missing
                    part.missing_since = _naive(self._clock()) if missing and lost else None
                    changed = True
            return changed

    def forget(self, target: LibraryTarget, item_key: str) -> None:
        with store_session(self._engine) as session, session.begin():
            deleted = cast(
                "CursorResult[Any]",
                session.execute(delete(ItemFileRow).where(*self._match(target, item_key))),
            )
            if deleted.rowcount == 0:
                raise LookupError("no file is recorded for this item")
            retire_item_file(session, native_target_key(target.owner, target.key), item_key)

    def forget_target(self, target: LibraryTarget) -> None:
        """Drop every file of one target; a target with none is not an error."""

        with store_session(self._engine) as session, session.begin():
            session.execute(
                delete(ItemFileRow).where(
                    ItemFileRow.owner == target.owner,
                    ItemFileRow.target_key == target.key,
                )
            )
            retire_item_files(session, native_target_key(target.owner, target.key))

    def get(self, target: LibraryTarget, item_key: str) -> ItemFile | None:
        """The present file, or None: an item without one is normal, not missing."""

        with store_session(self._engine) as session:
            return next(iter(_read_files(session, *self._match(target, item_key))), None)

    def targets_at(self, path: str) -> tuple[LibraryTarget, ...]:
        """Every target with a present file that has a part at ``path``.

        Nothing stops two targets from recording one path — the table is unique
        on owner/target/item, not on path — so an import that is about to
        replace a file has to ask who owns what is there before it does. String
        equality is the right comparison because every recorded path was
        written by the same destination naming this asks on behalf of.
        """

        holders = self.holders_at_each((path,)).get(path, ())
        return tuple(dict.fromkeys(target for target, _item_key in holders))

    def holders_at_each(
        self, paths: Sequence[str]
    ) -> Mapping[str, tuple[tuple[LibraryTarget, str], ...]]:
        """The (target, item) of every record with a part at each path, asked at
        once and without reading the records. A path nobody records is absent."""

        with store_session(self._engine) as session:
            rows = session.execute(
                select(
                    ItemFilePartRow.path,
                    ItemFileRow.owner,
                    ItemFileRow.target_key,
                    ItemFileRow.item_key,
                )
                .join(ItemFileRow, ItemFileRow.id == ItemFilePartRow.item_file_id)
                .where(ItemFilePartRow.path.in_(paths))
                .distinct()
                .order_by(ItemFileRow.owner, ItemFileRow.target_key, ItemFileRow.item_key)
            ).all()
        found: dict[str, list[tuple[LibraryTarget, str]]] = {}
        for path, owner, target_key, item_key in rows:
            found.setdefault(path, []).append((LibraryTarget(owner, target_key), item_key))
        return {path: tuple(holders) for path, holders in found.items()}

    def at_path(self, path: str) -> tuple[ItemFile, ...]:
        """Every item file record with a part at ``path``, ordered by record id."""

        with store_session(self._engine) as session:
            return _read_files(session, holds_path(path))

    def list(
        self, target: LibraryTarget | None = None, *, owner: str | None = None
    ) -> tuple[ItemFile, ...]:
        """One target's files, one owner's, or every file, in record order."""

        if target is not None:
            with store_session(self._engine) as session:
                return _read_files(
                    session,
                    ItemFileRow.owner == target.owner,
                    ItemFileRow.target_key == target.key,
                )
        files = self._held().files
        if owner is None:
            return files
        return tuple(item_file for item_file in files if item_file.target.owner == owner)

    def present(self, owner: str | None = None) -> Mapping[LibraryTarget, Mapping[str, ItemFile]]:
        """Every present file, or one owner's, grouped by target and item.

        Shared with every other caller, so it must not be changed.
        """

        by_target = self._held().by_target
        if owner is None:
            return by_target
        return {target: files for target, files in by_target.items() if target.owner == owner}

    @staticmethod
    def _match(target: LibraryTarget, item_key: str) -> tuple[ColumnElement[bool], ...]:
        return (
            ItemFileRow.owner == target.owner,
            ItemFileRow.target_key == target.key,
            ItemFileRow.item_key == item_key,
        )
