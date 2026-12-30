"""Repair series catalogs an unchecked refresh damaged.

A catalog refresh once merged whichever provider answered. Where
TVmaze numbers a series differently from the TVDB numbering an imported series
carries, the same episodes were added a second time under TVmaze keys, most of
them monitored; and every matched episode lost the absolute number TVmaze does
not supply.

The repair finds, per series, the episodes ``refresh_duplicates`` names
(judging the series' stored listing as a refresh now would) and removes the ones nothing durable refers to: no file, no live or grabbed
acquisition, no search in flight, no blocklist entry. A failed acquisition
that never got a release, and a finished search operation, are leftovers of
the sweep searching the duplicate, not references: they go with it when they
name nothing else. A duplicate something does refer to is kept, unmonitored so
automatic search cannot grab it, and reported. A finished search's job goes
with its operation. A series whose provider keys
disagree with no imported key to say which numbering is right is reported and
left alone.

Given an earlier Solarr database of the same library (an import of the same
upstream snapshot), it also puts back absolute numbers the live catalog lost,
for episodes both hold under the same key; it never overwrites a different
live number and reports such conflicts. Air dates are only compared: see
``SeriesRepair.dates_differ``.

It is a dry run unless applied, applies everything in one transaction, and a
second run finds nothing more to do. It runs offline: the CLI holds the
database lease, so the host must be stopped. The source database is opened
read-only and never migrated, so it must be at a schema this version reads; an
older one is refused before anything is written.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import cast

from sqlalchemy import Engine, create_engine, delete, select
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from solarr.media import EpisodeRecord, LibraryTarget, TvRecord, with_episodes
from solarr.media.tv_catalog import catalog_numbering, item_key_namespaces, refresh_duplicates
from solarr.queue import AcquisitionState
from solarr.storage.database import LibraryStore
from solarr.storage.details import ItemMonitoring, ItemMonitoringStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.schema import (
    AcquisitionHistoryRow,
    AcquisitionItemRow,
    AcquisitionRow,
    ItemFileRow,
    ItemMonitoringRow,
    JobRow,
    ReleaseBlocklistRow,
    SearchOperationRow,
    SearchReservationRow,
    SearchSweepItemRow,
)
from solarr.system.jobs import TERMINAL_JOB_STATES

__all__ = ["EpisodeNote", "SeriesRepair", "open_source_database", "repair_catalogs"]


@dataclass(frozen=True, slots=True)
class EpisodeNote:
    """One episode the repair names, readable without decoding its key."""

    key: str
    season: int
    number: int
    detail: str = ""


@dataclass(frozen=True, slots=True)
class SeriesRepair:
    """What the repair removes, keeps, restores or cannot decide for one series."""

    target: LibraryTarget
    title: str
    numbering: str | None
    #: How the stored listing was judged, which decides what is a duplicate.
    basis: str = ""
    #: Duplicates nothing durable refers to.
    removed: tuple[EpisodeNote, ...] = ()
    #: Duplicates a file, live acquisition, search or blocklist entry refers to;
    #: kept, and unmonitored.
    kept: tuple[EpisodeNote, ...] = ()
    #: Of ``kept``, those this run unmonitors (the rest already were).
    unmonitored: tuple[EpisodeNote, ...] = ()
    #: Episodes in another numbering the stored, agreeing listing adds beyond
    #: the catalog's own run: genuinely new ones, left alone.
    new: int = 0
    #: Leftover failed acquisitions and finished search operations removed with
    #: the duplicates they named.
    acquisitions: tuple[int, ...] = ()
    searches: tuple[str, ...] = ()
    #: Absolute numbers put back from the source database.
    restored: tuple[EpisodeNote, ...] = ()
    #: Absolute numbers the source gives that were not put back, and why.
    conflicts: tuple[EpisodeNote, ...] = ()
    #: Episodes both databases date, on different days, and episodes only the
    #: source dates. Reported, never changed: the importer stores no air dates,
    #: so an import's are absent rather than right, and the live ones come from
    #: the provider.
    dates_differ: int = 0
    dates_only_in_source: int = 0
    #: Why the series was left alone, when it was.
    skipped: str = ""

    @property
    def changes(self) -> bool:
        return bool(self.removed or self.unmonitored or self.restored)


@dataclass
class _Leftovers:
    """Rows that name items but are not references when every item they name goes."""

    acquisitions: dict[int, tuple[str, frozenset[str]]] = field(
        default_factory=dict[int, tuple[str, frozenset[str]]]
    )
    searches: dict[str, tuple[str, frozenset[str]]] = field(
        default_factory=dict[str, tuple[str, frozenset[str]]]
    )


def open_source_database(path: Path) -> Engine:
    """An earlier Solarr database, read-only; it is never migrated or written."""

    if not path.is_file():
        raise ValueError(f"no database at {path}")
    return create_engine(f"sqlite+pysqlite:///file:{path.resolve()}?mode=ro&uri=true")


def repair_catalogs(
    engine: Engine,
    *,
    owner: str = "tv",
    apply: bool = False,
    source: Engine | None = None,
) -> tuple[SeriesRepair, ...]:
    """Every series the repair would change or report, changed when ``apply``."""

    library = LibraryStore(engine=engine)
    flags: dict[tuple[str, str], bool] = {
        (state.target.key, state.item_key): state.monitored
        for state in ItemMonitoringStore(engine).list()
        if state.target.owner == owner
    }
    referenced, leftovers = _references(engine, owner)
    earlier: dict[str, TvRecord] = {}
    if source is not None:
        try:
            earlier = {
                record.target.key: record
                for record in LibraryStore(engine=source).tv_records(owner)
            }
        except DatabaseError as error:
            raise ValueError(
                "cannot read the --restore-from database; it must be a copy at this "
                f"version's schema (migrate a copy with any offline command): {error.orig}"
            ) from error
    listings = TargetMetadataStore(engine)
    repairs: list[SeriesRepair] = []
    updated: dict[LibraryTarget, TvRecord] = {}
    for record in library.tv_records(owner):
        target = record.target
        try:
            numbering = catalog_numbering(record)
            stored = listings.get(target)
            listing = stored.result if stored is not None else None
            duplicates, basis = refresh_duplicates(record, listing)
        except ValueError as error:
            repairs.append(SeriesRepair(target, record.title, None, skipped=str(error)))
            continue
        removable, acquisitions, searches = _removable(
            target.key, duplicates, referenced.get(target.key, frozenset()), leftovers
        )
        kept = tuple(episode for episode in duplicates if episode.item.key not in removable)
        repair = SeriesRepair(
            target,
            record.title,
            numbering,
            basis=basis,
            removed=tuple(_note(e) for e in duplicates if e.item.key in removable),
            kept=tuple(_note(e) for e in kept),
            # An item with no flag reads as monitored natively.
            unmonitored=tuple(_note(e) for e in kept if flags.get((target.key, e.item.key), True)),
            new=_new_count(record, numbering, duplicates) if numbering is not None else 0,
            acquisitions=acquisitions,
            searches=searches,
        )
        episodes = tuple(e for e in record.episodes if e.item.key not in removable)
        held = earlier.get(target.key)
        if held is not None:
            episodes, repair = _restore(episodes, held, repair)
        if repair.changes or repair.kept or repair.new or repair.conflicts or repair.dates_differ:
            repairs.append(repair)
        if episodes != record.episodes:
            updated[target] = with_episodes(record, episodes)
    if apply:
        _apply(engine, library, repairs, updated)
    return tuple(repairs)


def _note(episode: EpisodeRecord, detail: str = "") -> EpisodeNote:
    return EpisodeNote(episode.item.key, episode.season, episode.number, detail)


def _new_count(record: TvRecord, numbering: str, duplicates: tuple[EpisodeRecord, ...]) -> int:
    duplicate_keys = {episode.item.key for episode in duplicates}
    return sum(
        1
        for episode in record.episodes
        if (namespaces := item_key_namespaces(episode.item.key)) is not None
        and namespaces != frozenset({numbering})
        and episode.item.key not in duplicate_keys
    )


def _removable(
    target_key: str,
    duplicates: tuple[EpisodeRecord, ...],
    referenced: frozenset[str],
    leftovers: _Leftovers,
) -> tuple[frozenset[str], tuple[int, ...], tuple[str, ...]]:
    """The duplicates that can go, and the leftover rows that go with them.

    A leftover row naming any item that stays is a reference to all it names,
    so the set shrinks until it is stable.
    """

    removable = {episode.item.key for episode in duplicates} - referenced
    while True:
        blocking = {
            key
            for owner_key, keys in (
                *leftovers.acquisitions.values(),
                *leftovers.searches.values(),
            )
            if owner_key == target_key and keys & removable and not keys <= removable
            for key in keys
        }
        if not blocking & removable:
            break
        removable -= blocking
    acquisitions = tuple(
        sorted(
            identifier
            for identifier, (owner_key, keys) in leftovers.acquisitions.items()
            if owner_key == target_key and keys and keys <= removable
        )
    )
    searches = tuple(
        sorted(
            identifier
            for identifier, (owner_key, keys) in leftovers.searches.items()
            if owner_key == target_key and keys and keys <= removable
        )
    )
    return frozenset(removable), acquisitions, searches


def _restore(
    episodes: tuple[EpisodeRecord, ...], earlier: TvRecord, repair: SeriesRepair
) -> tuple[tuple[EpisodeRecord, ...], SeriesRepair]:
    """Put back absolute numbers the live catalog lost, where nothing else holds them."""

    source = {episode.item.key: episode for episode in earlier.episodes}
    taken = {
        (episode.season, number) for episode in episodes for number in episode.absolute_numbers
    }
    restored: list[EpisodeNote] = []
    conflicts: list[EpisodeNote] = []
    differ = only_source = 0
    result: list[EpisodeRecord] = []
    for episode in episodes:
        before = source.get(episode.item.key)
        if before is None:
            result.append(episode)
            continue
        if before.air_date is not None:
            if episode.air_date is None:
                only_source += 1
            elif episode.air_date != before.air_date:
                differ += 1
        wanted = before.absolute_numbers
        if not wanted or episode.absolute_numbers == wanted:
            result.append(episode)
            continue
        numbers = ", ".join(str(number) for number in wanted)
        if episode.absolute_numbers:
            live = ", ".join(str(number) for number in episode.absolute_numbers)
            conflicts.append(_note(episode, f"source {numbers}, live {live}"))
            result.append(episode)
            continue
        clash = [number for number in wanted if (episode.season, number) in taken]
        if clash:
            conflicts.append(_note(episode, f"source {numbers}, already held by another episode"))
            result.append(episode)
            continue
        taken.update((episode.season, number) for number in wanted)
        restored.append(_note(episode, numbers))
        result.append(replace(episode, absolute_numbers=wanted))
    return tuple(result), replace(
        repair,
        restored=tuple(restored),
        conflicts=tuple(conflicts),
        dates_differ=differ,
        dates_only_in_source=only_source,
    )


def _apply(
    engine: Engine,
    library: LibraryStore,
    repairs: list[SeriesRepair],
    updated: dict[LibraryTarget, TvRecord],
) -> None:
    monitoring = ItemMonitoringStore(engine)
    with Session(engine) as session, session.begin():
        for record in updated.values():
            library._replace_tv(session, record)
        for repair in repairs:
            target = repair.target
            removed = [note.key for note in repair.removed]
            if removed:
                for table in (ItemMonitoringRow, SearchSweepItemRow):
                    session.execute(
                        delete(table).where(
                            table.owner == target.owner,
                            table.target_key == target.key,
                            table.item_key.in_(removed),
                        )
                    )
            if repair.acquisitions:
                # History is never cascaded with its acquisition; it names
                # only what is being removed, so it goes too.
                session.execute(
                    delete(AcquisitionHistoryRow).where(
                        AcquisitionHistoryRow.acquisition_id.in_(repair.acquisitions)
                    )
                )
                session.execute(
                    delete(AcquisitionRow).where(AcquisitionRow.id.in_(repair.acquisitions))
                )
            if repair.searches:
                # The job is the operation's parent; deleting it cascades to
                # the operation and its reservations.
                jobs = select(SearchOperationRow.job_id).where(
                    SearchOperationRow.id.in_(repair.searches)
                )
                session.execute(delete(JobRow).where(JobRow.id.in_(jobs.scalar_subquery())))
            for note in repair.unmonitored:
                monitoring._record(session, ItemMonitoring(target, note.key, False))


def _references(engine: Engine, owner: str) -> tuple[dict[str, frozenset[str]], _Leftovers]:
    """Per target key, the item keys something durable names; and the leftover rows.

    References: item files, acquisitions that grabbed or imported or got a
    release or a transfer, search reservations and unfinished search
    operations, blocklist entries. Leftovers: failed acquisitions that never
    got a release or a transfer, and finished search operations.
    """

    found: defaultdict[str, set[str]] = defaultdict(set)
    leftovers = _Leftovers()
    with Session(engine) as session:
        for target_key, item_key in session.execute(
            select(ItemFileRow.target_key, ItemFileRow.item_key).where(ItemFileRow.owner == owner)
        ):
            found[target_key].add(item_key)
        for target_key, item_key in session.execute(
            select(SearchReservationRow.target_key, SearchReservationRow.item_key).where(
                SearchReservationRow.owner == owner
            )
        ):
            found[target_key].add(item_key)
        acquired: defaultdict[int, set[str]] = defaultdict(set)
        heads: dict[int, tuple[str, bool]] = {}
        for row, item_key in session.execute(
            select(AcquisitionRow, AcquisitionItemRow.item_key)
            .join(AcquisitionItemRow, AcquisitionItemRow.acquisition_id == AcquisitionRow.id)
            .where(AcquisitionRow.owner == owner)
        ):
            acquired[row.id].add(item_key)
            heads[row.id] = (
                row.target_key,
                row.state == AcquisitionState.FAILED.value
                and row.release_title is None
                and row.handle is None
                and row.download_client_key is None,
            )
        for identifier, keys in acquired.items():
            target_key, leftover = heads[identifier]
            if leftover:
                leftovers.acquisitions[identifier] = (target_key, frozenset(keys))
            else:
                found[target_key].update(keys)
        terminal = tuple(state.value for state in TERMINAL_JOB_STATES)
        for identifier, target_key, encoded, state in session.execute(
            select(
                SearchOperationRow.id,
                SearchOperationRow.target_key,
                SearchOperationRow.item_keys_json,
                JobRow.state,
            )
            .join(JobRow, JobRow.id == SearchOperationRow.job_id)
            .where(SearchOperationRow.owner == owner)
        ):
            keys = frozenset(_keys(encoded))
            if state in terminal:
                leftovers.searches[identifier] = (target_key, keys)
            else:
                found[target_key].update(keys)
        for target_key, encoded in session.execute(
            select(ReleaseBlocklistRow.target_key, ReleaseBlocklistRow.item_keys_json).where(
                ReleaseBlocklistRow.owner == owner
            )
        ):
            found[target_key].update(_keys(encoded))
    return {target_key: frozenset(keys) for target_key, keys in found.items()}, leftovers


def _keys(encoded: str) -> list[str]:
    decoded: object = json.loads(encoded)
    if not isinstance(decoded, list):
        return []
    return [key for key in cast("list[object]", decoded) if isinstance(key, str)]
