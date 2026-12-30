"""SQLite persistence for search operations and their atomic reservations."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Engine, case, delete, func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from solarr.acquisition.search_operations import (
    ACTIVE_PHASES,
    DISPATCHED_PHASES,
    PHASE_TRANSITIONS,
    SearchBusyError,
    SearchOperation,
    SearchOutcome,
    SearchPhase,
    phases_into,
)
from solarr.media import LibraryTarget
from solarr.system.jobs import TERMINAL_JOB_STATES, JobState
from solarr.transaction import store_session

from .jobs import UNFINISHED_JOB_STATES, end_job
from .schema import JobRow, SearchOperationRow, SearchReservationRow

# A lost race is settled by the next read, so a few attempts are plenty.
_RESERVE_ATTEMPTS = 3


def _from(*targets: SearchPhase) -> tuple[str, ...]:
    """The stored phases a guarded update may move from to reach ``targets``."""

    return tuple(sorted(phase.value for phase in phases_into(*targets)))


def _move(source: str, target: SearchPhase) -> str:
    """``target`` as stored, after checking the table allows the move."""

    if target not in PHASE_TRANSITIONS.get(SearchPhase(source), frozenset()):
        raise ValueError(f"a search cannot move from {source} to {target.value}")
    return target.value


_ACTIVE = tuple(sorted(phase.value for phase in ACTIVE_PHASES))
_DISPATCHED = tuple(sorted(phase.value for phase in DISPATCHED_PHASES))


def _rowcount(result: object) -> int:
    assert isinstance(result, CursorResult)
    return result.rowcount


class SearchOperationStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def reserve(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str,
        *,
        deadline: datetime,
    ) -> tuple[SearchOperation, bool]:
        # A concurrent transaction that won the unique reservation is committed
        # by the time this one fails, so a re-read finds it and applies the same
        # exact-join/partial-overlap contract. An IntegrityError that persists
        # is not a lost race, and goes to the caller.
        for _ in range(_RESERVE_ATTEMPTS - 1):
            try:
                return self._reserve_once(target, item_keys, category, deadline=deadline)
            except IntegrityError:
                continue
        return self._reserve_once(target, item_keys, category, deadline=deadline)

    def _reserve_once(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str,
        *,
        deadline: datetime,
    ) -> tuple[SearchOperation, bool]:
        now = datetime.now(UTC).replace(tzinfo=None)
        operation_id = uuid4().hex
        with store_session(self._engine) as session, session.begin():
            blocking = session.scalars(
                select(SearchReservationRow).where(
                    SearchReservationRow.owner == target.owner,
                    SearchReservationRow.target_key == target.key,
                    SearchReservationRow.item_key.in_(item_keys),
                )
            ).all()
            ids: list[str] = []
            for blocking_id in sorted({row.operation_id for row in blocking}):
                existing, existing_job = self._load(session, blocking_id)
                if JobState(existing_job.state) in TERMINAL_JOB_STATES:
                    # A reservation outlived its operation's job: the
                    # job ended while the row's terminal write failed, or
                    # ``finish`` committed between the two reads above, since
                    # pysqlite opens no transaction for a SELECT. Either way
                    # nothing will run it; a retry is a new attempt (ADR-0051).
                    # A busy answer below rolls this back too; a later call or
                    # expire() reclaims it then.
                    self._release_ended(session, existing)
                    continue
                ids.append(blocking_id)
            if ids:
                if len(ids) == 1:
                    existing, existing_job = self._load(session, ids[0])
                    if (
                        tuple(json.loads(existing.item_keys_json)) == item_keys
                        and existing.category == category
                    ):
                        return self._value(session, existing, existing_job), False
                raise SearchBusyError(tuple(ids))
            job = JobRow(
                kind="automatic-search",
                request_json=json.dumps(
                    {
                        "target": f"{target.owner}/{target.key}",
                        "items": item_keys,
                        "category": category,
                    }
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
            row = SearchOperationRow(
                id=operation_id,
                job_id=job.id,
                owner=target.owner,
                target_key=target.key,
                category=category,
                item_keys_json=json.dumps(item_keys),
                phase=SearchPhase.QUEUED.value,
                generation=1,
                deadline=deadline.astimezone(UTC).replace(tzinfo=None),
                cancel_requested=False,
                acquisition_id=None,
                reused=False,
                outcome=SearchOutcome.PENDING.value,
                late_acquisition_id=None,
            )
            session.add(row)
            session.add_all(
                SearchReservationRow(
                    owner=target.owner,
                    target_key=target.key,
                    item_key=item,
                    operation_id=operation_id,
                )
                for item in item_keys
            )
            session.flush()
            return self._value(session, row), True

    def get(self, operation_id: str) -> SearchOperation:
        with store_session(self._engine) as session:
            return self._value(session, *self._load(session, operation_id))

    def list_target(self, target: LibraryTarget, *, limit: int = 20) -> tuple[SearchOperation, ...]:
        # One statement: every active operation and the newest terminal ones.
        # Separate active/terminal queries could list an operation twice when
        # it finished between them (see _load for why reads must not split).
        # row_number() needs SQLite 3.25 or newer (window functions).
        terminal_values = tuple(state.value for state in TERMINAL_JOB_STATES)
        terminal = case((JobRow.state.in_(terminal_values), 1), else_=0)
        ranked = (
            select(
                SearchOperationRow.id,
                terminal.label("terminal"),
                func.row_number()
                .over(partition_by=terminal, order_by=SearchOperationRow.job_id.desc())
                .label("rank"),
            )
            .join(JobRow, JobRow.id == SearchOperationRow.job_id)
            .where(
                SearchOperationRow.owner == target.owner,
                SearchOperationRow.target_key == target.key,
            )
            .subquery()
        )
        with store_session(self._engine) as session:
            rows = session.execute(
                select(SearchOperationRow, JobRow)
                .join(JobRow, JobRow.id == SearchOperationRow.job_id)
                .join(ranked, ranked.c.id == SearchOperationRow.id)
                .where(or_(ranked.c.terminal == 0, ranked.c.rank <= limit))
                .order_by(ranked.c.terminal, SearchOperationRow.job_id.desc())
            ).all()
            return tuple(self._value(session, row, job) for row, job in rows)

    def list_active(self) -> tuple[SearchOperation, ...]:
        """Every operation not finished yet, across the library, oldest first."""

        # By the unfinished states, not "not terminal": ix_jobs_state then
        # reads only the few live jobs instead of every job ever recorded.
        with store_session(self._engine) as session:
            rows = session.execute(
                select(SearchOperationRow, JobRow)
                .join(JobRow, JobRow.id == SearchOperationRow.job_id)
                .where(JobRow.state.in_(UNFINISHED_JOB_STATES))
                .order_by(SearchOperationRow.job_id)
            ).all()
            return tuple(self._value(session, row, job) for row, job in rows)

    def begin_dispatch(self, operation_id: str, generation: int) -> bool:
        with store_session(self._engine) as session, session.begin():
            changed = (
                session.query(SearchOperationRow)
                .filter(
                    SearchOperationRow.id == operation_id,
                    SearchOperationRow.generation == generation,
                    SearchOperationRow.cancel_requested.is_(False),
                    SearchOperationRow.phase.in_(_from(SearchPhase.DISPATCHING)),
                )
                .update(
                    {SearchOperationRow.phase: SearchPhase.DISPATCHING.value},
                    synchronize_session=False,
                )
            )
            return changed == 1

    def begin_running(self, operation_id: str, generation: int, deadline: datetime) -> bool:
        with store_session(self._engine) as session, session.begin():
            running_jobs = select(JobRow.id).where(JobRow.state == JobState.RUNNING.value)
            changed = _rowcount(
                session.execute(
                    update(SearchOperationRow)
                    .where(
                        SearchOperationRow.id == operation_id,
                        SearchOperationRow.generation == generation,
                        SearchOperationRow.phase.in_(_from(SearchPhase.SEARCHING)),
                        SearchOperationRow.job_id.in_(running_jobs),
                    )
                    .values(
                        phase=SearchPhase.SEARCHING.value,
                        deadline=deadline.astimezone(UTC).replace(tzinfo=None),
                    )
                )
            )
            return changed == 1

    def finish(
        self,
        operation_id: str,
        generation: int,
        acquisition_id: str | None,
        outcome: SearchOutcome,
        reused: bool,
        message: str = "",
    ) -> bool:
        with store_session(self._engine) as session, session.begin():
            cancelled_outcome = (
                SearchOutcome.DOWNLOAD_ALREADY_STARTED
                if outcome in {SearchOutcome.STARTED, SearchOutcome.REUSED}
                else outcome
            )
            terminal_outcome = case(
                (SearchOperationRow.cancel_requested.is_(True), cancelled_outcome.value),
                else_=outcome.value,
            )
            changed = _rowcount(
                session.execute(
                    update(SearchOperationRow)
                    .where(
                        SearchOperationRow.id == operation_id,
                        SearchOperationRow.generation == generation,
                        SearchOperationRow.phase.in_(_from(SearchPhase.FINISHED)),
                    )
                    .values(
                        acquisition_id=None if acquisition_id is None else int(acquisition_id),
                        reused=reused,
                        outcome=terminal_outcome,
                        phase=SearchPhase.FINISHED.value,
                    )
                )
            )
            if changed != 1:
                if acquisition_id is not None:
                    session.execute(
                        update(SearchOperationRow)
                        .where(SearchOperationRow.id == operation_id)
                        .values(late_acquisition_id=int(acquisition_id))
                    )
                return False
            row = session.get(SearchOperationRow, operation_id)
            assert row is not None
            job_result = json.dumps(
                {"acquisition": acquisition_id, "outcome": row.outcome, "reused": reused}
            )
            end_job(
                session,
                row.job_id,
                JobState.COMPLETED,
                message,
                datetime.now(UTC),
                result_json=job_result,
            )
            session.execute(
                delete(SearchReservationRow).where(SearchReservationRow.operation_id == row.id)
            )
            return True

    def cancel(self, operation_id: str) -> tuple[SearchOperation, bool]:
        with store_session(self._engine) as session, session.begin():
            # One statement: a finish committed between a row read and a job
            # read would report a completed job over a still-searching row.
            row, job = self._load(session, operation_id)
            if JobState(job.state) in TERMINAL_JOB_STATES:
                return self._value(session, row, job), False
            changed = _rowcount(
                session.execute(
                    update(SearchOperationRow)
                    .where(
                        SearchOperationRow.id == operation_id,
                        SearchOperationRow.generation == row.generation,
                        SearchOperationRow.phase.in_(
                            _from(SearchPhase.CANCELLED, SearchPhase.FINISHING)
                        ),
                    )
                    .values(
                        cancel_requested=True,
                        # Past dispatch the client may be acting: the search
                        # finishes rather than ending cancelled.
                        phase=case(
                            (
                                SearchOperationRow.phase.in_(_from(SearchPhase.FINISHING)),
                                SearchPhase.FINISHING.value,
                            ),
                            else_=SearchPhase.CANCELLED.value,
                        ),
                        outcome=case(
                            (
                                SearchOperationRow.phase.in_(_from(SearchPhase.FINISHING)),
                                SearchOperationRow.outcome,
                            ),
                            else_=SearchOutcome.CANCELLED.value,
                        ),
                        generation=case(
                            (
                                SearchOperationRow.phase.in_(_from(SearchPhase.FINISHING)),
                                SearchOperationRow.generation,
                            ),
                            else_=SearchOperationRow.generation + 1,
                        ),
                    )
                )
            )
            if changed != 1:
                # The guarded UPDATE opened the write transaction, so this
                # reload reads the row and job that beat it, consistently.
                session.expire_all()
                row, job = self._load(session, operation_id)
                return self._value(session, row, job), False
            session.expire_all()
            row = session.get(SearchOperationRow, operation_id)
            assert row is not None
            if row.phase == SearchPhase.FINISHING.value:
                return self._value(session, row), True
            end_job(session, row.job_id, JobState.CANCELLED, "search cancelled", datetime.now(UTC))
            session.execute(
                delete(SearchReservationRow).where(SearchReservationRow.operation_id == row.id)
            )
            return self._value(session, row), False

    def fail(
        self, operation_id: str, generation: int, message: str, *, uncertain: bool = False
    ) -> None:
        """End a search that raised; ``uncertain`` when its client call's
        result is unknown, which only a dispatched search can be."""

        ending = (
            case(
                (
                    SearchOperationRow.phase.in_(_from(SearchPhase.UNCERTAIN)),
                    SearchPhase.UNCERTAIN.value,
                ),
                else_=SearchPhase.FAILED.value,
            )
            if uncertain
            else SearchPhase.FAILED.value
        )
        with store_session(self._engine) as session, session.begin():
            changed = _rowcount(
                session.execute(
                    update(SearchOperationRow)
                    .where(
                        SearchOperationRow.id == operation_id,
                        SearchOperationRow.generation == generation,
                        SearchOperationRow.phase.in_(_from(SearchPhase.FAILED)),
                    )
                    .values(
                        # Phase and outcome share these words; both read the
                        # phase before this update changes it.
                        outcome=ending,
                        phase=ending,
                        generation=SearchOperationRow.generation + 1,
                    )
                )
            )
            if changed != 1:
                return
            row = session.get(SearchOperationRow, operation_id)
            assert row is not None
            end_job(session, row.job_id, JobState.FAILED, message, datetime.now(UTC))
            session.execute(
                delete(SearchReservationRow).where(SearchReservationRow.operation_id == row.id)
            )

    def record_late(self, operation_id: str, acquisition_id: str) -> None:
        with store_session(self._engine) as session, session.begin():
            row = session.get(SearchOperationRow, operation_id)
            if row is not None:
                row.late_acquisition_id = int(acquisition_id)

    def next_deadline(self) -> datetime | None:
        # Match expire even when the job ended before its operation.
        with store_session(self._engine) as session:
            deadline = session.scalar(
                select(func.min(SearchOperationRow.deadline)).where(
                    SearchOperationRow.phase.in_(_ACTIVE)
                )
            )
            return None if deadline is None else deadline.replace(tzinfo=UTC)

    def expire(self, now: datetime) -> tuple[str, ...]:
        stored_now = now.astimezone(UTC).replace(tzinfo=None)
        expired: list[str] = []
        with store_session(self._engine) as session, session.begin():
            # By phase alone, as recover() is: an operation whose job
            # already ended but whose row was never written terminal still
            # holds its reservations. end_job leaves an ended job be.
            rows = session.scalars(
                select(SearchOperationRow).where(
                    SearchOperationRow.deadline <= stored_now,
                    SearchOperationRow.phase.in_(_ACTIVE),
                )
            ).all()
            for candidate in rows:
                ending = _move(
                    candidate.phase,
                    SearchPhase.UNCERTAIN
                    if candidate.phase in _DISPATCHED
                    else SearchPhase.TIMED_OUT,
                )
                changed = _rowcount(
                    session.execute(
                        update(SearchOperationRow)
                        .where(
                            SearchOperationRow.id == candidate.id,
                            SearchOperationRow.generation == candidate.generation,
                            SearchOperationRow.phase == candidate.phase,
                        )
                        .values(
                            outcome=SearchOutcome.TIMEOUT.value,
                            phase=ending,
                            generation=SearchOperationRow.generation + 1,
                        )
                    )
                )
                if changed != 1:
                    continue
                end_job(session, candidate.job_id, JobState.FAILED, "search deadline exceeded", now)
                session.execute(
                    delete(SearchReservationRow).where(
                        SearchReservationRow.operation_id == candidate.id
                    )
                )
                expired.append(candidate.id)
        return tuple(expired)

    def recover(self) -> None:
        """End every search a stopped host left unfinished, and free its items.

        Keyed on the operation's own phase, not its job's state, so it works
        whether or not ``JobService`` already ended the job: built
        first, it ends every unfinished job, and a recovery that skipped those
        would leave their searches holding their items for good. The job keeps
        whichever ending was written first.
        """

        now = datetime.now(UTC)
        with store_session(self._engine) as session, session.begin():
            rows = session.scalars(
                select(SearchOperationRow).where(SearchOperationRow.phase.in_(_ACTIVE))
            ).all()
            for row in rows:
                dispatched = row.phase in _DISPATCHED
                end_job(
                    session,
                    row.job_id,
                    JobState.FAILED,
                    "interrupted after download dispatch; status unknown"
                    if dispatched
                    else "interrupted by host restart",
                    now,
                )
                row.phase = _move(
                    row.phase, SearchPhase.UNCERTAIN if dispatched else SearchPhase.INTERRUPTED
                )
                row.outcome = (
                    SearchOutcome.UNCERTAIN if dispatched else SearchOutcome.INTERRUPTED
                ).value
                row.generation += 1
                session.execute(
                    delete(SearchReservationRow).where(SearchReservationRow.operation_id == row.id)
                )

    @staticmethod
    def _release_ended(session: Session, row: SearchOperationRow) -> None:
        """End an operation whose job already ended, and free its items.

        Guarded on the phase and generation it was read with, so an operation
        that ended meanwhile is left as it ended. A dispatch that had begun may
        have started a download, so it ends uncertain (ADR-0044); the job keeps
        the ending it already has.
        """

        ending = SearchPhase.UNCERTAIN if row.phase in _DISPATCHED else SearchPhase.FAILED
        session.execute(
            update(SearchOperationRow)
            .where(
                SearchOperationRow.id == row.id,
                SearchOperationRow.generation == row.generation,
                SearchOperationRow.phase.in_(_from(ending)),
            )
            .values(
                phase=ending.value,
                outcome=(
                    SearchOutcome.UNCERTAIN
                    if ending is SearchPhase.UNCERTAIN
                    else SearchOutcome.FAILED
                ).value,
                generation=SearchOperationRow.generation + 1,
            )
        )
        session.execute(
            delete(SearchReservationRow).where(SearchReservationRow.operation_id == row.id)
        )
        session.expire(row)

    @staticmethod
    def _load(session: Session, operation_id: str) -> tuple[SearchOperationRow, JobRow]:
        """Read an operation and its job in one statement.

        pysqlite opens no transaction for a SELECT, so two statements in one
        session each see the latest commit. ``finish`` commits the row and job
        together; reading them separately could report a completed job over a
        still-searching row with no acquisition.
        """

        found = session.execute(
            select(SearchOperationRow, JobRow)
            .join(JobRow, JobRow.id == SearchOperationRow.job_id)
            .where(SearchOperationRow.id == operation_id)
        ).one_or_none()
        if found is None:
            raise LookupError(f"unknown search operation: {operation_id!r}")
        return found

    @staticmethod
    def _value(
        session: Session, row: SearchOperationRow, job: JobRow | None = None
    ) -> SearchOperation:
        # Callers that read before any DML have no snapshot, so they pass the
        # job read in the same statement as the row.
        if job is None:
            job = session.get(JobRow, row.job_id)
        assert job is not None
        return SearchOperation(
            row.id,
            row.job_id,
            LibraryTarget(row.owner, row.target_key),
            tuple(json.loads(row.item_keys_json)),
            row.category,
            JobState(job.state),
            SearchPhase(row.phase),
            row.generation,
            job.created.replace(tzinfo=UTC),
            None if job.started is None else job.started.replace(tzinfo=UTC),
            None if job.ended is None else job.ended.replace(tzinfo=UTC),
            row.deadline.replace(tzinfo=UTC),
            row.cancel_requested,
            job.message,
            SearchOutcome(row.outcome),
            None if row.acquisition_id is None else str(row.acquisition_id),
            row.reused,
            None if row.late_acquisition_id is None else str(row.late_acquisition_id),
        )
