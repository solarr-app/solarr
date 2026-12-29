"""Requesting a title through the composed host (issue #106).

The host is the real one with its stores; only the metadata source, the indexer
and the download client are stubs.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Barrier, BrokenBarrierError, Event
from time import monotonic, sleep
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from solarr.accounts import RequestAllowance
from solarr.api import create_app
from solarr.artwork import Fetch, urlopen_artwork
from solarr.events import TargetAdded, TargetMonitoringChanged
from solarr.files import ItemFile, ItemFilePart
from solarr.media import (
    AudiobookEdition,
    LibraryTarget,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
)
from solarr.media.presentation import presented_items
from solarr.plugin_channel import InProcessPluginChannel
from solarr.plugins import (
    ActivationError,
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_metadata_providers,
)
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.routes.kernel import Runtime
from solarr.search_operations import SearchBusyError
from solarr.storage import AcquisitionStore, create_library_engine
from solarr.storage.requests import NewRequest, RequestStore, TitleRequest
from solarr.title_requests import Remaining, RequestRefused
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    EpisodeMetadata,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
)

from .conftest import enable_audiobooks, entry_point

HEADERS = {"X-Api-Key": "api-secret"}
PASSWORD = "correct horse battery"
OLD = date(2001, 1, 1)
FUTURE = date(2999, 1, 1)


@dataclass
class _Source:
    """What the stub provider answers, and how it misbehaves."""

    titles: dict[MetadataIdentifier, MetadataResult] = field(
        default_factory=dict[MetadataIdentifier, MetadataResult]
    )
    failure: Exception | None = None
    lookups: list[MetadataIdentifier] = field(default_factory=list[MetadataIdentifier])
    #: Set while a lookup waits for ``release``.
    waiting: Event = field(default_factory=Event)
    release: Event | None = None
    #: What a search for a word of their title answers, in the source's order.
    candidates: list[MetadataCandidate] = field(default_factory=list[MetadataCandidate])
    searches: list[str] = field(default_factory=list[str])


SOURCE = _Source()


class _Provider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "stub provider")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        SOURCE.searches.append(request.term)
        if SOURCE.failure is not None:
            raise SOURCE.failure
        return tuple(
            candidate
            for candidate in SOURCE.candidates
            if candidate.kind is request.kind
            and request.term.casefold() in candidate.title.casefold()
        )[: request.limit]

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        SOURCE.lookups.append(request.identifier)
        if SOURCE.release is not None:
            SOURCE.waiting.set()
            assert SOURCE.release.wait(30)
        if SOURCE.failure is not None:
            raise SOURCE.failure
        found = SOURCE.titles.get(request.identifier)
        return found if found is not None and found.kind is request.kind else None


definition = MetadataProviderDefinition(
    PluginManifest(
        "test.request-metadata",
        1,
        "1.0.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "movie",
                "series",
                "audiobook",
                "tmdb",
                "imdb",
                "tvdb",
                "audible",
            }
        ),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _Provider,
)


def _known(result: MetadataResult) -> MetadataIdentifier:
    SOURCE.titles[result.identifiers[0]] = result
    return result.identifiers[0]


def _film(number: int = 78, **changes: Any) -> MetadataResult:
    return replace(
        MetadataResult(
            MetadataKind.MOVIE,
            f"Film {number}",
            (MetadataIdentifier("tmdb", str(number)),),
            year=2001,
            digital_release=OLD,
        ),
        **changes,
    )


def _show(seasons: Mapping[int, tuple[date, ...]] | None = None) -> MetadataResult:
    """A series; by default a special, two aired seasons and one to come."""

    catalog = seasons or {0: (OLD,), 1: (OLD, OLD), 2: (OLD, OLD), 3: (FUTURE,)}
    return MetadataResult(
        MetadataKind.SERIES,
        "The Show",
        (MetadataIdentifier("tvdb", "900"),),
        year=2001,
        episodes=tuple(
            EpisodeMetadata(
                MetadataIdentifier("tvdb", str(season * 100 + number)),
                season,
                number,
                f"Episode {number}",
                aired,
            )
            for season, dates in catalog.items()
            for number, aired in enumerate(dates, 1)
        ),
    )


def _book(asin: str = "us:B000000001", **changes: Any) -> MetadataResult:
    return replace(
        MetadataResult(
            MetadataKind.AUDIOBOOK,
            "The Book",
            (MetadataIdentifier("audible", asin),),
            year=2001,
            release_date=OLD,
        ),
        **changes,
    )


@dataclass
class _Host:
    client: TestClient
    runtime: Runtime
    engine: Engine
    searches: list[tuple[LibraryTarget, tuple[str, ...]]]
    base: Path
    #: The coordinator's own submit, which ``searches`` otherwise stands in for.
    submit: Callable[..., Any]

    @property
    def store(self) -> RequestStore:
        return RequestStore(self.engine)

    def person(self, name: str = "sam", **limits: int | None) -> tuple[int, str]:
        """A requester allowed movies, series and audiobooks without a limit
        unless one is named; its account id and a session token."""

        accounts = self.runtime.accounts
        account = accounts.create(
            name,
            PASSWORD,
            "requester",
            requests=[
                RequestAllowance(kind, True, limits.get(kind))
                for kind in ("movie", "series", "audiobook")
            ],
        )
        return account.id, accounts.open_session(account.id)

    def request(self, token: str, result: MetadataResult, *parts: str) -> tuple[TitleRequest, ...]:
        return self.runtime.title_requests.request(token, result.kind.value, _known(result), parts)

    def refused(self, token: str, result: MetadataResult, *parts: str) -> RequestRefused:
        with pytest.raises(RequestRefused) as refusal:
            self.request(token, result, *parts)
        return refusal.value

    def seasons(self, result: MetadataResult) -> dict[int, str]:
        module = self.runtime.media_types.module_for("tv", "")
        assert module is not None
        groups = cast(Any, module).request_parts(result)
        return {group.number: group.key for group in groups}

    def items(self, target: LibraryTarget) -> dict[str, str]:
        """The title's item keys by their labels."""

        module = self.runtime.media_types.module_for(target.owner, target.key)
        return {entry.label: entry.item.key for entry in presented_items(module, target)}

    def monitored(self, target: LibraryTarget) -> set[str]:
        flags = self.runtime.details.monitored_items(target)
        return {label for label, key in self.items(target).items() if flags.get(key) is not False}

    def watched(self, target: LibraryTarget) -> bool:
        details = self.runtime.details.get(target)
        return details is None or details.monitored

    def searched(self) -> list[tuple[str, list[str]]]:
        """Each submitted search, its items named by their labels."""

        answer: list[tuple[str, list[str]]] = []
        for target, keys in self.searches:
            labels = {key: label for label, key in self.items(target).items()}
            answer.append((target.owner, sorted(labels[key] for key in keys)))
        return answer

    def add(
        self, result: MetadataResult, *, monitored: bool = True, **changes: Any
    ) -> LibraryTarget:
        """The title as the admin adds it."""

        identifier = _known(result)
        return self.runtime.discovery.add(
            result.kind.value,
            identifier,
            root_folder_key="/library",
            profile_key=self.profile(result.kind),
            monitored=monitored,
            **changes,
        ).target

    def profile(self, kind: MetadataKind) -> str:
        if kind is not MetadataKind.AUDIOBOOK:
            return "web"
        return next(
            profile.key for profile in self.runtime.profiles.list() if profile.domain == "audiobook"
        )

    def has_file(
        self,
        target: LibraryTarget,
        label: str,
        *,
        quality: str = "webdl-1080p",
        incomplete: bool = False,
    ) -> None:
        key = self.items(target)[label]
        path = f"/library/{target.key}/{key}.mkv"
        parts = (
            (
                ItemFilePart(path, "primary", 1),
                ItemFilePart(f"{path}.2", "primary", 1, 1, True, datetime.now(UTC)),
            )
            if incomplete
            else ()
        )
        self.runtime.item_files.record(
            ItemFile(None, target, key, path, quality, size=2 if parts else 1, parts=parts)
        )

    def held_titles(self) -> list[LibraryTarget]:
        return sorted(self.runtime.details.all_details(), key=lambda target: target.key)

    def library_state(self) -> object:
        return (
            self.runtime.details.all_details(),
            self.runtime.details.all_monitored_items(),
            self.store.everyone(),
        )


@contextmanager
def _started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, artwork_fetch: Fetch = urlopen_artwork
) -> Generator[_Host]:
    enable_audiobooks(tmp_path / "library.db")
    plugins = HostPlugins(
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "request-metadata",
                    f"{__name__}:definition",
                    "solarr.metadata_providers",
                ),
            )
        ),
        indexers=discover_indexers(
            (
                entry_point(
                    "pipeline-indexer",
                    "tests.fake_pipeline_plugins:indexer_definition",
                    "solarr.indexers",
                ),
            )
        ),
        download_clients=discover_download_clients(
            (
                entry_point(
                    "pipeline-client",
                    "tests.fake_pipeline_plugins:download_client_definition",
                    "solarr.download_clients",
                ),
            )
        ),
        channel=InProcessPluginChannel(),
    )
    engine = create_library_engine(tmp_path / "library.db")
    try:
        app = create_app(
            tmp_path / "library.db", "api-secret", plugins=plugins, artwork_fetch=artwork_fetch
        )
        with TestClient(app) as client:
            runtime = cast(Runtime, cast(Any, client.app).state.runtime)

            def post(path: str, body: object) -> None:
                answer = client.post(path, headers=HEADERS, json=body)
                assert answer.status_code in (200, 201), answer.text

            post(
                "/api/v1/quality-profiles",
                {"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
            )
            post("/api/v1/root-folders", {"path": "/library"})
            post(
                "/api/v1/metadata-providers",
                {
                    "key": "stub",
                    "name": "Stub",
                    "plugin_id": "test.request-metadata",
                    "configuration": {},
                },
            )
            runtime.accounts.create("admin", PASSWORD, "admin")
            searches: list[tuple[LibraryTarget, tuple[str, ...]]] = []
            original = runtime.search_operations.submit

            def submit(target: LibraryTarget, keys: tuple[str, ...]) -> None:
                searches.append((target, keys))

            monkeypatch.setattr(runtime.search_operations, "submit", submit)
            host = _Host(client, runtime, engine, searches, tmp_path, original)
            for kind in (MetadataKind.MOVIE, MetadataKind.SERIES, MetadataKind.AUDIOBOOK):
                runtime.title_requests.defaults.set(
                    kind.value, root_folder_key="/library", profile_key=host.profile(kind)
                )
            yield host
    finally:
        engine.dispose()


@pytest.fixture
def host(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> Generator[_Host]:
    global SOURCE
    SOURCE = _Source()
    with _started(tmp_path, monkeypatch) as started:
        yield started


def test_a_new_movie_series_or_book_is_added_monitored_and_searched(
    host: _Host, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, "solarr.title_requests")
    user, token = host.person()
    show = _show()
    season = host.seasons(show)

    (movie,) = host.request(token, _film())
    first, second = host.request(token, show, season[1], season[2], season[1])
    (book,) = host.request(token, _book())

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


def test_a_title_that_was_removed_can_be_requested_again(host: _Host) -> None:
    user, token = host.person()
    (first,) = host.request(token, _film())
    assert first.target is not None
    host.runtime.removals.remove_owned(first.target)

    (again,) = host.request(token, _film())

    assert again.id != first.id
    assert len(host.store.of_user(user)) == 2


@pytest.mark.parametrize("present", [("S01E01", "S01E02"), ("S01E01",)])
def test_a_held_title_gets_only_its_missing_items(host: _Host, present: tuple[str, ...]) -> None:
    show = _show()
    target = host.add(show)
    host.runtime.details.set_monitoring(
        target, items={key: False for key in host.items(target).values()}
    )
    for label in present:
        host.has_file(target, label)
    tag = host.runtime.tags.add("kept")
    host.runtime.tags.replace(target, (tag.id,))
    before = host.runtime.details.get(target)
    _, token = host.person()

    (row,) = host.request(token, show, host.seasons(show)[1])

    missing = {"S01E01", "S01E02"} - set(present)
    assert row.target == target
    assert host.monitored(target) == missing
    assert host.runtime.details.get(target) == before
    assert host.runtime.tags.tag_ids(target) == (tag.id,)
    assert host.searched() == ([("tv", sorted(missing))] if missing else [])


def test_an_unmonitored_title_monitors_only_what_was_asked(host: _Host) -> None:
    show = _show()
    target = host.add(show, monitored=False)
    season = host.seasons(show)
    _, token = host.person()
    host.has_file(target, "S01E01")
    host.has_file(target, "S01E02")

    host.request(token, show, season[1])
    assert not host.watched(target)

    _, other = host.person("kim")
    host.has_file(target, "S02E01")
    host.request(other, show, season[2])

    assert host.watched(target)
    assert host.monitored(target) == {"S02E02"}
    details = host.runtime.details.get(target)
    assert details is not None and not details.monitor_new_items
    assert host.searched() == [("tv", ["S02E02"])]


def test_an_incomplete_book_is_monitored_but_not_searched(host: _Host) -> None:
    target = host.add(_book(), monitored=False)
    host.has_file(target, "The Book", incomplete=True)
    _, token = host.person()

    host.request(token, _book())

    assert host.watched(target) and host.monitored(target) == {"The Book"}
    assert host.searched() == []


def test_an_unreleased_film_is_not_searched(host: _Host) -> None:
    _, token = host.person()

    (row,) = host.request(token, _film(1, digital_release=FUTURE))
    assert row.target is not None and host.watched(row.target)
    assert host.searched() == []

    (row,) = host.request(token, _show(), host.seasons(_show())[3])
    assert row.target is not None and host.monitored(row.target) == {"S03E01"}
    assert host.searched() == []


def test_a_held_film_waits_for_its_own_minimum_availability(host: _Host) -> None:
    in_cinemas = {
        "digital_release": None,
        "theatrical_release": datetime.now(UTC).date() - timedelta(days=10),
    }
    waiting = host.add(_film(1, **in_cinemas))
    early = host.add(_film(2, **in_cinemas), availability="in_cinemas")
    _, token = host.person()

    host.request(token, _film(1, **in_cinemas))
    host.request(token, _film(2, **in_cinemas))

    assert waiting != early
    assert [target for target, _ in host.searches] == [early]


def test_repeating_costs_and_changes_nothing(host: _Host) -> None:
    show = _show()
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


def test_the_limit_at_its_edge(host: _Host) -> None:
    show = _show()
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
    refusal = host.refused(token, _show(), season[3])
    assert (refusal.code, refusal.left) == ("limit_reached", 0)
    assert host.runtime.title_requests.remaining(user) == (
        Remaining("movie", True, None, None),
        Remaining("series", True, 3, 0),
        Remaining("audiobook", True, None, None),
    )


def test_what_is_left_is_never_negative_and_leaves_out_what_is_not_allowed(host: _Host) -> None:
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
    assert host.runtime.title_requests.remaining(admin.id) == ()


def test_simultaneous_requests_cannot_pass_the_limit(
    host: _Host, monkeypatch: pytest.MonkeyPatch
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
    films = [_film(1), _film(2)]
    for film in films:
        _known(film)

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
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    show = _show()
    season = host.seasons(show)[1]
    (sam, first), (kim, second) = host.person(series=1), host.person("kim", series=1)
    _known(show)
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


def _grabbed(host: _Host, target: LibraryTarget, label: str) -> None:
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


def test_items_in_flight_are_not_searched_again(host: _Host) -> None:
    show = _show()
    season = host.seasons(show)
    target = host.add(show)
    _grabbed(host, target, "S01E01")
    _grabbed(host, target, "S02E01")
    _grabbed(host, target, "S02E02")
    _, token = host.person()

    host.request(token, show, season[1], season[2])

    assert host.searched() == [("tv", ["S01E02"])]


@pytest.mark.parametrize("change", ["role", "allowance", "switched off", "defaults"])
def test_permission_is_checked_again_inside_the_write(host: _Host, change: str) -> None:
    user, token = host.person()
    film = _film() if change != "switched off" else _book()
    identifier = _known(film)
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


def test_a_media_type_out_of_reach_never_asks_the_source(host: _Host) -> None:
    accounts = host.runtime.accounts
    account = accounts.create(
        "sam", PASSWORD, "requester", requests=[RequestAllowance("movie", False, None)]
    )
    token = accounts.open_session(account.id)

    assert host.refused(token, _film()).code == "kind_not_allowed"
    host.runtime.media_kinds.set_enabled("audiobook", False)
    _, other = host.person("kim")
    assert host.refused(other, _book()).code == "kind_not_allowed"
    admin = accounts.find("admin")
    assert admin is not None
    assert host.refused(accounts.open_session(admin.id), _film()).code == "kind_not_allowed"
    assert host.refused("no such session", _film()).code == "kind_not_allowed"
    assert SOURCE.lookups == []

    # Someone with a request of a type they may no longer use still gets it back.
    accounts.update(account.id, requests=[RequestAllowance("movie", True, None)])
    (row,) = host.request(token, _film())
    accounts.update(account.id, requests=[RequestAllowance("movie", False, None)])
    assert host.request(token, _film()) == (row,)
    assert host.refused(token, _film(2)).code == "kind_not_allowed"


@dataclass(frozen=True)
class _Case:
    result: MetadataResult
    parts: tuple[str, ...]
    reason: str


def _refusal_case(name: str, host: _Host, monkeypatch: pytest.MonkeyPatch) -> _Case:
    show = _show()
    season = host.seasons(show)
    match name:
        case "two titles":
            host.add(_film(1))
            host.add(_film(2))
            ids = tuple(MetadataIdentifier("tmdb", str(n)) for n in (3, 1, 2))
            return _Case(_film(1, identifiers=ids), (), "several held titles")
        case "namesake":
            host.add(_film(1, identifiers=(MetadataIdentifier("imdb", "tt1"),)))
            return _Case(_film(1), (), "may be a title already held")
        case "other region":
            host.add(_book("uk:B000000001"))
            return _Case(_book(), (), "may be a recording already held")
        case "folder":
            held = host.add(_film(1))
            details = host.runtime.details.get(held)
            assert details is not None
            folder = host.runtime.naming.metadata_folder("movie", _film(2))
            host.runtime.details.record(replace(details, path=f"/library/{folder}"))
            return _Case(_film(2), (), "belongs to another title")
        case "module":
            # Added by another id: the source repeats a recent answer to one question.
            ids = (MetadataIdentifier("imdb", "tt9"), *show.identifiers)
            host.add(replace(_show({1: (OLD,)}), identifiers=ids))
            return _Case(show, (season[2],), "episode catalog has no")
        case "being removed":
            held = host.add(_film())
            monkeypatch.setattr(host.runtime.removals, "removing", lambda: (held,))
            return _Case(_film(), (), "being removed")
        case "queued for removal":
            held = host.add(_film())
            monkeypatch.setattr(host.runtime.library_removals, "waiting", lambda: {held})
            return _Case(_film(), (), "being removed")
        case "source fails":
            SOURCE.failure = RuntimeError("boom")
            return _Case(_film(), (), "boom")
        case "source has nothing":
            SOURCE.titles.clear()
            return _Case(_film(404), (), "no movie was found")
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
            return _Case(_film(), (season[1],), "no part")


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
    host: _Host,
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
    caplog.set_level(logging.INFO, "solarr.title_requests")
    caplog.clear()

    with pytest.raises(RequestRefused) as refusal:
        host.runtime.title_requests.request(token, case.result.kind.value, identifier, case.parts)

    assert (str(refusal.value), refusal.value.left) == ("not_requestable", None)
    assert host.library_state() == before
    assert host.searches == []
    (line,) = [r for r in caplog.records if r.name == "solarr.title_requests"]
    assert line.levelno == logging.INFO
    assert case.reason in line.getMessage()


def test_a_queued_removal_counts_until_it_has_run(host: _Host) -> None:
    held = host.add(_film())
    _, token = host.person()

    def run() -> None:
        # The runner waits for this write, so the removal stays queued.
        host.runtime.library_removals.start((held,))
        assert host.runtime.library_removals.waiting() == {held}
        assert host.refused(token, _film()).code == "not_requestable"

    host.runtime.writes.run(run)

    deadline = monotonic() + 30
    while host.runtime.library_removals.waiting():
        assert monotonic() < deadline
        sleep(0.01)


def test_a_failed_add_rolls_everything_back(host: _Host, monkeypatch: pytest.MonkeyPatch) -> None:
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
            host.request(token, _show(), host.seasons(_show())[1])

    assert host.library_state() == before
    assert host.held_titles() == []
    with pytest.raises(LookupError):
        host.runtime.library.tv_record(LibraryTarget("tv", "tvdb-900"))
    assert announced == [] and host.searches == []

    host.request(token, _show(), host.seasons(_show())[1])
    assert [type(event) for event in announced] == [TargetAdded, TargetMonitoringChanged]


def test_a_search_that_cannot_start_does_not_fail_the_request(
    host: _Host, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(target: LibraryTarget, keys: tuple[str, ...]) -> None:
        del target, keys
        raise RuntimeError("no worker")

    monkeypatch.setattr(host.runtime.search_operations, "submit", broken)
    user, token = host.person()

    (row,) = host.request(token, _film())

    assert host.store.of_user(user) == (row,)
    assert "could not be started" in caplog.text


def test_a_held_partial_season_may_take_a_pack(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    show = _show({1: (OLD, OLD, OLD)})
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


def _gone_from_reach(host: _Host, case: str, monkeypatch: pytest.MonkeyPatch) -> MetadataResult:
    """A title of each standing to the library: what a request would ask for."""

    match case:
        case "held":
            host.add(_film(1))
            return _film(1)
        case "unknown":
            return _film(1)
        case "ambiguous":
            host.add(_film(1))
            host.add(_film(2))
            return _film(
                1,
                identifiers=tuple(MetadataIdentifier("tmdb", str(number)) for number in (3, 1, 2)),
            )
        case _:
            held = host.add(_film(1))
            monkeypatch.setattr(host.runtime.removals, "removing", lambda: (held,))
            return _film(1)


@pytest.mark.parametrize("case", ["held", "unknown", "ambiguous", "being removed"])
@pytest.mark.parametrize("code", ["limit_reached", "kind_not_allowed"])
def test_nothing_about_a_title_is_learned_without_room_for_it(
    host: _Host, monkeypatch: pytest.MonkeyPatch, case: str, code: str
) -> None:
    result = _gone_from_reach(host, case, monkeypatch)
    user, token = host.person(movie=1)
    # A request made before, so the source is still asked when the type is taken away.
    host.request(token, _film(50))
    if code == "kind_not_allowed":
        host.runtime.accounts.update(user, requests=[RequestAllowance("movie", False, 1)])
    before = host.library_state()

    assert host.refused(token, result).code == code
    assert host.library_state() == before


def test_a_repeat_succeeds_after_the_series_was_renumbered(host: _Host) -> None:
    show = _show()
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
    host: _Host, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    show = _show()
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
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = OperationalError("select", {}, Exception("disk I/O error"))

    def resolve(kind: str, identifier: MetadataIdentifier, *, answers: object) -> object:
        del kind, identifier, answers
        raise failure

    monkeypatch.setattr(host.runtime.discovery, "resolve", resolve)
    _, token = host.person()

    with pytest.raises(OperationalError):
        host.request(token, _film())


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
    host: _Host,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
    unexpected: bool,
) -> None:
    def resolve(kind: str, identifier: MetadataIdentifier, *, answers: object) -> object:
        del kind, identifier, answers
        raise failure

    monkeypatch.setattr(host.runtime.discovery, "resolve", resolve)
    _, token = host.person()
    caplog.set_level(logging.INFO, "solarr.title_requests")

    assert host.refused(token, _film()).code == "not_requestable"

    lines = [r for r in caplog.records if r.name == "solarr.title_requests"]
    errors = [r for r in lines if r.levelno >= logging.ERROR]
    assert [r.levelno for r in lines if r not in errors] == [logging.INFO]
    assert len(errors) == unexpected
    assert [r.exc_info[1] for r in errors if isinstance(r.exc_info, tuple)] == [
        failure for _ in errors
    ]


def _second_edition(host: _Host, target: LibraryTarget) -> None:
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
@pytest.mark.parametrize("result", [_film(), _book()], ids=["movie", "book"])
def test_only_the_default_edition_is_monitored_and_searched(
    host: _Host, result: MetadataResult, watched: bool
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


def test_a_refresh_monitors_new_episodes_of_a_requested_season_only(host: _Host) -> None:
    show = _show({1: (OLD,), 2: (OLD,)})
    _, token = host.person()
    (row,) = host.request(token, show, host.seasons(show)[2])
    assert row.target is not None

    _known(_show({1: (OLD,), 2: (OLD, OLD), 3: (OLD,)}))
    host.runtime.catalog_refresh.refresh(row.target)

    assert set(host.items(row.target)) == {"S01E01", "S02E01", "S02E02", "S03E01"}
    assert host.monitored(row.target) == {"S02E01", "S02E02"}
