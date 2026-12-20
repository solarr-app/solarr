"""Trigger-kept change counters that say whether a held read is still current.

Each counter is one row of ``catalog_generation``, advanced by triggers in the
writer's own transaction, so a write from any connection or process moves it. A reader that holds a
value built at one count can reuse it
until the count moves.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from threading import Lock

from sqlalchemy import ColumnElement, Engine, select, tuple_
from sqlalchemy.orm import InstrumentedAttribute, Session

from solarr.media import LibraryTarget
from solarr.transaction import holds_uncommitted

from .schema import CatalogGenerationRow, TargetRevisionRow
from .snapshot import read_snapshot

#: The catalog tables every media module is built from (migration 0038).
CATALOG = 1
#: Stored target metadata, ``target_metadata`` (migration 0039).
METADATA = 2
#: Present item files, ``item_files`` (migration 0041).
ITEM_FILES = 3
#: Host-owned target details, ``target_details`` (migration 0041).
TARGET_DETAILS = 4
#: Recorded item monitoring flags, ``item_monitoring`` (migration 0041).
ITEM_MONITORING = 5
#: Per-target change stamps, ``target_revisions`` (migration 0051, ADR-0079).
TARGET_REVISIONS = 6

#: Past this many changed targets a held read reads everything again: one
#: query for the whole table is then cheaper than chunks of keys.
PATCH_LIMIT = 1000
#: Targets per ``IN`` clause when only the changed ones are read.
_CHUNK = 500


def read_generation(session: Session, counter: int) -> int:
    value = session.scalar(
        select(CatalogGenerationRow.generation).where(CatalogGenerationRow.id == counter)
    )
    if value is None:
        raise RuntimeError(f"change counter {counter} is missing; migrate the database")
    return value


class HeldRead[T]:
    """One whole-table read, reused until its counter moves.

    The counter and the rows are read in one snapshot, so a held value is
    never newer or older than the count it is kept under. The value is shared
    by every caller and must not be changed by any of them. A value read
    inside an uncommitted host write is not kept: a rollback can reuse its count.
    """

    def __init__(self, engine: Engine, counter: int, read: Callable[[Session], T]) -> None:
        self._engine = engine
        self._counter = counter
        self._read = read
        self._held: tuple[int, T] | None = None
        self._lock = Lock()

    def __call__(self) -> T:
        with self._lock:
            with read_snapshot(self._engine) as session:
                generation = read_generation(session, self._counter)
                if self._held is not None and self._held[0] == generation:
                    return self._held[1]
                value = self._read(session)
            if not holds_uncommitted(self._engine):
                self._held = (generation, value)
            return value


def changed_targets(session: Session, since: int, now: int) -> frozenset[LibraryTarget] | None:
    """Targets stamped after revision ``since``, or None to read everything.

    A stamp moves with any row about the target, in any of the tables
    migration 0051 watches, so a reader holding a read as of ``since`` that
    reads these targets again holds the whole table as of ``now``, the
    revision read in the same snapshot. None past :data:`PATCH_LIMIT`, and
    when ``now`` is behind ``since``: the database is not the one the read
    was held from (a restored copy), so no stamp can be trusted.
    """

    if now < since:
        return None
    rows = session.execute(
        select(TargetRevisionRow.owner, TargetRevisionRow.target_key)
        .where(TargetRevisionRow.revision > since)
        .limit(PATCH_LIMIT + 1)
    ).all()
    if len(rows) > PATCH_LIMIT:
        return None
    return frozenset(LibraryTarget(owner, key) for owner, key in rows)


def target_conditions(
    targets: Collection[LibraryTarget] | None,
    owner: InstrumentedAttribute[str],
    key: InstrumentedAttribute[str],
) -> Iterator[tuple[ColumnElement[bool], ...]]:
    """The conditions of each query reading ``targets``' rows.

    No condition, once, for every row; otherwise ``(owner, key) IN (...)``
    over a bounded number of targets at a time.
    """

    if targets is None:
        yield ()
        return
    ordered = sorted(targets, key=lambda target: (target.owner, target.key))
    for start in range(0, len(ordered), _CHUNK):
        yield (
            tuple_(owner, key).in_(
                [(target.owner, target.key) for target in ordered[start : start + _CHUNK]]
            ),
        )


@dataclass(frozen=True, slots=True)
class _HeldEntries[V, T]:
    generation: int
    revision: int
    entries: dict[LibraryTarget, tuple[int, V]]
    value: T


class HeldByTarget[V, T]:
    """A whole-table read held per target, read again per changed target.

    ``read`` answers each target's value and the id of its first row, for the
    targets it is given or, given None, for every target with rows; a target
    with no rows is left out. ``assemble`` builds the shared value from the
    entries in first-row order, which is the order a whole read gives, so a
    patched value equals a fresh one. When the counter moves, only the targets
    stamped since the held read are read again (ADR-0079). The counters, the
    stamps and the rows are read in one snapshot; a value read inside an
    uncommitted host write is not kept.
    """

    def __init__(
        self,
        engine: Engine,
        counter: int,
        read: Callable[
            [Session, Collection[LibraryTarget] | None], Mapping[LibraryTarget, tuple[int, V]]
        ],
        assemble: Callable[[Sequence[tuple[LibraryTarget, V]]], T],
    ) -> None:
        self._engine = engine
        self._counter = counter
        self._read = read
        self._assemble = assemble
        self._held: _HeldEntries[V, T] | None = None
        self._lock = Lock()

    def __call__(self) -> T:
        with self._lock:
            held = self._held
            with read_snapshot(self._engine) as session:
                generation = read_generation(session, self._counter)
                if held is not None and held.generation == generation:
                    return held.value
                revision = read_generation(session, TARGET_REVISIONS)
                changed = (
                    None if held is None else changed_targets(session, held.revision, revision)
                )
                if held is None or changed is None:
                    entries = dict(self._read(session, None))
                else:
                    entries = dict(held.entries)
                    for target in changed:
                        entries.pop(target, None)
                    entries.update(self._read(session, changed))
            ordered = sorted(entries.items(), key=lambda entry: entry[1][0])
            value = self._assemble([(target, entry[1]) for target, entry in ordered])
            if not holds_uncommitted(self._engine):
                self._held = _HeldEntries(generation, revision, dict(ordered), value)
            return value
