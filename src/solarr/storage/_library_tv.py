"""SQLite persistence for TV library aggregates."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
from typing import Protocol

from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session

from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    SceneNumber,
    SceneNumberSource,
    SeriesNumbering,
    TitleAlias,
    TvModule,
    TvRecord,
)
from solarr.media.tv import numbering_of, shape_of
from solarr_parser import InterpretationShape, normalize_title

from ._library_rows import add_items, add_target, drop_target_facts, grouped, require_available
from .projection import (
    EPISODE,
    SERIES,
    allocate_remote_id,
    native_target_key,
    project_items,
    retire_target,
)
from .schema import (
    ItemRow,
    TargetRow,
    TvAbsoluteLocatorRow,
    TvAliasRow,
    TvEpisodeRow,
    TvRemovedAliasRow,
    TvTargetRow,
)
from .tags import project_target_tags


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


def tv_target_id(session: Session, target: LibraryTarget) -> int:
    target_id = session.scalar(
        select(TargetRow.id)
        .join(TvTargetRow, TvTargetRow.target_id == TargetRow.id)
        .where(TargetRow.owner == target.owner, TargetRow.target_key == target.key)
    )
    if target_id is None:
        raise LookupError("this series is not in the library")
    return target_id


def add_tv(session: Session, record: TvRecord) -> None:
    """Add a validated series using a transaction owned by the caller."""

    TvModule(record.target.owner, (record,))
    require_available(session, record.target)
    insert_tv(session, record)


def _held_naming_facts(session: Session, target_id: int, record: TvRecord) -> TvRecord:
    """Keep the year and episode titles a replacement does not state.

    Like the origin country, they are provider metadata: an API or CLI edit,
    or a compat re-import, restates the episodes without them, and the next
    refresh restates them.
    """

    if record.year is None:
        year = session.scalar(select(TvTargetRow.year).where(TvTargetRow.target_id == target_id))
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


def replace_tv(session: Session, record: TvRecord) -> None:
    """Replace a validated series using a transaction owned by the caller."""

    TvModule(record.target.owner, (record,))
    target_id = tv_target_id(session, record.target)
    if not record.original_country:
        # The origin country is provider metadata: a replacement that does not
        # state one (an API or CLI edit, a compat re-import) keeps the held
        # value; the next refresh restates it.
        held = session.scalar(
            select(TvTargetRow.original_country).where(TvTargetRow.target_id == target_id)
        )
        record = replace(record, original_country=held or "")
    if record.removed_aliases is None:
        # Only the alias editor states the removed titles; any other
        # replacement keeps the held ones, less a title it names again as an
        # alias. A replacement that leaves out a title does not remove it: a
        # full series write that omits the aliases field would otherwise hold
        # back every provider title for good.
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
        # Only the scene numbering editor states them; a refresh or another
        # write keeps the held ones of the episodes it still has.
        kept = {episode.item.key for episode in record.episodes}
        record = replace(
            record,
            scene_numbers=tuple(
                entry for entry in _held_scene_numbers(session, target_id) if entry.episode in kept
            ),
        )
    record = _held_naming_facts(session, target_id, record)
    session.execute(delete(TargetRow).where(TargetRow.id == target_id))
    session.flush()
    insert_tv(session, record)


def set_numbering(session: Session, target: LibraryTarget, numbering: SeriesNumbering) -> None:
    row = session.get(TvTargetRow, tv_target_id(session, target))
    assert row is not None
    held = None if row.preferred_shape is None else InterpretationShape(row.preferred_shape)
    # Several shapes read as standard; stating what holds rewrites none of them.
    if numbering_of(held) is not numbering:
        shape = shape_of(numbering)
        row.preferred_shape = None if shape is None else shape.value


def remove_tv(session: Session, target: LibraryTarget) -> None:
    target_id = tv_target_id(session, target)
    session.execute(delete(TargetRow).where(TargetRow.id == target_id))
    retire_target(session, SERIES, EPISODE, native_target_key(target.owner, target.key))
    drop_target_facts(session, target)


def insert_tv(session: Session, record: TvRecord) -> None:
    """Write one complete series aggregate and project its compatibility ids.

    The series and its episodes are two id namespaces of one write, which is
    why the projection is addressed per resource rather than per store
    (ADR-0025 Decision 2).
    """

    target_id = add_target(session, record.target)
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
    item_ids = add_items(session, target_id, tuple(episode.item for episode in record.episodes))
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


def read_tv_rows(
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
    aliases = grouped(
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
    removed = grouped(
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
    episodes = grouped(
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
    locators = grouped(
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


def tv_keys_by_tvdb(session: Session, owner: str, tvdb_id: int) -> tuple[str, ...]:
    return tuple(
        session.scalars(
            select(TargetRow.target_key)
            .join(TvTargetRow, TvTargetRow.target_id == TargetRow.id)
            .where(TargetRow.owner == owner, TvTargetRow.tvdb_id == tvdb_id)
            .order_by(TargetRow.id)
        ).all()
    )
