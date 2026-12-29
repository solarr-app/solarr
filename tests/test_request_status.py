"""What became of a request, through the composed host (issue #106).

The host, its stores and its stubs are those of ``test_title_requests``; each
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

from solarr.files import ItemFile
from solarr.media import LibraryTarget
from solarr.media.movie import MovieModule
from solarr.queue import AcquisitionRecord, AcquisitionState, ImportFailure
from solarr.request_status import RequestState, RequestStatus, RequestStatusService
from solarr.storage import AcquisitionStore
from solarr.storage.import_journal import ImportJournalStore, JournalPart
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.requests import NewRequest, TitleRequest
from solarr.storage.search_operations import SearchOperationStore
from solarr.upgrades import ItemFileService
from solarr_plugin_api import MetadataKind, MetadataResult

from . import test_title_requests as stubs
from .test_title_requests import (
    FUTURE,
    OLD,
    _book,  # pyright: ignore[reportPrivateUsage]
    _film,  # pyright: ignore[reportPrivateUsage]
    _Host,  # pyright: ignore[reportPrivateUsage]
    _show,  # pyright: ignore[reportPrivateUsage]
    _started,  # pyright: ignore[reportPrivateUsage]
)


@pytest.fixture
def host(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> Generator[_Host]:
    stubs.SOURCE = type(stubs.SOURCE)()
    with _started(tmp_path, monkeypatch) as started:
        yield started


def _service(host: _Host) -> RequestStatusService:
    return host.runtime.request_status


def _state(host: _Host, request: TitleRequest) -> RequestState:
    return _service(host).of([request])[request.id]


def _requested(host: _Host, result: MetadataResult, *parts: int) -> tuple[TitleRequest, ...]:
    """A fresh person's request, of these seasons for a series."""

    _, token = host.person(f"sam{len(host.store.everyone())}")
    keys = host.seasons(result) if parts else {}
    return host.request(token, result, *(keys[number] for number in parts))


def _target(request: TitleRequest) -> LibraryTarget:
    assert request.target is not None
    return request.target


def _download(
    host: _Host,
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


def _search(host: _Host, request: TitleRequest, *labels: str) -> None:
    target = _target(request)
    items = host.items(target)
    SearchOperationStore(host.engine).reserve(
        target,
        tuple(items[label] for label in labels),
        "",
        deadline=datetime.now(UTC) + timedelta(hours=1),
    )


def _stuck(host: _Host, request: TitleRequest, label: str) -> int:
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
    arrange: Callable[[_Host, TitleRequest], None]
    expected: RequestState
    season: int | None = None


def _nothing(host: _Host, request: TitleRequest) -> None:
    del host, request


def _remove(host: _Host, request: TitleRequest) -> None:
    host.runtime.removals.remove_owned(_target(request))


def _files(*labels: str) -> Callable[[_Host, TitleRequest], None]:
    def arrange(host: _Host, request: TitleRequest) -> None:
        for label in labels:
            host.has_file(_target(request), label)

    return arrange


def _unmonitor(host: _Host, request: TitleRequest) -> None:
    host.runtime.details.set_monitoring(_target(request), monitored=False)


_AIRING = {1: (OLD, FUTURE)}

_CASES = {
    "removed": _Case(_film, _remove, RequestState("removed", False, 0, 0, None)),
    "available": _Case(_film, _files("Film 78"), RequestState("available", False, 1, 1, None)),
    "available so far": _Case(
        lambda: _show(_AIRING),
        _files("S01E01"),
        RequestState("available", True, 1, 2, None),
        season=1,
    ),
    "on hold, import": _Case(
        _film,
        lambda host, request: _download(
            host, request, "Film 78", failures=(ImportFailure("a.mkv", "disk full"),)
        ),
        RequestState("on_hold", False, 0, 1, None),
    ),
    "on hold, unmonitored title": _Case(
        _film, _unmonitor, RequestState("on_hold", False, 0, 1, None)
    ),
    "on hold, unmonitored items": _Case(
        _show,
        lambda host, request: host.runtime.details.set_monitoring(
            _target(request),
            items={key: False for key in host.items(_target(request)).values()},
        ),
        RequestState("on_hold", False, 0, 2, None),
        season=1,
    ),
    "downloading": _Case(
        _film,
        lambda host, request: _download(host, request, "Film 78"),
        RequestState("downloading", False, 0, 1, None),
    ),
    "searching": _Case(
        _film,
        lambda host, request: _search(host, request, "Film 78"),
        RequestState("searching", False, 0, 1, None),
    ),
    "partly available": _Case(
        _show,
        _files("S01E01"),
        RequestState("partly_available", False, 1, 2, None),
        season=1,
    ),
    "not out yet": _Case(
        _show, _nothing, RequestState("not_out_yet", False, 0, 1, FUTURE), season=3
    ),
    "not out yet, film": _Case(
        lambda: _film(digital_release=FUTURE),
        _nothing,
        RequestState("not_out_yet", False, 0, 1, FUTURE),
    ),
    "not out yet, no date": _Case(
        lambda: _film(digital_release=None),
        _nothing,
        RequestState("not_out_yet", False, 0, 1, None),
    ),
    "not found yet": _Case(_film, _nothing, RequestState("not_found_yet", False, 0, 1, None)),
    "incomplete book": _Case(
        _book,
        lambda host, request: host.has_file(_target(request), "The Book", incomplete=True),
        RequestState("not_found_yet", False, 0, 1, None),
    ),
}


@pytest.mark.parametrize("name", _CASES)
def test_each_status(host: _Host, name: str) -> None:
    case = _CASES[name]
    seasons = () if case.season is None else (case.season,)
    (request,) = _requested(host, case.result(), *seasons)
    case.arrange(host, request)
    (recorded,) = host.store.of_user(request.user_id)

    assert _state(host, recorded) == case.expected


def test_the_first_that_applies_wins(host: _Host) -> None:
    (season,) = _requested(host, _show({1: (OLD,) * 10}), 1)
    for number in range(1, 7):
        host.has_file(_target(season), f"S01E{number:02d}")
    _stuck(host, season, "S01E07")
    _download(host, season, "S01E08")

    assert _state(host, season) == RequestState("on_hold", False, 6, 10, None)

    (other,) = _requested(host, _film())
    _search(host, other, "Film 78")
    _download(host, other, "Film 78")
    assert _state(host, other).status == "downloading"

    (early,) = _requested(host, _film(2, digital_release=FUTURE))
    _unmonitor(host, early)
    assert _state(host, early).status == "not_out_yet"


def test_a_stuck_import_that_resolves_moves_on(host: _Host) -> None:
    (request,) = _requested(host, _film())
    _download(host, request, "Film 78")
    entry = _stuck(host, request, "Film 78")
    assert _state(host, request).status == "on_hold"

    journal = ImportJournalStore(host.engine)
    journal.advance(entry, "publishing")
    assert _state(host, request).status == "downloading"


def test_a_failed_download_is_no_hold(host: _Host) -> None:
    (request,) = _requested(host, _film())
    _download(host, request, "Film 78", state=AcquisitionState.FAILED)

    assert _state(host, request).status == "not_found_yet"


def test_only_the_requested_part_counts(host: _Host) -> None:
    show = _show()
    (first,) = _requested(host, show, 1)
    _download(host, first, "S02E01", failures=(ImportFailure("a.mkv", "disk full"),))
    _stuck(host, first, "S02E02")
    _search(host, first, "S02E01")
    assert _state(host, first) == RequestState("not_found_yet", False, 0, 2, None)

    (film,) = _requested(host, _film())
    host.runtime.item_files.record(
        ItemFile(None, _target(film), "directors-cut", "/library/cut.mkv", "webdl-1080p", size=1)
    )
    assert _state(host, film) == RequestState("not_found_yet", False, 0, 1, None)


def test_a_request_without_items_is_not_available(host: _Host) -> None:
    (season,) = _requested(host, _show(), 1)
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


def test_a_title_the_library_does_not_know_reads_as_removed(host: _Host) -> None:
    (film,) = _requested(host, _film())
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
    host: _Host, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    (film,) = _requested(host, _film())
    (show,) = _requested(host, _show(), 1)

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
        if record.name == "solarr.request_status" and record.levelno == logging.ERROR
    ]
    assert len(logged) == 1


def test_calendar_holds_only_what_was_requested(host: _Host) -> None:
    first, second, later = date(2030, 1, 1), date(2030, 1, 8), date(2030, 2, 1)
    user, token = host.person()
    show = _show({1: (first, second), 2: (second,)})
    (season,) = host.request(token, show, host.seasons(show)[1])
    (film,) = host.request(token, _film(theatrical_release=first, digital_release=later))
    (book,) = host.request(token, _book(release_date=second))
    (gone,) = host.request(token, _film(2, digital_release=first))
    host.runtime.removals.remove_owned(_target(gone))
    _requested(host, _film(3, digital_release=first))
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


def test_requests_and_calendar_never_ask_a_source(host: _Host) -> None:
    (film,) = _requested(host, _film())
    stubs.SOURCE.failure = OSError("down")
    asked = len(stubs.SOURCE.lookups)

    assert _state(host, film).status == "not_found_yet"
    assert len(_service(host).calendar(film.user_id, OLD, OLD)) == 1
    assert len(stubs.SOURCE.lookups) == asked


def test_a_switched_off_media_type_is_hidden(host: _Host) -> None:
    user, token = host.person()
    (film,) = host.request(token, _film())
    (book,) = host.request(token, _book())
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


def _queries(host: _Host, requests: tuple[TitleRequest, ...]) -> int:
    with _statements() as statements:
        _service(host).of(requests)
    return len(statements)


def test_nothing_is_read_where_no_request_is_shown(host: _Host) -> None:
    user, token = host.person()
    (book,) = host.request(token, _book())
    host.runtime.media_kinds.set_enabled(MetadataKind.AUDIOBOOK.value, False)

    assert _queries(host, ()) == 0
    assert _queries(host, (book,)) == 0
    with _statements() as read:
        assert _service(host).calendar(user, OLD, OLD) == ()
    # The person's own requests, to find that none is shown.
    assert len(read) == 1
    with pytest.raises(ValueError, match="ends before it starts"):
        _service(host).calendar(user, FUTURE, OLD)


def test_shared_facts_and_each_title_are_read_once(host: _Host) -> None:
    _, token = host.person()
    show = _show({season: (OLD,) for season in range(1, 31)})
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
    host: _Host, cinema: int, digital: int | None, expected: int
) -> None:
    def day(offset: int) -> date:
        return _today() + timedelta(offset)

    (film,) = _requested(
        host,
        _film(
            theatrical_release=day(cinema),
            digital_release=None if digital is None else day(digital),
        ),
    )

    assert _state(host, film) == RequestState("not_out_yet", False, 0, 1, day(expected))


def test_a_book_held_by_its_own_date_is_expected_then(host: _Host) -> None:
    (book,) = _requested(host, _book(release_date=FUTURE))
    stored = host.runtime.target_metadata.get(_target(book))
    assert stored is not None
    host.runtime.target_metadata.record(
        replace(stored, result=replace(stored.result, release_date=None))
    )

    assert _state(host, book) == RequestState("not_out_yet", False, 0, 1, FUTURE)


def test_an_episode_dated_today_is_expected_today(host: _Host) -> None:
    (season,) = _requested(host, _show({1: (_today(),)}), 1)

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
    host: _Host, arrange: Callable[[_Host, TitleRequest], object], status: RequestStatus
) -> None:
    (film,) = _requested(host, _film(digital_release=FUTURE))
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
    host: _Host,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    store: type,
    method: str,
) -> None:
    (film,) = _requested(host, _film())

    def broken(*args: object) -> None:
        raise ValueError("unreadable")

    monkeypatch.setattr(store, method, broken)

    with pytest.raises(ValueError, match="unreadable"):
        _service(host).of([film])
    assert not [record for record in caplog.records if record.name == "solarr.request_status"]
