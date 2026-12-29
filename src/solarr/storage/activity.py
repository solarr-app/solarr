"""Recent activity, read from records the host already keeps.

No event table: a grab, an import and a failure are acquisition transitions in
the append-only ``acquisition_history``, and a search is a row in
``search_operations`` beside its job. Each source is read by its own integer
id, and the cursor is the pair of high-water marks.

Why ids are a safe cursor: SQLite has one writer at a time, and a row's id is
assigned inside the write transaction that commits it. A row with a larger id
can therefore only become visible after every smaller one has. Reading the
heads first and then only rows at or below them, in one snapshot, means a row
committed during the read lands above the returned cursor and is seen by the
next read: none is skipped and none is answered twice.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, override

from sqlalchemy import Engine, func, select, true
from sqlalchemy.orm import Session, aliased

from solarr.media import LibraryTarget
from solarr.queue import AcquisitionState

from .acquisitions import none_about
from .schema import (
    AcquisitionHistoryRow,
    AcquisitionItemRow,
    AcquisitionRow,
    JobRow,
    SearchOperationRow,
)
from .snapshot import read_snapshot

__all__ = ["ActivityCursor", "ActivityKind", "ActivityRow", "ActivityStore"]

type ActivityKind = Literal["grabbed", "imported", "failed", "searching"]


@dataclass(frozen=True, slots=True)
class ActivityCursor:
    """Both sources' high-water marks: the last transition and the last search job."""

    transition: int = 0
    search: int = 0

    @override
    def __str__(self) -> str:
        return f"{self.transition}.{self.search}"

    @classmethod
    def parse(cls, text: str) -> ActivityCursor:
        """Read a cursor this host answered; ValueError for anything else."""

        transition, separator, search = text.partition(".")
        if (
            not separator
            or not transition.isdecimal()
            or not search.isdecimal()
            or not transition.isascii()
            or not search.isascii()
        ):
            raise ValueError(f"not an activity cursor: {text!r}")
        return cls(int(transition), int(search))


@dataclass(frozen=True, slots=True)
class ActivityRow:
    """One thing that happened, unnamed: the target and items as core holds them.

    ``target`` and ``acquisition_id`` are None for a transition whose download
    was removed from the queue since: a cleared download is not news to name.
    """

    id: str
    kind: ActivityKind
    at: datetime
    target: LibraryTarget | None
    item_keys: tuple[str, ...]
    acquisition_id: str | None
    release_title: str | None
    message: str


_KINDS: dict[str, ActivityKind] = {
    AcquisitionState.GRABBED.value: "grabbed",
    AcquisitionState.IMPORTED.value: "imported",
    AcquisitionState.FAILED.value: "failed",
}


def _utc(value: datetime) -> datetime:
    # Stored naive in UTC, as every instant in this schema is.
    return value.replace(tzinfo=UTC)


class ActivityStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def read(
        self, since: ActivityCursor | None, limit: int, *, excluding: Collection[str] = ()
    ) -> tuple[tuple[ActivityRow, ...], ActivityCursor, bool]:
        """Events after ``since`` (oldest first) or, without it, the latest ones.

        Answers the events, the cursor to ask from next, and whether more
        remain. ``limit`` bounds each source separately, so one answer holds up
        to twice ``limit`` events; ``more`` says either source was cut short.
        Without ``since`` the answer is the latest ``limit`` overall and the
        cursor is the current head: what came before is history, never news.
        Nothing about an owner in ``excluding`` is answered.
        """

        with read_snapshot(self._engine) as session:
            head = ActivityCursor(
                session.scalar(select(func.max(AcquisitionHistoryRow.id))) or 0,
                session.scalar(select(func.max(SearchOperationRow.job_id))) or 0,
            )
            if since is None:
                transitions = self._transitions(
                    session, 0, head.transition, limit, newest=True, excluding=excluding
                )
                searches = self._searches(
                    session, 0, head.search, limit, newest=True, excluding=excluding
                )
                latest = sorted((*transitions, *searches), key=_order)[-limit:]
                return tuple(row for _, row in latest), head, False
            transitions = self._transitions(
                session,
                since.transition,
                head.transition,
                limit + 1,
                newest=False,
                excluding=excluding,
            )
            searches = self._searches(
                session, since.search, head.search, limit + 1, newest=False, excluding=excluding
            )
            # A source cut short resumes after its last answered row; one read
            # in full is caught up to its head.
            cursor = ActivityCursor(
                transitions[limit - 1][0] if len(transitions) > limit else head.transition,
                searches[limit - 1][0] if len(searches) > limit else head.search,
            )
            more = len(transitions) > limit or len(searches) > limit
            answered = (*transitions[:limit], *searches[:limit])
            return tuple(row for _, row in sorted(answered, key=_order)), cursor, more

    @staticmethod
    def _transitions(
        session: Session,
        after: int,
        head: int,
        limit: int,
        *,
        newest: bool,
        excluding: Collection[str],
    ) -> list[tuple[int, ActivityRow]]:
        """State changes only: a repeated state is a progress message, not news.

        A failure with no release is a search that found nothing, which the
        search's own row already reports; it is not a failed download.

        A transition whose download was removed since is still news to a reader
        behind the cursor, so it is kept (outer join) even though nothing can
        name it. A first read is history, and there a removed download, which
        may well have been a search that found nothing, is left out.
        """

        previous = aliased(AcquisitionHistoryRow)
        prior_state = (
            select(previous.state)
            .where(
                previous.acquisition_id == AcquisitionHistoryRow.acquisition_id,
                previous.id < AcquisitionHistoryRow.id,
            )
            .order_by(previous.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        statement = (
            select(AcquisitionHistoryRow, AcquisitionRow)
            .outerjoin(AcquisitionRow, AcquisitionRow.id == AcquisitionHistoryRow.acquisition_id)
            .where(
                AcquisitionRow.id.is_not(None) if newest else true(),
                AcquisitionHistoryRow.id > after,
                AcquisitionHistoryRow.id <= head,
                AcquisitionHistoryRow.recorded.is_not(None),
                AcquisitionHistoryRow.state.in_(tuple(_KINDS)),
                func.coalesce(prior_state, "") != AcquisitionHistoryRow.state,
                (AcquisitionHistoryRow.state != AcquisitionState.FAILED.value)
                | AcquisitionRow.release_title.is_not(None)
                | AcquisitionRow.id.is_(None),
                *none_about(AcquisitionHistoryRow.__table__.c.acquisition_id, excluding),
            )
            .order_by(AcquisitionHistoryRow.id.desc() if newest else AcquisitionHistoryRow.id.asc())
            .limit(limit)
        )
        # The acquisition is outer-joined: a transition can outlive its row.
        found: Sequence[tuple[AcquisitionHistoryRow, AcquisitionRow | None]] = session.execute(
            statement
        ).all()
        acquisitions = {acquisition.id for _, acquisition in found if acquisition is not None}
        items: dict[int, list[str]] = {}
        for item in session.scalars(
            select(AcquisitionItemRow)
            .where(AcquisitionItemRow.acquisition_id.in_(acquisitions))
            .order_by(AcquisitionItemRow.acquisition_id, AcquisitionItemRow.position)
        ):
            items.setdefault(item.acquisition_id, []).append(item.item_key)
        rows = [
            (
                transition.id,
                ActivityRow(
                    f"transition-{transition.id}",
                    _KINDS[transition.state],
                    _utc(transition.recorded),
                    None
                    if acquisition is None
                    else LibraryTarget(acquisition.owner, acquisition.target_key),
                    () if acquisition is None else tuple(items.get(acquisition.id, ())),
                    None if acquisition is None else str(acquisition.id),
                    None if acquisition is None else acquisition.release_title,
                    transition.message if transition.state == AcquisitionState.FAILED.value else "",
                ),
            )
            for transition, acquisition in found
            if transition.recorded is not None
        ]
        return sorted(rows, key=lambda row: row[0])

    @staticmethod
    def _searches(
        session: Session,
        after: int,
        head: int,
        limit: int,
        *,
        newest: bool,
        excluding: Collection[str],
    ) -> list[tuple[int, ActivityRow]]:
        shown = (SearchOperationRow.owner.not_in(sorted(excluding)),) if excluding else ()
        found = session.execute(
            select(SearchOperationRow, JobRow)
            .join(JobRow, JobRow.id == SearchOperationRow.job_id)
            .where(SearchOperationRow.job_id > after, SearchOperationRow.job_id <= head, *shown)
            .order_by(
                SearchOperationRow.job_id.desc() if newest else SearchOperationRow.job_id.asc()
            )
            .limit(limit)
        ).all()
        rows = [
            (
                operation.job_id,
                ActivityRow(
                    f"search-{operation.job_id}",
                    "searching",
                    _utc(job.created),
                    LibraryTarget(operation.owner, operation.target_key),
                    tuple(json.loads(operation.item_keys_json)),
                    None,
                    None,
                    "",
                ),
            )
            for operation, job in found
        ]
        return sorted(rows, key=lambda row: row[0])


def _order(row: tuple[int, ActivityRow]) -> tuple[datetime, str]:
    return row[1].at, row[1].id
