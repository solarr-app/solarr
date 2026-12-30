"""Shared low-level row helpers for library aggregate persistence."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from solarr.media import LibraryTarget, MediaItem

from .projection import native_target_key, retire_item_files
from .schema import (
    CleanupExclusionRow,
    ItemFileRow,
    ItemRow,
    ReleaseBlocklistRow,
    RequestRow,
    TargetMetadataRow,
    TargetRow,
)
from .tags import drop_target_tags


def grouped[ParentT, ValueT](
    rows: Iterable[tuple[ParentT, ValueT]],
) -> dict[ParentT, tuple[ValueT, ...]]:
    """Collect child rows under their parent id, preserving query order."""

    collected: dict[ParentT, list[ValueT]] = {}
    for parent, value in rows:
        collected.setdefault(parent, []).append(value)
    return {parent: tuple(values) for parent, values in collected.items()}


def require_available(session: Session, target: LibraryTarget) -> None:
    existing = session.scalar(
        select(TargetRow.id).where(
            TargetRow.owner == target.owner,
            TargetRow.target_key == target.key,
        )
    )
    if existing is not None:
        raise FileExistsError(f"target already exists: {target.owner}/{target.key}")


def add_target(session: Session, target: LibraryTarget) -> int:
    row = TargetRow(owner=target.owner, target_key=target.key)
    session.add(row)
    session.flush()
    return row.id


def add_items(session: Session, target_id: int, items: Sequence[MediaItem]) -> tuple[int, ...]:
    rows = [
        ItemRow(target_id=target_id, item_key=item.key, position=position)
        for position, item in enumerate(items)
    ]
    session.add_all(rows)
    session.flush()
    return tuple(row.id for row in rows)


def drop_target_facts(session: Session, target: LibraryTarget) -> None:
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
