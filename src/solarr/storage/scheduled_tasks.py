"""Durable schedule of periodic host tasks and the sweep's backoff (ADR-0055)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import Engine, delete, select, tuple_

from solarr.media import LibraryTarget
from solarr.transaction import store_session

from .schema import ScheduledTaskRow, SearchSweepItemRow

__all__ = ["ScheduledTaskStore", "SearchSweepStore", "SweepBackoff", "TaskRun"]


def _store_time(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None)


def _load_time(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class TaskRun:
    """The latest pass of one scheduled task."""

    key: str
    started: datetime
    finished: datetime | None
    summary: str


class ScheduledTaskStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, key: str) -> TaskRun | None:
        with store_session(self._engine) as session:
            row = session.get(ScheduledTaskRow, key)
            return None if row is None else _task_run(row)

    def started(self, key: str, at: datetime) -> None:
        """Record a pass as begun; its finish and summary are cleared."""

        with store_session(self._engine) as session, session.begin():
            session.merge(
                ScheduledTaskRow(
                    task_key=key, last_started=_store_time(at), last_finished=None, last_summary=""
                )
            )

    def finished(self, key: str, at: datetime, summary: str) -> None:
        with store_session(self._engine) as session, session.begin():
            row = session.get(ScheduledTaskRow, key)
            if row is None:
                row = ScheduledTaskRow(task_key=key, last_started=_store_time(at))
                session.add(row)
            row.last_finished = _store_time(at)
            row.last_summary = summary


def _task_run(row: ScheduledTaskRow) -> TaskRun:
    return TaskRun(
        row.task_key,
        _load_time(row.last_started),
        None if row.last_finished is None else _load_time(row.last_finished),
        row.last_summary,
    )


@dataclass(frozen=True, slots=True)
class SweepBackoff:
    """When the sweep may search one item again, after a search with no grab."""

    target: LibraryTarget
    item_key: str
    attempts: int
    last_searched: datetime
    next_due: datetime
    dated: date | None


class SearchSweepStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def all(self) -> dict[tuple[LibraryTarget, str], SweepBackoff]:
        with store_session(self._engine) as session:
            rows = session.scalars(select(SearchSweepItemRow)).all()
            return {
                (backoff.target, backoff.item_key): backoff
                for backoff in (_backoff(row) for row in rows)
            }

    def save(self, backoff: SweepBackoff) -> None:
        with store_session(self._engine) as session, session.begin():
            session.merge(
                SearchSweepItemRow(
                    owner=backoff.target.owner,
                    target_key=backoff.target.key,
                    item_key=backoff.item_key,
                    attempts=backoff.attempts,
                    last_searched=_store_time(backoff.last_searched),
                    next_due=_store_time(backoff.next_due),
                    dated=backoff.dated,
                )
            )

    def forget(self, items: Iterable[tuple[LibraryTarget, str]]) -> None:
        keys = [(target.owner, target.key, item_key) for target, item_key in items]
        if not keys:
            return
        with store_session(self._engine) as session, session.begin():
            # SQLite bounds bound parameters per statement; three per key.
            for start in range(0, len(keys), 300):
                session.execute(
                    delete(SearchSweepItemRow).where(
                        tuple_(
                            SearchSweepItemRow.owner,
                            SearchSweepItemRow.target_key,
                            SearchSweepItemRow.item_key,
                        ).in_(keys[start : start + 300])
                    )
                )


def _backoff(row: SearchSweepItemRow) -> SweepBackoff:
    return SweepBackoff(
        LibraryTarget(row.owner, row.target_key),
        row.item_key,
        row.attempts,
        _load_time(row.last_searched),
        _load_time(row.next_due),
        row.dated,
    )
