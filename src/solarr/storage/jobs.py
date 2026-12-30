"""SQLite persistence for host-owned background jobs."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import cast

from sqlalchemy import CursorResult, Engine, case, select, update
from sqlalchemy.orm import Session

from solarr.system.jobs import TERMINAL_JOB_STATES, Job, JobState
from solarr.transaction import store_session

from .schema import JobRow

#: The states a job can still leave, as stored.
UNFINISHED_JOB_STATES = tuple(state.value for state in JobState if state not in TERMINAL_JOB_STATES)


def end_job(
    session: Session,
    job_id: int,
    state: JobState,
    message: str,
    ended: datetime,
    *,
    result_json: str | None = None,
) -> bool:
    """End one job inside the caller's transaction; whether it was unfinished.

    The one way a store that commits a job together with its own rows ends it: only an unfinished
    job ends, and only once, so whichever of a
    domain transition and ``JobService`` gets there first is the one recorded.
    """

    if state not in TERMINAL_JOB_STATES:
        raise ValueError(f"a job cannot end {state.value}")
    if ended.utcoffset() is None:
        raise ValueError("a job's end time must carry its zone")
    stored = ended.astimezone(UTC).replace(tzinfo=None)
    values: dict[str, object] = {
        "state": state.value,
        # Never before the job started. Callers take ``ended`` before
        # their transaction acquires the write lock, so a worker can start the
        # job in between; a clock stepping back does the same. A stored job
        # that ends before it starts fails ``Job`` validation on every load.
        "ended": case((JobRow.started > stored, JobRow.started), else_=stored),
        "message": message,
    }
    if result_json is not None:
        values["result_json"] = result_json
    result = session.execute(
        update(JobRow)
        .where(JobRow.id == job_id, JobRow.state.in_(UNFINISHED_JOB_STATES))
        .values(**values)
    )
    assert isinstance(result, CursorResult)
    return result.rowcount == 1


class JobStore:
    """Persist immutable job values without exposing ORM rows."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, job: Job) -> Job:
        if job.id is not None:
            raise ValueError("a new job cannot already have an id")
        with store_session(self._engine) as session, session.begin():
            row = JobRow(
                kind=job.kind,
                request_json=self._document(job.request, "request"),
                state=job.state.value,
                created=self._stored_time(job.created),
                started=self._stored_optional_time(job.started),
                ended=self._stored_optional_time(job.ended),
                message=job.message,
                result_json=self._document(job.result, "result"),
            )
            session.add(row)
            session.flush()
            return self._value(row)

    def update(self, job: Job) -> Job:
        identifier = self._identifier(job.id)
        with store_session(self._engine) as session, session.begin():
            row = session.get(JobRow, identifier)
            if row is None:
                raise LookupError(f"unknown job: {job.id!r}")
            row.kind = job.kind
            row.request_json = self._document(job.request, "request")
            row.state = job.state.value
            row.created = self._stored_time(job.created)
            row.started = self._stored_optional_time(job.started)
            row.ended = self._stored_optional_time(job.ended)
            row.message = job.message
            row.result_json = self._document(job.result, "result")
            session.flush()
            return self._value(row)

    def compare_and_set(self, job: Job, expected: JobState) -> Job | None:
        identifier = self._identifier(job.id)
        with store_session(self._engine) as session, session.begin():
            changed = (
                session.query(JobRow)
                .filter(JobRow.id == identifier, JobRow.state == expected.value)
                .update(
                    {
                        JobRow.kind: job.kind,
                        JobRow.request_json: self._document(job.request, "request"),
                        JobRow.state: job.state.value,
                        JobRow.created: self._stored_time(job.created),
                        JobRow.started: self._stored_optional_time(job.started),
                        JobRow.ended: self._stored_optional_time(job.ended),
                        JobRow.message: job.message,
                        JobRow.result_json: self._document(job.result, "result"),
                    },
                    synchronize_session=False,
                )
            )
            if changed != 1:
                return None
            session.flush()
            row = session.get(JobRow, identifier)
            assert row is not None
            return self._value(row)

    def get(self, job_id: int | str) -> Job:
        with store_session(self._engine) as session:
            row = session.get(JobRow, self._identifier(job_id))
            if row is None:
                raise LookupError(f"unknown job: {job_id!r}")
            return self._value(row)

    def list(self) -> tuple[Job, ...]:
        with store_session(self._engine) as session:
            rows = session.scalars(select(JobRow).order_by(JobRow.id)).all()
            return tuple(self._value(row) for row in rows)

    @staticmethod
    def _identifier(job_id: int | str | None) -> int:
        if job_id is None:
            raise ValueError("a stored job must have an id")
        try:
            identifier = int(job_id)
        except ValueError:
            raise LookupError(f"unknown job: {job_id!r}") from None
        if isinstance(job_id, str) and str(identifier) != job_id:
            raise LookupError(f"unknown job: {job_id!r}")
        return identifier

    @staticmethod
    def _document(document: object, label: str) -> str:
        try:
            return json.dumps(document, sort_keys=True, separators=(",", ":"))
        except (TypeError, ValueError) as error:
            raise ValueError(f"job {label} must be JSON-serializable") from error

    @staticmethod
    def _stored_time(value: datetime) -> datetime:
        return value.astimezone(UTC).replace(tzinfo=None)

    @classmethod
    def _stored_optional_time(cls, value: datetime | None) -> datetime | None:
        return cls._stored_time(value) if value is not None else None

    @staticmethod
    def _loaded_time(value: datetime) -> datetime:
        return value.replace(tzinfo=UTC)

    @classmethod
    def _loaded_optional_time(cls, value: datetime | None) -> datetime | None:
        return cls._loaded_time(value) if value is not None else None

    @classmethod
    def _value(cls, row: JobRow) -> Job:
        request = cls._mapping(row.request_json, "request")
        result = cls._mapping(row.result_json, "result")
        created = cls._loaded_time(row.created)
        started = cls._loaded_optional_time(row.started)
        ended = cls._loaded_optional_time(row.ended)
        # Writers no longer store an inverted order, but a row from an
        # earlier version or a clock step would otherwise fail validation on
        # every load, and the host lists every job when it starts.
        if started is not None and started < created:
            started = created
        if ended is not None and ended < (started or created):
            ended = started or created
        return Job(
            row.id,
            row.kind,
            request,
            JobState(row.state),
            created,
            started,
            ended,
            row.message,
            result,
        )

    @staticmethod
    def _mapping(raw: str, label: str) -> dict[str, object]:
        value: object = json.loads(raw)
        if not isinstance(value, dict):
            raise TypeError(f"stored job {label} is malformed")
        mapping = cast(dict[object, object], value)
        if any(not isinstance(key, str) for key in mapping):
            raise ValueError(f"stored job {label} is malformed")
        return cast(dict[str, object], mapping)
