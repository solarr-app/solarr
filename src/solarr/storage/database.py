"""SQLite adapter that rehydrates the Phase 1A module-owned record values."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Protocol, cast

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import Session
from sqlalchemy.pool import ConnectionPoolEntry

from solarr.acquisition.contract import HostMediaModule
from solarr.media import (
    AudiobookModule,
    AudiobookRecord,
    LibraryTarget,
    MinimumAvailability,
    MovieModule,
    MovieRecord,
    SeriesNumbering,
    TvModule,
    TvRecord,
)
from solarr.transaction import holds_uncommitted, store_session

from . import _library_audiobook, _library_movie, _library_tv
from .generation import CATALOG, TARGET_REVISIONS, changed_targets, read_generation
from .snapshot import read_snapshot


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
        _library_movie.add_movie(session, record)

    def _add_tv(self, session: Session, record: TvRecord) -> None:
        _library_tv.add_tv(session, record)

    def _add_audiobook(self, session: Session, record: AudiobookRecord) -> None:
        _library_audiobook.add_audiobook(session, record)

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
        _library_movie.replace_movie(session, record)

    def _replace_tv(self, session: Session, record: TvRecord) -> None:
        _library_tv.replace_tv(session, record)

    def _replace_audiobook(self, session: Session, record: AudiobookRecord) -> None:
        _library_audiobook.replace_audiobook(session, record)

    def set_minimum_availability(self, target: LibraryTarget, value: str) -> None:
        """Store one movie's minimum availability; an unknown stage is a ValueError."""

        stage = MinimumAvailability(value)
        with store_session(self._engine) as session, session.begin():
            _library_movie.set_minimum_availability(session, target, stage)

    def set_series_numbering(self, target: LibraryTarget, value: str) -> None:
        """Store how one series is numbered; an unknown word is a ValueError."""

        try:
            numbering = SeriesNumbering(value)
        except ValueError:
            raise ValueError(f"numbering must be one of: {', '.join(SeriesNumbering)}") from None
        with store_session(self._engine) as session, session.begin():
            _library_tv.set_numbering(session, target, numbering)

    def remove_movie(self, target: LibraryTarget) -> None:
        with store_session(self._engine) as session, session.begin():
            _library_movie.remove_movie(session, target)

    def remove_tv(self, target: LibraryTarget) -> None:
        with store_session(self._engine) as session, session.begin():
            _library_tv.remove_tv(session, target)

    def remove_audiobook(self, target: LibraryTarget) -> None:
        with store_session(self._engine) as session, session.begin():
            _library_audiobook.remove_audiobook(session, target)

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
        of a Library, Wanted, Calendar or History request. The module built
        last is still the library while the owner's held records are the ones
        it was built from: they are replaced once a target of the owner changed
        (``_held_records``). A built module only memoizes derived values
        afterwards (title indexes, presentations), each deterministic and
        assigned whole, so concurrent readers can share it. Each owner has its
        own lock: one owner's rebuild does not hold up another's reads.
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
        records again each time was a fifth of it at ten thousand titles. The
        records are the ones the owner's module is built from.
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
        targets stamped since the held read are read again (ADR-0079), and the
        records stay in target row order, as a whole read gives them. Records
        read inside an uncommitted host write are not kept: a rolled-back write
        can reuse the count.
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
        return lambda session, keys: _library_movie.read_movie_rows(session, owner, keys)

    def _movie_records(self, owner: str, key: str) -> tuple[MovieRecord, ...]:
        with read_snapshot(self._engine) as session:
            return tuple(
                record for _, record in _library_movie.read_movie_rows(session, owner, (key,))
            )

    def movie_keys_by_tmdb(self, owner: str, tmdb_id: int) -> tuple[str, ...]:
        """Keys of every movie this owner holds under one TMDB id, oldest first."""

        with store_session(self._engine) as session:
            return _library_movie.movie_keys_by_tmdb(session, owner, tmdb_id)

    def tv_keys_by_tvdb(self, owner: str, tvdb_id: int) -> tuple[str, ...]:
        """Keys of every series this owner holds under one TVDB id, oldest first."""

        with store_session(self._engine) as session:
            return _library_tv.tv_keys_by_tvdb(session, owner, tvdb_id)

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
        return lambda session, keys: _library_tv.read_tv_rows(session, owner, keys)

    def _tv_records(self, owner: str, key: str) -> tuple[TvRecord, ...]:
        with read_snapshot(self._engine) as session:
            return tuple(record for _, record in _library_tv.read_tv_rows(session, owner, (key,)))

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
        return lambda session, keys: _library_audiobook.read_audiobook_rows(session, owner, keys)

    def _audiobook_records(self, owner: str, key: str) -> tuple[AudiobookRecord, ...]:
        with read_snapshot(self._engine) as session:
            return tuple(
                record
                for _, record in _library_audiobook.read_audiobook_rows(session, owner, (key,))
            )
