"""Durable quality profiles and their per-target assignments."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, Engine, delete, select
from sqlalchemy.orm import Session

from solarr.log_text import counted
from solarr.media import LibraryTarget
from solarr.quality import QualityGroup, QualityProfile, QualityProfileInUseError
from solarr.transaction import store_session
from solarr_parser import Language

from .generation import target_conditions
from .projection import project_quality_profile, retire_quality_profile
from .schema import (
    QualityProfileFormatScoreRow,
    QualityProfileGroupItemRow,
    QualityProfileGroupRow,
    QualityProfileRow,
    TargetQualityProfileRow,
)
from .snapshot import read_snapshot

#: Up to this many targets, :meth:`QualityProfileStore.assignments` reads them
#: by key in one statement. A list read asks about every title, and two
#: chunks of 500 keys made a 1,000-title Library page 15% slower than one
#: whole read.
KEYED_READ_LIMIT = 100


class QualityProfileStore:
    """Profiles and assignments as values; no row ever leaves this adapter."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, profile: QualityProfile) -> QualityProfile:
        """Store one profile and project the id both surfaces address it by.

        A profile is not a media record, so it belongs to both surfaces at
        once and is numbered independently on each (ADR-0025 Decision 2). The
        allocation happens here rather than when a compat read needs it because
        a read may never allocate (Decision 4) — and every library row a surface
        answers with names the profile it was assigned, so without the id the
        whole library would answer upstream's "no such profile" sentinel.
        """

        with store_session(self._engine) as session, session.begin():
            existing = session.scalar(
                select(QualityProfileRow.id).where(QualityProfileRow.profile_key == profile.key)
            )
            if existing is not None:
                raise FileExistsError(f"quality profile already exists: {profile.key!r}")
            stored = self._insert(session, profile)
            project_quality_profile(session, profile.key, domain=profile.domain)
            return stored

    def replace(self, profile: QualityProfile) -> QualityProfile:
        """Rewrite one profile whole, keeping — or earning — its projected ids.

        Editing a profile is not deleting it, so ``project_quality_profile``
        returns the integers the profile already had. It allocates only for a
        profile that has none, which makes an edit the repair path for a profile
        that predates the projection and was never backfilled.

        The parent row is updated in place rather than deleted and re-inserted,
        because ``quality_profiles.id`` is this database's only record of the
        order profiles were added in: SQLite hands a re-inserted row
        ``max(rowid) + 1``, which would move an edited profile to the end of
        that order while its projected ids stay where they were. The 0012
        backfill numbers an upgraded host's profiles by that order and
        ``list`` returns them in it, so an edit that reordered it would make
        the same integer mean two different profiles depending on whether the
        host upgraded or started fresh.
        """

        with store_session(self._engine) as session, session.begin():
            row = session.scalar(
                select(QualityProfileRow).where(QualityProfileRow.profile_key == profile.key)
            )
            if row is None:
                raise LookupError(f"unknown quality profile: {profile.key!r}")
            # The groups and scores are one ordered value, so they are replaced
            # whole rather than diffed into place. Deleting the groups deletes
            # their items too, but by way of the database rather than the ORM:
            # this is a Core bulk delete, which bypasses ORM cascade entirely,
            # so what actually removes them is `ondelete="CASCADE"` on
            # `QualityProfileGroupItemRow.group_id` plus the `PRAGMA
            # foreign_keys = ON` every connection is opened with. Both are load
            # bearing — SQLite reuses rowids, so a leaked item row would be
            # silently inherited by whichever group next takes that id.
            session.execute(
                delete(QualityProfileGroupRow).where(QualityProfileGroupRow.profile_id == row.id)
            )
            session.execute(
                delete(QualityProfileFormatScoreRow).where(
                    QualityProfileFormatScoreRow.profile_id == row.id
                )
            )
            session.flush()
            stored = self._write(session, row, profile)
            project_quality_profile(session, profile.key, domain=profile.domain)
            return stored

    def remove(self, key: str) -> None:
        with store_session(self._engine) as session, session.begin():
            assigned = session.scalars(
                select(TargetQualityProfileRow.target_key).where(
                    TargetQualityProfileRow.profile_key == key
                )
            ).all()
            if assigned:
                raise QualityProfileInUseError(
                    f"quality profile {key!r} is still assigned to "
                    f"{counted(len(assigned), 'library title')}"
                )
            deleted = cast(
                "CursorResult[Any]",
                session.execute(
                    delete(QualityProfileRow).where(QualityProfileRow.profile_key == key)
                ),
            )
            if deleted.rowcount == 0:
                raise LookupError(f"unknown quality profile: {key!r}")
            retire_quality_profile(session, key)

    def get(self, key: str) -> QualityProfile:
        with read_snapshot(self._engine) as session:
            row = session.scalar(
                select(QualityProfileRow).where(QualityProfileRow.profile_key == key)
            )
            if row is None:
                raise LookupError(f"unknown quality profile: {key!r}")
            return self._values(session, (row,))[0]

    def list(self) -> tuple[QualityProfile, ...]:
        with read_snapshot(self._engine) as session:
            rows = session.scalars(select(QualityProfileRow).order_by(QualityProfileRow.id)).all()
            return self._values(session, rows)

    def assign(
        self,
        target: LibraryTarget,
        profile_key: str,
        *,
        expected_domain: str | None = None,
    ) -> None:
        with store_session(self._engine) as session, session.begin():
            self._assign(session, target, profile_key, expected_domain=expected_domain)

    def _assign(
        self,
        session: Session,
        target: LibraryTarget,
        profile_key: str,
        *,
        expected_domain: str | None = None,
    ) -> None:
        """Assign a profile using a transaction owned by the caller."""

        self._require(session, profile_key, expected_domain)
        row = session.scalar(select(TargetQualityProfileRow).where(*self._match(target)))
        if row is None:
            session.add(
                TargetQualityProfileRow(
                    owner=target.owner,
                    target_key=target.key,
                    profile_key=profile_key,
                )
            )
        else:
            row.profile_key = profile_key

    @staticmethod
    def _require(session: Session, profile_key: str, expected_domain: str | None) -> None:
        """Refuse a profile a title cannot use, naming those of its domain it can."""

        domain = session.scalar(
            select(QualityProfileRow.domain).where(QualityProfileRow.profile_key == profile_key)
        )
        if domain is not None and expected_domain in (None, domain):
            return
        choices = ""
        if expected_domain is not None:
            keys = session.scalars(
                select(QualityProfileRow.profile_key)
                .where(QualityProfileRow.domain == expected_domain)
                .order_by(QualityProfileRow.id)
            ).all()
            choices = (
                f"; {expected_domain} quality profiles: {', '.join(map(repr, keys))}"
                if keys
                else f"; there is no {expected_domain} quality profile, so add one first"
            )
        if domain is None:
            raise LookupError(f"unknown quality profile: {profile_key!r}{choices}")
        raise ValueError(
            f"quality profile {profile_key!r} belongs to domain {domain!r}, "
            f"not {expected_domain!r}{choices}"
        )

    def unassign(self, target: LibraryTarget) -> None:
        """Drop any assignment; a target that never had one is not an error."""

        with store_session(self._engine) as session, session.begin():
            session.execute(delete(TargetQualityProfileRow).where(*self._match(target)))

    def assignment(self, target: LibraryTarget) -> str | None:
        with store_session(self._engine) as session:
            return session.scalar(
                select(TargetQualityProfileRow.profile_key).where(*self._match(target))
            )

    def assignments(
        self, targets: Collection[LibraryTarget] | None = None
    ) -> Mapping[LibraryTarget, str]:
        """Target assignments: every one, or only ``targets``'.

        A read about a few targets reads only theirs: one title's page read
        every assignment in the library to judge its own cutoff, which was two
        thirds of it at ten thousand titles. Past
        :data:`KEYED_READ_LIMIT` targets one whole read is cheaper, so the
        answer may hold more targets than were asked for, never fewer.
        """

        if targets is not None and len(targets) > KEYED_READ_LIMIT:
            targets = None
        found: dict[LibraryTarget, str] = {}
        # Columns, not rows: every list read asks this of the whole library,
        # and building ten thousand ORM rows was a tenth of it.
        with store_session(self._engine) as session:
            for where in target_conditions(
                targets, TargetQualityProfileRow.owner, TargetQualityProfileRow.target_key
            ):
                rows = session.execute(
                    select(
                        TargetQualityProfileRow.owner,
                        TargetQualityProfileRow.target_key,
                        TargetQualityProfileRow.profile_key,
                    ).where(*where)
                ).all()
                found.update((LibraryTarget(owner, key), profile) for owner, key, profile in rows)
        return found

    @staticmethod
    def _match(target: LibraryTarget) -> tuple[ColumnElement[bool], ...]:
        return (
            TargetQualityProfileRow.owner == target.owner,
            TargetQualityProfileRow.target_key == target.key,
        )

    @staticmethod
    def _insert(session: Session, profile: QualityProfile) -> QualityProfile:
        row = QualityProfileRow(profile_key=profile.key)
        session.add(row)
        return QualityProfileStore._write(session, row, profile)

    @staticmethod
    def _write(session: Session, row: QualityProfileRow, profile: QualityProfile) -> QualityProfile:
        """Write a profile's fields and children onto a parent row.

        The row is either brand new or the one the profile already had; the
        flush below allocates an id only in the first case, which is what keeps
        an edit from moving the profile to the end of the id order.
        """

        row.name = profile.name
        row.domain = profile.domain
        row.language = profile.language.value if profile.language is not None else None
        row.min_format_score = profile.min_format_score
        row.cutoff = profile.cutoff
        row.cutoff_format_score = profile.cutoff_format_score
        row.upgrade_allowed = profile.upgrade_allowed
        row.min_upgrade_format_score = profile.min_upgrade_format_score
        session.flush()
        session.add_all(
            QualityProfileFormatScoreRow(profile_id=row.id, format_key=key, score=score)
            for key, score in sorted(profile.format_scores.items())
        )
        for position, group in enumerate(profile.groups):
            group_row = QualityProfileGroupRow(profile_id=row.id, position=position)
            session.add(group_row)
            session.flush()
            session.add_all(
                QualityProfileGroupItemRow(
                    group_id=group_row.id,
                    definition_id=definition_id,
                    position=item_position,
                )
                for item_position, definition_id in enumerate(group.definition_ids)
            )
        return QualityProfile(
            row.id,
            profile.key,
            profile.name,
            profile.groups,
            profile.language,
            dict(profile.format_scores),
            profile.min_format_score,
            profile.cutoff,
            profile.cutoff_format_score,
            profile.upgrade_allowed,
            profile.min_upgrade_format_score,
            profile.domain,
        )

    @staticmethod
    def _values(session: Session, rows: Sequence[QualityProfileRow]) -> tuple[QualityProfile, ...]:
        """The profiles of ``rows``, their groups, items and scores read in three statements.

        Every decision policy reads its profile, and a read per quality group
        was a statement per group per policy.
        """

        profile_ids = [row.id for row in rows]
        # One IN list of ids, unbatched: formats, profiles and their groups
        # number in the hundreds, far below SQLite's 32,766 bound parameters.
        groups: dict[int, dict[int, list[str]]] = {profile_id: {} for profile_id in profile_ids}
        group_profiles: dict[int, int] = {}
        for group_id, profile_id in session.execute(
            select(QualityProfileGroupRow.id, QualityProfileGroupRow.profile_id)
            .where(QualityProfileGroupRow.profile_id.in_(profile_ids))
            .order_by(QualityProfileGroupRow.profile_id, QualityProfileGroupRow.position)
        ).all():
            groups[profile_id][group_id] = []
            group_profiles[group_id] = profile_id
        for group_id, definition_id in session.execute(
            select(QualityProfileGroupItemRow.group_id, QualityProfileGroupItemRow.definition_id)
            .where(QualityProfileGroupItemRow.group_id.in_(group_profiles))
            .order_by(QualityProfileGroupItemRow.group_id, QualityProfileGroupItemRow.position)
        ).all():
            groups[group_profiles[group_id]][group_id].append(definition_id)
        scores: dict[int, dict[str, int]] = {profile_id: {} for profile_id in profile_ids}
        for entry in session.scalars(
            select(QualityProfileFormatScoreRow)
            .where(QualityProfileFormatScoreRow.profile_id.in_(profile_ids))
            .order_by(
                QualityProfileFormatScoreRow.profile_id, QualityProfileFormatScoreRow.format_key
            )
        ).all():
            scores[entry.profile_id][entry.format_key] = entry.score
        return tuple(
            QualityProfile(
                row.id,
                row.profile_key,
                row.name,
                tuple(QualityGroup(tuple(items)) for items in groups[row.id].values()),
                Language(row.language) if row.language is not None else None,
                scores[row.id],
                row.min_format_score,
                row.cutoff,
                row.cutoff_format_score,
                row.upgrade_allowed,
                row.min_upgrade_format_score,
                row.domain,
            )
            for row in rows
        )
