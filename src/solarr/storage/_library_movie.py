"""SQLite persistence for movie library aggregates."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace

from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session

from solarr.media import (
    LibraryTarget,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
    MovieModule,
    MovieRecord,
)
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY

from ._library_rows import add_items, add_target, drop_target_facts, grouped, require_available
from .projection import MOVIE, allocate_remote_id, native_target_key, retire_remote_id
from .schema import (
    ItemRow,
    MovieAliasRow,
    MovieEditionAliasRow,
    MovieEditionRow,
    MovieTargetRow,
    TargetRow,
)
from .tags import project_target_tags


def minimum_availability(value: str | None) -> MinimumAvailability:
    """A stored stage, or the default for one this version does not know."""

    try:
        return MinimumAvailability(value or "")
    except ValueError:
        return DEFAULT_MINIMUM_AVAILABILITY


def movie_target_id(session: Session, target: LibraryTarget) -> int:
    target_id = session.scalar(
        select(TargetRow.id)
        .join(MovieTargetRow, MovieTargetRow.target_id == TargetRow.id)
        .where(TargetRow.owner == target.owner, TargetRow.target_key == target.key)
    )
    if target_id is None:
        raise LookupError("this movie is not in the library")
    return target_id


def add_movie(session: Session, record: MovieRecord) -> None:
    """Add a validated movie using a transaction owned by the caller."""

    MovieModule(record.target.owner, (record,))
    require_available(session, record.target)
    insert_movie(session, record)


def replace_movie(session: Session, record: MovieRecord) -> None:
    """Replace a validated movie using a transaction owned by the caller."""

    MovieModule(record.target.owner, (record,))
    target_id = movie_target_id(session, record.target)
    if record.minimum_availability is None:
        # A replacement that states no minimum availability (a refresh, an
        # API edit, a compat re-import without one) keeps the reader's
        # choice (ADR-0060).
        held = session.scalar(
            select(MovieTargetRow.minimum_availability).where(MovieTargetRow.target_id == target_id)
        )
        record = replace(record, minimum_availability=minimum_availability(held))
    session.execute(delete(TargetRow).where(TargetRow.id == target_id))
    session.flush()
    insert_movie(session, record)


def set_minimum_availability(
    session: Session, target: LibraryTarget, stage: MinimumAvailability
) -> None:
    target_id = movie_target_id(session, target)
    row = session.get(MovieTargetRow, target_id)
    assert row is not None
    row.minimum_availability = stage.value


def remove_movie(session: Session, target: LibraryTarget) -> None:
    target_id = movie_target_id(session, target)
    session.execute(delete(TargetRow).where(TargetRow.id == target_id))
    retire_remote_id(session, MOVIE, native_target_key(target.owner, target.key))
    drop_target_facts(session, target)


def insert_movie(session: Session, record: MovieRecord) -> None:
    """Write one complete movie aggregate and project the compatibility id.

    Allocation belongs in the same transaction as the insert (ADR-0025
    Decision 4): every native creation path — the API, the CLI, an importer
    — reaches the library through this one seam, and a projection written
    separately could be lost by a rollback that kept the record.
    """

    target_id = add_target(session, record.target)
    allocate_remote_id(session, MOVIE, native_target_key(record.target.owner, record.target.key))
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
    item_ids = add_items(session, target_id, tuple(edition.item for edition in record.editions))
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


def read_movie_rows(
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
    aliases = grouped(
        (row.target_id, row.title)
        for row in session.execute(
            select(MovieAliasRow.target_id, MovieAliasRow.title)
            .where(MovieAliasRow.target_id.in_(target_ids))
            .order_by(MovieAliasRow.position)
        ).all()
    )
    editions = grouped(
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
    edition_aliases = grouped(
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
                    minimum_availability(row.minimum_availability),
                ),
            )
        )
    return records


def movie_keys_by_tmdb(session: Session, owner: str, tmdb_id: int) -> tuple[str, ...]:
    return tuple(
        session.scalars(
            select(TargetRow.target_key)
            .join(MovieTargetRow, MovieTargetRow.target_id == TargetRow.id)
            .where(TargetRow.owner == owner, MovieTargetRow.tmdb_id == tmdb_id)
            .order_by(TargetRow.id)
        ).all()
    )
