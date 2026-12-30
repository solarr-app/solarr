"""SQLite persistence for review-only cleanup scans."""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast
from uuid import uuid4

from sqlalchemy import ColumnElement, Engine, case, func, insert, select, tuple_
from sqlalchemy.orm import Session

from solarr.library.cleanup import (
    CandidateStatus,
    CandidateVerdict,
    CleanupCandidate,
    CleanupConflictError,
    CleanupScan,
    ScanState,
    apply_live_status,
)
from solarr.media import CleanupPreset, LibraryTarget
from solarr.system.jobs import JobState
from solarr.transaction import holds_uncommitted, store_session

from .generation import TARGET_REVISIONS, changed_targets, read_generation, target_conditions
from .jobs import end_job
from .schema import CleanupCandidateRow, CleanupExclusionRow, CleanupScanRow, JobRow
from .snapshot import read_snapshot


class CleanupStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create(self, instance_key: str, age_days: int, identity: str) -> tuple[CleanupScan, bool]:
        with store_session(self._engine) as session, session.begin():
            active = session.scalar(
                select(CleanupScanRow).where(
                    CleanupScanRow.instance_key == instance_key,
                    CleanupScanRow.state.in_(("queued", "running")),
                )
            )
            if active is not None:
                if active.age_days == age_days and active.configuration_identity == identity:
                    return self._scan(active), False
                raise CleanupConflictError("this connector already has an active cleanup scan")
            identifier = uuid4().hex
            now = datetime.now(UTC).replace(tzinfo=None)
            job = JobRow(
                kind="cleanup-scan",
                request_json=json.dumps(
                    {"scan_id": identifier, "instance_key": instance_key, "age_days": age_days}
                ),
                state=JobState.QUEUED.value,
                created=now,
                started=None,
                ended=None,
                message="",
                result_json="{}",
            )
            session.add(job)
            session.flush()
            row = CleanupScanRow(
                id=identifier,
                instance_key=instance_key,
                age_days=age_days,
                state="queued",
                job_id=job.id,
                created=now,
                completed=None,
                expires_at=None,
                user_count=0,
                message="",
                row_count=0,
                configuration_identity=identity,
            )
            session.add(row)
            session.flush()
            return self._scan(row), True

    def get(self, scan_id: str) -> CleanupScan:
        with store_session(self._engine) as session:
            row = session.get(CleanupScanRow, scan_id)
            if row is None:
                raise LookupError(f"unknown cleanup scan: {scan_id!r}")
            return self._scan(row)

    def list(self, limit: int) -> tuple[CleanupScan, ...]:
        with store_session(self._engine) as session:
            rows = session.scalars(
                select(CleanupScanRow).order_by(CleanupScanRow.created.desc()).limit(limit)
            ).all()
            return tuple(self._scan(row) for row in rows)

    def mark_running(self, scan_id: str) -> None:
        with store_session(self._engine) as session, session.begin():
            row = self._required(session, scan_id)
            if row.state != "queued":
                raise CleanupConflictError("cleanup scan is not queued")
            row.state = "running"

    def complete(
        self,
        scan_id: str,
        observed_at: datetime,
        user_count: int,
        rows: Sequence[CleanupCandidate],
        *,
        inventory_revision: int | None = None,
    ) -> None:
        if not observed_at.tzinfo or observed_at.utcoffset() != timedelta(0):
            raise ValueError("snapshot observation time must be UTC")
        with store_session(self._engine) as session, session.begin():
            scan = self._required(session, scan_id)
            if scan.state != "running":
                raise CleanupConflictError("cleanup scan is not running")
            if rows:
                session.execute(
                    insert(CleanupCandidateRow),
                    [
                        {
                            "scan_id": scan_id,
                            "position": position,
                            "owner": value.target.owner,
                            "target_key": value.target.key,
                            "title": value.title,
                            "title_sort": value.title.casefold(),
                            # The scan's verdict: a read derives the rest.
                            "preset": value.preset,
                            "status": value.verdict,
                            "reason": value.verdict_reason,
                            "match_reason": value.match_reason,
                            "external_id": value.external_id,
                            "added_at": self._store_time(value.added_at),
                            "age_days": value.age_days,
                            "size_bytes": value.size_bytes,
                            "file_count": value.file_count,
                            "inventory_identity": value.inventory_identity,
                        }
                        for position, value in enumerate(rows)
                    ],
                )
            completed = datetime.now(UTC).replace(tzinfo=None)
            scan.state = "completed"
            scan.completed = completed
            observed = self._store_time(observed_at)
            assert observed is not None
            scan.expires_at = min(scan.created, observed) + timedelta(hours=24)
            scan.user_count = user_count
            scan.message = ""
            scan.row_count = len(rows)
            scan.inventory_revision = inventory_revision

    def fail(self, scan_id: str, message: str) -> None:
        with store_session(self._engine) as session, session.begin():
            row = self._required(session, scan_id)
            if row.state in {"completed", "failed", "interrupted"}:
                return
            now = datetime.now(UTC)
            row.state = "failed"
            row.completed = now.replace(tzinfo=None)
            row.message = message
            end_job(session, row.job_id, JobState.FAILED, message, now)

    def interrupt_active(self) -> None:
        with store_session(self._engine) as session, session.begin():
            now = datetime.now(UTC).replace(tzinfo=None)
            rows = session.scalars(
                select(CleanupScanRow).where(CleanupScanRow.state.in_(("queued", "running")))
            ).all()
            for row in rows:
                row.state = "interrupted"
                row.completed = now
                row.message = "interrupted by host restart"

    def rows(self, scan_id: str) -> tuple[CleanupCandidate, ...]:
        with store_session(self._engine) as session:
            self._required(session, scan_id)
            rows = session.scalars(
                select(CleanupCandidateRow)
                .where(CleanupCandidateRow.scan_id == scan_id)
                .order_by(CleanupCandidateRow.position)
            ).all()
            return tuple(self._candidate(row) for row in rows)

    def candidate_identities(
        self, scan_id: str, targets: Collection[LibraryTarget]
    ) -> dict[LibraryTarget, str]:
        if not targets:
            return {}
        identities: dict[LibraryTarget, str] = {}
        with read_snapshot(self._engine) as session:
            for where in target_conditions(
                targets, CleanupCandidateRow.owner, CleanupCandidateRow.target_key
            ):
                rows = session.execute(
                    select(
                        CleanupCandidateRow.owner,
                        CleanupCandidateRow.target_key,
                        CleanupCandidateRow.inventory_identity,
                    ).where(CleanupCandidateRow.scan_id == scan_id, *where)
                ).all()
                for owner, target_key, inventory_identity in rows:
                    identities[LibraryTarget(owner, target_key)] = inventory_identity
        return identities

    def page(
        self,
        scan_id: str,
        *,
        preset: str,
        status: str,
        sort: str,
        direction: str,
        offset: int,
        limit: int,
        global_override: tuple[Literal["unavailable", "stale"], str] | None = None,
        stale_targets: frozenset[LibraryTarget] = frozenset(),
        expected_revision: int | None = None,
        excluding: Collection[str] = (),
    ) -> tuple[tuple[CleanupCandidate, ...], int] | None:
        with read_snapshot(self._engine) as session:
            if (
                expected_revision is not None
                and read_generation(session, TARGET_REVISIONS) != expected_revision
            ):
                return None
            if global_override is not None and status not in {"all", global_override[0]}:
                return (), 0
            if global_override is None and (
                status == "unavailable" or (status == "stale" and not stale_targets)
            ):
                return (), 0

            c = CleanupCandidateRow
            e = CleanupExclusionRow
            conditions: list[ColumnElement[bool]] = [c.scan_id == scan_id]
            if preset != "all":
                conditions.append(c.preset == preset)
            if excluding:
                conditions.append(c.owner.not_in(excluding))
            stale_pairs = sorted((target.owner, target.key) for target in stale_targets)
            if global_override is None:
                if status == "stale":
                    conditions.append(tuple_(c.owner, c.target_key).in_(stale_pairs))
                elif status == "excluded":
                    conditions.append(e.owner.is_not(None))
                    if stale_pairs:
                        conditions.append(tuple_(c.owner, c.target_key).not_in(stale_pairs))
                elif status != "all":
                    conditions.append(c.status == status)
                    conditions.append(e.owner.is_(None))
                    if stale_pairs:
                        conditions.append(tuple_(c.owner, c.target_key).not_in(stale_pairs))

            join_on = (e.owner == c.owner) & (e.target_key == c.target_key)
            total = int(
                session.scalar(
                    select(func.count()).select_from(c).outerjoin(e, join_on).where(*conditions)
                )
                or 0
            )
            if total == 0 or offset >= total:
                return (), total

            rows = session.execute(
                select(c, e.owner.is_not(None))
                .outerjoin(e, join_on)
                .where(*conditions)
                .order_by(*self._order_columns(sort, direction))
                .limit(limit)
                .offset(offset)
            ).all()

        return (
            tuple(
                apply_live_status(
                    candidate,
                    excluded=bool(is_excluded),
                    global_override=global_override,
                    stale=candidate.target in stale_targets,
                )
                for row, is_excluded in rows
                for candidate in (self._candidate(row),)
            ),
            total,
        )

    def inventory_revision(self) -> int | None:
        """Current committed ``target_revisions`` counter, or None inside an uncommitted write."""
        if holds_uncommitted(self._engine):
            return None
        with read_snapshot(self._engine) as session:
            return read_generation(session, TARGET_REVISIONS)

    def changed_inventory(self, since: int) -> tuple[int, frozenset[LibraryTarget] | None]:
        """Current revision and targets stamped since ``since`` (or None if past the patch limit)."""
        with read_snapshot(self._engine) as session:
            now = read_generation(session, TARGET_REVISIONS)
            if now == since:
                return now, frozenset()
            return now, changed_targets(session, since, now)

    def excluded(self, target: LibraryTarget) -> bool:
        with store_session(self._engine) as session:
            return session.get(CleanupExclusionRow, (target.owner, target.key)) is not None

    def excluded_targets(self) -> frozenset[LibraryTarget]:
        with store_session(self._engine) as session:
            rows = session.scalars(select(CleanupExclusionRow)).all()
            return frozenset(LibraryTarget(row.owner, row.target_key) for row in rows)

    def set_excluded(self, target: LibraryTarget, excluded: bool) -> bool:
        with store_session(self._engine) as session, session.begin():
            row = session.get(CleanupExclusionRow, (target.owner, target.key))
            if excluded and row is None:
                session.add(CleanupExclusionRow(owner=target.owner, target_key=target.key))
            elif not excluded and row is not None:
                session.delete(row)
            return excluded

    @staticmethod
    def _required(session: Session, scan_id: str) -> CleanupScanRow:
        row = session.get(CleanupScanRow, scan_id)
        if row is None:
            raise LookupError(f"unknown cleanup scan: {scan_id!r}")
        return row

    @classmethod
    def _scan(cls, row: CleanupScanRow) -> CleanupScan:
        created = cls._load_time(row.created)
        assert created is not None
        # The column is written only from ``ScanState`` values.
        return CleanupScan(
            row.id,
            row.instance_key,
            row.age_days,
            cast(ScanState, row.state),
            row.job_id,
            created,
            cls._load_time(row.completed),
            cls._load_time(row.expires_at),
            row.user_count,
            row.message,
            row.row_count,
            row.configuration_identity,
            row.inventory_revision,
        )

    @staticmethod
    def _order_columns(sort: str, direction: str) -> tuple[ColumnElement[Any], ...]:
        c = CleanupCandidateRow
        columns: tuple[Any, ...]
        if sort == "age":
            columns = (
                case((c.age_days.is_(None), 1), else_=0),
                func.coalesce(c.age_days, 0),
                c.title_sort,
                c.owner,
                c.target_key,
            )
        elif sort == "size":
            columns = (c.size_bytes, c.title_sort, c.owner, c.target_key)
        else:
            columns = (c.title_sort, c.owner, c.target_key)
        if direction == "desc":
            return tuple(col.desc() for col in columns)
        return tuple(col.asc() for col in columns)

    @classmethod
    def _candidate(cls, row: CleanupCandidateRow) -> CleanupCandidate:
        # Both columns are written only from their Literal types' values.
        return CleanupCandidate(
            LibraryTarget(row.owner, row.target_key),
            row.title,
            cast(CleanupPreset, row.preset),
            cast(CandidateStatus, row.status),
            row.reason,
            row.match_reason,
            row.external_id,
            cls._load_time(row.added_at),
            row.age_days,
            row.size_bytes,
            row.file_count,
            inventory_identity=row.inventory_identity,
            # The stored status is the scan's verdict; reads derive the rest.
            verdict=cast(CandidateVerdict, row.status),
            verdict_reason=row.reason,
        )

    @staticmethod
    def _store_time(value: datetime | None) -> datetime | None:
        return None if value is None else value.astimezone(UTC).replace(tzinfo=None)

    @staticmethod
    def _load_time(value: datetime | None) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)
