"""Native tag identities, assignments, compatibility projections, and scopes."""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from solarr.log_text import counted
from solarr.media import LibraryTarget
from solarr.transaction import store_session

from .schema import (
    CompatibilityTagRow,
    CompatibilityUnresolvedTagAssignmentRow,
    CompatResourceRow,
    IndexerTagScopeRow,
    NativeTagRow,
    TargetRow,
    TargetTagAssignmentRow,
)
from .snapshot import read_snapshot

__all__ = [
    "CompatibilityTag",
    "CompatibilityTagStore",
    "NativeTag",
    "TagReferencedError",
    "TagReferences",
    "TagStore",
    "drop_target_tags",
    "project_target_tags",
]


@dataclass(frozen=True, slots=True)
class NativeTag:
    id: int
    label: str


@dataclass(frozen=True, slots=True)
class CompatibilityTag:
    surface: str
    remote_id: int
    label: str
    tag_id: int


@dataclass(frozen=True, slots=True)
class TagReferences:
    targets: int
    indexers: int


class TagReferencedError(ValueError):
    def __init__(self, tag_id: int, references: TagReferences) -> None:
        self.tag_id = tag_id
        self.references = references
        super().__init__(
            f"this tag is on {counted(references.targets, 'title')} "
            f"and {counted(references.indexers, 'indexer')}"
        )


def normalize_label(label: str) -> tuple[str, str]:
    normalized = " ".join(unicodedata.normalize("NFKC", label).split())
    if not normalized:
        raise ValueError("tag label must be non-blank")
    return normalized, normalized.casefold()


def _native_row(session: Session, tag_id: int) -> NativeTagRow:
    row = session.get(NativeTagRow, tag_id)
    if row is None:
        raise LookupError(f"unknown tag: {tag_id}")
    return row


def _target_exists(session: Session, target: LibraryTarget) -> bool:
    return (
        session.scalar(
            select(TargetRow.id).where(
                TargetRow.owner == target.owner, TargetRow.target_key == target.key
            )
        )
        is not None
    )


def _assert_unique_native_label(
    session: Session, label_key: str, *, excluding: int | None = None
) -> None:
    statement = select(NativeTagRow.id).where(NativeTagRow.label_key == label_key)
    if excluding is not None:
        statement = statement.where(NativeTagRow.id != excluding)
    if session.scalar(statement) is not None:
        raise FileExistsError("tag label is already in use")


def _compat_label(session: Session, surface: str, tag_id: int, label: str) -> str:
    collision = session.scalar(
        select(CompatibilityTagRow.id).where(
            CompatibilityTagRow.surface == surface,
            CompatibilityTagRow.label == label,
            CompatibilityTagRow.retired.is_(False),
            CompatibilityTagRow.tag_id != tag_id,
        )
    )
    if collision is None:
        return label
    base = f"{label} [solarr-{tag_id}]"
    candidate = base
    suffix = 2
    while (
        session.scalar(
            select(CompatibilityTagRow.id).where(
                CompatibilityTagRow.surface == surface,
                CompatibilityTagRow.label == candidate,
                CompatibilityTagRow.retired.is_(False),
                CompatibilityTagRow.tag_id != tag_id,
            )
        )
        is not None
    ):
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _project_tag(session: Session, surface: str, tag: NativeTagRow) -> CompatibilityTagRow:
    existing = session.scalar(
        select(CompatibilityTagRow).where(
            CompatibilityTagRow.surface == surface,
            CompatibilityTagRow.tag_id == tag.id,
            CompatibilityTagRow.retired.is_(False),
        )
    )
    if existing is not None:
        return existing
    highest = session.scalar(
        select(func.max(CompatibilityTagRow.remote_id)).where(
            CompatibilityTagRow.surface == surface
        )
    )
    row = CompatibilityTagRow(
        surface=surface,
        remote_id=(highest or 0) + 1,
        label=_compat_label(session, surface, tag.id, tag.label),
        tag_id=tag.id,
        retired=False,
    )
    session.add(row)
    session.flush()
    return row


def _target_surfaces(session: Session, target: LibraryTarget) -> tuple[str, ...]:
    native_key = f"{target.owner}/{target.key}"
    rows = session.scalars(
        select(CompatResourceRow.surface)
        .where(
            CompatResourceRow.native_key == native_key,
            CompatResourceRow.retired.is_(False),
            CompatResourceRow.resource.in_(("movie", "series")),
        )
        .distinct()
    ).all()
    return tuple(rows)


def project_target_tags(session: Session, target: LibraryTarget) -> None:
    tag_ids = session.scalars(
        select(TargetTagAssignmentRow.tag_id).where(
            TargetTagAssignmentRow.owner == target.owner,
            TargetTagAssignmentRow.target_key == target.key,
        )
    ).all()
    for surface in _target_surfaces(session, target):
        for tag_id in tag_ids:
            _project_tag(session, surface, _native_row(session, tag_id))


def drop_target_tags(session: Session, target: LibraryTarget) -> None:
    session.execute(
        delete(TargetTagAssignmentRow).where(
            TargetTagAssignmentRow.owner == target.owner,
            TargetTagAssignmentRow.target_key == target.key,
        )
    )
    session.execute(
        delete(CompatibilityUnresolvedTagAssignmentRow).where(
            CompatibilityUnresolvedTagAssignmentRow.owner == target.owner,
            CompatibilityUnresolvedTagAssignmentRow.target_key == target.key,
        )
    )


class TagStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list(self) -> tuple[NativeTag, ...]:
        with store_session(self._engine) as session:
            rows = session.scalars(select(NativeTagRow).order_by(NativeTagRow.id)).all()
            return tuple(NativeTag(row.id, row.label) for row in rows)

    def add(self, label: str) -> NativeTag:
        display, key = normalize_label(label)
        with store_session(self._engine) as session, session.begin():
            _assert_unique_native_label(session, key)
            row = NativeTagRow(label=display, label_key=key)
            session.add(row)
            session.flush()
            return NativeTag(row.id, row.label)

    def rename(self, tag_id: int, label: str) -> NativeTag:
        display, key = normalize_label(label)
        with store_session(self._engine) as session, session.begin():
            row = _native_row(session, tag_id)
            _assert_unique_native_label(session, key, excluding=tag_id)
            row.label = display
            row.label_key = key
            projections = session.scalars(
                select(CompatibilityTagRow).where(
                    CompatibilityTagRow.tag_id == tag_id,
                    CompatibilityTagRow.retired.is_(False),
                )
            ).all()
            for projection in projections:
                projection.label = _compat_label(session, projection.surface, tag_id, display)
            session.flush()
            return NativeTag(row.id, row.label)

    def references(self, tag_id: int) -> TagReferences:
        with read_snapshot(self._engine) as session:
            _native_row(session, tag_id)
            return self._references(session, tag_id)

    @staticmethod
    def _references(session: Session, tag_id: int) -> TagReferences:
        return TagReferences(
            session.scalar(
                select(func.count())
                .select_from(TargetTagAssignmentRow)
                .where(TargetTagAssignmentRow.tag_id == tag_id)
            )
            or 0,
            session.scalar(
                select(func.count())
                .select_from(IndexerTagScopeRow)
                .where(IndexerTagScopeRow.tag_id == tag_id)
            )
            or 0,
        )

    def remove(self, tag_id: int) -> None:
        with store_session(self._engine) as session, session.begin():
            row = _native_row(session, tag_id)
            references = self._references(session, tag_id)
            if references.targets or references.indexers:
                raise TagReferencedError(tag_id, references)
            for projection in session.scalars(
                select(CompatibilityTagRow).where(
                    CompatibilityTagRow.tag_id == tag_id,
                    CompatibilityTagRow.retired.is_(False),
                )
            ).all():
                projection.tag_id = None
                projection.retired = True
            session.delete(row)

    def tag_ids(self, target: LibraryTarget) -> tuple[int, ...]:
        with store_session(self._engine) as session:
            return tuple(
                session.scalars(
                    select(TargetTagAssignmentRow.tag_id)
                    .where(
                        TargetTagAssignmentRow.owner == target.owner,
                        TargetTagAssignmentRow.target_key == target.key,
                    )
                    .order_by(TargetTagAssignmentRow.tag_id)
                ).all()
            )

    def tag_ids_for(
        self, targets: Sequence[LibraryTarget]
    ) -> Mapping[LibraryTarget, tuple[int, ...]]:
        wanted = {(target.owner, target.key): target for target in targets}
        answer: dict[LibraryTarget, list[int]] = {target: [] for target in targets}
        if not wanted:
            return {}
        with store_session(self._engine) as session:
            rows = session.scalars(select(TargetTagAssignmentRow)).all()
            for row in rows:
                target = wanted.get((row.owner, row.target_key))
                if target is not None:
                    answer[target].append(row.tag_id)
        return {target: tuple(sorted(ids)) for target, ids in answer.items()}

    def replace(self, target: LibraryTarget, tag_ids: Sequence[int]) -> tuple[int, ...]:
        requested = tuple(dict.fromkeys(tag_ids))
        with store_session(self._engine) as session, session.begin():
            if not _target_exists(session, target):
                raise LookupError("this title is not in the library")
            for tag_id in requested:
                _native_row(session, tag_id)
            drop_target_tags(session, target)
            session.add_all(
                TargetTagAssignmentRow(owner=target.owner, target_key=target.key, tag_id=tag_id)
                for tag_id in requested
            )
            session.flush()
            project_target_tags(session, target)
        return tuple(sorted(requested))


class CompatibilityTagStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list(self, surface: str) -> tuple[CompatibilityTag, ...]:
        with store_session(self._engine) as session:
            rows = session.scalars(
                select(CompatibilityTagRow)
                .where(
                    CompatibilityTagRow.surface == surface,
                    CompatibilityTagRow.retired.is_(False),
                )
                .order_by(CompatibilityTagRow.remote_id)
            ).all()
            return tuple(
                CompatibilityTag(row.surface, row.remote_id, row.label, row.tag_id)
                for row in rows
                if row.tag_id is not None
            )

    def add(self, surface: str, label: str) -> CompatibilityTag:
        with store_session(self._engine) as session, session.begin():
            existing = session.scalar(
                select(CompatibilityTagRow.id).where(
                    CompatibilityTagRow.surface == surface,
                    CompatibilityTagRow.label == label,
                    CompatibilityTagRow.retired.is_(False),
                )
            )
            if existing is not None:
                raise FileExistsError(f"tag label is already in use: {label!r}")
            row = NativeTagRow(label=label, label_key=normalize_label(label)[1])
            session.add(row)
            session.flush()
            projection = _project_tag(session, surface, row)
            return CompatibilityTag(surface, projection.remote_id, projection.label, row.id)

    def replace_assignments(
        self, surface: str, target: LibraryTarget, remote_ids: Sequence[int]
    ) -> tuple[int, ...]:
        requested = tuple(dict.fromkeys(remote_ids))
        with store_session(self._engine) as session, session.begin():
            if not _target_exists(session, target):
                raise LookupError(f"unknown target: {target.owner}/{target.key}")
            rows = session.scalars(
                select(CompatibilityTagRow).where(
                    CompatibilityTagRow.surface == surface,
                    CompatibilityTagRow.remote_id.in_(requested or (-1,)),
                    CompatibilityTagRow.retired.is_(False),
                )
            ).all()
            mappings = {row.remote_id: row.tag_id for row in rows if row.tag_id is not None}
            drop_target_tags(session, target)
            session.add_all(
                TargetTagAssignmentRow(owner=target.owner, target_key=target.key, tag_id=tag_id)
                for remote_id, tag_id in mappings.items()
                if remote_id in requested
            )
            session.add_all(
                CompatibilityUnresolvedTagAssignmentRow(
                    surface=surface,
                    owner=target.owner,
                    target_key=target.key,
                    remote_id=remote_id,
                )
                for remote_id in requested
                if remote_id not in mappings
            )
            session.flush()
            project_target_tags(session, target)
        return tuple(sorted(requested))

    def assigned_remote_ids(self, surface: str, target: LibraryTarget) -> tuple[int, ...]:
        with read_snapshot(self._engine) as session:
            known = session.scalars(
                select(CompatibilityTagRow.remote_id)
                .join(
                    TargetTagAssignmentRow,
                    TargetTagAssignmentRow.tag_id == CompatibilityTagRow.tag_id,
                )
                .where(
                    CompatibilityTagRow.surface == surface,
                    CompatibilityTagRow.retired.is_(False),
                    TargetTagAssignmentRow.owner == target.owner,
                    TargetTagAssignmentRow.target_key == target.key,
                )
            ).all()
            unresolved = session.scalars(
                select(CompatibilityUnresolvedTagAssignmentRow.remote_id).where(
                    CompatibilityUnresolvedTagAssignmentRow.surface == surface,
                    CompatibilityUnresolvedTagAssignmentRow.owner == target.owner,
                    CompatibilityUnresolvedTagAssignmentRow.target_key == target.key,
                )
            ).all()
            return tuple(sorted((*known, *unresolved)))

    def assigned_remote_ids_by_target(self, surface: str) -> dict[LibraryTarget, tuple[int, ...]]:
        """``assigned_remote_ids`` for every target at once, in two reads.

        A target with no tag on the surface is absent. A compatibility list
        answers every title's tags, so it asks once rather than per title.
        """

        assigned: dict[LibraryTarget, list[int]] = {}
        with read_snapshot(self._engine) as session:
            known = session.execute(
                select(
                    TargetTagAssignmentRow.owner,
                    TargetTagAssignmentRow.target_key,
                    CompatibilityTagRow.remote_id,
                )
                .join(
                    TargetTagAssignmentRow,
                    TargetTagAssignmentRow.tag_id == CompatibilityTagRow.tag_id,
                )
                .where(
                    CompatibilityTagRow.surface == surface,
                    CompatibilityTagRow.retired.is_(False),
                )
            ).all()
            unresolved = session.execute(
                select(
                    CompatibilityUnresolvedTagAssignmentRow.owner,
                    CompatibilityUnresolvedTagAssignmentRow.target_key,
                    CompatibilityUnresolvedTagAssignmentRow.remote_id,
                ).where(CompatibilityUnresolvedTagAssignmentRow.surface == surface)
            ).all()
            for owner, target_key, remote_id in (*known, *unresolved):
                assigned.setdefault(LibraryTarget(owner, target_key), []).append(remote_id)
        return {target: tuple(sorted(ids)) for target, ids in assigned.items()}
