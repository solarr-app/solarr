"""What a requester reads of the sources, through the composed host (issue #106).

The host, its stores and its stubs are those of ``request_host``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Event

import anyio
import pytest
from anyio import to_thread
from sqlalchemy import Engine, event

from solarr.accounts.service import RequestAllowance
from solarr.acquisition.upgrades import ItemFileService
from solarr.library.artwork import Artwork
from solarr.library.media_types import MediaTypeRegistry
from solarr.library.service import LibraryDetailService
from solarr.media import AudiobookEdition, LibraryTarget, MediaItem
from solarr.media.movie import MovieModule
from solarr.requests.browsing import (
    POSTER_LOOKUPS,
    FoundTitle,
    RequestableTitle,
    RequestBrowser,
    SourceUnavailable,
)
from solarr.requests.status import Holding
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.requests import NewRequest, TitleRequest
from solarr_plugin_api import (
    MetadataCandidate,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataResult,
)

from .request_host import (
    HEADERS,
    IMAGE,
    POSTER,
    SOURCE,
    Host,
    a_book,
    a_film,
    a_show,
    browsing,
    known,
)

FILM = MetadataIdentifier("tmdb", "78")


@pytest.fixture
def host(tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch) -> Generator[Host]:
    with browsing(tmp_path, monkeypatch) as started:
        yield started


def _browser(host: Host) -> RequestBrowser:
    return host.runtime.request_browser


def _title(host: Host, user: int, result: MetadataResult) -> RequestableTitle:
    return _browser(host).title(user, result.kind.value, result.identifiers[0])


def _poster(host: Host, user: int, kind: str, identifier: MetadataIdentifier) -> Artwork:
    return anyio.run(_browser(host).poster, user, kind, identifier)


def _candidate(
    namespace: str, value: str, title: str = "Film 78", year: int | None = 2001
) -> MetadataCandidate:
    return MetadataCandidate(
        MetadataKind.MOVIE, MetadataIdentifier(namespace, value), title, year=year
    )


def _row(host: Host, user: int, result: MetadataResult) -> TitleRequest:
    """A recorded request, its title long removed, without asking any source."""

    (row,) = host.store.record(
        [
            NewRequest(
                user,
                None,
                result.kind.value,
                result.identifiers,
                result.title,
                result.year,
                None,
                None,
                datetime.now(UTC),
            )
        ]
    )
    return row


@contextmanager
def _tables_read() -> Generator[set[str]]:
    tables: set[str] = set()

    def note(*args: object) -> None:
        tables.update(re.findall(r"\b(?:FROM|JOIN|INTO|UPDATE)\s+(\w+)", str(args[2])))

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield tables
    finally:
        event.remove(Engine, "before_cursor_execute", note)


def _answers_about_the_film(host: Host, user: int) -> tuple[str, bool]:
    """Everything answered about the film without its marks, and whether it had any."""

    browser = _browser(host)
    found = browser.search(user, "movie", "film")
    title = browser.title(user, "movie", FILM)
    marked = title.holding is not None and any(one.holding is not None for one in found)
    answered = (
        [replace(one, holding=None) for one in found],
        replace(title, holding=None, part_holdings={}),
        _poster(host, user, "movie", FILM),
    )
    return repr(answered), marked


def test_only_the_marks_depend_on_the_library(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[str] = []
    for held in (False, True):
        with browsing(tmp_path / str(held), monkeypatch) as host:
            film = a_film(images=(POSTER,))
            if held:
                # Stored under another name and more ids than the source gives now.
                target = host.add(
                    a_film(
                        title="Stored Name",
                        identifiers=(FILM, MetadataIdentifier("imdb", "tt78")),
                        images=(POSTER,),
                    )
                )
                served = host.client.get(
                    f"/api/v1/library/{target.owner}/{target.key}/poster", headers=HEADERS
                )
                assert served.content == IMAGE
                host.has_file(target, "Stored Name")
            known(film)
            SOURCE.candidates = [_candidate("tmdb", "78"), _candidate("other", "1", "Film 1")]
            user, _ = host.person()

            def unread(url: str) -> object:
                raise AssertionError(f"the library's artwork was read: {url}")

            for name in ("serve", "get"):
                monkeypatch.setattr(host.runtime.artwork, name, unread)
            answered, marked = _answers_about_the_film(host, user)
            answers.append(answered)
            assert marked is held

    assert answers[0] == answers[1]


def _marks(found: tuple[FoundTitle, ...]) -> dict[str, Holding | None]:
    return {one.candidate.identifier.value: one.holding for one in found}


def test_search_marks_what_is_available(host: Host) -> None:
    complete = host.add(a_film(1))
    host.has_file(complete, "Film 1")
    host.add(a_film(2))
    show = a_show()
    series = host.add(show)
    host.has_file(series, "S01E01")
    SOURCE.candidates = [_candidate("tmdb", str(n), f"Film {n}") for n in (1, 2, 3)]
    SOURCE.candidates.append(
        MetadataCandidate(
            MetadataKind.SERIES, MetadataIdentifier("tvdb", "900"), "The Show", year=2001
        )
    )
    user, _ = host.person()

    assert _marks(_browser(host).search(user, "movie", "film")) == {
        "1": Holding("available", False, 1, 1),
        "2": None,
        "3": None,
    }
    assert _marks(_browser(host).search(user, "series", "show")) == {
        "900": Holding("partly_available", False, 1, 5)
    }


def test_two_sources_naming_one_title_show_the_held_one(host: Host) -> None:
    target = host.add(a_film(identifiers=(MetadataIdentifier("imdb", "tt78"),)))
    host.has_file(target, "Film 78")
    SOURCE.candidates = [
        _candidate("tmdb", "78"),
        _candidate("imdb", "tt78"),
        _candidate("tmdb", "79"),
        _candidate("imdb", "tt80", year=None),
    ]
    user, _ = host.person()

    found = _browser(host).search(user, "movie", " film ")

    assert _marks(found) == {"tt78": Holding("available", False, 1, 1), "tt80": None}


def test_a_result_naming_another_edition_is_not_marked(host: Host) -> None:
    book = a_book()
    target = host.add(book)
    host.has_file(target, "The Book")
    library = host.runtime.library
    record = library.audiobook_record(target)
    other = AudiobookEdition(
        MediaItem(target, "second"), ("Abridged",), audible_asin="B000000002", audible_region="us"
    )
    library.replace_audiobook(replace(record, editions=(*record.editions, other)))
    user, _ = host.person()

    for asin, holding in (
        ("us:B000000002", None),
        ("us:B000000001", Holding("available", False, 1, 1)),
    ):
        SOURCE.candidates = [
            MetadataCandidate(
                MetadataKind.AUDIOBOOK,
                MetadataIdentifier("audible", asin),
                f"The Book {asin}",
                year=2001,
            )
        ]
        known(a_book(asin))

        assert _marks(_browser(host).search(user, "audiobook", asin)) == {asin: holding}
        assert _title(host, user, a_book(asin)).holding == holding


def test_a_title_marks_each_season(host: Host) -> None:
    show = a_show()
    target = host.add(show)
    for label in ("S01E01", "S01E02", "S02E01"):
        host.has_file(target, label)
    season = host.seasons(show)
    user, _ = host.person()

    title = _title(host, user, show)

    assert title.holding == Holding("partly_available", False, 3, 5)
    assert title.part_holdings == {
        season[1]: Holding("available", False, 2, 2),
        season[2]: Holding("partly_available", False, 1, 2),
    }


@pytest.mark.parametrize("case", ["ambiguous", "being removed", "queued for removal"])
def test_an_ambiguous_title_is_not_marked(
    host: Host, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    asked = a_film(1)
    held = [host.add(a_film(1))]
    host.has_file(held[0], "Film 1")
    match case:
        case "ambiguous":
            held.append(host.add(a_film(2)))
            host.has_file(held[1], "Film 2")
            ids = tuple(MetadataIdentifier("tmdb", str(n)) for n in (3, 1, 2))
            asked = a_film(1, identifiers=ids)
        case "being removed":
            monkeypatch.setattr(host.runtime.removals, "removing", lambda: tuple(held))
        case _:
            monkeypatch.setattr(host.runtime.library_removals, "waiting", lambda: set(held))
    known(asked)
    user, _ = host.person()

    title = _title(host, user, asked)

    assert (title.holding, dict(title.part_holdings)) == (None, {})
    if case != "ambiguous":
        SOURCE.candidates = [_candidate("tmdb", "1", "Film 1")]
        assert _marks(_browser(host).search(user, "movie", "film")) == {"1": None}


def _held_films(host: Host, *names: str) -> list[LibraryTarget]:
    """Complete films, listed by a search for a word of their names."""

    targets: list[LibraryTarget] = []
    for number, name in enumerate(names, 1):
        targets.append(host.add(a_film(number, title=name)))
        host.has_file(targets[-1], name)
    SOURCE.candidates = [_candidate("tmdb", str(n), name) for n, name in enumerate(names, 1)]
    return targets


def test_search_reads_holdings_once(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    _held_films(host, "Aa 1", "Bb 1", "Bb 2", "Bb 3")
    user, _ = host.person()
    reads: list[str] = []
    for owner, name in (
        (ItemFileService, "present"),
        (LibraryDetailService, "all_details"),
        (TargetMetadataStore, "summaries"),
    ):
        real = getattr(owner, name)

        def counted(self: object, real: Callable[..., object] = real, name: str = name) -> object:
            reads.append(name)
            return real(self)

        monkeypatch.setattr(owner, name, counted)

    for term, results in (("aa", 1), ("bb", 3)):
        reads.clear()
        found = _browser(host).search(user, "movie", term)
        assert [one.holding is not None for one in found] == [True] * results
        assert sorted(reads) == ["all_details", "present", "summaries"]


def _logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]


def test_one_title_that_cannot_be_read_leaves_the_others_marked(
    host: Host, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    broken = _held_films(host, "Film 1", "Film 2", "Film 3")[1]
    real = MediaTypeRegistry.module_for

    def module_for(self: MediaTypeRegistry, owner: str, key: str | None = None) -> object:
        # The whole library holds the broken title too.
        if key is None or key == broken.key:
            raise ValueError("unreadable")
        return real(self, owner, key)

    monkeypatch.setattr(MediaTypeRegistry, "module_for", module_for)
    user, _ = host.person()

    for _ in range(2):
        found = _browser(host).search(user, "movie", "film")
        assert [one.holding is not None for one in found] == [True, False, True]

    assert _logged(caplog) == [f"{broken.owner}/{broken.key} cannot be read"]


def test_a_refusal_check_that_fails_leaves_no_mark(
    host: Host, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    (target,) = _held_films(host, "Film 1")
    known(a_film(1))

    def broken(*args: object) -> None:
        raise ValueError("unreadable")

    monkeypatch.setattr(MovieModule, "request_refusal", broken)
    user, _ = host.person()

    for _ in range(2):
        assert _marks(_browser(host).search(user, "movie", "film")) == {"1": None}
        title = _title(host, user, a_film(1))
        assert (title.holding, dict(title.part_holdings)) == (None, {})

    assert _logged(caplog) == [f"{target.owner}/{target.key} cannot be read"]


def test_a_poster_does_not_look_at_the_library(host: Host) -> None:
    film = a_film(images=(POSTER,))
    target = host.add(film)
    host.has_file(target, "Film 78")
    user, _ = host.person()

    with _tables_read() as tables:
        assert _poster(host, user, "movie", FILM).body == IMAGE

    assert "library_targets" not in tables


def test_search_needs_a_media_type_the_person_may_request(host: Host) -> None:
    user, _ = host.person()
    browser = _browser(host)
    host.store.set_allowances(user, [RequestAllowance("movie", False, None)])
    host.runtime.media_types.switch("audiobook", on=False)

    messages = set[str]()
    for kind in ("movie", "audiobook", "podcast"):
        with pytest.raises(LookupError) as refusal:
            browser.search(user, kind, "film")
        messages.add(str(refusal.value))
    with pytest.raises(LookupError) as unknown:
        browser.title(user, "series", MetadataIdentifier("tvdb", "404"))
    with pytest.raises(ValueError, match="non-blank"):
        browser.search(user, "series", "  ")

    assert messages == {str(unknown.value)}
    assert SOURCE.searches == []


def test_the_poster_names_its_media_type(host: Host) -> None:
    film = a_film(images=(POSTER,))
    known(film)
    other, _ = host.person("alex")
    user, _ = host.person()
    SOURCE.candidates = [_candidate("tmdb", "78")]
    _browser(host).search(other, "movie", "film")
    assert _poster(host, other, "movie", FILM).body == IMAGE

    with pytest.raises(LookupError):
        _poster(host, user, "series", FILM)
    with pytest.raises(LookupError):
        _title(host, user, a_film(5))


def test_a_title_without_a_poster_has_none_to_serve(host: Host) -> None:
    known(a_film())
    user, _ = host.person()

    with pytest.raises(LookupError):
        _poster(host, user, "movie", FILM)


def test_an_image_that_cannot_be_served_is_unavailable(host: Host) -> None:
    known(a_film(images=(MetadataImage("poster", "http://images.invalid/78.jpg"),)))
    user, _ = host.person()

    with pytest.raises(SourceUnavailable) as refusal:
        _poster(host, user, "movie", FILM)

    assert "https" not in str(refusal.value)


def test_a_title_names_the_parts_that_can_be_requested(host: Host) -> None:
    show = a_show()
    known(show)
    known(a_book())
    user, _ = host.person()

    seasons = _title(host, user, show).parts

    assert seasons is not None and [group.number for group in seasons] == [1, 2, 3]
    assert _title(host, user, a_book()).parts is None


def test_a_type_taken_away_keeps_old_requests_readable(host: Host) -> None:
    user, token = host.person()
    film = a_film(images=(POSTER,))
    (row,) = host.request(token, film)
    known(a_film(5))
    host.store.set_allowances(user, [RequestAllowance("movie", False, None)])

    assert _title(host, user, film).requests == (row,)
    assert _poster(host, user, "movie", FILM).body == IMAGE
    with pytest.raises(LookupError):
        _browser(host).search(user, "movie", "film")
    with pytest.raises(LookupError):
        _title(host, user, a_film(5))


def test_a_type_switched_off_hides_its_requested_titles(host: Host) -> None:
    user, token = host.person()
    book = a_book()
    host.request(token, book)
    host.runtime.media_types.switch("audiobook", on=False)

    with pytest.raises(LookupError):
        _title(host, user, book)


def test_requester_needs_defaults_consistently_while_keeping_old_requests(host: Host) -> None:
    user, token = host.person()
    film = a_film(images=(POSTER,))
    (row,) = host.request(token, film)
    other = a_film(5)
    known(other)
    host.runtime.title_requests.defaults.set("movie", root_folder_key=None, profile_key=None)

    assert _title(host, user, film).requests == (row,)
    assert _poster(host, user, "movie", FILM).body == IMAGE
    with pytest.raises(LookupError):
        _browser(host).search(user, "movie", "film")
    with pytest.raises(LookupError):
        _browser(host).search(user, ["movie", "series"], "film")
    with pytest.raises(LookupError):
        _title(host, user, other)

    viewer = host.runtime.accounts.create("viewer", "s3cret-password", "viewer")
    assert _title(host, viewer.id, other).metadata.title == other.title


def test_a_failing_source_says_nothing_of_why(host: Host, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, "solarr.requests.browsing")
    user, _ = host.person()
    film = a_film()
    known(film)
    _row(host, user, film)
    host.add(film)
    SOURCE.failure = RuntimeError("quota of key abc123 spent")

    refusals: list[str] = []
    with pytest.raises(SourceUnavailable) as search:
        _browser(host).search(user, "movie", "film")
    with pytest.raises(SourceUnavailable) as title:
        _browser(host).title(user, "movie", MetadataIdentifier("imdb", "tt1"))
    refusals += [str(search.value), str(title.value)]

    assert not any("abc123" in text for text in refusals)
    assert search.value.__cause__ is None and search.value.__suppress_context__
    assert any(
        "abc123" in record.getMessage() and record.name == "solarr.requests.browsing"
        for record in caplog.records
    )


def test_own_requests_are_found_from_another_source(host: Host) -> None:
    show = a_show()
    user, token = host.person()
    other, _ = host.person("alex")
    (row,) = host.request(token, show, host.seasons(show)[1])
    elsewhere = MetadataIdentifier("tmdb", "1396")
    SOURCE.titles[elsewhere] = _show_as(show, elsewhere)

    assert _browser(host).title(user, "series", elsewhere).requests == (row,)
    assert _browser(host).title(other, "series", elsewhere).requests == ()

    assert row.target is not None
    host.runtime.removals.remove_owned(row.target)
    (removed,) = _browser(host).title(user, "series", elsewhere).requests
    assert removed.id == row.id and removed.target is None


def _show_as(show: MetadataResult, identifier: MetadataIdentifier) -> MetadataResult:
    """The same series as another source gives it: its own id beside the shared one."""

    return MetadataResult(
        show.kind, show.title, (identifier, *show.identifiers), episodes=show.episodes
    )


def test_a_title_opened_is_not_asked_for_again_to_be_requested(host: Host) -> None:
    film = a_film()
    known(film)
    user, token = host.person()

    _title(host, user, film)
    _title(host, user, film)
    host.request(token, film)

    assert SOURCE.lookups == [FILM]


def test_a_failed_lookup_is_asked_again(host: Host) -> None:
    film = a_film()
    known(film)
    user, _ = host.person()
    SOURCE.failure = RuntimeError("down")
    with pytest.raises(SourceUnavailable):
        _title(host, user, film)
    SOURCE.failure = None

    assert _title(host, user, film).metadata == film
    assert len(SOURCE.lookups) == 2


def _asked() -> int:
    asked = len(SOURCE.lookups) + len(SOURCE.searches)
    SOURCE.lookups.clear()
    SOURCE.searches.clear()
    return asked


def _library_search(host: Host) -> None:
    answer = host.client.get(
        "/api/v1/metadata/search", params={"query": "film", "kind": "movie"}, headers=HEADERS
    )
    assert answer.status_code == 200, answer.text


def _library_add(host: Host) -> None:
    host.add(a_film())


def _compat_lookup(host: Host) -> None:
    answer = host.client.get(
        "/radarr/api/v3/movie/lookup", params={"term": "tmdb:78"}, headers=HEADERS
    )
    assert answer.status_code == 200, answer.text


def _library_poster(host: Host) -> None:
    answer = host.client.get("/api/v1/metadata/tmdb/78/poster", headers=HEADERS)
    assert answer.status_code == 200, answer.text


@pytest.mark.parametrize(
    "library_side", [_library_search, _library_add, _compat_lookup, _library_poster]
)
def test_the_library_and_a_requester_remember_apart(
    host: Host, library_side: Callable[[Host], None]
) -> None:
    film = a_film(images=(POSTER,))
    known(film)
    SOURCE.candidates = [_candidate("tmdb", "78")]
    user, _ = host.person()

    def requester_side() -> None:
        if library_side is _library_search:
            _browser(host).search(user, "movie", "film")
        else:
            _title(host, user, film)

    library_side(host)
    assert _asked()
    requester_side()
    assert _asked() == 1
    requester_side()
    assert _asked() == 0


@pytest.mark.parametrize("library_side", [_library_search, _compat_lookup, _library_poster])
def test_a_requester_fills_nothing_the_library_reads(
    host: Host, library_side: Callable[[Host], None]
) -> None:
    film = a_film(images=(POSTER,))
    known(film)
    SOURCE.candidates = [_candidate("tmdb", "78")]
    user, _ = host.person()
    _browser(host).search(user, "movie", "film")
    _title(host, user, film)
    _asked()

    library_side(host)

    assert _asked() >= 1


def test_a_request_fills_nothing_the_library_reads(host: Host) -> None:
    film = a_film()
    _, token = host.person()
    host.request(token, film)
    _asked()

    _compat_lookup(host)
    host.runtime.discovery.resolve("movie", FILM)

    assert _asked() == 1


def test_a_namespace_only_another_media_type_is_served_under_is_unknown(host: Host) -> None:
    user, _ = host.person()
    # The stub serves films and series, and nothing under this namespace.
    foreign = MetadataIdentifier("trakt", "78")
    with pytest.raises(LookupError) as unknown:
        _browser(host).title(user, "series", MetadataIdentifier("tvdb", "404"))

    for ask in (
        lambda: _browser(host).title(user, "series", foreign),
        lambda: _poster(host, user, "series", foreign),
    ):
        with pytest.raises(LookupError) as refusal:
            ask()
        assert str(refusal.value) == str(unknown.value)

    assert host.client.delete("/api/v1/metadata-providers/stub", headers=HEADERS).is_success
    with pytest.raises(SourceUnavailable):
        _browser(host).title(user, "series", foreign)


def _listed(number: int) -> MetadataCandidate:
    return MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", str(number)),
        f"Film {number}",
        poster_url=POSTER.remote_url,
    )


def test_the_posters_of_a_result_list_cost_no_lookups(host: Host) -> None:
    SOURCE.candidates = [_listed(1), _listed(2)]
    user, _ = host.person()
    _browser(host).search(user, "movie", "film")

    for number in (1, 2):
        identifier = MetadataIdentifier("tmdb", str(number))
        assert _poster(host, user, "movie", identifier).body == IMAGE

    assert SOURCE.lookups == []


def test_a_remembered_poster_still_needs_permission(host: Host) -> None:
    SOURCE.candidates = [_listed(1)]
    other, _ = host.person("alex")
    user, _ = host.person()
    identifier = MetadataIdentifier("tmdb", "1")
    _browser(host).search(other, "movie", "film")

    host.store.set_allowances(user, [RequestAllowance("movie", False, None)])
    with pytest.raises(LookupError):
        _poster(host, user, "movie", identifier)
    with pytest.raises(LookupError):
        _poster(host, other, "series", identifier)


def test_only_so_many_poster_addresses_are_remembered(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("solarr.requests.browsing.POSTERS_HELD", 1)
    SOURCE.candidates = [_listed(1), _listed(2)]
    user, _ = host.person()
    _browser(host).search(user, "movie", "film")

    _poster(host, user, "movie", MetadataIdentifier("tmdb", "2"))
    assert SOURCE.lookups == []
    with pytest.raises(LookupError):
        _poster(host, user, "movie", MetadataIdentifier("tmdb", "1"))
    assert SOURCE.lookups == [MetadataIdentifier("tmdb", "1")]


def test_a_hanging_source_leaves_the_shared_threads_alone(host: Host) -> None:
    user, _ = host.person()
    SOURCE.release = release = Event()

    async def ask() -> tuple[float, int]:
        posters = [
            asyncio.create_task(
                _browser(host).poster(user, "movie", MetadataIdentifier("tmdb", str(number)))
            )
            for number in range(10)
        ]
        # Long enough for every one that gets a thread to reach the source.
        await asyncio.sleep(1)
        borrowed = to_thread.current_default_thread_limiter().borrowed_tokens
        asking = len(SOURCE.lookups)
        release.set()
        await asyncio.gather(*posters, return_exceptions=True)
        return borrowed, asking

    assert anyio.run(ask) == (0, POSTER_LOOKUPS)


def test_the_request_side_artwork_is_bounded(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("solarr.api.services.BROWSED_ARTWORK_BYTES", 0)
    with browsing(tmp_path, monkeypatch) as host:
        known(a_film(images=(POSTER,)))
        user, _ = host.person()

        assert _poster(host, user, "movie", FILM).body == IMAGE
        assert not list((tmp_path / "request-artwork").glob("*/*"))
