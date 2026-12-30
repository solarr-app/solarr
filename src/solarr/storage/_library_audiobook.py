"""SQLite persistence for audiobook library aggregates."""

from __future__ import annotations

from collections.abc import Collection

from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session

from solarr.media import (
    AudiobookEdition,
    AudiobookModule,
    AudiobookRecord,
    LibraryTarget,
    MediaItem,
    distinct_aliases,
)

from ._library_rows import add_items, add_target, drop_target_facts, grouped, require_available
from .metadata import alternate_titles, publishers
from .schema import (
    AudiobookAuthorRow,
    AudiobookEditionNarratorRow,
    AudiobookEditionRow,
    AudiobookTargetRow,
    ItemRow,
    TargetRow,
)


def _split_names(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def audiobook_target_id(session: Session, target: LibraryTarget) -> int:
    target_id = session.scalar(
        select(TargetRow.id)
        .join(AudiobookTargetRow, AudiobookTargetRow.target_id == TargetRow.id)
        .where(TargetRow.owner == target.owner, TargetRow.target_key == target.key)
    )
    if target_id is None:
        raise LookupError("this audiobook is not in the library")
    return target_id


def add_audiobook(session: Session, record: AudiobookRecord) -> None:
    """Add a validated audiobook using a transaction owned by the caller."""

    AudiobookModule(record.target.owner, (record,))
    require_available(session, record.target)
    insert_audiobook(session, record)


def replace_audiobook(session: Session, record: AudiobookRecord) -> None:
    """Replace a validated audiobook using a transaction owned by the caller."""

    AudiobookModule(record.target.owner, (record,))
    target_id = audiobook_target_id(session, record.target)
    session.execute(delete(TargetRow).where(TargetRow.id == target_id))
    session.flush()
    insert_audiobook(session, record)


def remove_audiobook(session: Session, target: LibraryTarget) -> None:
    target_id = audiobook_target_id(session, target)
    session.execute(delete(TargetRow).where(TargetRow.id == target_id))
    drop_target_facts(session, target)


def insert_audiobook(session: Session, record: AudiobookRecord) -> None:
    """Write one complete audiobook aggregate without allocating compat ids (ADR-0090)."""

    target_id = add_target(session, record.target)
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
    item_ids = add_items(session, target_id, tuple(edition.item for edition in record.editions))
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


def read_audiobook_rows(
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
    authors = grouped(
        (row.target_id, row.name)
        for row in session.execute(
            select(AudiobookAuthorRow.target_id, AudiobookAuthorRow.name)
            .where(AudiobookAuthorRow.target_id.in_(target_ids))
            .order_by(AudiobookAuthorRow.position)
        ).all()
    )
    editions = grouped(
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
    narrators = grouped(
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
