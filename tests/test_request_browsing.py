"""What a requester reads of the sources, through the composed host (issue #106).

The host, its stores and its stubs are those of ``request_host``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Event

import anyio
import pytest
from anyio import to_thread
from sqlalchemy import Engine, event

from solarr.accounts.service import RequestAllowance
from solarr.library.artwork import Artwork
from solarr.requests.browsing import (
    POSTER_LOOKUPS,
    RequestableTitle,
    RequestBrowser,
    SourceUnavailable,
)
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


def _answers_about_the_film(host: Host, user: int) -> str:
    browser = _browser(host)
    return repr(
        (
            browser.search(user, "movie", "film"),
            browser.title(user, "movie", FILM),
            _poster(host, user, "movie", FILM),
        )
    )


def test_answers_do_not_depend_on_the_library(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[str] = []
    for held in (False, True):
        with browsing(tmp_path / str(held), monkeypatch) as host:
            film = a_film(images=(POSTER,))
            if held:
                # Stored under another name and more ids than the source gives now,
                # and listed second in the search.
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
            known(film)
            SOURCE.candidates = [_candidate("other", "1"), _candidate("tmdb", "78")]
            user, _ = host.person()

            def unread(url: str) -> object:
                raise AssertionError(f"the library's artwork was read: {url}")

            for name in ("serve", "get"):
                monkeypatch.setattr(host.runtime.artwork, name, unread)
            with _tables_read() as tables:
                answers.append(_answers_about_the_film(host, user))
            # The account, its own requests and the configured sources: no title's.
            assert tables <= {
                "users",
                "request_allowances",
                "requests",
                "plugin_instances",
                "indexer_tag_scopes",
            }

    assert answers[0] == answers[1]


def test_two_sources_naming_one_title_show_the_first_ones(host: Host) -> None:
    host.add(a_film(identifiers=(MetadataIdentifier("imdb", "tt78"),)))
    SOURCE.candidates = [
        _candidate("tmdb", "78"),
        _candidate("imdb", "tt78"),
        _candidate("tmdb", "79"),
        _candidate("imdb", "tt80", year=None),
    ]
    user, _ = host.person()

    found = _browser(host).search(user, "movie", " film ")

    assert [hit.identifier.value for hit in found] == ["78", "79", "tt80"]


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
