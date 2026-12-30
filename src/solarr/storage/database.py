"""SQLite adapter that rehydrates the Phase 1A module-owned record values."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Lock
from typing import Protocol, cast

from sqlalchemy import Engine, and_, create_engine, delete, event, select, update
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import Session
from sqlalchemy.pool import ConnectionPoolEntry

from solarr.acquisition.contract import HostMediaModule
from solarr.media import (
    AudiobookEdition,
    AudiobookModule,
    AudiobookRecord,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
    MovieModule,
    MovieRecord,
    SceneNumber,
    SceneNumberSource,
    TitleAlias,
    TvModule,
    TvRecord,
    distinct_aliases,
)
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY
from solarr.transaction import holds_uncommitted, store_session
from solarr_parser import InterpretationShape, normalize_title

from .generation import CATALOG, TARGET_REVISIONS, changed_targets, read_generation
from .metadata import alternate_titles, publishers
from .projection import (
    EPISODE,
    MOVIE,
    SERIES,
    allocate_remote_id,
    native_target_key,
    project_items,
    retire_item_files,
    retire_remote_id,
    retire_target,
)
from .schema import (
    AudiobookAuthorRow,
    AudiobookEditionNarratorRow,
    AudiobookEditionRow,
    AudiobookTargetRow,
    CleanupExclusionRow,
    ItemFileRow,
    ItemRow,
    MovieAliasRow,
    MovieEditionAliasRow,
    MovieEditionRow,
    MovieTargetRow,
    ReleaseBlocklistRow,
    RequestRow,
    TargetMetadataRow,
    TargetRow,
    TvAbsoluteLocatorRow,
    TvAliasRow,
    TvEpisodeRow,
    TvRemovedAliasRow,
    TvTargetRow,
)
from .snapshot import read_snapshot
from .tags import drop_target_tags, project_target_tags


def _database_url(path: Path) -> str:
    return f"sqlite+pysqlite:///{path.resolve()}"


def _configure_sqlite(connection: DBAPIConnection, _record: ConnectionPoolEntry) -> None:
    """Configure correctness and short-lived writer coordination per connection.

    SQLite defaults foreign-key enforcement off, and the pragma is scoped to a
    connection rather than to a transaction. WAL persists on the database after
    the first connection; the busy timeout lets concurrent CLI writers wait for
    SQLite's single writer instead of failing immediately.
    """

    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA busy_timeout = 5000")
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.close()


def create_library_engine(path: Path) -> Engine:
    engine = create_engine(_database_url(path))
    event.listen(engine, "connect", _configure_sqlite)
    return engine


def migrate(path: Path) -> None:
    """Upgrade an SQLite database from empty to the current schema."""

    # Alembic pulls in Mako and its own script machinery, which no read or write
    # path needs; importing it here keeps that cost on the migration caller.
    from alembic import command
    from alembic.config import Config

    path.parent.mkdir(parents=True, exist_ok=True)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    config.set_main_option("sqlalchemy.url", _database_url(path))
    command.upgrade(config, "head")


def _grouped[ParentT, ValueT](
    rows: Iterable[tuple[ParentT, ValueT]],
) -> dict[ParentT, tuple[ValueT, ...]]:
    """Collect child rows under their parent id, preserving query order."""

    grouped: dict[ParentT, list[ValueT]] = {}
    for parent, value in rows:
        grouped.setdefault(parent, []).append(value)
    return {parent: tuple(values) for parent, values in grouped.items()}


class _Record(Protocol):
    @property
    def target(self) -> LibraryTarget: ...


class OwnerStorageAdapter(Protocol):
    """Build one owner's media module from a store's persisted records."""

    def __call__(
        self,
        owner: str,
        naming: Mapping[str, str] | None = None,
        *,
        key: str | None = None,
    ) -> HostMediaModule: ...


#: Each record with its target's row id: the owner's every record, or the keys'.
type _ReadRows[RecordT] = Callable[[Session, Collection[str] | None], list[tuple[int, RecordT]]]


@dataclass(frozen=True, slots=True)
class _HeldRecords[RecordT]:
    """One owner's records as of a catalog generation and a target revision."""

    generation: int
    revision: int
    #: Target key -> its row id and record, in row order.
    rows: dict[str, tuple[int, RecordT]]
    records: tuple[RecordT, ...]


class LibraryStore:
    """Persist and reload records without exposing rows to media modules."""

    def __init__(self, path: Path | None = None, *, engine: Engine | None = None) -> None:
        if (path is None) == (engine is None):
            raise ValueError("supply exactly one of path or engine")
        if engine is not None:
            self._engine = engine
        else:
            assert path is not None
            self._engine = create_library_engine(path)
        # Each owner's last whole-library module, the held records it was
        # built from and the naming it was built with. One per owner: a
        # naming change replaces the entry rather than adding one.
        self._whole: dict[
            tuple[str, str], tuple[tuple[object, ...], tuple[tuple[str, str], ...] | None, object]
        ] = {}
        # Each owner's records at a catalog generation, shared by its module
        # and by readers of the records themselves.
        self._records: dict[tuple[str, str], _HeldRecords[object]] = {}
        self._whole_locks: dict[tuple[str, str], Lock] = {}
        self._whole_lock = Lock()
        self._adapters: dict[str, OwnerStorageAdapter] = {}
        self.register_adapter("movie", self.movie_module)
        self.register_adapter("tv", self.tv_module)
        self.register_adapter("audiobook", self.audiobook_module)

    def register_adapter(self, owner: str, adapter: OwnerStorageAdapter) -> None:
        """Register the storage adapter that loads ``owner``'s media module."""

        normalized = owner.strip()
        if not normalized or normalized != owner:
            raise ValueError("owner must be a non-empty trimmed string")
        self._adapters[owner] = adapter

    def module(
        self, owner: str, naming: Mapping[str, str] | None = None, *, key: str | None = None
    ) -> HostMediaModule:
        """Load the registered media module for ``owner``."""

        adapter = self._adapters.get(owner)
        if adapter is None:
            raise LookupError(f"no storage adapter registered for owner {owner!r}")
        return adapter(owner, naming, key=key)

    def close(self) -> None:
        self._engine.dispose()

    def add_movie(self, record: MovieRecord) -> None:
        with store_session(self._engine) as session, session.begin():
            self._add_movie(session, record)

    def add_tv(self, record: TvRecord) -> None:
        with store_session(self._engine) as session, session.begin():
            self._add_tv(session, record)

    def add_audiobook(self, record: AudiobookRecord) -> None:
        with store_session(self._engine) as session, session.begin():
            self._add_audiobook(session, record)

    def _add_movie(self, session: Session, record: MovieRecord) -> None:
        """Add a validated movie using a transaction owned by the caller."""

        MovieModule(record.target.owner, (record,))
        self._require_available(session, record.target)
        self._insert_movie(session, record)

    def _add_tv(self, session: Session, record: TvRecord) -> None:
        """Add a validated series using a transaction owned by the caller."""

        TvModule(record.target.owner, (record,))
        self._require_available(session, record.target)
        self._insert_tv(session, record)

    def _add_audiobook(self, session: Session, record: AudiobookRecord) -> None:
        """Add a validated audiobook using a transaction owned by the caller."""

        AudiobookModule(record.target.owner, (record,))
        self._require_available(session, record.target)
        self._insert_audiobook(session, record)

    def replace_movie(self, record: MovieRecord) -> None:
        """Atomically replace one complete movie aggregate."""

        with store_session(self._engine) as session, session.begin():
            self._replace_movie(session, record)

    def replace_tv(self, record: TvRecord) -> None:
        """Atomically replace one complete series aggregate."""

        with store_session(self._engine) as session, session.begin():
            self._replace_tv(session, record)

    def replace_audiobook(self, record: AudiobookRecord) -> None:
        """Atomically replace one complete audiobook aggregate."""

        with store_session(self._engine) as session, session.begin():
            self._replace_audiobook(session, record)

    def _replace_movie(self, session: Session, record: MovieRecord) -> None:
        """Replace a validated movie using a transaction owned by the caller."""

        MovieModule(record.target.owner, (record,))
        target_id = self._movie_target_id(session, record.target)
        if record.minimum_availability is None:
            # A replacement that states no minimum availability (a refresh, an
            # API edit, a compat re-import without one) keeps the reader's
            # choice (ADR-0060).
            held = session.scalar(
                select(MovieTargetRow.minimum_availability).where(
                    MovieTargetRow.target_id == target_id
                )
            )
            record = replace(record, minimum_availability=_minimum_availability(held))
        session.execute(delete(TargetRow).where(TargetRow.id == target_id))
        session.flush()
        self._insert_movie(session, record)

    def set_minimum_availability(self, target: LibraryTarget, value: str) -> None:
        """Store one movie's minimum availability; an unknown stage is a ValueError."""

        stage = MinimumAvailability(value)
        with store_session(self._engine) as session, session.begin():
            target_id = self._movie_target_id(session, target)
            row = session.get(MovieTargetRow, target_id)
            assert row is not None
            row.minimum_availability = stage.value

    @staticmethod
    def _held_naming_facts(session: Session, target_id: int, record: TvRecord) -> TvRecord:
        """Keep the year and episode titles a replacement does not state.

        Like the origin country, they are provider metadata: an API
        or CLI edit, or a compat re-import, restates the episodes without
        them, and the next refresh restates them.
        """

        if record.year is None:
            year = session.scalar(
                select(TvTargetRow.year).where(TvTargetRow.target_id == target_id)
            )
            record = replace(record, year=year)
        if all(episode.title for episode in record.episodes):
            return record
        held = {
            row.item_key: row.title
            for row in session.execute(
                select(ItemRow.item_key, TvEpisodeRow.title)
                .join(TvEpisodeRow, TvEpisodeRow.item_id == ItemRow.id)
                .where(ItemRow.target_id == target_id)
            ).all()
            if row.title
        }
        return replace(
            record,
            episodes=tuple(
                episode if episode.title else replace(episode, title=held.get(episode.item.key, ""))
                for episode in record.episodes
            ),
        )

    def _replace_tv(self, session: Session, record: TvRecord) -> None:
        """Replace a validated series using a transaction owned by the caller."""

        TvModule(record.target.owner, (record,))
        target_id = self._tv_target_id(session, record.target)
        if not record.original_country:
            # The origin country is provider metadata: a replacement
            # that does not state one (an API or CLI edit, a compat re-import)
            # keeps the held value; the next refresh restates it.
            held = session.scalar(
                select(TvTargetRow.original_country).where(TvTargetRow.target_id == target_id)
            )
            record = replace(record, original_country=held or "")
        if record.removed_aliases is None:
            # Only the alias editor states the removed titles; any
            # other replacement keeps the held ones, less a title it names
            # again as an alias. A replacement that leaves out a title does
            # not remove it: a full series write that omits the aliases field
            # would otherwise hold back every provider title for good.
            named = {normalize_title(alias.title) for alias in record.aliases}
            record = replace(
                record,
                removed_aliases=tuple(
                    TitleAlias(row.title, row.season, row.scene_season)
                    for row in session.execute(
                        select(
                            TvRemovedAliasRow.title,
                            TvRemovedAliasRow.season,
                            TvRemovedAliasRow.scene_season,
                        )
                        .where(TvRemovedAliasRow.target_id == target_id)
                        .order_by(TvRemovedAliasRow.position)
                    )
                    if normalize_title(row.title) not in named
                ),
            )
        if record.scene_numbers is None:
            # Only the scene numbering editor states them; a refresh
            # or another write keeps the held ones of the episodes it still has.
            kept = {episode.item.key for episode in record.episodes}
            record = replace(
                record,
                scene_numbers=tuple(
                    entry
                    for entry in self._held_scene_numbers(session, target_id)
                    if entry.episode in kept
                ),
            )
        record = self._held_naming_facts(session, target_id, record)
        session.execute(delete(TargetRow).where(TargetRow.id == target_id))
        session.flush()
        self._insert_tv(session, record)

    @staticmethod
    def _held_scene_numbers(session: Session, target_id: int) -> tuple[SceneNumber, ...]:
        rows = session.execute(
            select(
                ItemRow.item_key,
                TvEpisodeRow.scene_season,
                TvEpisodeRow.scene_number,
                TvEpisodeRow.scene_absolute,
                TvEpisodeRow.scene_source,
                TvEpisodeRow.scene_unverified,
            )
            .join(TvEpisodeRow, TvEpisodeRow.item_id == ItemRow.id)
            .where(ItemRow.target_id == target_id)
            .order_by(ItemRow.position)
        ).all()
        return tuple(_scene_number(row) for row in rows if _has_scene_number(row))

    def _replace_audiobook(self, session: Session, record: AudiobookRecord) -> None:
        """Replace a validated audiobook using a transaction owned by the caller."""

        AudiobookModule(record.target.owner, (record,))
        target_id = self._audiobook_target_id(session, record.target)
        session.execute(delete(TargetRow).where(TargetRow.id == target_id))
        session.flush()
        self._insert_audiobook(session, record)

    def remove_movie(self, target: LibraryTarget) -> None:
        with store_session(self._engine) as session, session.begin():
            target_id = self._movie_target_id(session, target)
            session.execute(delete(TargetRow).where(TargetRow.id == target_id))
            retire_remote_id(session, MOVIE, native_target_key(target.owner, target.key))
            self._drop_target_facts(session, target)

    def remove_tv(self, target: LibraryTarget) -> None:
        with store_session(self._engine) as session, session.begin():
            target_id = self._tv_target_id(session, target)
            session.execute(delete(TargetRow).where(TargetRow.id == target_id))
            retire_target(session, SERIES, EPISODE, native_target_key(target.owner, target.key))
            self._drop_target_facts(session, target)

    def remove_audiobook(self, target: LibraryTarget) -> None:
        with store_session(self._engine) as session, session.begin():
            target_id = self._audiobook_target_id(session, target)
            session.execute(delete(TargetRow).where(TargetRow.id == target_id))
            self._drop_target_facts(session, target)

    @staticmethod
    def _drop_target_facts(session: Session, target: LibraryTarget) -> None:
        """Forget target-keyed host facts in the transaction that removes the target.

        Item files are keyed on the target's opaque owner and key rather than on
        its row, so nothing in the schema takes them with the target. Doing it
        here rather than leaving each transport to call ``ItemFileStore`` after
        the removal is what makes the omission unrepresentable: a transport that
        forgot the second call left live file projections pointing at a
        deleted target, which is the stale reference
        ADR-0025 Decision 5 exists to prevent, and orphaned rows a later target
        reusing the key would inherit.
        """

        drop_target_tags(session, target)
        session.execute(
            delete(ItemFileRow).where(
                ItemFileRow.owner == target.owner,
                ItemFileRow.target_key == target.key,
            )
        )
        session.execute(
            delete(TargetMetadataRow).where(
                TargetMetadataRow.owner == target.owner,
                TargetMetadataRow.target_key == target.key,
            )
        )
        # A removed target takes its blocklist with it, as upstream's
        # series/movie deletion does (ADR-0046 Decision 1).
        session.execute(
            delete(ReleaseBlocklistRow).where(
                ReleaseBlocklistRow.owner == target.owner,
                ReleaseBlocklistRow.target_key == target.key,
            )
        )
        # A re-added title gets the same key from its external id, so a kept
        # exclusion would hide it from cleanup without anyone choosing that
        # again.
        session.execute(
            delete(CleanupExclusionRow).where(
                CleanupExclusionRow.owner == target.owner,
                CleanupExclusionRow.target_key == target.key,
            )
        )
        retire_item_files(session, native_target_key(target.owner, target.key))
        # A request outlives its title as a record of what was asked. Unlinked
        # for good: the title added again is not the one that was requested.
        session.execute(
            update(RequestRow)
            .where(RequestRow.owner == target.owner, RequestRow.target_key == target.key)
            .values(owner=None, target_key=None)
        )

    def _whole_module[RecordT: _Record, ModuleT](
        self,
        kind: str,
        owner: str,
        naming: Mapping[str, str] | None,
        read: _ReadRows[RecordT],
        build: Callable[[tuple[RecordT, ...]], ModuleT],
        module_type: type[ModuleT],
    ) -> ModuleT:
        """An owner's whole-library module, rebuilt only once the catalog changed.

        Building one reads every record and indexes every title, which was most
        of a Library, Wanted, Calendar or History request. The module
        built last is still the library while the owner's held records are
        the ones it was built from: they are replaced once a target of the
        owner changed (``_held_records``). A built module
        only memoizes derived values afterwards (title indexes, presentations),
        each deterministic and assigned whole, so concurrent readers can share
        it. Each owner
        has its own lock: one owner's rebuild does not hold up another's reads.
        """

        stated = None if naming is None else tuple(sorted(naming.items()))
        # Built under the owner's lock, so a reader of the records alone waits
        # out a rebuild after a catalog write; two readers never build twice.
        with self._owner_lock(kind, owner):
            records, kept = self._held_records(kind, owner, read)
            held = self._whole.get((kind, owner))
            # Built from these very records: held records are replaced only
            # when a target of this owner changed, so a catalog write to the
            # other owner keeps this module too (ADR-0079).
            if (
                held is not None
                and held[0] is records
                and held[1] == stated
                and isinstance(held[2], module_type)
            ):
                return held[2]
            # Built after the snapshot ends, which would otherwise hold back
            # WAL checkpointing for the whole build.
            module = build(records)
            if kept:
                self._whole[kind, owner] = (records, stated, module)
            return module

    def _whole_records[RecordT: _Record](
        self, kind: str, owner: str, read: _ReadRows[RecordT]
    ) -> tuple[RecordT, ...]:
        """An owner's every record, read again only once the catalog changed.

        A compatibility list answers every title on each call; reading the
        records again each time was a fifth of it at ten thousand titles. The records are the ones
        the owner's module is built from.
        """

        with self._owner_lock(kind, owner):
            return self._held_records(kind, owner, read)[0]

    def _owner_lock(self, kind: str, owner: str) -> Lock:
        # Each owner has its own lock: one owner's rebuild does not hold up
        # another's reads.
        with self._whole_lock:
            return self._whole_locks.setdefault((kind, owner), Lock())

    def _held_records[RecordT: _Record](
        self, kind: str, owner: str, read: _ReadRows[RecordT]
    ) -> tuple[tuple[RecordT, ...], bool]:
        """The owner's records, and whether they are kept.

        The caller holds the owner's lock. The generation is read in the
        snapshot the records are read in, so records are never held under a
        newer generation than they reflect. After a catalog write only the
        targets stamped since the held read are read again (ADR-0079),
        and the records stay in target row order, as a whole read gives them.
        Records read inside an uncommitted host write are not kept: a
        rolled-back write can reuse the count.
        """

        with read_snapshot(self._engine) as session:
            generation = read_generation(session, CATALOG)
            held = cast(_HeldRecords[RecordT] | None, self._records.get((kind, owner)))
            if held is not None and held.generation == generation:
                return held.records, True
            revision = read_generation(session, TARGET_REVISIONS)
            changed = None if held is None else changed_targets(session, held.revision, revision)
            keys = None if changed is None else {t.key for t in changed if t.owner == owner}
            if held is not None and keys is not None and not keys:
                # Only other owners' targets changed: the records stand.
                held = _HeldRecords(generation, revision, held.rows, held.records)
                kept = not holds_uncommitted(self._engine)
                if kept:
                    self._records[kind, owner] = cast(_HeldRecords[object], held)
                return held.records, kept
            if held is None or keys is None:
                rows = {
                    record.target.key: (row_id, record) for row_id, record in read(session, None)
                }
            else:
                rows = dict(held.rows)
                for key in keys:
                    rows.pop(key, None)
                rows.update(
                    (record.target.key, (row_id, record)) for row_id, record in read(session, keys)
                )
        ordered = sorted(rows.items(), key=lambda entry: entry[1][0])
        records = tuple(record for _, (_, record) in ordered)
        kept = not holds_uncommitted(self._engine)
        if kept:
            self._records[kind, owner] = _HeldRecords(generation, revision, dict(ordered), records)
        return records, kept

    def movie_record(self, target: LibraryTarget) -> MovieRecord:
        # Loaded alone: a single record must not cost a read of the whole
        # library.
        for record in self._movie_records(target.owner, target.key):
            return record
        raise LookupError("this movie is not in the library")

    def tv_record(self, target: LibraryTarget) -> TvRecord:
        for record in self._tv_records(target.owner, target.key):
            return record
        raise LookupError("this series is not in the library")

    def audiobook_record(self, target: LibraryTarget) -> AudiobookRecord:
        for record in self._audiobook_records(target.owner, target.key):
            return record
        raise LookupError("this audiobook is not in the library")

    def movie_module(
        self, owner: str, naming: Mapping[str, str] | None = None, *, key: str | None = None
    ) -> MovieModule:
        """This owner's module, or one holding only the record under ``key``.

        Stored records were validated when written, so the module defers its
        title bindings until a release is matched.
        """

        if key is not None:
            return MovieModule(owner, self._movie_records(owner, key), naming, index_titles=False)
        return self._whole_module(
            "movie",
            owner,
            naming,
            self._whole_movie_read(owner),
            lambda records: MovieModule(owner, records, naming, index_titles=False),
            MovieModule,
        )

    def movie_records(self, owner: str) -> tuple[MovieRecord, ...]:
        return self._whole_records("movie", owner, self._whole_movie_read(owner))

    def _whole_movie_read(self, owner: str) -> _ReadRows[MovieRecord]:
        return lambda session, keys: self._read_movie_rows(session, owner, keys)

    def _movie_records(self, owner: str, key: str) -> tuple[MovieRecord, ...]:
        """Only the record under ``key``."""

        with read_snapshot(self._engine) as session:
            return self._read_movie_records(session, owner, key)

    @staticmethod
    def _read_movie_records(
        session: Session, owner: str, key: str | None
    ) -> tuple[MovieRecord, ...]:
        keys = None if key is None else (key,)
        return tuple(record for _, record in LibraryStore._read_movie_rows(session, owner, keys))

    @staticmethod
    def _read_movie_rows(
        session: Session, owner: str, keys: Collection[str] | None
    ) -> list[tuple[int, MovieRecord]]:
        """Each record with its target's row id: every one of the owner's, or ``keys``'."""

        selected = TargetRow.owner == owner
        if keys is not None:
            selected = and_(selected, TargetRow.target_key.in_(sorted(keys)))
        target_ids = (
            select(TargetRow.id)
            .join(MovieTargetRow, MovieTargetRow.target_id == TargetRow.id)
            .where(selected)
        )
        targets = session.execute(
            select(
                TargetRow.id,
                TargetRow.target_key,
                MovieTargetRow.title,
                MovieTargetRow.year,
                MovieTargetRow.tmdb_id,
                MovieTargetRow.imdb_id,
                MovieTargetRow.minimum_availability,
            )
            .join(MovieTargetRow, MovieTargetRow.target_id == TargetRow.id)
            .where(selected)
            .order_by(TargetRow.id)
        ).all()
        aliases = _grouped(
            (row.target_id, row.title)
            for row in session.execute(
                select(MovieAliasRow.target_id, MovieAliasRow.title)
                .where(MovieAliasRow.target_id.in_(target_ids))
                .order_by(MovieAliasRow.position)
            ).all()
        )
        editions = _grouped(
            (row.target_id, row)
            for row in session.execute(
                select(
                    ItemRow.target_id,
                    ItemRow.id,
                    ItemRow.item_key,
                    MovieEditionRow.is_default,
                )
                .join(MovieEditionRow, MovieEditionRow.item_id == ItemRow.id)
                .where(ItemRow.target_id.in_(target_ids))
                .order_by(ItemRow.position)
            ).all()
        )
        edition_aliases = _grouped(
            (row.item_id, row.title)
            for row in session.execute(
                select(MovieEditionAliasRow.item_id, MovieEditionAliasRow.title)
                .where(
                    MovieEditionAliasRow.item_id.in_(
                        select(ItemRow.id).where(ItemRow.target_id.in_(target_ids))
                    )
                )
                .order_by(MovieEditionAliasRow.position)
            ).all()
        )
        records: list[tuple[int, MovieRecord]] = []
        for row in targets:
            target = LibraryTarget(owner, row.target_key)
            records.append(
                (
                    row.id,
                    MovieRecord(
                        target,
                        row.title,
                        aliases.get(row.id, ()),
                        row.year,
                        tuple(
                            MovieEdition(
                                MediaItem(target, edition.item_key),
                                edition_aliases.get(edition.id, ()),
                                edition.is_default,
                            )
                            for edition in editions.get(row.id, ())
                        ),
                        row.tmdb_id,
                        row.imdb_id,
                        _minimum_availability(row.minimum_availability),
                    ),
                )
            )
        return records

    def movie_keys_by_tmdb(self, owner: str, tmdb_id: int) -> tuple[str, ...]:
        """Keys of every movie this owner holds under one TMDB id, oldest first."""

        with store_session(self._engine) as session:
            return tuple(
                session.scalars(
                    select(TargetRow.target_key)
                    .join(MovieTargetRow, MovieTargetRow.target_id == TargetRow.id)
                    .where(TargetRow.owner == owner, MovieTargetRow.tmdb_id == tmdb_id)
                    .order_by(TargetRow.id)
                ).all()
            )

    def tv_keys_by_tvdb(self, owner: str, tvdb_id: int) -> tuple[str, ...]:
        """Keys of every series this owner holds under one TVDB id, oldest first."""

        with store_session(self._engine) as session:
            return tuple(
                session.scalars(
                    select(TargetRow.target_key)
                    .join(TvTargetRow, TvTargetRow.target_id == TargetRow.id)
                    .where(TargetRow.owner == owner, TvTargetRow.tvdb_id == tvdb_id)
                    .order_by(TargetRow.id)
                ).all()
            )

    def tv_module(
        self, owner: str, naming: Mapping[str, str] | None = None, *, key: str | None = None
    ) -> TvModule:
        """This owner's module, or one holding only the record under ``key``.

        Stored records were validated when written, so the module defers its
        title bindings until a release is matched.
        """

        if key is not None:
            return TvModule(owner, self._tv_records(owner, key), naming, index_titles=False)
        return self._whole_module(
            "tv",
            owner,
            naming,
            self._whole_tv_read(owner),
            lambda records: TvModule(owner, records, naming, index_titles=False),
            TvModule,
        )

    def tv_records(self, owner: str) -> tuple[TvRecord, ...]:
        return self._whole_records("tv", owner, self._whole_tv_read(owner))

    def _whole_tv_read(self, owner: str) -> _ReadRows[TvRecord]:
        return lambda session, keys: self._read_tv_rows(session, owner, keys)

    def _tv_records(self, owner: str, key: str) -> tuple[TvRecord, ...]:
        """Only the record under ``key``."""

        with read_snapshot(self._engine) as session:
            return self._read_tv_records(session, owner, key)

    @staticmethod
    def _read_tv_records(session: Session, owner: str, key: str | None) -> tuple[TvRecord, ...]:
        keys = None if key is None else (key,)
        return tuple(record for _, record in LibraryStore._read_tv_rows(session, owner, keys))

    @staticmethod
    def _read_tv_rows(
        session: Session, owner: str, keys: Collection[str] | None
    ) -> list[tuple[int, TvRecord]]:
        """Each record with its target's row id: every one of the owner's, or ``keys``'."""

        selected = TargetRow.owner == owner
        if keys is not None:
            selected = and_(selected, TargetRow.target_key.in_(sorted(keys)))
        target_ids = (
            select(TargetRow.id)
            .join(TvTargetRow, TvTargetRow.target_id == TargetRow.id)
            .where(selected)
        )
        targets = session.execute(
            select(
                TargetRow.id,
                TargetRow.target_key,
                TvTargetRow.title,
                TvTargetRow.preferred_shape,
                TvTargetRow.tvdb_id,
                TvTargetRow.tmdb_id,
                TvTargetRow.imdb_id,
                TvTargetRow.original_country,
                TvTargetRow.year,
            )
            .join(TvTargetRow, TvTargetRow.target_id == TargetRow.id)
            .where(selected)
            .order_by(TargetRow.id)
        ).all()
        aliases = _grouped(
            (row.target_id, TitleAlias(row.title, row.season, row.scene_season))
            for row in session.execute(
                select(
                    TvAliasRow.target_id,
                    TvAliasRow.title,
                    TvAliasRow.season,
                    TvAliasRow.scene_season,
                )
                .where(TvAliasRow.target_id.in_(target_ids))
                .order_by(TvAliasRow.position)
            ).all()
        )
        removed = _grouped(
            (row.target_id, TitleAlias(row.title, row.season, row.scene_season))
            for row in session.execute(
                select(
                    TvRemovedAliasRow.target_id,
                    TvRemovedAliasRow.title,
                    TvRemovedAliasRow.season,
                    TvRemovedAliasRow.scene_season,
                )
                .where(TvRemovedAliasRow.target_id.in_(target_ids))
                .order_by(TvRemovedAliasRow.position)
            ).all()
        )
        episodes = _grouped(
            (row.target_id, row)
            for row in session.execute(
                select(
                    ItemRow.target_id,
                    ItemRow.id,
                    ItemRow.item_key,
                    TvEpisodeRow.season,
                    TvEpisodeRow.number,
                    TvEpisodeRow.air_date,
                    TvEpisodeRow.daily_part,
                    TvEpisodeRow.title,
                    TvEpisodeRow.scene_season,
                    TvEpisodeRow.scene_number,
                    TvEpisodeRow.scene_absolute,
                    TvEpisodeRow.scene_source,
                    TvEpisodeRow.scene_unverified,
                )
                .join(TvEpisodeRow, TvEpisodeRow.item_id == ItemRow.id)
                .where(ItemRow.target_id.in_(target_ids))
                .order_by(ItemRow.position)
            ).all()
        )
        locators = _grouped(
            (row.item_id, row)
            for row in session.execute(
                select(
                    TvAbsoluteLocatorRow.item_id,
                    TvAbsoluteLocatorRow.number,
                    TvAbsoluteLocatorRow.is_special,
                )
                .where(
                    TvAbsoluteLocatorRow.item_id.in_(
                        select(ItemRow.id).where(ItemRow.target_id.in_(target_ids))
                    )
                )
                .order_by(TvAbsoluteLocatorRow.position)
            ).all()
        )
        records: list[tuple[int, TvRecord]] = []
        for row in targets:
            target = LibraryTarget(owner, row.target_key)
            records.append(
                (
                    row.id,
                    TvRecord(
                        target,
                        row.title,
                        aliases.get(row.id, ()),
                        tuple(
                            EpisodeRecord(
                                MediaItem(target, episode.item_key),
                                episode.season,
                                episode.number,
                                tuple(
                                    int(locator.number)
                                    for locator in locators.get(episode.id, ())
                                    if not locator.is_special
                                ),
                                tuple(
                                    float(locator.number)
                                    for locator in locators.get(episode.id, ())
                                    if locator.is_special
                                ),
                                episode.air_date,
                                episode.daily_part,
                                episode.title or "",
                            )
                            for episode in episodes.get(row.id, ())
                        ),
                        (
                            InterpretationShape(row.preferred_shape)
                            if row.preferred_shape is not None
                            else None
                        ),
                        row.tvdb_id,
                        row.tmdb_id,
                        row.imdb_id,
                        row.original_country or "",
                        row.year,
                        tuple(removed.get(row.id, ())),
                        tuple(
                            _scene_number(episode)
                            for episode in episodes.get(row.id, ())
                            if _has_scene_number(episode)
                        ),
                    ),
                )
            )
        return records

    def audiobook_module(
        self, owner: str, naming: Mapping[str, str] | None = None, *, key: str | None = None
    ) -> AudiobookModule:
        """This owner's module, or one holding only the record under ``key``."""

        if key is not None:
            return AudiobookModule(owner, self._audiobook_records(owner, key), naming)
        return self._whole_module(
            "audiobook",
            owner,
            naming,
            self._whole_audiobook_read(owner),
            lambda records: AudiobookModule(owner, records, naming),
            AudiobookModule,
        )

    def audiobook_records(self, owner: str) -> tuple[AudiobookRecord, ...]:
        return self._whole_records("audiobook", owner, self._whole_audiobook_read(owner))

    def _whole_audiobook_read(self, owner: str) -> _ReadRows[AudiobookRecord]:
        return lambda session, keys: self._read_audiobook_rows(session, owner, keys)

    def _audiobook_records(self, owner: str, key: str) -> tuple[AudiobookRecord, ...]:
        """Only the record under ``key``."""

        with read_snapshot(self._engine) as session:
            return self._read_audiobook(session, owner, key)

    @staticmethod
    def _read_audiobook(
        session: Session, owner: str, key: str | None
    ) -> tuple[AudiobookRecord, ...]:
        keys = None if key is None else (key,)
        return tuple(
            record for _, record in LibraryStore._read_audiobook_rows(session, owner, keys)
        )

    @staticmethod
    def _read_audiobook_rows(
        session: Session, owner: str, keys: Collection[str] | None
    ) -> list[tuple[int, AudiobookRecord]]:
        """Each record with its target's row id: every one of the owner's, or ``keys``'."""

        selected = TargetRow.owner == owner
        if keys is not None:
            selected = and_(selected, TargetRow.target_key.in_(sorted(keys)))
        target_ids = (
            select(TargetRow.id)
            .join(AudiobookTargetRow, AudiobookTargetRow.target_id == TargetRow.id)
            .where(selected)
        )
        targets = session.execute(
            select(
                TargetRow.id,
                TargetRow.target_key,
                AudiobookTargetRow.title,
                AudiobookTargetRow.year,
                AudiobookTargetRow.series_name,
                AudiobookTargetRow.series_position,
            )
            .join(AudiobookTargetRow, AudiobookTargetRow.target_id == TargetRow.id)
            .where(selected)
            .order_by(TargetRow.id)
        ).all()
        if not targets:
            return []
        authors = _grouped(
            (row.target_id, row.name)
            for row in session.execute(
                select(AudiobookAuthorRow.target_id, AudiobookAuthorRow.name)
                .where(AudiobookAuthorRow.target_id.in_(target_ids))
                .order_by(AudiobookAuthorRow.position)
            ).all()
        )
        editions = _grouped(
            (row.target_id, row)
            for row in session.execute(
                select(
                    ItemRow.target_id,
                    ItemRow.id,
                    ItemRow.item_key,
                    AudiobookEditionRow.language,
                    AudiobookEditionRow.abridged,
                    AudiobookEditionRow.runtime_minutes,
                    AudiobookEditionRow.release_date,
                    AudiobookEditionRow.audible_asin,
                    AudiobookEditionRow.audible_region,
                    AudiobookEditionRow.is_default,
                )
                .join(AudiobookEditionRow, AudiobookEditionRow.item_id == ItemRow.id)
                .where(ItemRow.target_id.in_(target_ids))
                .order_by(ItemRow.position)
            ).all()
        )
        narrators = _grouped(
            (row.item_id, row.name)
            for row in session.execute(
                select(AudiobookEditionNarratorRow.item_id, AudiobookEditionNarratorRow.name)
                .where(
                    AudiobookEditionNarratorRow.item_id.in_(
                        select(ItemRow.id).where(ItemRow.target_id.in_(target_ids))
                    )
                )
                .order_by(AudiobookEditionNarratorRow.position)
            ).all()
        )
        alternates = alternate_titles(session, owner, select(TargetRow.target_key).where(selected))
        published = publishers(session, owner, select(TargetRow.target_key).where(selected))
        records: list[tuple[int, AudiobookRecord]] = []
        for row in targets:
            target = LibraryTarget(owner, row.target_key)
            built_editions = tuple(
                AudiobookEdition(
                    MediaItem(target, edition.item_key),
                    is_default=edition.is_default,
                    language=edition.language or "",
                    abridged=edition.abridged,
                    runtime_minutes=edition.runtime_minutes,
                    release_date=edition.release_date,
                    audible_asin=edition.audible_asin,
                    audible_region=edition.audible_region,
                    narrators=narrators.get(edition.id, ()),
                )
                for edition in editions.get(row.id, ())
            )
            default = next(edition for edition in built_editions if edition.is_default)
            records.append(
                (
                    row.id,
                    AudiobookRecord(
                        target,
                        row.title,
                        distinct_aliases(row.title, alternates.get(row.target_key, ())),
                        row.year,
                        built_editions,
                        author=", ".join(authors.get(row.id, ())),
                        authors=authors.get(row.id, ()),
                        narrator=", ".join(default.narrators),
                        series=row.series_name or "",
                        series_position=row.series_position or "",
                        asin=default.audible_asin,
                        abridged=default.abridged,
                        release_date=default.release_date,
                        publisher=published.get(row.target_key, ""),
                    ),
                )
            )
        return records

    @staticmethod
    def _require_available(session: Session, target: LibraryTarget) -> None:
        existing = session.scalar(
            select(TargetRow.id).where(
                TargetRow.owner == target.owner,
                TargetRow.target_key == target.key,
            )
        )
        if existing is not None:
            raise FileExistsError(f"target already exists: {target.owner}/{target.key}")

    @staticmethod
    def _movie_target_id(session: Session, target: LibraryTarget) -> int:
        target_id = session.scalar(
            select(TargetRow.id)
            .join(MovieTargetRow, MovieTargetRow.target_id == TargetRow.id)
            .where(TargetRow.owner == target.owner, TargetRow.target_key == target.key)
        )
        if target_id is None:
            raise LookupError("this movie is not in the library")
        return target_id

    @staticmethod
    def _tv_target_id(session: Session, target: LibraryTarget) -> int:
        target_id = session.scalar(
            select(TargetRow.id)
            .join(TvTargetRow, TvTargetRow.target_id == TargetRow.id)
            .where(TargetRow.owner == target.owner, TargetRow.target_key == target.key)
        )
        if target_id is None:
            raise LookupError("this series is not in the library")
        return target_id

    @staticmethod
    def _audiobook_target_id(session: Session, target: LibraryTarget) -> int:
        target_id = session.scalar(
            select(TargetRow.id)
            .join(AudiobookTargetRow, AudiobookTargetRow.target_id == TargetRow.id)
            .where(TargetRow.owner == target.owner, TargetRow.target_key == target.key)
        )
        if target_id is None:
            raise LookupError("this audiobook is not in the library")
        return target_id

    def _insert_movie(self, session: Session, record: MovieRecord) -> None:
        """Write one complete movie aggregate and project the compatibility id.

        Allocation belongs in the same transaction as the insert (ADR-0025
        Decision 4): every native creation path — the API, the CLI, an importer
        — reaches the library through this one seam, and a projection written
        separately could be lost by a rollback that kept the record.
        """

        target_id = self._add_target(session, record.target)
        allocate_remote_id(
            session, MOVIE, native_target_key(record.target.owner, record.target.key)
        )
        project_target_tags(session, record.target)
        session.add(
            MovieTargetRow(
                target_id=target_id,
                title=record.title,
                year=record.year,
                tmdb_id=record.tmdb_id,
                imdb_id=record.imdb_id,
                minimum_availability=(
                    record.minimum_availability or DEFAULT_MINIMUM_AVAILABILITY
                ).value,
            )
        )
        item_ids = self._add_items(
            session, target_id, tuple(edition.item for edition in record.editions)
        )
        session.add_all(
            MovieAliasRow(target_id=target_id, title=title, position=position)
            for position, title in enumerate(record.aliases)
        )
        session.add_all(
            MovieEditionRow(item_id=item_id, is_default=edition.is_default)
            for item_id, edition in zip(item_ids, record.editions, strict=True)
        )
        session.flush()
        for item_id, edition in zip(item_ids, record.editions, strict=True):
            session.add_all(
                MovieEditionAliasRow(item_id=item_id, title=title, position=position)
                for position, title in enumerate(edition.aliases)
            )

    def _insert_tv(self, session: Session, record: TvRecord) -> None:
        """Write one complete series aggregate and project its compatibility ids.

        The series and its episodes are two id namespaces of one write, which is
        why the projection is addressed per resource rather than per store
        (ADR-0025 Decision 2).
        """

        target_id = self._add_target(session, record.target)
        target_native = native_target_key(record.target.owner, record.target.key)
        allocate_remote_id(session, SERIES, target_native)
        project_target_tags(session, record.target)
        project_items(
            session, EPISODE, target_native, tuple(episode.item.key for episode in record.episodes)
        )
        session.add(
            TvTargetRow(
                target_id=target_id,
                title=record.title,
                preferred_shape=(
                    record.preferred_shape.value if record.preferred_shape is not None else None
                ),
                tvdb_id=record.tvdb_id,
                tmdb_id=record.tmdb_id,
                imdb_id=record.imdb_id,
                original_country=record.original_country or None,
                year=record.year,
            )
        )
        item_ids = self._add_items(
            session, target_id, tuple(episode.item for episode in record.episodes)
        )
        session.add_all(
            TvAliasRow(
                target_id=target_id,
                title=alias.title,
                season=alias.season,
                scene_season=alias.scene_season,
                position=position,
            )
            for position, alias in enumerate(record.aliases)
        )
        session.add_all(
            TvRemovedAliasRow(
                target_id=target_id,
                title=alias.title,
                season=alias.season,
                scene_season=alias.scene_season,
                position=position,
            )
            for position, alias in enumerate(record.removed_aliases or ())
        )
        scene_by_key = {entry.episode: entry for entry in record.scene_numbers or ()}
        session.add_all(
            TvEpisodeRow(
                item_id=item_id,
                season=episode.season,
                number=episode.number,
                air_date=episode.air_date,
                daily_part=episode.daily_part,
                title=episode.title or None,
                scene_season=None if scene is None else scene.season,
                scene_number=None if scene is None else scene.number,
                scene_absolute=None if scene is None else scene.absolute,
                scene_source=None if scene is None else scene.source,
                scene_unverified=False if scene is None else scene.unverified,
            )
            for item_id, episode in zip(item_ids, record.episodes, strict=True)
            for scene in (scene_by_key.get(episode.item.key),)
        )
        session.flush()
        for item_id, episode in zip(item_ids, record.episodes, strict=True):
            for is_special, numbers in (
                (False, episode.absolute_numbers),
                (True, episode.special_absolute_numbers),
            ):
                session.add_all(
                    TvAbsoluteLocatorRow(
                        item_id=item_id,
                        number=str(number),
                        is_special=is_special,
                        position=position,
                    )
                    for position, number in enumerate(numbers)
                )

    def _insert_audiobook(self, session: Session, record: AudiobookRecord) -> None:
        """Write one complete audiobook aggregate without allocating compat ids (ADR-0090)."""

        target_id = self._add_target(session, record.target)
        session.add(
            AudiobookTargetRow(
                target_id=target_id,
                title=record.title,
                year=record.year,
                series_name=record.series or None,
                series_position=record.series_position or None,
            )
        )
        session.flush()
        session.add_all(
            AudiobookAuthorRow(target_id=target_id, name=name, position=position)
            for position, name in enumerate(record.authors)
        )
        item_ids = self._add_items(
            session, target_id, tuple(edition.item for edition in record.editions)
        )
        for item_id, edition in zip(item_ids, record.editions, strict=True):
            raw_asin = (
                edition.audible_asin
                if edition.audible_asin is not None
                else (record.asin if edition.is_default else None)
            )
            audible_asin = raw_asin.strip().upper() if raw_asin and raw_asin.strip() else None
            audible_region = (
                edition.audible_region.strip().casefold()
                if edition.audible_region and edition.audible_region.strip()
                else None
            )
            session.add(
                AudiobookEditionRow(
                    item_id=item_id,
                    language=edition.language or None,
                    abridged=(
                        edition.abridged
                        if edition.abridged is not None
                        else (record.abridged if edition.is_default else None)
                    ),
                    runtime_minutes=edition.runtime_minutes,
                    release_date=(
                        edition.release_date
                        if edition.release_date is not None
                        else (record.release_date if edition.is_default else None)
                    ),
                    audible_asin=audible_asin,
                    audible_region=audible_region,
                    is_default=edition.is_default,
                )
            )
        session.flush()
        for item_id, edition in zip(item_ids, record.editions, strict=True):
            narrators = edition.narrators or (
                _split_names(record.narrator) if edition.is_default else ()
            )
            session.add_all(
                AudiobookEditionNarratorRow(item_id=item_id, name=name, position=position)
                for position, name in enumerate(narrators)
            )

    @staticmethod
    def _add_target(session: Session, target: LibraryTarget) -> int:
        row = TargetRow(owner=target.owner, target_key=target.key)
        session.add(row)
        session.flush()
        return row.id

    @staticmethod
    def _add_items(session: Session, target_id: int, items: Sequence[MediaItem]) -> tuple[int, ...]:
        rows = [
            ItemRow(target_id=target_id, item_key=item.key, position=position)
            for position, item in enumerate(items)
        ]
        session.add_all(rows)
        session.flush()
        return tuple(row.id for row in rows)


def _split_names(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _minimum_availability(value: str | None) -> MinimumAvailability:
    """A stored stage, or the default for one this version does not know."""

    try:
        return MinimumAvailability(value or "")
    except ValueError:
        return DEFAULT_MINIMUM_AVAILABILITY


class _SceneColumns(Protocol):
    item_key: str
    scene_season: int | None
    scene_number: int | None
    scene_absolute: int | None
    scene_source: str | None
    scene_unverified: bool


def _has_scene_number(row: _SceneColumns) -> bool:
    return row.scene_season is not None or row.scene_absolute is not None


def _scene_source(value: str | None) -> SceneNumberSource:
    if value == "thexem":
        return "thexem"
    return "manual"


def _scene_number(row: _SceneColumns) -> SceneNumber:
    source = _scene_source(row.scene_source)
    return SceneNumber(
        row.item_key,
        row.scene_season,
        row.scene_number,
        row.scene_absolute,
        source=source,
        unverified=bool(row.scene_unverified) if source == "thexem" else False,
    )
