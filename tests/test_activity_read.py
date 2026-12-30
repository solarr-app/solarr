"""The recent-activity read and its cursor."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.acquisition.search_operations import SearchOperationCoordinator, SearchTerminalError
from solarr.acquisition.service import AcquisitionService
from solarr.api.app import create_app
from solarr.events import EventBus, SearchOperationChanged
from solarr.library.activity import RecentActivity
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState, AutomaticResult
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.activity import ActivityCursor, ActivityStore
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.search_operations import SearchOperationStore
from solarr.system.jobs import JobService
from solarr_plugin_api import Release

from .conftest import presented

SHOW = LibraryTarget("tv", "show")
FILM = LibraryTarget("movie", "film")
KEY = "api-secret"
PASSWORD = "correct horse"
ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    yield engine
    engine.dispose()


def _grab(
    store: AcquisitionStore, target: LibraryTarget, items: tuple[str, ...], name: str
) -> AcquisitionRecord:
    return store.add(
        AcquisitionRecord(
            "",
            target,
            items,
            AcquisitionState.GRABBED,
            "query",
            "transfer started",
            release=Release(name, f"https://indexer.invalid/{name}", protocol="torrent"),
        ),
        None,
    )


def _drain(store: ActivityStore, since: ActivityCursor, limit: int) -> list[str]:
    """Read from ``since`` until caught up; every id answered, in order."""

    seen: list[str] = []
    while True:
        rows, since, more = store.read(since, limit)
        seen.extend(row.id for row in rows)
        if not more:
            return seen


def test_transitions_are_news_only_when_the_state_changes(engine: Engine) -> None:
    acquisitions = AcquisitionStore(engine)
    activity = ActivityStore(engine)
    _, start, _ = activity.read(None, 50)

    record = _grab(acquisitions, SHOW, ("s01e01",), "Show.S01E01")
    acquisitions.update(replace(record, message="downloading 40%"))
    acquisitions.update(replace(record, state=AcquisitionState.IMPORTED, message="imported"))
    failed = _grab(acquisitions, FILM, ("default",), "Film.2020")
    acquisitions.update(replace(failed, state=AcquisitionState.FAILED, message="disk full"))
    # A search that found nothing is no failed download.
    acquisitions.add(
        AcquisitionRecord("", FILM, ("default",), AcquisitionState.FAILED, "q", "no release"),
        None,
    )

    rows, cursor, more = activity.read(start, 50)

    assert [(row.kind, row.target, row.release_title) for row in rows] == [
        ("grabbed", SHOW, "Show.S01E01"),
        ("imported", SHOW, "Show.S01E01"),
        ("grabbed", FILM, "Film.2020"),
        ("failed", FILM, "Film.2020"),
    ]
    assert rows[0].item_keys == ("s01e01",)
    assert rows[3].message == "disk full"
    assert rows[0].message == ""
    assert more is False
    # Caught up: asking again from the answer's cursor is empty.
    assert activity.read(cursor, 50)[0] == ()


def test_a_first_read_answers_history_and_a_cursor_at_now(engine: Engine) -> None:
    acquisitions = AcquisitionStore(engine)
    activity = ActivityStore(engine)
    for index in range(3):
        _grab(acquisitions, SHOW, (f"s01e0{index}",), f"Show.{index}")

    rows, cursor, _ = activity.read(None, 2)

    # The latest two, oldest first; the cursor is the head, not the last row.
    assert [row.release_title for row in rows] == ["Show.1", "Show.2"]
    assert activity.read(cursor, 50)[0] == ()


def test_paging_across_a_cursor_boundary_neither_misses_nor_repeats(engine: Engine) -> None:
    acquisitions = AcquisitionStore(engine)
    searches = SearchOperationStore(engine)
    activity = ActivityStore(engine)
    _, start, _ = activity.read(None, 50)
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    for index in range(5):
        _grab(acquisitions, SHOW, (f"s01e0{index}",), f"Show.{index}")
        searches.reserve(FILM, (f"part-{index}",), "", deadline=deadline)

    every = [row.id for row in activity.read(start, 50)[0]]
    paged = _drain(activity, start, 2)

    assert len(every) == 10
    assert sorted(paged) == sorted(every)
    assert len(set(paged)) == len(paged)


def test_a_row_written_after_a_read_is_answered_once_by_the_next(engine: Engine) -> None:
    acquisitions = AcquisitionStore(engine)
    activity = ActivityStore(engine)
    _, start, _ = activity.read(None, 50)
    _grab(acquisitions, SHOW, ("s01e01",), "First")
    first, cursor, _ = activity.read(start, 50)

    _grab(acquisitions, SHOW, ("s01e02",), "Second")
    second, cursor, _ = activity.read(cursor, 50)
    third, _, _ = activity.read(cursor, 50)

    assert [row.release_title for row in first] == ["First"]
    assert [row.release_title for row in second] == ["Second"]
    assert third == ()


def test_searches_are_events_and_active_until_they_finish(engine: Engine) -> None:
    searches = SearchOperationStore(engine)
    activity = ActivityStore(engine)
    _, start, _ = activity.read(None, 50)
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    operation, _ = searches.reserve(SHOW, ("s01e01", "s01e02"), "", deadline=deadline)
    other, _ = searches.reserve(FILM, ("default",), "", deadline=deadline)

    rows, _, _ = activity.read(start, 50)
    running = searches.list_active()
    searches.cancel(operation.id)

    assert [(row.kind, row.target, row.item_keys) for row in rows] == [
        ("searching", SHOW, ("s01e01", "s01e02")),
        ("searching", FILM, ("default",)),
    ]
    # Across the library, oldest first; a finished one is no longer active.
    assert [(search.target, search.item_keys) for search in running] == [
        (SHOW, ("s01e01", "s01e02")),
        (FILM, ("default",)),
    ]
    assert [search.id for search in searches.list_active()] == [other.id]


@pytest.mark.parametrize("text", ["", "1", "1.", ".1", "a.b", "-1.2", "1.2.3", "١.٢"])
def test_a_cursor_the_host_did_not_answer_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="not an activity cursor"):
        ActivityCursor.parse(text)


def test_events_are_named_by_title_and_item_label(engine: Engine) -> None:
    acquisitions = AcquisitionStore(engine)
    searches = SearchOperationStore(engine)
    _, start, _ = ActivityStore(engine).read(None, 50)
    names = {
        SHOW: presented(SHOW, "The Show", {"s01e01": "S01E01", "s01e02": "S01E02"}),
        FILM: presented(FILM, "The Film", {"default": "Film"}),
    }
    reads = RecentActivity(ActivityStore(engine), names.get)
    _grab(acquisitions, SHOW, ("s01e01",), "Show.S01E01")
    _grab(acquisitions, SHOW, ("s01e01", "s01e02"), "Show.S01")
    _grab(acquisitions, FILM, ("default",), "Film.2020")
    # Gone from the library: the release still names it, a search cannot.
    _grab(acquisitions, LibraryTarget("tv", "gone"), ("x",), "Gone.S01E01")
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    searches.reserve(LibraryTarget("tv", "gone"), ("x",), "", deadline=deadline)
    searches.reserve(SHOW, ("s01e02",), "", deadline=deadline)

    answer = reads.read(ActivityCursor.parse(str(start)), 50)

    assert [(event.title, event.items, event.target) for event in answer.events] == [
        ("The Show", ("S01E01",), SHOW),
        # A whole season pack or a movie's one edition is just the title.
        ("The Show", (), SHOW),
        ("The Film", (), FILM),
        ("Gone.S01E01", (), None),
        ("The Show", ("S01E02",), SHOW),
    ]


class _Jobs:
    def __init__(self) -> None:
        self.scheduled: list[Callable[[], object]] = []

    def schedule_stored(self, _job: int, run: Callable[[], object], *, lane: str) -> None:
        self.scheduled.append(run)

    def persist(self, _subject: str, write: Callable[[], object]) -> object:
        return write()


class _Acquisitions:
    def coordinate_automatic(self, _submit: object) -> None:
        pass

    def normalize_items(self, _target: object, items: tuple[str, ...]) -> tuple[str, ...]:
        return items

    def run_automatic(
        self, target: LibraryTarget, items: tuple[str, ...], *_: object, **__: object
    ) -> AutomaticResult:
        return AutomaticResult(
            AcquisitionRecord("", target, items, AcquisitionState.FAILED, "q", "no release")
        )


def _coordinator(
    engine: Engine, deadline: timedelta = timedelta(minutes=5)
) -> tuple[SearchOperationCoordinator, _Jobs, list[LibraryTarget]]:
    events = EventBus()
    announced: list[LibraryTarget] = []
    events.subscribe(SearchOperationChanged, lambda event: announced.append(event.target))
    jobs = _Jobs()
    coordinator = SearchOperationCoordinator(
        SearchOperationStore(engine),
        cast(JobService, jobs),
        cast(AcquisitionService, _Acquisitions()),
        deadline=deadline,
        events=events,
    )
    return coordinator, jobs, announced


def test_a_search_announces_its_start_and_its_end(engine: Engine) -> None:
    coordinator, jobs, announced = _coordinator(engine)
    try:
        coordinator.submit(SHOW, ("s01e01",))
        started = list(announced)
        # Not started by a job runner, the run ends at once; ending, however
        # it ends, is what must be announced.
        with pytest.raises(SearchTerminalError):
            jobs.scheduled[0]()
    finally:
        coordinator.shutdown()

    assert started == [SHOW]
    assert announced == [SHOW, SHOW]


def test_a_cancelled_search_announces_that_it_stopped(engine: Engine) -> None:
    coordinator, _, announced = _coordinator(engine)
    try:
        operation = coordinator.submit(SHOW, ("s01e01",))
        coordinator.cancel(operation.id)
    finally:
        coordinator.shutdown()

    # Never run, it would otherwise stay "running" for a reader on the stream.
    assert announced == [SHOW, SHOW]
    assert SearchOperationStore(engine).list_active() == ()


def test_a_search_that_times_out_announces_that_it_stopped(engine: Engine) -> None:
    coordinator, _, announced = _coordinator(engine, deadline=timedelta(0))
    try:
        coordinator.submit(SHOW, ("s01e01",))
        waited = 0.0
        while len(announced) < 2 and waited < 5:
            sleep(0.05)
            waited += 0.05
    finally:
        coordinator.shutdown()

    assert announced == [SHOW, SHOW]
    assert SearchOperationStore(engine).list_active() == ()


def test_a_download_removed_since_is_still_news_but_unnamed(engine: Engine) -> None:
    acquisitions = AcquisitionStore(engine)
    activity = ActivityStore(engine)
    reads = RecentActivity(activity, {SHOW: presented(SHOW, "The Show", {"s01e01": "S01E01"})}.get)
    _, start, _ = activity.read(None, 50)
    record = _grab(acquisitions, SHOW, ("s01e01",), "Show.S01E01")
    acquisitions.update(replace(record, state=AcquisitionState.FAILED, message="disk full"))
    acquisitions.remove(record.id)

    answer = reads.read(start, 50)

    # Cleared from the queue before the reader asked: the grab and failure
    # still arrive, with no name and nothing to link to.
    assert [(e.kind, e.title, e.target, e.acquisition_id, e.message) for e in answer.events] == [
        ("grabbed", "", None, None, ""),
        ("failed", "", None, None, "disk full"),
    ]
    # A first read is history, where a removed download is left out.
    assert reads.read(None, 50).events == ()


# -- the native route -------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "library.db", KEY)) as client:
        for name, role in (("admin", "admin"), ("viewer", "viewer")):
            created = client.post(
                "/api/v1/users",
                headers={**ORIGIN, "X-Api-Key": KEY},
                json={"username": name, "password": PASSWORD, "role": role},
            )
            assert created.status_code == 201, created.text
        client.cookies.clear()
        yield client


def _sign_in(client: TestClient, username: str) -> None:
    client.cookies.clear()
    answer = client.post("/api/v1/session", json={"username": username, "password": PASSWORD})
    assert answer.status_code == 200, answer.text


def test_the_route_reads_from_a_cursor_for_any_signed_in_role(
    client: TestClient, tmp_path: Path
) -> None:
    _sign_in(client, "viewer")
    first = client.get("/api/v1/activity")
    assert first.status_code == 200, first.text
    assert first.json()["events"] == []
    engine = create_library_engine(tmp_path / "library.db")
    try:
        _grab(AcquisitionStore(engine), FILM, ("default",), "Film.2020")
    finally:
        engine.dispose()

    since = client.get("/api/v1/activity", params={"since": first.json()["cursor"]}).json()
    again = client.get("/api/v1/activity", params={"since": since["cursor"]}).json()

    # Not in the library: the release names it, and there is no page to link.
    assert [
        (event["kind"], event["title"], event["owner"], event["acquisition"] is not None)
        for event in since["events"]
    ] == [("grabbed", "Film.2020", None, True)]
    assert again["events"] == []


def test_the_route_refuses_strangers_and_unread_cursors(client: TestClient) -> None:
    client.cookies.clear()
    assert client.get("/api/v1/activity").status_code == 401
    _sign_in(client, "admin")
    assert client.get("/api/v1/activity", params={"since": "nope"}).status_code == 422
    assert client.get("/api/v1/activity", params={"limit": 0}).status_code == 422
