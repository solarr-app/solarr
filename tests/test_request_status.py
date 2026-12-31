"""What became of a request, through the composed host (issue #106).

The host, its stores and its stubs are those of ``request_host``; each
state is made from the rows the host itself would write.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, event

from solarr.acquisition.upgrades import ItemFileService
from solarr.files.records import ItemFile
from solarr.media import LibraryTarget
from solarr.media.movie import MovieModule
from solarr.queue import AcquisitionRecord, AcquisitionState, ImportFailure
from solarr.requests.status import Holding, RequestState, RequestStatus, RequestStatusService
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.import_journal import ImportJournalStore, JournalPart
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.requests import NewRequest, TitleRequest
from solarr.storage.search_operations import SearchOperationStore
from solarr_plugin_api import MetadataKind, MetadataResult

from .request_host import FUTURE, OLD, SOURCE, Host, a_book, a_film, a_show, running_host


@pytest.fixture
def host(tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch) -> Generator[Host]:
    with running_host(tmp_path, monkeypatch) as started:
        yield started


def _service(host: Host) -> RequestStatusService:
    return host.runtime.request_status


def _state(host: Host, request: TitleRequest) -> RequestState:
    return _service(host).of([request])[request.id]


def _requested(host: Host, result: MetadataResult, *parts: int) -> tuple[TitleRequest, ...]:
    """A fresh person's request, of these seasons for a series."""

    _, token = host.person(f"sam{len(host.store.everyone())}")
    keys = host.seasons(result) if parts else {}
    return host.request(token, result, *(keys[number] for number in parts))


def _target(request: TitleRequest) -> LibraryTarget:
    assert request.target is not None
    return request.target


def _download(
    host: Host,
    request: TitleRequest,
    *labels: str,
    state: AcquisitionState = AcquisitionState.GRABBED,
    failures: tuple[ImportFailure, ...] = (),
) -> None:
    target = _target(request)
    items = host.items(target)
    AcquisitionStore(host.engine).add(
        AcquisitionRecord(
            "",
            target,
            tuple(items[label] for label in labels),
            state,
            labels[0],
            "",
            import_failures=failures,
        ),
        None,
    )


def _search(host: Host, request: TitleRequest, *labels: str) -> None:
    target = _target(request)
    items = host.items(target)
    SearchOperationStore(host.engine).reserve(
        target,
        tuple(items[label] for label in labels),
        "",
        deadline=datetime.now(UTC) + timedelta(hours=1),
    )


def _stuck(host: Host, request: TitleRequest, label: str) -> int:
    """An import that stopped and needs a person; its journal entry's id."""

    target = _target(request)
    journal = ImportJournalStore(host.engine)
    key = host.items(target)[label]
    entry = journal.create(
        target,
        (key,),
        f"download-{key}",
        "/library",
        [
            JournalPart(
                f"/downloads/{key}", f"/library/{key}.staged", f"/library/{key}", "primary", 0
            )
        ],
        [],
    )
    journal.advance(entry.id, "publishing")
    journal.advance(entry.id, "unresolved", "the destination is taken")
    return entry.id


@dataclass(frozen=True)
class _Case:
    result: Callable[[], MetadataResult]
    arrange: Callable[[Host, TitleRequest], None]
    expected: RequestState
    season: int | None = None


def _nothing(host: Host, request: TitleRequest) -> None:
    del host, request


def _remove(host: Host, request: TitleRequest) -> None:
    host.runtime.removals.remove_owned(_target(request))


def _files(*labels: str) -> Callable[[Host, TitleRequest], None]:
    def arrange(host: Host, request: TitleRequest) -> None:
        for label in labels:
            host.has_file(_target(request), label)

    return arrange


def _unmonitor(host: Host, request: TitleRequest) -> None:
    host.runtime.details.set_monitoring(_target(request), monitored=False)


_AIRING = {1: (OLD, FUTURE)}

_CASES = {
    "removed": _Case(a_film, _remove, RequestState("removed", False, 0, 0, None)),
    "available": _Case(a_film, _files("Film 78"), RequestState("available", False, 1, 1, None)),
    "available so far": _Case(
        lambda: a_show(_AIRING),
        _files("S01E01"),
        RequestState("available", True, 1, 2, None),
        season=1,
    ),
    "on hold, import": _Case(
        a_film,
        lambda host, request: _download(
            host, request, "Film 78", failures=(ImportFailure("a.mkv", "disk full"),)
        ),
        RequestState("on_hold", False, 0, 1, None),
    ),
    "on hold, unmonitored title": _Case(
        a_film, _unmonitor, RequestState("on_hold", False, 0, 1, None)
    ),
    "on hold, unmonitored items": _Case(
        a_show,
        lambda host, request: host.runtime.details.set_monitoring(
            _target(request),
            items={key: False for key in host.items(_target(request)).values()},
        ),
        RequestState("on_hold", False, 0, 2, None),
        season=1,
    ),
    "downloading": _Case(
        a_film,
        lambda host, request: _download(host, request, "Film 78"),
        RequestState("downloading", False, 0, 1, None),
    ),
    "searching": _Case(
        a_film,
        lambda host, request: _search(host, request, "Film 78"),
        RequestState("searching", False, 0, 1, None),
    ),
    "partly available": _Case(
        a_show,
        _files("S01E01"),
        RequestState("partly_available", False, 1, 2, None),
        season=1,
    ),
    "not out yet": _Case(
        a_show, _nothing, RequestState("not_out_yet", False, 0, 1, FUTURE), season=3
    ),
    "not out yet, film": _Case(
        lambda: a_film(digital_release=FUTURE),
        _nothing,
        RequestState("not_out_yet", False, 0, 1, FUTURE),
    ),
    "not out yet, no date": _Case(
        lambda: a_film(digital_release=None),
        _nothing,
        RequestState("not_out_yet", False, 0, 1, None),
    ),
    "not found yet": _Case(a_film, _nothing, RequestState("not_found_yet", False, 0, 1, None)),
    "incomplete book": _Case(
        a_book,
        lambda host, request: host.has_file(_target(request), "The Book", incomplete=True),
        RequestState("not_found_yet", False, 0, 1, None),
    ),
}


@pytest.mark.parametrize("name", _CASES)
def test_each_status(host: Host, name: str) -> None:
    case = _CASES[name]
    seasons = () if case.season is None else (case.season,)
    (request,) = _requested(host, case.result(), *seasons)
    case.arrange(host, request)
    (recorded,) = host.store.of_user(request.user_id)

    assert _state(host, recorded) == case.expected


def test_the_first_that_applies_wins(host: Host) -> None:
    (season,) = _requested(host, a_show({1: (OLD,) * 10}), 1)
    for number in range(1, 7):
        host.has_file(_target(season), f"S01E{number:02d}")
    _stuck(host, season, "S01E07")
    _download(host, season, "S01E08")

    assert _state(host, season) == RequestState("on_hold", False, 6, 10, None)

    (other,) = _requested(host, a_film())
    _search(host, other, "Film 78")
    _download(host, other, "Film 78")
    assert _state(host, other).status == "downloading"

    (early,) = _requested(host, a_film(2, digital_release=FUTURE))
    _unmonitor(host, early)
    assert _state(host, early).status == "not_out_yet"


def test_a_stuck_import_that_resolves_moves_on(host: Host) -> None:
    (request,) = _requested(host, a_film())
    _download(host, request, "Film 78")
    entry = _stuck(host, request, "Film 78")
    assert _state(host, request).status == "on_hold"

    journal = ImportJournalStore(host.engine)
    journal.advance(entry, "publishing")
    assert _state(host, request).status == "downloading"


def test_a_failed_download_is_no_hold(host: Host) -> None:
    (request,) = _requested(host, a_film())
    _download(host, request, "Film 78", state=AcquisitionState.FAILED)

    assert _state(host, request).status == "not_found_yet"


def test_only_the_requested_part_counts(host: Host) -> None:
    show = a_show()
    (first,) = _requested(host, show, 1)
    _download(host, first, "S02E01", failures=(ImportFailure("a.mkv", "disk full"),))
    _stuck(host, first, "S02E02")
    _search(host, first, "S02E01")
    assert _state(host, first) == RequestState("not_found_yet", False, 0, 2, None)

    (film,) = _requested(host, a_film())
    host.runtime.item_files.record(
        ItemFile(None, _target(film), "directors-cut", "/library/cut.mkv", "webdl-1080p", size=1)
    )
    assert _state(host, film) == RequestState("not_found_yet", False, 0, 1, None)


def test_a_request_without_items_is_not_available(host: Host) -> None:
    (season,) = _requested(host, a_show(), 1)
    (emptied,) = host.store.record(
        [
            NewRequest(
                season.user_id,
                season.target,
                "series",
                season.identifiers,
                season.title,
                season.year,
                "gone",
                "Season 9",
                season.requested_at,
            )
        ]
    )

    assert _state(host, emptied) == RequestState("not_out_yet", False, 0, 0, None)


def test_a_title_the_library_does_not_know_reads_as_removed(host: Host) -> None:
    (film,) = _requested(host, a_film())
    (lost,) = host.store.record(
        [
            NewRequest(
                film.user_id,
                LibraryTarget("movie", "no-such-title"),
                "movie",
                film.identifiers,
                film.title,
                film.year,
                "x",
                None,
                film.requested_at,
            )
        ]
    )

    assert _state(host, lost) == RequestState("removed", False, 0, 0, None)


def test_a_broken_title_does_not_break_the_list(
    host: Host, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    (film,) = _requested(host, a_film())
    (show,) = _requested(host, a_show(), 1)

    def broken(*args: object) -> None:
        raise ValueError("unreadable")

    monkeypatch.setattr(MovieModule, "requested_items", broken)

    for _ in range(2):
        states = _service(host).of([film, show])
        assert states[film.id] == RequestState("not_found_yet", False, 0, 0, None)
        assert states[show.id].items == 2
    assert _service(host).calendar(film.user_id, OLD, FUTURE) == ()
    logged = [
        record
        for record in caplog.records
        if record.name == "solarr.requests.status" and record.levelno == logging.ERROR
    ]
    assert len(logged) == 1


def test_calendar_holds_only_what_was_requested(host: Host) -> None:
    first, second, later = date(2030, 1, 1), date(2030, 1, 8), date(2030, 2, 1)
    user, token = host.person()
    show = a_show({1: (first, second), 2: (second,)})
    (season,) = host.request(token, show, host.seasons(show)[1])
    (film,) = host.request(token, a_film(theatrical_release=first, digital_release=later))
    (book,) = host.request(token, a_book(release_date=second))
    (gone,) = host.request(token, a_film(2, digital_release=first))
    host.runtime.removals.remove_owned(_target(gone))
    _requested(host, a_film(3, digital_release=first))
    host.has_file(_target(season), "S01E01")

    entries = _service(host).calendar(user, first, second)

    assert [(entry.on, entry.request.id, entry.label, entry.available) for entry in entries] == [
        (first, film.id, None, False),
        (first, season.id, "S01E01", True),
        (second, book.id, None, False),
        (second, season.id, "S01E02", False),
    ]
    assert _service(host).calendar(user, first + timedelta(1), second - timedelta(1)) == ()
    assert [entry.on for entry in _service(host).calendar(user, later, later)] == [later]
    with pytest.raises(ValueError, match="ends before it starts"):
        _service(host).calendar(user, second, first)


def test_requests_and_calendar_never_ask_a_source(host: Host) -> None:
    (film,) = _requested(host, a_film())
    SOURCE.failure = OSError("down")
    asked = len(SOURCE.lookups)

    assert _state(host, film).status == "not_found_yet"
    assert len(_service(host).calendar(film.user_id, OLD, OLD)) == 1
    assert len(SOURCE.lookups) == asked


def test_a_switched_off_media_type_is_hidden(host: Host) -> None:
    user, token = host.person()
    (film,) = host.request(token, a_film())
    (book,) = host.request(token, a_book())
    host.runtime.media_kinds.set_enabled(MetadataKind.AUDIOBOOK.value, False)

    assert set(_service(host).of([film, book])) == {film.id}
    assert [entry.request.id for entry in _service(host).calendar(user, OLD, OLD)] == [film.id]


@contextmanager
def _statements() -> Generator[list[str]]:
    statements: list[str] = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    event.listen(Engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", record)


def _queries(host: Host, requests: tuple[TitleRequest, ...]) -> int:
    with _statements() as statements:
        _service(host).of(requests)
    return len(statements)


def test_nothing_is_read_where_no_request_is_shown(host: Host) -> None:
    user, token = host.person()
    (book,) = host.request(token, a_book())
    host.runtime.media_kinds.set_enabled(MetadataKind.AUDIOBOOK.value, False)

    assert _queries(host, ()) == 0
    assert _queries(host, (book,)) == 0
    with _statements() as read:
        assert _service(host).calendar(user, OLD, OLD) == ()
    # The person's own requests, to find that none is shown.
    assert len(read) == 1
    with pytest.raises(ValueError, match="ends before it starts"):
        _service(host).calendar(user, FUTURE, OLD)


def test_shared_facts_and_each_title_are_read_once(host: Host) -> None:
    _, token = host.person()
    show = a_show({season: (OLD,) for season in range(1, 31)})
    seasons = host.seasons(show)
    rows = host.request(token, show, *seasons.values())
    _service(host).of(rows)  # warms what is cached between calls

    assert len(rows) == 30
    assert _queries(host, rows) == _queries(host, rows[:1])


def _today() -> date:
    return datetime.now(UTC).date()


@pytest.mark.parametrize(
    ("cinema", "digital", "expected"),
    [(30, None, 120), (-1, None, 89), (7, 90, 90)],
    ids=["only a cinema date", "cinema over", "cinema and digital"],
)
def test_a_held_film_is_expected_when_its_availability_opens(
    host: Host, cinema: int, digital: int | None, expected: int
) -> None:
    def day(offset: int) -> date:
        return _today() + timedelta(offset)

    (film,) = _requested(
        host,
        a_film(
            theatrical_release=day(cinema),
            digital_release=None if digital is None else day(digital),
        ),
    )

    assert _state(host, film) == RequestState("not_out_yet", False, 0, 1, day(expected))


def test_a_book_held_by_its_own_date_is_expected_then(host: Host) -> None:
    (book,) = _requested(host, a_book(release_date=FUTURE))
    stored = host.runtime.target_metadata.get(_target(book))
    assert stored is not None
    host.runtime.target_metadata.record(
        replace(stored, result=replace(stored.result, release_date=None))
    )

    assert _state(host, book) == RequestState("not_out_yet", False, 0, 1, FUTURE)


def test_an_episode_dated_today_is_expected_today(host: Host) -> None:
    (season,) = _requested(host, a_show({1: (_today(),)}), 1)

    assert _state(host, season) == RequestState("not_out_yet", False, 0, 1, _today())


@pytest.mark.parametrize(
    ("arrange", "status"),
    [
        (lambda host, request: _download(host, request, "Film 78"), "downloading"),
        (lambda host, request: _search(host, request, "Film 78"), "searching"),
        (lambda host, request: _stuck(host, request, "Film 78"), "on_hold"),
    ],
    ids=["download", "search", "stuck import"],
)
def test_what_is_on_its_way_counts_before_the_release(
    host: Host, arrange: Callable[[Host, TitleRequest], object], status: RequestStatus
) -> None:
    (film,) = _requested(host, a_film(digital_release=FUTURE))
    arrange(host, film)

    assert _state(host, film) == RequestState(status, False, 0, 1, None)


@pytest.mark.parametrize(
    ("store", "method"),
    [
        (ImportJournalStore, "open_entries"),
        (ItemFileService, "present"),
        (TargetMetadataStore, "summaries"),
    ],
)
def test_a_shared_read_that_fails_fails_the_call(
    host: Host,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    store: type,
    method: str,
) -> None:
    (film,) = _requested(host, a_film())

    def broken(*args: object) -> None:
        raise ValueError("unreadable")

    monkeypatch.setattr(store, method, broken)

    with pytest.raises(ValueError, match="unreadable"):
        _service(host).of([film])
    assert not [record for record in caplog.records if record.name == "solarr.requests.status"]


@dataclass(frozen=True)
class _Held:
    result: Callable[[], MetadataResult]
    files: tuple[str, ...]
    #: The season asked about beside the whole title, by number.
    season: int | None = None
    #: None: no mark at all.
    expected: Holding | None = None
    incomplete: bool = False


_HELD = {
    "film": _Held(a_film, ("Film 78",), expected=Holding("available", False, 1, 1)),
    "film, no file": _Held(a_film, ()),
    "film, file before its release": _Held(
        lambda: a_film(digital_release=FUTURE),
        ("Film 78",),
        expected=Holding("available", False, 1, 1),
    ),
    "book": _Held(a_book, ("The Book",), expected=Holding("available", False, 1, 1)),
    "book, incomplete": _Held(a_book, ("The Book",), incomplete=True),
    "season": _Held(
        lambda: a_show({1: (OLD, OLD)}),
        ("S01E01", "S01E02"),
        1,
        Holding("available", False, 2, 2),
    ),
    "season, one of several missing": _Held(
        lambda: a_show({1: (OLD, OLD, OLD)}),
        ("S01E01", "S01E02"),
        1,
        Holding("partly_available", False, 2, 3),
    ),
    "season, so far": _Held(
        lambda: a_show(_AIRING), ("S01E01",), 1, Holding("available", True, 1, 2)
    ),
    "season, only specials": _Held(lambda: a_show({0: (OLD,), 1: (OLD,)}), ("S00E01",), 1),
}


@pytest.mark.parametrize("name", _HELD)
def test_holdings_follow_the_same_rule_as_requests(host: Host, name: str) -> None:
    case = _HELD[name]
    result = case.result()
    target = host.add(result)
    for label in case.files:
        host.has_file(target, label, incomplete=case.incomplete)
    parts: tuple[str | None, ...] = (None,)
    if case.season is not None:
        parts = (None, host.seasons(result)[case.season])

    holdings = _service(host).holdings({target: parts})

    expected = {} if case.expected is None else {(target, part): case.expected for part in parts}
    assert holdings == expected


def test_a_whole_series_is_marked_over_all_its_seasons(host: Host) -> None:
    show = a_show()
    target = host.add(show)
    season = host.seasons(show)
    parts = (None, season[1], season[2], season[3])
    host.has_file(target, "S00E01")
    host.has_file(target, "S01E01")
    host.has_file(target, "S01E02")

    assert _service(host).holdings({target: parts}) == {
        (target, None): Holding("partly_available", False, 2, 5),
        (target, season[1]): Holding("available", False, 2, 2),
    }

    host.has_file(target, "S02E01")
    host.has_file(target, "S02E02")

    assert _service(host).holdings({target: parts}) == {
        (target, None): Holding("available", True, 4, 5),
        (target, season[1]): Holding("available", False, 2, 2),
        (target, season[2]): Holding("available", False, 2, 2),
    }


def test_a_title_that_cannot_be_marked_is_left_out(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    film = host.add(a_film())
    host.has_file(film, "Film 78")
    book = host.add(a_book())
    host.has_file(book, "The Book")
    gone = LibraryTarget("movie", "no-such-title")

    def broken(*args: object) -> None:
        raise ValueError("unreadable")

    monkeypatch.setattr(MovieModule, "requested_items", broken)

    holdings = _service(host).holdings({film: (None,), book: (None,), gone: (None,)})

    assert set(holdings) == {(book, None)}
    assert _service(host).holdings({}) == {}


def test_downloading_request_exposes_observed_progress(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    (film_req,) = _requested(host, a_film())
    show = a_show()
    (season_req,) = _requested(host, show, 1)

    film_target = _target(film_req)
    film_items = host.items(film_target)
    film_acq = AcquisitionStore(host.engine).add(
        AcquisitionRecord(
            "",
            film_target,
            (film_items["Film 78"],),
            AcquisitionState.GRABBED,
            "Film 78",
            "",
        ),
        None,
    )

    show_target = _target(season_req)
    show_items = host.items(show_target)
    ep1_acq = AcquisitionStore(host.engine).add(
        AcquisitionRecord(
            "",
            show_target,
            (show_items["S01E01"],),
            AcquisitionState.GRABBED,
            "S01E01",
            "",
        ),
        None,
    )
    ep2_acq = AcquisitionStore(host.engine).add(
        AcquisitionRecord(
            "",
            show_target,
            (show_items["S01E02"],),
            AcquisitionState.GRABBED,
            "S01E02",
            "",
        ),
        None,
    )

    progress_by_id: dict[str, float | None] = {
        film_acq.id: 0.42,
        ep1_acq.id: 0.40,
        ep2_acq.id: 0.80,
    }
    service = _service(host)
    monkeypatch.setattr(service, "_download_progress", progress_by_id.get)

    states = service.of([film_req, season_req])
    assert states[film_req.id].status == "downloading"
    assert states[film_req.id].progress == pytest.approx(0.42)
    assert states[season_req.id].status == "downloading"
    assert states[season_req.id].progress == pytest.approx(0.60)

    # Unobserved downloads leave progress as None rather than guessing 0%.
    progress_by_id.clear()
    unobserved = service.of([film_req])
    assert unobserved[film_req.id].status == "downloading"
    assert unobserved[film_req.id].progress is None
