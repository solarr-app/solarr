"""Wanted, calendar, queue, history, activity and overview reads."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from solarr.api.acquisitions.models import QueueRowResponse
from solarr.api.kernel import LibraryRead, RuntimeDep, parse_target, problem
from solarr.api.shared import PageEnvelope, page_payload
from solarr.api.views.models import (
    ActivityEventResponse,
    ActivityResponse,
    CalendarWindowResponse,
    HistoryRowResponse,
    OverviewResponse,
    WantedRowResponse,
    WantedTitleResponse,
)
from solarr.api.views.payloads import (
    calendar_entry_payload,
    history_entry_payload,
    overview_payload,
    queue_entry_payload,
    wanted_entry_payload,
    wanted_title_payload,
)
from solarr.library.activity import ActivityAnswer
from solarr.library.readmodel import DEFAULT_PAGE_SIZE
from solarr.queue import AcquisitionState
from solarr.storage.activity import ActivityCursor

#: How many events one activity read answers by default, and at most.
DEFAULT_ACTIVITY_EVENTS = 50
MAX_ACTIVITY_EVENTS = 200


def activity_payload(answer: ActivityAnswer) -> ActivityResponse:
    return ActivityResponse(
        cursor=str(answer.cursor),
        more=answer.more,
        events=[
            ActivityEventResponse(
                id=event.id,
                kind=event.kind,
                at=event.at.isoformat(),
                owner=None if event.target is None else event.target.owner,
                key=None if event.target is None else event.target.key,
                title=event.title,
                items=list(event.items),
                item_summary=event.item_summary,
                acquisition=event.acquisition_id,
                message=event.message,
            )
            for event in answer.events
        ],
    )


def build_router() -> APIRouter:
    router = APIRouter(dependencies=[LibraryRead])

    # -- Phase 3.2 joined operational reads ---------------------------------
    # The web client is a first-party reader of this surface, so the joins,
    # filters, ordering and paging a page needs happen here rather than in a
    # browser that would otherwise fetch the library to render fifty rows of it.

    def _acquisition_state(value: str | None) -> AcquisitionState | None:
        if not value:
            return None
        try:
            return AcquisitionState(value)
        except ValueError as error:
            raise problem(ValueError(f"{value!r} is not an acquisition state")) from error

    @router.get(
        "/api/v1/wanted",
        operation_id="readWanted",
        response_model=PageEnvelope[WantedRowResponse],
    )
    def read_wanted(
        host: RuntimeDep,
        kind: str | None = None,
        missing_only: bool = False,
        cutoff_unmet: bool = False,
        target: str | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, object]:
        """Every item a person should act on, named, explained and paged.

        The monitoring-applied sweep the home counts rather than the raw
        ``/cutoff-unmet`` one: offering work on an unmonitored target would be
        offering work this host will never do. ``missing_only`` leaves only
        items with no file, ``cutoff_unmet`` only those whose file a better one
        should replace, and ``target`` one title's.
        """

        try:
            owned = None if target is None else parse_target(target)
        except ValueError as error:
            raise problem(error) from error
        answer = host.reads.wanted(
            kind=kind,
            missing_only=missing_only,
            cutoff_unmet=cutoff_unmet,
            target=owned,
            page=page,
            page_size=page_size,
        )
        return page_payload(answer, [wanted_entry_payload(entry) for entry in answer.items])

    @router.get(
        "/api/v1/wanted-titles",
        operation_id="readWantedTitles",
        response_model=PageEnvelope[WantedTitleResponse],
    )
    def read_wanted_titles(
        host: RuntimeDep,
        kind: str | None = None,
        missing_only: bool = False,
        cutoff_unmet: bool = False,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, object]:
        """The wanted items counted per title, in the same order."""

        answer = host.reads.wanted_titles(
            kind=kind,
            missing_only=missing_only,
            cutoff_unmet=cutoff_unmet,
            page=page,
            page_size=page_size,
        )
        return page_payload(answer, [wanted_title_payload(entry) for entry in answer.items])

    @router.get(
        "/api/v1/calendar",
        operation_id="readCalendar",
        response_model=CalendarWindowResponse,
    )
    def read_calendar(
        host: RuntimeDep,
        start: date,
        end: date,
        kind: str | None = None,
        monitored: bool | None = None,
    ) -> dict[str, object]:
        """Everything dated inside an inclusive window, earliest first.

        The window is required rather than defaulted: a calendar without one is
        a request for every date the library holds, which is the unbounded
        answer this surface exists to refuse.
        """

        try:
            entries = host.reads.calendar(start, end, kind=kind, monitored=monitored)
        except ValueError as error:
            raise problem(error) from None
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "entries": [calendar_entry_payload(entry) for entry in entries],
        }

    @router.get(
        "/api/v1/queue",
        operation_id="readQueue",
        response_model=PageEnvelope[QueueRowResponse],
    )
    def read_queue(
        host: RuntimeDep,
        state: Annotated[list[str] | None, Query()] = None,
        target: str | None = None,
        current: bool = False,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, object]:
        """The durable queue, newest first, filtered and paged.

        ``state`` may repeat: the Downloads page opens on work still in flight
        or needing attention (``grabbed`` and ``failed`` with ``current``), and
        filtering here rather than in the browser keeps the total and the
        pages truthful. ``current`` drops failed searches that grabbed nothing
        and failures whose items were all grabbed again since.
        """

        states = frozenset(
            parsed for value in state or () if (parsed := _acquisition_state(value)) is not None
        )
        answer = host.reads.queue(
            states=states or None,
            target=parse_target(target) if target else None,
            current=current,
            page=page,
            page_size=page_size,
        )
        return page_payload(answer, [queue_entry_payload(entry) for entry in answer.items])

    @router.get(
        "/api/v1/history",
        operation_id="readHistory",
        response_model=PageEnvelope[HistoryRowResponse],
    )
    def read_history(
        host: RuntimeDep,
        state: str | None = None,
        target: str | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, object]:
        """Recorded transitions, newest first, joined to their acquisition."""

        answer = host.reads.history(
            state=_acquisition_state(state),
            target=parse_target(target) if target else None,
            page=page,
            page_size=page_size,
        )
        return page_payload(answer, [history_entry_payload(entry) for entry in answer.items])

    @router.get("/api/v1/activity", operation_id="readActivity")
    def read_activity(
        host: RuntimeDep,
        since: str | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_ACTIVITY_EVENTS)] = DEFAULT_ACTIVITY_EVENTS,
    ) -> ActivityResponse:
        """What the host did since a cursor.

        The change feed's ``activity`` notice says this read moved; the client
        asks it with its cursor, so pushed and polled readers see the same
        events through one path (ADR-0063).

        ``limit`` bounds each source (transitions, searches) separately, so a
        ``since`` answer holds up to twice ``limit`` events; a first read
        answers the latest ``limit`` overall.
        """

        try:
            cursor = None if since is None else ActivityCursor.parse(since)
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return activity_payload(host.activity.read(cursor, limit))

    @router.get("/api/v1/overview", operation_id="readOverview", response_model=OverviewResponse)
    def read_overview(host: RuntimeDep) -> dict[str, object]:
        """The operational home: what is true, and what needs a person."""

        return overview_payload(host.reads.overview(datetime.now(UTC).date()))

    return router
