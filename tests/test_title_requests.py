"""Requesting a title through the composed host (issue #106).

The host is the real one with its stores; only the metadata source, the indexer
and the download client are stubs.
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, BrokenBarrierError, Event
from time import monotonic, sleep

import pytest
from sqlalchemy.exc import OperationalError

from solarr.accounts.service import RequestAllowance
from solarr.acquisition.search_operations import SearchBusyError
from solarr.events import TargetAdded, TargetMonitoringChanged
from solarr.library.media_types import MediaTypeRegistry
from solarr.media import (
    AudiobookEdition,
    LibraryTarget,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
)
from solarr.plugins.registry import ActivationError
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.requests.identity import HeldTitleFinder
from solarr.requests.service import Remaining, RequestOverrides, RequestRefused
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import LibraryStore
from solarr.storage.details import TargetDetailStore
from solarr.storage.requests import NewRequest, RequestStore, TitleRequest
from solarr_plugin_api import (
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)

from .request_host import (
    FUTURE,
    HEADERS,
    OLD,
    PASSWORD,
    SOURCE,
    Host,
    a_book,
    a_film,
    a_show,
    known,
    running_host,
)


@pytest.fixture
def host(tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch) -> Generator[Host]:
    with running_host(tmp_path, monkeypatch) as started:
        yield started


def test_a_new_movie_series_or_book_is_added_monitored_and_searched(
    host: Host, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, "solarr.requests.service")
    user, token = host.person()
    show = a_show()
    season = host.seasons(show)

    (movie,) = host.request(token, a_film())
    first, second = host.request(token, show, season[1], season[2], season[1])
    (book,) = host.request(token, a_book())

    assert movie.target is not None and first.target is not None and book.target is not None
    assert (movie.part, movie.title, movie.year, movie.user_id) == (None, "Film 78", 2001, user)
    assert [(row.part, row.part_label) for row in (first, second)] == [
        (season[1], "Season 1"),
        (season[2], "Season 2"),
    ]
    assert first.identifiers == (MetadataIdentifier("tvdb", "900"),)
    for target, profile in (
        (movie.target, "web"),
        (first.target, "web"),
        (book.target, host.profile(MetadataKind.AUDIOBOOK)),
    ):
        details = host.runtime.details.get(target)
        assert details is not None
        assert details.monitored and details.root_folder == "/library"
        assert host.runtime.profiles.effective(target).key == profile
    series = host.runtime.details.get(first.target)
    assert series is not None and not series.monitor_new_items
    assert host.monitored(first.target) == {"S01E01", "S01E02", "S02E01", "S02E02"}
    assert host.runtime.library.movie_record(movie.target).minimum_availability == (
        MinimumAvailability.RELEASED
    )
    # One search per season: a search takes one release.
    assert host.searched() == [
        ("movie", ["Film 78"]),
        ("tv", ["S01E01", "S01E02"]),
        ("tv", ["S02E01", "S02E02"]),
        ("audiobook", ["The Book"]),
    ]
    assert host.store.of_user(user) == (book, second, first, movie)
    assert any("sam requested movie 'Film 78'" in line for line in caplog.messages)


def test_a_title_that_was_removed_can_be_requested_again(host: Host) -> None:
    user, token = host.person()
    (first,) = host.request(token, a_film())
    assert first.target is not None
    host.runtime.removals.remove_owned(first.target)

    (again,) = host.request(token, a_film())

    assert again.id != first.id
    assert len(host.store.of_user(user)) == 2


def test_a_held_title_gets_only_its_missing_items(host: Host) -> None:
    show = a_show()
    target = host.add(show)
    host.runtime.details.set_monitoring(
        target, items={key: False for key in host.items(target).values()}
    )
    host.has_file(target, "S01E01")
    tag = host.runtime.tags.add("kept")
    host.runtime.tags.replace(target, (tag.id,))
    before = host.runtime.details.get(target)
    _, token = host.person()

    (row,) = host.request(token, show, host.seasons(show)[1])

    assert row.target == target
    assert host.monitored(target) == {"S01E02"}
    assert host.runtime.details.get(target) == before
    assert host.runtime.tags.tag_ids(target) == (tag.id,)
    assert host.searched() == [("tv", ["S01E02"])]


def test_an_unmonitored_title_monitors_only_what_was_asked(host: Host) -> None:
    show = a_show()
    target = host.add(show, monitored=False)
    season = host.seasons(show)
    _, token = host.person()
    host.has_file(target, "S01E01")
    host.has_file(target, "S01E02")

    assert host.refused(token, show, season[1]).code == "already_available"
    assert not host.watched(target)

    _, other = host.person("kim")
    host.has_file(target, "S02E01")
    host.request(other, show, season[2])

    assert host.watched(target)
    assert host.monitored(target) == {"S02E02"}
    details = host.runtime.details.get(target)
    assert details is not None and not details.monitor_new_items
    assert host.searched() == [("tv", ["S02E02"])]


def test_an_incomplete_book_is_monitored_but_not_searched(host: Host) -> None:
    target = host.add(a_book(), monitored=False)
    host.has_file(target, "The Book", incomplete=True)
    _, token = host.person()

    host.request(token, a_book())

    assert host.watched(target) and host.monitored(target) == {"The Book"}
    assert host.searched() == []


def test_an_unreleased_film_is_not_searched(host: Host) -> None:
    _, token = host.person()

    (row,) = host.request(token, a_film(1, digital_release=FUTURE))
    assert row.target is not None and host.watched(row.target)
    assert host.searched() == []

    (row,) = host.request(token, a_show(), host.seasons(a_show())[3])
    assert row.target is not None and host.monitored(row.target) == {"S03E01"}
    assert host.searched() == []


def test_a_held_film_waits_for_its_own_minimum_availability(host: Host) -> None:
    in_cinemas = {
        "digital_release": None,
        "theatrical_release": datetime.now(UTC).date() - timedelta(days=10),
    }
    waiting = host.add(a_film(1, **in_cinemas))
    early = host.add(a_film(2, **in_cinemas), availability="in_cinemas")
    _, token = host.person()

    host.request(token, a_film(1, **in_cinemas))
    host.request(token, a_film(2, **in_cinemas))

    assert waiting != early
    assert [target for target, _ in host.searches] == [early]


def test_repeating_costs_and_changes_nothing(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    user, token = host.person(series=2)
    (first,) = host.request(token, show, season[1])
    assert first.target is not None
    keys = host.items(first.target)
    # The admin stops the season; asking again must not start it.
    host.runtime.details.set_monitoring(
        first.target, items={keys["S01E01"]: False, keys["S01E02"]: False}
    )
    host.searches.clear()

    assert host.request(token, show, season[1]) == (first,)
    assert host.searches == [] and host.monitored(first.target) == set()

    mixed = host.request(token, show, season[1], season[2])

    assert [row.part for row in mixed] == [season[1], season[2]]
    assert mixed[0] == first
    assert host.monitored(first.target) == {"S02E01", "S02E02"}
    assert host.searched() == [("tv", ["S02E01", "S02E02"])]
    assert len(host.store.of_user(user)) == 2
    # Both are spent, and repeating them still costs nothing.
    assert host.request(token, show, season[2], season[1]) == (mixed[1], mixed[0])


def _earlier(user: int, age: timedelta, number: int) -> NewRequest:
    return NewRequest(
        user,
        None,
        "series",
        (MetadataIdentifier("tvdb", str(number)),),
        "Gone",
        2000,
        "season-1",
        "Season 1",
        datetime.now(UTC) - age,
    )


def test_the_limit_at_its_edge(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    user, token = host.person(series=3)
    week = timedelta(days=7)
    # One is out of the window; a removed title's row inside it counts.
    host.store.record(
        [
            _earlier(user, week + timedelta(seconds=1), 1),
            _earlier(user, week - timedelta(minutes=1), 2),
        ]
    )
    held = host.add(show)

    host.request(token, show, season[1])
    before = host.library_state()

    refusal = host.refused(token, show, season[2], season[3])

    assert (refusal.code, refusal.left) == ("limit_reached", 1)
    assert host.library_state() == before
    # A title the library holds counts, and the third of three fits.
    (row,) = host.request(token, show, season[2])
    assert row.target == held
    refusal = host.refused(token, a_show(), season[3])
    assert (refusal.code, refusal.left) == ("limit_reached", 0)
    assert host.runtime.title_requests.remaining(user) == (
        Remaining("movie", True, None, None),
        Remaining("series", True, 3, 0),
        Remaining("audiobook", True, None, None),
    )


def test_what_is_left_is_never_negative_and_leaves_out_what_is_not_allowed(host: Host) -> None:
    accounts = host.runtime.accounts
    account = accounts.create(
        "sam",
        PASSWORD,
        "requester",
        requests=[RequestAllowance("series", True, 1), RequestAllowance("movie", False, 5)],
    )
    host.store.record([_earlier(account.id, timedelta(), n) for n in (1, 2)])
    host.runtime.title_requests.defaults.set("series", root_folder_key=None, profile_key=None)

    assert host.runtime.title_requests.remaining(account.id) == (Remaining("series", False, 1, 0),)
    admin = accounts.find("admin")
    assert admin is not None
    assert host.runtime.title_requests.remaining(admin.id) == (
        Remaining("movie", True, None, None),
        Remaining("series", False, None, None),
        Remaining("audiobook", True, None, None),
    )


def test_simultaneous_requests_cannot_pass_the_limit(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two that may both read the count wait for each other before either goes
    # on. Inside one write only one gets there, and only waits out the timeout.
    both = Barrier(2, timeout=1)
    counted = RequestStore.counted_since

    def meet(self: RequestStore, user_id: int, kind: str, since: datetime) -> int:
        answer = counted(self, user_id, kind, since)
        with suppress(BrokenBarrierError):
            both.wait()
        return answer

    monkeypatch.setattr(RequestStore, "counted_since", meet)
    user, token = host.person(movie=1)
    films = [a_film(1), a_film(2)]
    for film in films:
        known(film)

    def ask(film: MetadataResult) -> str:
        try:
            host.runtime.title_requests.request(token, "movie", film.identifiers[0])
        except RequestRefused as refusal:
            return refusal.code
        return "ok"

    with ThreadPoolExecutor(2) as pool:
        answers = sorted(pool.map(ask, films))

    assert answers == ["limit_reached", "ok"]
    assert len(host.store.of_user(user)) == 1
    assert len(host.held_titles()) == 1


def test_two_people_requesting_one_season_share_the_title(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    show = a_show()
    season = host.seasons(show)[1]
    (sam, first), (kim, second) = host.person(series=1), host.person("kim", series=1)
    known(show)
    # The real coordinator, with its search held until both have asked.
    finish = Event()

    def searching(*args: object, **kwargs: object) -> object:
        del args, kwargs
        assert finish.wait(30)
        raise RuntimeError("nothing to report")

    operations: list[str] = []

    def submit(target: LibraryTarget, keys: tuple[str, ...]) -> None:
        operations.append(host.submit(target, keys).id)

    monkeypatch.setattr(host.runtime.acquisitions, "run_automatic", searching)
    monkeypatch.setattr(host.runtime.search_operations, "submit", submit)

    def ask(token: str) -> tuple[TitleRequest, ...]:
        return host.runtime.title_requests.request(token, "series", show.identifiers[0], [season])

    try:
        with ThreadPoolExecutor(2) as pool:
            (one,), (other,) = pool.map(ask, (first, second))
    finally:
        finish.set()

    assert one.target == other.target and one.target is not None
    assert host.held_titles() == [one.target]
    assert host.store.of_user(sam) == (one,) and host.store.of_user(kim) == (other,)
    assert [left.left for left in host.runtime.title_requests.remaining(kim)][1] == 0
    assert len(operations) == 2 and len(set(operations)) == 1


def _grabbed(host: Host, target: LibraryTarget, label: str) -> None:
    AcquisitionStore(host.engine).add(
        AcquisitionRecord(
            "",
            target,
            (host.items(target)[label],),
            AcquisitionState.GRABBED,
            label,
            "on its way",
        ),
        None,
    )


def test_items_in_flight_are_not_searched_again(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    target = host.add(show)
    _grabbed(host, target, "S01E01")
    _grabbed(host, target, "S02E01")
    _grabbed(host, target, "S02E02")
    _, token = host.person()

    host.request(token, show, season[1], season[2])

    assert host.searched() == [("tv", ["S01E02"])]


@pytest.mark.parametrize("change", ["role", "allowance", "switched off", "defaults"])
def test_permission_is_checked_again_inside_the_write(host: Host, change: str) -> None:
    user, token = host.person()
    film = a_film() if change != "switched off" else a_book()
    identifier = known(film)
    before = host.library_state()
    SOURCE.release = Event()
    accounts = host.runtime.accounts

    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(
            host.runtime.title_requests.request, token, film.kind.value, identifier
        )
        assert SOURCE.waiting.wait(30)
        if change == "role":
            accounts.update(user, role="viewer")
        elif change == "allowance":
            accounts.update(user, requests=[RequestAllowance("movie", False, None)])
        elif change == "switched off":
            host.runtime.media_kinds.set_enabled("audiobook", False)
        else:
            host.runtime.title_requests.defaults.set(
                "movie", root_folder_key="/library", profile_key=None
            )
        SOURCE.release.set()
        with pytest.raises(RequestRefused) as refusal:
            waiting.result(30)

    assert refusal.value.code == ("not_set_up" if change == "defaults" else "kind_not_allowed")
    assert host.library_state() == before


def test_a_media_type_out_of_reach_never_asks_the_source(host: Host) -> None:
    accounts = host.runtime.accounts
    account = accounts.create(
        "sam", PASSWORD, "requester", requests=[RequestAllowance("movie", False, None)]
    )
    token = accounts.open_session(account.id)

    assert host.refused(token, a_film()).code == "kind_not_allowed"
    host.runtime.media_kinds.set_enabled("audiobook", False)
    _, other = host.person("kim")
    assert host.refused(other, a_book()).code == "kind_not_allowed"
    admin = accounts.find("admin")
    assert admin is not None
    assert host.refused(accounts.open_session(admin.id), a_book()).code == "kind_not_allowed"
    assert host.refused("no such session", a_film()).code == "kind_not_allowed"
    assert SOURCE.lookups == []

    # Someone with a request of a type they may no longer use still gets it back.
    accounts.update(account.id, requests=[RequestAllowance("movie", True, None)])
    (row,) = host.request(token, a_film())
    accounts.update(account.id, requests=[RequestAllowance("movie", False, None)])
    assert host.request(token, a_film()) == (row,)
    assert host.refused(token, a_film(2)).code == "kind_not_allowed"


@dataclass(frozen=True)
class _Case:
    result: MetadataResult
    parts: tuple[str, ...]
    reason: str


def _refusal_case(name: str, host: Host, monkeypatch: pytest.MonkeyPatch) -> _Case:
    show = a_show()
    season = host.seasons(show)
    match name:
        case "two titles":
            host.add(a_film(1))
            host.add(a_film(2))
            ids = tuple(MetadataIdentifier("tmdb", str(n)) for n in (3, 1, 2))
            return _Case(a_film(1, identifiers=ids), (), "several held titles")
        case "namesake":
            host.add(a_film(1, identifiers=(MetadataIdentifier("imdb", "tt1"),)))
            return _Case(a_film(1), (), "may be a title already held")
        case "other region":
            host.add(a_book("uk:B000000001"))
            return _Case(a_book(), (), "may be a recording already held")
        case "folder":
            held = host.add(a_film(1))
            details = host.runtime.details.get(held)
            assert details is not None
            folder = host.runtime.naming.metadata_folder("movie", a_film(2))
            host.runtime.details.record(replace(details, path=f"/library/{folder}"))
            return _Case(a_film(2), (), "belongs to another title")
        case "module":
            # Added by another id: the source repeats a recent answer to one question.
            ids = (MetadataIdentifier("imdb", "tt9"), *show.identifiers)
            host.add(replace(a_show({1: (OLD,)}), identifiers=ids))
            return _Case(show, (season[2],), "episode catalog has no")
        case "being removed":
            held = host.add(a_film())
            monkeypatch.setattr(host.runtime.removals, "removing", lambda: (held,))
            return _Case(a_film(), (), "being removed")
        case "queued for removal":
            held = host.add(a_film())
            monkeypatch.setattr(host.runtime.library_removals, "waiting", lambda: {held})
            return _Case(a_film(), (), "being removed")
        case "source fails":
            SOURCE.failure = RuntimeError("boom")
            return _Case(a_film(), (), "boom")
        case "source has nothing":
            SOURCE.titles.clear()
            return _Case(a_film(404), (), "no movie was found")
        case "source states nothing usable":
            twice = replace(show, episodes=(show.episodes[1], show.episodes[1]))
            return _Case(twice, (season[1],), "duplicate episode item key")
        case "unknown part":
            return _Case(show, (season[1], "season-9"), "no part season-9")
        case "special":
            return _Case(show, ("season-0",), "no part season-0")
        case "no part":
            return _Case(show, (), "no part was named")
        case _:
            return _Case(a_film(), (season[1],), "no part")


@pytest.mark.parametrize(
    "name",
    [
        "two titles",
        "namesake",
        "other region",
        "folder",
        "module",
        "being removed",
        "queued for removal",
        "source fails",
        "source has nothing",
        "source states nothing usable",
        "unknown part",
        "special",
        "no part",
        "part of a film",
    ],
)
def test_every_refusal_reads_the_same_and_leaves_nothing(
    host: Host,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    name: str,
) -> None:
    case = _refusal_case(name, host, monkeypatch)
    _, token = host.person()
    identifier = case.result.identifiers[0]
    if name != "source has nothing":
        SOURCE.titles[identifier] = case.result
    before = host.library_state()
    caplog.set_level(logging.INFO, "solarr.requests.service")
    caplog.clear()

    with pytest.raises(RequestRefused) as refusal:
        host.runtime.title_requests.request(token, case.result.kind.value, identifier, case.parts)

    assert (str(refusal.value), refusal.value.left) == ("not_requestable", None)
    assert host.library_state() == before
    assert host.searches == []
    (line,) = [r for r in caplog.records if r.name == "solarr.requests.service"]
    assert line.levelno == logging.INFO
    assert case.reason in line.getMessage()


def test_a_queued_removal_counts_until_it_has_run(host: Host) -> None:
    held = host.add(a_film())
    _, token = host.person()

    def run() -> None:
        # The runner waits for this write, so the removal stays queued.
        host.runtime.library_removals.start((held,))
        assert host.runtime.library_removals.waiting() == {held}
        assert host.refused(token, a_film()).code == "not_requestable"

    host.runtime.writes.run(run)

    deadline = monotonic() + 30
    while host.runtime.library_removals.waiting():
        assert monotonic() < deadline
        sleep(0.01)


def test_a_failed_add_rolls_everything_back(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    _, token = host.person()
    before = host.library_state()
    announced: list[object] = []
    host.runtime.events.subscribe(TargetAdded, announced.append)
    host.runtime.events.subscribe(TargetMonitoringChanged, announced.append)

    def broken(self: RequestStore, requests: object) -> None:
        del self, requests
        raise RuntimeError("the database is full")

    with monkeypatch.context() as patched:
        patched.setattr(RequestStore, "record", broken)
        # A bug is not dressed up as a refusal.
        with pytest.raises(RuntimeError, match="the database is full"):
            host.request(token, a_show(), host.seasons(a_show())[1])

    assert host.library_state() == before
    assert host.held_titles() == []
    with pytest.raises(LookupError):
        host.runtime.library.tv_record(LibraryTarget("tv", "tvdb-900"))
    assert announced == [] and host.searches == []

    host.request(token, a_show(), host.seasons(a_show())[1])
    assert [type(event) for event in announced] == [TargetAdded, TargetMonitoringChanged]


def test_a_search_that_cannot_start_does_not_fail_the_request(
    host: Host, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(target: LibraryTarget, keys: tuple[str, ...]) -> None:
        del target, keys
        raise RuntimeError("no worker")

    monkeypatch.setattr(host.runtime.search_operations, "submit", broken)
    user, token = host.person()

    (row,) = host.request(token, a_film())

    assert host.store.of_user(user) == (row,)
    assert "could not be started" in caplog.text


def test_a_held_partial_season_may_take_a_pack(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host.runtime.search_operations, "submit", host.submit)
    for path, body in (
        (
            "/api/v1/indexers",
            {
                "key": "packs",
                "name": "Packs",
                "plugin_id": "example.pipeline.indexer",
                "configuration": {"endpoint": "http://indexer.invalid", "catalog": "packsizes:700"},
            },
        ),
        (
            "/api/v1/download-clients",
            {
                "key": "client",
                "name": "Client",
                "plugin_id": "example.pipeline.client",
                "configuration": {"directory": str(host.base / "downloads")},
            },
        ),
    ):
        answer = host.client.post(path, headers=HEADERS, json=body)
        assert answer.status_code in (200, 201), answer.text
    show = a_show({1: (OLD, OLD, OLD)})
    target = host.add(show)
    # Worse than the profile wants, so the pack improves it too.
    host.has_file(target, "S01E01", quality="sdtv")
    _, token = host.person()

    host.request(token, show, host.seasons(show)[1])

    items = host.items(target)
    deadline = monotonic() + 30
    while not (records := AcquisitionStore(host.engine).list(target)):
        assert monotonic() < deadline
        sleep(0.02)
    (record,) = records
    assert record.release is not None and ".S01." in record.release.title, record
    # The pack covers the episode already held too, as the profile allows.
    assert set(record.item_keys) >= {items["S01E02"], items["S01E03"]}


def _gone_from_reach(host: Host, case: str, monkeypatch: pytest.MonkeyPatch) -> MetadataResult:
    """A title of each standing to the library: what a request would ask for."""

    match case:
        case "held":
            host.add(a_film(1))
            return a_film(1)
        case "unknown":
            return a_film(1)
        case "ambiguous":
            host.add(a_film(1))
            host.add(a_film(2))
            return a_film(
                1,
                identifiers=tuple(MetadataIdentifier("tmdb", str(number)) for number in (3, 1, 2)),
            )
        case _:
            held = host.add(a_film(1))
            monkeypatch.setattr(host.runtime.removals, "removing", lambda: (held,))
            return a_film(1)


@pytest.mark.parametrize("case", ["held", "unknown", "ambiguous", "being removed"])
@pytest.mark.parametrize("code", ["limit_reached", "kind_not_allowed"])
def test_nothing_about_a_title_is_learned_without_room_for_it(
    host: Host, monkeypatch: pytest.MonkeyPatch, case: str, code: str
) -> None:
    result = _gone_from_reach(host, case, monkeypatch)
    user, token = host.person(movie=1)
    # A request made before, so the source is still asked when the type is taken away.
    host.request(token, a_film(50))
    if code == "kind_not_allowed":
        host.runtime.accounts.update(user, requests=[RequestAllowance("movie", False, 1)])
    before = host.library_state()

    assert host.refused(token, result).code == code
    assert host.library_state() == before


def test_a_repeat_succeeds_after_the_series_was_renumbered(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    _, token = host.person(series=1)
    (row,) = host.request(token, show, season[1])
    # Asked by another id: the source repeats a recent answer to one question.
    renumbered = replace(
        show,
        identifiers=(MetadataIdentifier("imdb", "tt9"), *show.identifiers),
        episodes=tuple(
            replace(episode, identifier=MetadataIdentifier("tmdb", episode.identifier.value))
            for episode in show.episodes
        ),
    )

    assert host.request(token, renumbered, season[1]) == (row,)
    # A further season is refused for the limit, whatever the numbering.
    assert host.refused(token, renumbered, season[2]).code == "limit_reached"
    _, other = host.person("kim")
    refusal = host.refused(other, renumbered, season[2])
    assert refusal.code == "not_requestable" and "numbers episodes by tmdb" in refusal.reason


@pytest.mark.parametrize(
    "failure",
    [SearchBusyError(("9",)), RuntimeError("no worker")],
    ids=["busy", "broken"],
)
def test_one_season_that_cannot_be_searched_does_not_stop_the_next(
    host: Host, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    show = a_show()
    season = host.seasons(show)
    submitted: list[tuple[str, ...]] = []

    def submit(target: LibraryTarget, keys: tuple[str, ...]) -> None:
        del target
        submitted.append(keys)
        if len(submitted) == 1:
            raise failure

    monkeypatch.setattr(host.runtime.search_operations, "submit", submit)
    _, token = host.person()

    host.request(token, show, season[1], season[2])

    assert len(submitted) == 2


def test_a_database_that_fails_while_resolving_is_not_a_refusal(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = OperationalError("select", {}, Exception("disk I/O error"))

    def resolve(
        kind: str, identifier: MetadataIdentifier, *, answers: object, defer_prepare: bool = False
    ) -> object:
        del kind, identifier, answers, defer_prepare
        raise failure

    monkeypatch.setattr(host.runtime.discovery, "resolve", resolve)
    _, token = host.person()

    with pytest.raises(OperationalError):
        host.request(token, a_film())


@pytest.mark.parametrize(
    ("failure", "unexpected"),
    [
        (ActivationError("the source is down"), False),
        (LookupError("no source"), False),
        (ValueError("half an answer"), False),
        (TimeoutError("too slow"), False),
        (ConnectionError("unreachable"), False),
        (TypeError("a bug"), True),
        (RuntimeError("a bug"), True),
    ],
    ids=["activation", "lookup", "value", "timeout", "network", "type", "runtime"],
)
def test_only_an_unexpected_failure_to_resolve_is_logged_as_an_error(
    host: Host,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
    unexpected: bool,
) -> None:
    def resolve(
        kind: str, identifier: MetadataIdentifier, *, answers: object, defer_prepare: bool = False
    ) -> object:
        del kind, identifier, answers, defer_prepare
        raise failure

    monkeypatch.setattr(host.runtime.discovery, "resolve", resolve)
    _, token = host.person()
    caplog.set_level(logging.INFO, "solarr.requests.service")

    assert host.refused(token, a_film()).code == "not_requestable"

    lines = [r for r in caplog.records if r.name == "solarr.requests.service"]
    errors = [r for r in lines if r.levelno >= logging.ERROR]
    assert [r.levelno for r in lines if r not in errors] == [logging.INFO]
    assert len(errors) == unexpected
    assert [r.exc_info[1] for r in errors if isinstance(r.exc_info, tuple)] == [
        failure for _ in errors
    ]


def _second_edition(host: Host, target: LibraryTarget) -> None:
    item = MediaItem(target, "second")
    library = host.runtime.library
    if target.owner == "movie":
        movie = library.movie_record(target)
        library.replace_movie(
            replace(movie, editions=(*movie.editions, MovieEdition(item, ("Extended",))))
        )
    else:
        book = library.audiobook_record(target)
        library.replace_audiobook(
            replace(book, editions=(*book.editions, AudiobookEdition(item, ("Abridged",))))
        )


@pytest.mark.parametrize("watched", [True, False])
@pytest.mark.parametrize("result", [a_film(), a_book()], ids=["movie", "book"])
def test_only_the_default_edition_is_monitored_and_searched(
    host: Host, result: MetadataResult, watched: bool
) -> None:
    target = host.add(result)
    _second_edition(host, target)
    keys = list(host.items(target).values())
    default = host.items(target)[result.title]
    assert len(keys) == 2
    # Watched: nothing is monitored yet. Unwatched: everything underneath is.
    host.runtime.details.set_monitoring(
        target, monitored=watched, items={key: not watched for key in keys}
    )
    _, token = host.person()

    host.request(token, result)

    assert host.watched(target)
    assert host.monitored(target) == {result.title}
    assert host.searches == [(target, (default,))]


def test_a_refresh_monitors_new_episodes_of_a_requested_season_only(host: Host) -> None:
    show = a_show({1: (OLD,), 2: (OLD,)})
    _, token = host.person()
    (row,) = host.request(token, show, host.seasons(show)[2])
    assert row.target is not None

    known(a_show({1: (OLD,), 2: (OLD, OLD), 3: (OLD,)}))
    host.runtime.catalog_refresh.refresh(row.target)

    assert set(host.items(row.target)) == {"S01E01", "S02E01", "S02E02", "S03E01"}
    assert host.monitored(row.target) == {"S02E01", "S02E02"}


def _forbid_the_library(monkeypatch: pytest.MonkeyPatch, host: Host) -> None:
    """Fail on any look at which titles the library holds, or at one of them."""

    def looked(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise AssertionError("the library was looked at")

    monkeypatch.setattr(HeldTitleFinder, "find", looked)
    monkeypatch.setattr(MediaTypeRegistry, "module_for", looked)
    monkeypatch.setattr(LibraryStore, "module", looked)
    for name in ("get", "path_in_use", "by_target"):
        monkeypatch.setattr(TargetDetailStore, name, looked)
    monkeypatch.setattr(host.runtime.item_files, "list", looked)


@pytest.mark.parametrize("held", [True, False], ids=["held", "unheld"])
@pytest.mark.parametrize(
    ("case", "code", "left"),
    [
        ("unknown part", "not_requestable", None),
        ("not allowed", "kind_not_allowed", None),
        ("defaults unset", "not_set_up", None),
    ],
)
def test_a_refusal_that_costs_nothing_does_not_look_at_the_library(
    host: Host,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    code: str,
    left: int | None,
    held: bool,
) -> None:
    show = a_show()
    season = host.seasons(show)
    if held:
        host.add(show)
    known(show)
    user, token = host.person(series=1 if case == "limit reached" else None)
    # A request made before, so the source is still asked when the type is taken away.
    other = replace(a_show(), title="Another", identifiers=(MetadataIdentifier("tvdb", "901"),))
    host.request(token, other, season[1])
    part = season[1]
    if case == "unknown part":
        part = "season-9"
    elif case == "not allowed":
        host.runtime.accounts.update(user, requests=[RequestAllowance("series", False, None)])
    elif case == "defaults unset":
        host.runtime.title_requests.defaults.set("series", root_folder_key=None, profile_key=None)
    _forbid_the_library(monkeypatch, host)

    with pytest.raises(RequestRefused) as refusal:
        host.runtime.title_requests.request(token, "series", show.identifiers[0], [part])

    assert (refusal.value.code, refusal.value.left) == (code, left)


@pytest.mark.parametrize("limit", [1, None], ids=["at the limit", "below it"])
def test_a_repeat_succeeds_after_the_ids_became_ambiguous(host: Host, limit: int | None) -> None:
    _, token = host.person(movie=limit)
    (row,) = host.request(token, a_film(1))
    host.add(a_film(2))
    ids = tuple(MetadataIdentifier("tmdb", str(number)) for number in (3, 1, 2))

    assert host.request(token, a_film(1, identifiers=ids)) == (row,)


def _also_known_as(host: Host, target: LibraryTarget, identifier: MetadataIdentifier) -> None:
    store = host.runtime.target_metadata
    stored = store.get(target)
    assert stored is not None
    identifiers = (*stored.result.identifiers, identifier)
    store.record(replace(stored, result=replace(stored.result, identifiers=identifiers)))


def test_a_repeat_by_an_id_the_request_never_saw_returns_it(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    user, token = host.person()
    (movie,) = host.request(token, a_film(1))
    (first,) = host.request(token, show, season[1])
    assert movie.target is not None and first.target is not None
    # The library learns another source's ids, which the rows do not hold.
    film_id, show_id = MetadataIdentifier("imdb", "tt1"), MetadataIdentifier("imdb", "tt9")
    _also_known_as(host, movie.target, film_id)
    _also_known_as(host, first.target, show_id)
    same_film = a_film(1, identifiers=(film_id,))
    same_show = replace(show, identifiers=(show_id,))

    assert host.request(token, same_film) == (movie,)
    mixed = host.request(token, same_show, season[1], season[2])

    assert mixed[0] == first and mixed[1].part == season[2]
    assert len(host.store.of_user(user)) == 3


def test_a_title_its_own_request_names_is_not_added_twice(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    imdb = MetadataIdentifier("imdb", "tt9")
    # Held under another name, so nothing but the ids can tell it is the same.
    target = host.add(replace(show, title="Stored Name"))
    _, token = host.person()
    (first,) = host.request(token, replace(show, identifiers=(*show.identifiers, imdb)), season[1])
    assert first.target == target
    # Its source no longer states the id the library knows it by.
    dropped = replace(show, identifiers=(imdb,))
    before = host.library_state()

    refusal = host.refused(token, dropped, season[1], season[2])

    assert refusal.code == "not_requestable"
    assert "requested it before" in refusal.reason
    assert host.library_state() == before
    assert host.request(token, dropped, season[1]) == (first,)


_COMPLETE = {
    "film": (a_film(), ("Film 78",)),
    "book": (a_book(), ("The Book",)),
    "season": (a_show({1: (OLD, OLD), 2: (OLD,)}), ("S01E01", "S01E02")),
}


def _season_of(host: Host, result: MetadataResult, number: int = 1) -> list[str]:
    return [host.seasons(result)[number]] if result.kind is MetadataKind.SERIES else []


@pytest.mark.parametrize("room", [True, False], ids=["room", "at the limit"])
@pytest.mark.parametrize("name", _COMPLETE)
def test_what_is_complete_is_refused_and_costs_nothing(
    host: Host, caplog: pytest.LogCaptureFixture, name: str, room: bool
) -> None:
    result, files = _COMPLETE[name]
    target = host.add(result, monitored=False)
    for label in files:
        host.has_file(target, label)
    limit = None if room else 1
    user, token = host.person(movie=limit, series=limit, audiobook=limit)
    if not room:
        spent = replace(_earlier(user, timedelta(), 1), kind=result.kind.value)
        host.store.record([spent])
    before = host.library_state()
    caplog.set_level(logging.INFO, "solarr.title_requests")

    refusal = host.refused(token, result, *_season_of(host, result))

    assert (refusal.code, refusal.left) == ("already_available", None)
    assert host.library_state() == before
    assert host.searches == [] and len(host.store.of_user(user)) == (0 if room else 1)
    assert any(target.key in line for line in caplog.messages)


def test_one_complete_season_refuses_the_whole_request(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    target = host.add(show)
    host.has_file(target, "S01E01")
    host.has_file(target, "S01E02")
    _, token = host.person()
    before = host.library_state()

    assert host.refused(token, show, season[2], season[1]).code == "already_available"
    assert host.library_state() == before and host.searches == []


def test_a_season_available_so_far_can_be_requested(host: Host) -> None:
    show = a_show({1: (OLD, FUTURE)})
    target = host.add(show, monitored=False)
    host.has_file(target, "S01E01")
    _, token = host.person(series=1)

    (row,) = host.request(token, show, host.seasons(show)[1])

    assert row.target == target and host.monitored(target) == {"S01E02"}
    assert host.searches == []


def test_repeating_an_own_request_that_became_available_still_answers_it(host: Host) -> None:
    show = a_show()
    season = host.seasons(show)
    _, token = host.person(series=1)
    (row,) = host.request(token, show, season[1])
    assert row.target is not None
    host.has_file(row.target, "S01E01")
    host.has_file(row.target, "S01E02")

    assert host.request(token, show, season[1]) == (row,)
    # Asked by another id, so that only the held title tells it is the same one.
    elsewhere = replace(show, identifiers=(MetadataIdentifier("imdb", "tt9"), *show.identifiers))
    assert host.request(token, elsewhere, season[1]) == (row,)


def _anime_defaults(host: Host, *, folder: str | None, profile: str | None) -> None:
    for path, body in (
        ("/api/v1/root-folders", {"path": "/anime"}),
        (
            "/api/v1/quality-profiles",
            {"key": "anime", "name": "Anime", "groups": [["webdl-1080p"]]},
        ),
    ):
        assert host.client.post(path, headers=HEADERS, json=body).status_code in (200, 201)
    host.runtime.title_requests.defaults.set(
        "series", variant="anime", root_folder_key=folder, profile_key=profile
    )


def _an_anime() -> MetadataResult:
    return replace(a_show(), genres=("Anime",))


def _placed(host: Host, target: LibraryTarget) -> tuple[str, str]:
    details = host.runtime.details.get(target)
    assert details is not None and details.root_folder is not None
    return details.root_folder, host.runtime.profiles.effective(target).key


@pytest.mark.parametrize(
    ("folder", "profile", "placed"),
    [
        ("/anime", "anime", ("/anime", "anime")),
        ("/anime", None, ("/anime", "web")),
        (None, "anime", ("/library", "anime")),
        (None, None, ("/library", "web")),
    ],
)
def test_a_requested_anime_series_is_added_with_the_anime_pair(
    host: Host,
    caplog: pytest.LogCaptureFixture,
    folder: str | None,
    profile: str | None,
    placed: tuple[str, str],
) -> None:
    caplog.set_level(logging.INFO, "solarr.requests.service")
    _anime_defaults(host, folder=folder, profile=profile)
    _, token = host.person()
    show = _an_anime()

    (row,) = host.request(token, show, host.seasons(show)[1])

    assert row.target is not None
    assert _placed(host, row.target) == placed
    assert any(
        "sam requested series" in line and f"added to {placed[0]}" in line
        for line in caplog.messages
    )


def test_a_deleted_anime_folder_falls_back_to_the_types(host: Host) -> None:
    _anime_defaults(host, folder="/anime", profile="anime")
    host.runtime.root_folders.remove("/anime")
    _, token = host.person()
    show = _an_anime()

    (row,) = host.request(token, show, host.seasons(show)[1])

    assert row.target is not None
    assert _placed(host, row.target) == ("/library", "anime")


def test_an_ordinary_series_takes_the_types_pair(host: Host) -> None:
    _anime_defaults(host, folder="/anime", profile="anime")
    _, token = host.person()
    show = a_show()

    (row,) = host.request(token, show, host.seasons(show)[1])

    assert row.target is not None
    assert _placed(host, row.target) == ("/library", "web")


def test_a_held_anime_series_stays_where_it_is(
    host: Host, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, "solarr.requests.service")
    show = _an_anime()
    target = host.add(show)
    _anime_defaults(host, folder="/anime", profile="anime")
    _, token = host.person()

    (row,) = host.request(token, show, host.seasons(show)[2])

    assert row.target == target
    assert _placed(host, target) == ("/library", "web")
    assert not any("added to" in line for line in caplog.messages)


def test_the_anime_pair_alone_sets_nothing_up(host: Host) -> None:
    _anime_defaults(host, folder="/anime", profile="anime")
    host.runtime.title_requests.defaults.set("series", root_folder_key=None, profile_key=None)
    _, token = host.person()
    show = _an_anime()

    assert host.refused(token, show, host.seasons(show)[1]).code == "not_set_up"
    assert host.held_titles() == []


def test_every_variant_a_module_answers_is_declared(host: Host) -> None:
    samples = [
        replace(a_show(), genres=genres, original_language=language)
        for genres in ((), ("Anime",), ("Animation",), ("Drama",))
        for language in ("", "en", "ja")
    ]

    for descriptor in host.runtime.media_types.descriptors:
        assert descriptor.requestable is not None
        answers = {descriptor.requestable.request_variant(sample) for sample in samples}
        assert answers - {None} == set(descriptor.request_variants), descriptor.owner


def test_tv_request_does_not_block_on_scene_numbering(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = Event()
    release = Event()

    def slow_xem(_tvdb_id: int | None) -> tuple[()]:
        started.set()
        release.wait(timeout=5.0)
        return ()

    scene_numbers = host.runtime.library_writes._scene_numbers
    assert scene_numbers is not None
    monkeypatch.setattr(scene_numbers, "fetch_mappings", slow_xem)
    _, token = host.person()
    show = a_show()
    season = host.seasons(show)

    try:
        (row,) = host.request(token, show, season[1])
        assert row.target is not None
        # Request returned before TheXEM finished; enrichment runs in the background.
        assert started.wait(timeout=2.0)
    finally:
        release.set()


def _operator(host: Host, username: str, role: str) -> tuple[int, str]:
    account = host.runtime.accounts.create(username, PASSWORD, role)
    return account.id, host.runtime.accounts.open_session(account.id)


@pytest.mark.parametrize("role", ["admin", "editor"])
def test_operator_overrides_apply_to_new_movie_and_series_and_record_rows(
    host: Host, role: str
) -> None:
    alt_folder = host.client.post("/api/v1/root-folders", headers=HEADERS, json={"path": "/alt"})
    assert alt_folder.status_code in (200, 201), alt_folder.text
    alt_profile = host.client.post(
        "/api/v1/quality-profiles",
        headers=HEADERS,
        json={"key": "hd", "name": "HD", "groups": [["webdl-1080p"]]},
    )
    assert alt_profile.status_code in (200, 201), alt_profile.text
    user_id, token = _operator(host, f"op-{role}", role)
    film = a_film(701)
    show = a_show()
    season = host.seasons(show)

    (movie_row,) = host.runtime.title_requests.request(
        token,
        "movie",
        known(film),
        overrides=RequestOverrides(
            root_folder="/alt",
            profile="hd",
            minimum_availability="in_cinemas",
        ),
    )
    (series_row,) = host.runtime.title_requests.request(
        token,
        "series",
        known(show),
        [season[1]],
        overrides=RequestOverrides(
            root_folder="/alt",
            profile="hd",
            numbering="anime",
        ),
    )

    assert movie_row.target is not None and series_row.target is not None
    assert _placed(host, movie_row.target) == ("/alt", "hd")
    assert host.runtime.library.movie_record(movie_row.target).minimum_availability == (
        MinimumAvailability.IN_CINEMAS
    )
    assert _placed(host, series_row.target) == ("/alt", "hd")
    presence = host.runtime.reads.presence(series_row.target)
    assert presence.numbering is not None and presence.numbering.current == "anime"
    assert {row.id for row in host.store.of_user(user_id)} == {movie_row.id, series_row.id}


@pytest.mark.parametrize(
    "overrides",
    [
        RequestOverrides(root_folder="/alt"),
        RequestOverrides(profile="web"),
        RequestOverrides(minimum_availability="in_cinemas"),
        RequestOverrides(numbering="anime"),
    ],
)
def test_requester_sending_any_override_is_refused_before_discovery_or_library(
    host: Host, monkeypatch: pytest.MonkeyPatch, overrides: RequestOverrides
) -> None:
    _, token = host.person()
    film = a_film(702)
    SOURCE.lookups.clear()
    _forbid_the_library(monkeypatch, host)

    with pytest.raises(PermissionError):
        host.runtime.title_requests.request(token, "movie", known(film), overrides=overrides)

    assert SOURCE.lookups == []


@pytest.mark.parametrize(
    ("kind", "overrides"),
    [
        ("movie", RequestOverrides(root_folder="/missing")),
        ("movie", RequestOverrides(profile="missing")),
        ("movie", RequestOverrides(minimum_availability="bogus")),
        ("movie", RequestOverrides(numbering="anime")),
        ("series", RequestOverrides(minimum_availability="released")),
        ("series", RequestOverrides(numbering="bogus")),
    ],
)
def test_invalid_operator_override_raises_value_error_before_provider_lookup(
    host: Host, kind: str, overrides: RequestOverrides
) -> None:
    _, token = _operator(host, "ed-bad", "editor")
    result = a_film(703) if kind == "movie" else a_show()
    identifier = known(result)
    SOURCE.lookups.clear()

    with pytest.raises(ValueError):
        host.runtime.title_requests.request(token, kind, identifier, overrides=overrides)

    assert SOURCE.lookups == []


def test_wrong_domain_profile_override_raises_value_error_before_provider_lookup(
    host: Host,
) -> None:
    _, token = _operator(host, "ed-domain", "editor")
    audio_profile = host.profile(MetadataKind.AUDIOBOOK)
    identifier = known(a_film(704))
    SOURCE.lookups.clear()

    with pytest.raises(ValueError):
        host.runtime.title_requests.request(
            token, "movie", identifier, overrides=RequestOverrides(profile=audio_profile)
        )

    assert SOURCE.lookups == []


def test_held_title_without_defaults_allows_operators_but_not_requesters_or_unheld_titles(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    film = a_film(705)
    target = host.add(film, monitored=False)
    unheld = a_film(706)
    host.runtime.title_requests.defaults.set("movie", root_folder_key=None, profile_key=None)
    _, admin_token = _operator(host, "boss-nd", "admin")
    _, editor_token = _operator(host, "ed-nd", "editor")
    _, requester_token = host.person("req-nd")

    # Unheld title still requires saved defaults even when overrides are provided.
    for token in (admin_token, editor_token):
        with pytest.raises(RequestRefused) as refusal:
            host.runtime.title_requests.request(
                token,
                "movie",
                known(unheld),
                overrides=RequestOverrides(root_folder="/library", profile="web"),
            )
        assert refusal.value.code == "not_set_up"

    # Held title succeeds for Editor/Admin without defaults.
    (ed_row,) = host.runtime.title_requests.request(editor_token, "movie", known(film))
    (ad_row,) = host.runtime.title_requests.request(admin_token, "movie", known(film))
    assert ed_row.target == target and ad_row.target == target

    # Requester still checks defaults BEFORE find_held().
    def forbid_find(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise AssertionError("find_held must not run for requester without defaults")

    monkeypatch.setattr(HeldTitleFinder, "find", forbid_find)
    with pytest.raises(RequestRefused) as req_refusal:
        host.runtime.title_requests.request(requester_token, "movie", known(film))
    assert req_refusal.value.code == "not_set_up"


def test_mid_resolution_target_removal_without_defaults_refuses_operator(host: Host) -> None:
    film = a_film(707)
    target = host.add(film, monitored=False)
    host.runtime.title_requests.defaults.set("movie", root_folder_key=None, profile_key=None)
    _, editor_token = _operator(host, "ed-race-rm", "editor")
    release = Event()
    SOURCE.waiting.clear()
    SOURCE.release = release
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                host.runtime.title_requests.request, editor_token, "movie", known(film)
            )
            assert SOURCE.waiting.wait(timeout=5)
            host.runtime.removals.remove_owned(target)
            release.set()
            with pytest.raises(RequestRefused) as refusal:
                future.result(timeout=5)
        assert refusal.value.code == "not_set_up"
    finally:
        SOURCE.release = None
        release.set()


def test_mid_resolution_role_change_to_requester_refuses_override(host: Host) -> None:
    film = a_film(708)
    user_id, editor_token = _operator(host, "ed-race-role", "editor")
    release = Event()
    SOURCE.waiting.clear()
    SOURCE.release = release
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                host.runtime.title_requests.request,
                editor_token,
                "movie",
                known(film),
                overrides=RequestOverrides(root_folder="/library"),
            )
            assert SOURCE.waiting.wait(timeout=5)
            host.runtime.accounts.update(user_id, role="requester")
            release.set()
            with pytest.raises(RequestRefused) as refusal:
                future.result(timeout=5)
        assert refusal.value.code == "kind_not_allowed"
        assert host.held_titles() == []
    finally:
        SOURCE.release = None
        release.set()
