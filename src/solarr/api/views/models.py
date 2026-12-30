"""Native API response and request models for views."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from solarr.api.acquisitions.models import QueueRowResponse
from solarr.api.item_files.models import ItemFileResponse
from solarr.api.manual_import.models import ItemGroupResponse


class WantedRowResponse(BaseModel):
    """One item the host still wants a file for, and why.

    The reason is the point of the row: "no file is present" and "the present
    file is below the cutoff" are different work, and a list that only says an
    item is wanted leaves a person to open every target to find out which.
    """

    target: str
    owner: str
    key: str
    kind: str
    title: str
    item: str
    label: str
    #: What the item is called beside its label, when the host knows.
    name: str | None
    profile: str
    reason: str
    present: ItemFileResponse | None
    #: The date the item's module places it on, when it knows one.
    dated: str | None
    group: ItemGroupResponse | None


class WantedTitleResponse(BaseModel):
    """One title with everything it still wants counted."""

    target: str
    owner: str
    key: str
    kind: str
    title: str
    profile: str
    profile_name: str
    #: Items with no file at all.
    missing: int
    #: Items whose present file is below the profile's cutoff.
    cutoff_unmet: int
    #: The item itself, where the title wants just one.
    only: WantedRowResponse | None


class CalendarRowResponse(BaseModel):
    """One dated item, with the target it belongs to already resolved."""

    date: str
    target: str
    owner: str
    key: str
    kind: str
    title: str
    label: str
    #: What the item is called beside its label, when the host knows.
    name: str | None
    item: str | None
    monitored: bool
    has_file: bool
    #: Where it stands against the host's date, which the search sweep and
    #: Wanted decide on: a reader's own date may differ near midnight.
    state: Literal["not_monitored", "present", "upcoming", "awaiting", "missing"]


class CalendarWindowResponse(BaseModel):
    """An inclusive date window and everything dated inside it, earliest first."""

    start: str
    end: str
    entries: list[CalendarRowResponse]


class ActivityEventResponse(BaseModel):
    """One recent thing the host did, named for a reader.

    ``kind`` is ``grabbed``, ``imported``, ``failed`` (a download or import
    that failed; a search that found nothing is not one) or ``searching``.
    ``title`` is the title's name, or the release's once the title is gone, in
    which case ``owner`` and ``key`` are null: there is no page to link to.
    ``title`` is empty, and ``acquisition`` null, for a download removed from
    the queue since the event: nothing names it any more.
    ``items`` labels the items involved, and ``item_summary`` names them as one
    line; both are empty when it is the whole title.
    ``acquisition`` is the download the event belongs to, for a link to it;
    null for a search. ``message`` is a failure's reason, empty otherwise.
    """

    id: str
    kind: Literal["grabbed", "imported", "failed", "searching"]
    at: str
    owner: str | None
    key: str | None
    title: str
    items: list[str]
    item_summary: str
    acquisition: str | None
    message: str


class ActivityResponse(BaseModel):
    """The recent-activity read: events since a cursor.

    What is running now is not here: the queue and the search operations list
    answer that (``GET /api/v1/search-operations`` without ``target``).

    Pass ``cursor`` back as ``since`` to get only what happened after this
    answer, none missed and none twice. ``more`` says a source stopped at the
    limit (each source, grabs-and-imports and searches, answers at most
    ``limit`` events): ask again with the new cursor at once. Without ``since`` the
    answer is the latest events and the current cursor, so a reader starts
    from now and never mistakes earlier history for news.
    """

    cursor: str
    more: bool
    events: list[ActivityEventResponse]


class HistoryRowResponse(BaseModel):
    """One recorded transition, joined to the acquisition it happened to.

    ``removed`` says the acquisition is no longer in the queue, so it can be
    neither opened nor blocked. What it was about stays on the row; ``target``,
    ``owner`` and ``key`` are null together only for one removed before the
    host kept that, which is a fact rather than an error.

    ``recorded`` reasons the same way about time. It is the UTC instant the
    host wrote the step down, and it is null for a row written before the host
    recorded one — rows that predate the column, which no migration can date
    afterwards. A blank there says the time is unknown, which is a fact too;
    filling it in would say the step happened at a moment nobody measured.
    """

    position: int
    acquisition: str
    state: str
    message: str
    recorded: str | None
    target: str | None
    owner: str | None
    key: str | None
    title: str
    items: list[str]
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str
    quality: str | None
    release_title: str | None
    removed: bool


class OverviewResponse(BaseModel):
    """The operational home: what is true, and a sample of what needs a person."""

    targets: int
    monitored_targets: int
    items: int
    items_with_files: int
    missing: int
    upgradeable: int
    downloading: int
    failed: int
    active: list[QueueRowResponse]
    failures: list[QueueRowResponse]
    upcoming: list[CalendarRowResponse]
