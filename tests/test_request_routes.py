"""The request routes as a browser and an admin call them (issue #106).

The host, its stores and its stubs are those of ``request_host``.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from solarr.accounts.service import RequestAllowance
from solarr_plugin_api import (
    MetadataCandidate,
    MetadataCredit,
    MetadataIdentifier,
    MetadataKind,
    MetadataRating,
    MetadataResult,
)

from .request_host import (
    HEADERS,
    IMAGE,
    OLD,
    POSTER,
    SOURCE,
    Host,
    a_book,
    a_film,
    a_show,
    browsing,
    known,
)

ORIGIN = "http://testserver"
TITLE = "/api/v1/requests/titles/movie/tmdb/78"
WINDOW = "/api/v1/requests/calendar?start=1900-01-01&end=3000-01-01"
REFUSED = "This could not be requested. Ask your admin."


@pytest.fixture
def host(tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch) -> Generator[Host]:
    with browsing(tmp_path, monkeypatch) as started:
        yield started


def _as(token: str) -> dict[str, str]:
    return {"Cookie": f"solarr_session={token}", "Origin": ORIGIN}


def _body(result: MetadataResult, *parts: str) -> dict[str, object]:
    identifier = known(result)
    return {
        "kind": result.kind.value,
        "namespace": identifier.namespace,
        "value": identifier.value,
        "parts": list(parts),
    }


def _get(host: Host, token: str, path: str) -> Any:
    answer = host.client.get(path, headers=_as(token))
    assert answer.status_code == 200, (path, answer.text)
    return answer.json()


def _ask(host: Host, token: str, result: MetadataResult, *parts: str) -> Any:
    return host.client.post("/api/v1/requests", headers=_as(token), json=_body(result, *parts))


def _listed(title: str = "Film 78") -> None:
    SOURCE.candidates = [
        MetadataCandidate(
            MetadataKind.MOVIE,
            MetadataIdentifier("tmdb", "78"),
            title,
            year=2001,
            poster_url=POSTER.remote_url,
        )
    ]


def test_a_title_is_searched_opened_requested_and_followed(host: Host) -> None:
    film = a_film(
        images=(POSTER,),
        overview="A film.",
        genres=("Drama",),
        runtime_minutes=117,
        ratings=(MetadataRating("tmdb", 8.1, 5),),
    )
    known(film)
    _listed()
    _, token = host.person(movie=5)

    (found,) = _get(host, token, "/api/v1/requests/search?kind=movie&term=film")
    assert (found["namespace"], found["value"], found["has_poster"]) == ("tmdb", "78", True)
    # The provider's own address never reaches the browser (ADR-0038).
    assert POSTER.remote_url not in repr(found)

    title = _get(host, token, TITLE)
    assert (title["overview"], title["genres"], title["runtime_minutes"], title["rating"]) == (
        "A film.",
        ["Drama"],
        117,
        8.1,
    )
    assert (title["parts"], title["requests"], title["has_poster"]) == (None, [], True)
    assert POSTER.remote_url not in repr(title)

    poster = host.client.get(f"{TITLE}/poster", headers=_as(token))
    assert poster.content == IMAGE
    assert poster.headers["cache-control"] == "private"
    assert "Cookie" in poster.headers["vary"]

    asked = _ask(host, token, film)
    assert asked.status_code == 200, asked.text
    (row,) = asked.json()
    assert (row["namespace"], row["value"], row["status"]) == ("tmdb", "78", "not_found_yet")
    assert _get(host, token, "/api/v1/requests/mine") == asked.json()
    assert _get(host, token, TITLE)["requests"] == asked.json()
    assert _get(host, token, "/api/v1/requests/remaining")[0] == {
        "kind": "movie",
        "set_up": True,
        "weekly_limit": 5,
        "left": 4,
        "can_request": True,
        "cover_aspect": "poster",
    }
    (dated,) = _get(host, token, WINDOW)
    assert (dated["title"], dated["date"], dated["available"]) == ("Film 78", "2001-01-01", False)

    (listed,) = host.client.get("/api/v1/requests", headers=HEADERS).json()
    (target,) = host.held_titles()
    assert (listed["username"], listed["kind"], listed["owner"], listed["key"]) == (
        "sam",
        "movie",
        target.owner,
        target.key,
    )
    assert listed["status"] == row["status"]


def test_a_series_and_a_book_name_their_parts_and_people(host: Host) -> None:
    show = a_show()
    book = a_book(
        credits=(MetadataCredit("author", "A. Writer"), MetadataCredit("narrator", "A. Voice"))
    )
    known(show)
    known(book)
    _, token = host.person()

    title = _get(host, token, "/api/v1/requests/titles/series/tvdb/900")
    assert [part["number"] for part in title["parts"]] == [1, 2, 3]
    seasons = host.seasons(show)
    rows = _ask(host, token, show, seasons[1], seasons[2]).json()
    assert [row["part"] for row in rows] == [seasons[1], seasons[2]]
    assert all(row["part_label"] for row in rows)

    heard = _get(host, token, "/api/v1/requests/titles/audiobook/audible/us:B000000001")
    assert (heard["authors"], heard["narrators"]) == (["A. Writer"], ["A. Voice"])


def test_requests_of_a_switched_off_type_are_left_out(host: Host) -> None:
    _, token = host.person()
    assert _ask(host, token, a_book()).status_code == 200
    assert _ask(host, token, a_film()).status_code == 200

    switched = host.client.put(
        "/api/v1/media-kinds/audiobook", headers=HEADERS, json={"enabled": False}
    )
    assert switched.status_code == 200, switched.text

    assert [row["kind"] for row in _get(host, token, "/api/v1/requests/mine")] == ["movie"]
    listed = host.client.get("/api/v1/requests", headers=HEADERS).json()
    assert [row["kind"] for row in listed] == ["movie"]
    defaults = host.client.get("/api/v1/requests/defaults", headers=HEADERS).json()
    assert [entry["kind"] for entry in defaults] == ["movie", "series"]


#: Names of fields that would say how the library holds a title, or who else asked.
_LIBRARY_FIELDS = {
    "owner",
    "target",
    "path",
    "root_folder",
    "root_folder_key",
    "profile",
    "profile_key",
    "monitored",
    "username",
}


def _names(value: object) -> set[str]:
    if isinstance(value, dict):
        entries = cast("dict[str, object]", value)
        return set(entries) | {name for one in entries.values() for name in _names(one)}
    if isinstance(value, list):
        return {name for one in cast("list[object]", value) for name in _names(one)}
    return set()


def test_request_answers_hold_no_library_facts(host: Host) -> None:
    for path, body in (
        ("/api/v1/root-folders", {"path": "/zz-private-folder"}),
        (
            "/api/v1/quality-profiles",
            {"key": "zz-private-profile", "name": "Zz", "groups": [["webdl-1080p"]]},
        ),
    ):
        assert host.client.post(path, headers=HEADERS, json=body).status_code in (200, 201)
    film = a_film(images=(POSTER,))
    target = host.runtime.discovery.add(
        "movie",
        known(film),
        root_folder_key="/zz-private-folder",
        profile_key="zz-private-profile",
        monitored=True,
    ).target
    _listed()
    _, other = host.person("zz-other-person")
    assert _ask(host, other, film).status_code == 200
    _, token = host.person()

    assert _ask(host, token, film).status_code == 200
    host.has_file(target, "Film 78")
    asked = _ask(host, token, film)
    assert asked.status_code == 200, asked.text
    answers = [asked.json()] + [
        _get(host, token, path)
        for path in (
            "/api/v1/requests/search?kind=movie&term=film",
            TITLE,
            "/api/v1/requests/mine",
            "/api/v1/requests/remaining",
            WINDOW,
        )
    ]

    complete = {"status": "available", "so_far": False, "files": 1, "items": 1}
    assert (answers[1][0]["holding"], answers[2]["holding"]) == (complete, complete)
    assert not _names(answers) & _LIBRARY_FIELDS
    for marker in ("zz-private", "zz-other-person", target.key):
        assert marker not in repr(answers)
    # Positive control: the admin's list says all of it.
    listed = host.client.get("/api/v1/requests", headers=HEADERS).text
    assert target.key in listed and "zz-other-person" in listed


def test_unrequested_titles_answer_the_same_bytes(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[list[object]] = []
    for held in (False, True):
        with browsing(tmp_path / str(held), monkeypatch) as host:
            film = a_film(images=(POSTER,))
            if held:
                target = host.add(a_film(title="Stored Name", images=(POSTER,)))
                served = host.client.get(
                    f"/api/v1/library/{target.owner}/{target.key}/poster", headers=HEADERS
                )
                assert served.content == IMAGE
                host.has_file(target, next(iter(host.items(target))))
            known(film)
            _listed()
            _, token = host.person()
            seen: list[object] = []
            for path in (
                f"{TITLE}/poster",
                WINDOW,
                "/api/v1/requests/mine",
            ):
                answer = host.client.get(path, headers=_as(token))
                assert answer.status_code == 200, (path, answer.text)
                headers = {k: v for k, v in answer.headers.items() if k != "date"}
                seen.append((path, headers, answer.content))
            answers.append(seen)

    assert answers[0] == answers[1]


def _refusal(code: str, message: str, **more: object) -> dict[str, object]:
    return {"detail": {"code": code, "message": message, **more}}


def _refused(host: Host, token: str, result: MetadataResult, *parts: str) -> object:
    answer = _ask(host, token, result, *parts)
    assert answer.status_code == 409, answer.text
    return answer.json()


@pytest.mark.parametrize(
    ("result", "word"),
    [(a_film(), "Movie"), (a_show(), "TV"), (a_book(), "Audiobook")],
    ids=["movie", "tv", "audiobook"],
)
def test_a_type_that_is_not_set_up_is_named(host: Host, result: MetadataResult, word: str) -> None:
    host.runtime.title_requests.defaults.set(
        result.kind.value, root_folder_key=None, profile_key=None
    )
    _, token = host.person()

    # A series names a season: parts are checked before the defaults.
    parts = [host.seasons(result)[1]] if result.kind is MetadataKind.SERIES else []

    assert _refused(host, token, result, *parts) == _refusal(
        "not_set_up", f"{word} requests are not set up yet. Ask your admin."
    )


def test_what_is_available_is_marked_and_not_requested(host: Host) -> None:
    show = a_show({1: (OLD, OLD), 2: (OLD, OLD)})
    target = host.add(show)
    for label in ("S01E01", "S01E02", "S02E01"):
        host.has_file(target, label)
    season = host.seasons(show)
    _, token = host.person()

    title = _get(host, token, "/api/v1/requests/titles/series/tvdb/900")

    assert title["holding"] == {
        "status": "partly_available",
        "so_far": False,
        "files": 3,
        "items": 4,
    }
    assert [part["holding"]["status"] for part in title["parts"]] == [
        "available",
        "partly_available",
    ]
    assert _refused(host, token, show, season[1]) == _refusal(
        "already_available", "This is already available."
    )


def test_refusals_name_their_code_only(host: Host) -> None:
    user, token = host.person(movie=1)

    assert _ask(host, token, a_film(1)).status_code == 200
    assert _refused(host, token, a_film(2)) == _refusal(
        "limit_reached", "This is over your weekly limit.", left=0
    )

    host.runtime.accounts.update(user, requests=[RequestAllowance("movie", True, None)])
    SOURCE.failure = OSError("zz-secret /zz/path")
    failed = host.client.post(
        "/api/v1/requests",
        headers=_as(token),
        json={"kind": "movie", "namespace": "tmdb", "value": "3"},
    )
    assert (failed.status_code, failed.json()) == (409, _refusal("not_requestable", REFUSED))
    SOURCE.failure = None

    host.runtime.accounts.update(user, requests=[RequestAllowance("series", False, None)])
    assert _refused(host, token, a_show(), "1") == _refusal("kind_not_allowed", REFUSED)


def test_what_may_not_be_read_or_found_answers_alike(host: Host) -> None:
    user, token = host.person()
    host.runtime.accounts.update(user, requests=[RequestAllowance("series", False, None)])
    known(a_show())
    missing = "/api/v1/requests/titles/movie/tmdb/999"

    for path in (
        missing,
        f"{missing}/poster",
        "/api/v1/requests/titles/series/tvdb/900",
        "/api/v1/requests/search?kind=series&term=show",
        "/api/v1/requests/search?kind=nothing&term=show",
    ):
        answer = host.client.get(path, headers=_as(token))
        assert (answer.status_code, answer.json()) == (404, {"detail": "no such title"}), path


def test_a_failing_source_is_only_unavailable(host: Host) -> None:
    _, token = host.person()
    SOURCE.failure = OSError("zz-secret /zz/path")

    for path in ("/api/v1/requests/search?kind=movie&term=film", TITLE, f"{TITLE}/poster"):
        answer = host.client.get(path, headers=_as(token))
        assert (answer.status_code, answer.json()) == (
            503,
            {"detail": {"code": "source_unavailable"}},
        ), path


def test_a_bug_answers_no_exception_text(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    _, token = host.person()

    def broken(*_: object) -> object:
        raise RuntimeError("zz-secret /zz/path")

    monkeypatch.setattr(host.runtime.request_status, "of", broken)
    app = host.client.app
    assert isinstance(app, FastAPI)
    # No ``with``: the host is already running.
    browser = TestClient(app, raise_server_exceptions=False)

    answer = browser.get("/api/v1/requests/mine", headers=_as(token))

    assert (answer.status_code, answer.text) == (500, "Internal Server Error")


def test_a_request_is_bounded(host: Host, subtests: pytest.Subtests) -> None:
    _, token = host.person()
    body = _body(a_film())
    changes: dict[str, dict[str, object]] = {
        "kind": {"kind": "m" * 33},
        "namespace": {"namespace": "n" * 65},
        "value": {"value": "v" * 257},
        "blank": {"value": " "},
        "parts": {"parts": ["1"] * 101},
        "part": {"parts": ["p" * 65]},
        "extra": {"extra": True},
    }
    for case, change in changes.items():
        with subtests.test(case=case):
            answer = host.client.post("/api/v1/requests", headers=_as(token), json=body | change)
            assert answer.status_code == 422, answer.text
            assert host.store.everyone() == ()

    accepted = host.client.post("/api/v1/requests", headers=_as(token), json=body)
    assert accepted.status_code == 200, accepted.text
    assert len(host.store.everyone()) == 1


def test_what_is_read_is_bounded(host: Host) -> None:
    _, token = host.person()

    for path in (
        "/api/v1/requests/search?kind=movie&term=" + "t" * 201,
        "/api/v1/requests/search?kind=movie&term=%20",
        "/api/v1/requests/titles/movie/tmdb/" + "v" * 257,
        "/api/v1/requests/titles/movie/" + "n" * 65 + "/78",
        "/api/v1/requests/calendar?start=2001-01-02&end=2001-01-01",
    ):
        assert host.client.get(path, headers=_as(token)).status_code == 422, path


def _defaults(host: Host) -> dict[str, dict[str, Any]]:
    answer = host.client.get("/api/v1/requests/defaults", headers=HEADERS)
    assert answer.status_code == 200, answer.text
    return {entry["kind"]: entry for entry in answer.json()}


def test_the_session_says_when_there_are_requests_to_show(host: Host) -> None:
    """The menu's Requests entry: for ``requests.view`` whenever requests are on."""

    def shows(headers: dict[str, str]) -> bool:
        answer = host.client.get("/api/v1/session", headers=headers)
        assert answer.status_code == 200, answer.text
        return answer.json()["shows_requests"]

    assert shows(HEADERS) is True
    user, token = host.person()
    assert shows(_as(token)) is False

    host.runtime.accounts.update(user, role="viewer")
    assert shows(_as(host.runtime.accounts.open_session(user))) is False

    host.runtime.accounts.remove(user)
    assert shows(HEADERS) is True


def test_admin_can_read_remaining_and_request_without_limit(host: Host) -> None:
    admin = host.runtime.accounts.create("boss", "s3cret-password", "admin")
    admin_token = host.runtime.accounts.open_session(admin.id)

    remaining = host.client.get("/api/v1/requests/remaining", headers=_as(admin_token))
    assert remaining.status_code == 200, remaining.text
    by_kind = {entry["kind"]: entry for entry in remaining.json()}
    assert by_kind["movie"] == {
        "kind": "movie",
        "set_up": True,
        "weekly_limit": None,
        "left": None,
        "can_request": True,
        "cover_aspect": "poster",
    }
    assert by_kind["series"] == {
        "kind": "series",
        "set_up": True,
        "weekly_limit": None,
        "left": None,
        "can_request": True,
        "cover_aspect": "poster",
    }

    asked = _ask(host, admin_token, a_film())
    assert asked.status_code == 200, asked.text
    listed = host.client.get("/api/v1/requests", headers=_as(admin_token))
    assert listed.status_code == 200, listed.text
    assert [row["username"] for row in listed.json()] == ["boss"]


def test_the_defaults_say_what_a_new_requester_starts_with(host: Host) -> None:
    assert {kind: entry["new_requester"] for kind, entry in _defaults(host).items()} == {
        "movie": {"allowed": True, "weekly_limit": 5},
        "series": {"allowed": True, "weekly_limit": 3},
        "audiobook": {"allowed": False, "weekly_limit": 5},
    }


def test_the_admin_reads_and_sets_the_defaults(host: Host) -> None:
    def put(kind: str, folder: str | None, profile: str | None) -> int:
        body = {"kind": kind, "root_folder_key": folder, "profile_key": profile}
        return host.client.put("/api/v1/requests/defaults", headers=HEADERS, json=body).status_code

    assert put("movie", None, None) == 200
    assert _defaults(host)["movie"] == {
        "kind": "movie",
        "root_folder_key": None,
        "profile_key": None,
        "set_up": False,
        "new_requester": {"allowed": True, "weekly_limit": 5},
        "variants": [],
    }
    assert put("movie", "/library", "web") == 200
    assert _defaults(host)["movie"]["set_up"] is True

    for refused in (
        ("nothing", "/library", "web"),
        ("movie", "/nowhere", "web"),
        ("movie", "/library", "nothing"),
        # A profile of another quality domain.
        ("movie", "/library", host.profile(MetadataKind.AUDIOBOOK)),
    ):
        assert put(*refused) == 422, refused
    assert _defaults(host)["movie"]["profile_key"] == "web"


def test_the_admin_sets_a_variant_apart_from_its_type(host: Host) -> None:
    def put(kind: str, variant: str, folder: str | None, profile: str | None) -> int:
        body = {
            "kind": kind,
            "variant": variant,
            "root_folder_key": folder,
            "profile_key": profile,
        }
        return host.client.put("/api/v1/requests/defaults", headers=HEADERS, json=body).status_code

    unset = {"variant": "anime", "root_folder_key": None, "profile_key": None}
    before = _defaults(host)["series"]
    assert before["variants"] == [unset]

    assert put("series", "anime", "/library", None) == 200
    after = _defaults(host)["series"]
    assert after == before | {"variants": [unset | {"root_folder_key": "/library"}]}

    assert put("series", "anime", None, None) == 200
    assert _defaults(host)["series"] == before
    for refused in (
        ("series", "cartoon", None, None),
        ("movie", "anime", None, None),
        ("series", "anime", "/nowhere", None),
        ("series", "anime", None, host.profile(MetadataKind.AUDIOBOOK)),
    ):
        assert put(*refused) == 422, refused


def test_a_removed_title_stays_listed_without_a_link(host: Host) -> None:
    _, token = host.person()
    assert _ask(host, token, a_film()).status_code == 200
    (target,) = host.held_titles()
    removed = host.client.delete(f"/api/v1/library/{target.owner}/{target.key}", headers=HEADERS)
    assert removed.status_code == 200, removed.text

    (listed,) = host.client.get("/api/v1/requests", headers=HEADERS).json()

    assert (listed["status"], listed["owner"], listed["key"]) == ("removed", None, None)


def test_requester_and_admin_can_remove_requests_with_ownership_boundary(host: Host) -> None:
    _, ada = host.person("ada", movie=5)
    _, sam = host.person("sam", movie=5)
    film = a_film()
    asked = _ask(host, ada, film)
    assert asked.status_code == 200, asked.text
    (row,) = asked.json()
    request_id = row["id"]

    # Another requester gets 404 (same as nonexistent) and cannot remove Ada's request.
    assert host.client.delete(f"/api/v1/requests/{request_id}", headers=_as(sam)).status_code == 404
    assert host.client.delete("/api/v1/requests/999999", headers=_as(sam)).status_code == 404
    assert len(_get(host, ada, "/api/v1/requests/mine")) == 1

    # Ada removes her own request: 200, gone from lists, weekly limit not refunded, library kept.
    removed = host.client.delete(f"/api/v1/requests/{request_id}", headers=_as(ada))
    assert removed.status_code == 200
    assert removed.json() == {"id": request_id, "removed": True}
    assert _get(host, ada, "/api/v1/requests/mine") == []
    assert host.client.get("/api/v1/requests", headers=HEADERS).json() == []
    # Second removal returns 404.
    assert host.client.delete(f"/api/v1/requests/{request_id}", headers=_as(ada)).status_code == 404
    # Weekly limit still reflects the earlier request (default 5 -> 4 left).
    remaining = {entry["kind"]: entry for entry in _get(host, ada, "/api/v1/requests/remaining")}
    assert remaining["movie"]["left"] == 4
    # Library title stays held.
    assert len(host.held_titles()) == 1

    # Ada can re-request, and Admin (API key) can remove any user's request.
    again = _ask(host, ada, film)
    assert again.status_code == 200, again.text
    (second_row,) = again.json()
    admin_removed = host.client.delete(f"/api/v1/requests/{second_row['id']}", headers=HEADERS)
    assert admin_removed.status_code == 200
    assert admin_removed.json() == {"id": second_row["id"], "removed": True}
    assert _get(host, ada, "/api/v1/requests/mine") == []


def test_requester_payloads_include_cover_aspect_without_media_kinds_access(host: Host) -> None:
    film = a_film(images=(POSTER,))
    show = a_show()
    book = a_book(images=(POSTER,))
    known(film)
    known(show)
    known(book)
    SOURCE.candidates = [
        MetadataCandidate(
            MetadataKind.MOVIE,
            MetadataIdentifier("tmdb", "78"),
            "Film 78",
            year=2001,
            poster_url=POSTER.remote_url,
        ),
        MetadataCandidate(
            MetadataKind.AUDIOBOOK,
            MetadataIdentifier("audible", "us:B000000001"),
            "The Book",
            year=2001,
            poster_url=POSTER.remote_url,
        ),
    ]
    user_id, token = host.person("ada", movie=5, series=3, audiobook=5)

    assert host.client.get("/api/v1/media-kinds", headers=_as(token)).status_code == 403
    admin_kinds = {
        row["id"]: row["cover_aspect"]
        for row in host.client.get("/api/v1/media-kinds", headers=HEADERS).json()
    }
    assert admin_kinds == {"movie": "poster", "tv": "poster", "audiobook": "square"}

    remaining = {
        entry["kind"]: entry["cover_aspect"]
        for entry in _get(host, token, "/api/v1/requests/remaining")
    }
    assert remaining == {"movie": "poster", "series": "poster", "audiobook": "square"}

    (movie_hit,) = _get(host, token, "/api/v1/requests/search?kind=movie&term=film")
    (book_hit,) = _get(host, token, "/api/v1/requests/search?kind=audiobook&term=book")
    assert movie_hit["cover_aspect"] == "poster"
    assert book_hit["cover_aspect"] == "square"

    movie_title = _get(host, token, TITLE)
    series_title = _get(host, token, "/api/v1/requests/titles/series/tvdb/900")
    book_title = _get(host, token, "/api/v1/requests/titles/audiobook/audible/us:B000000001")
    assert movie_title["cover_aspect"] == "poster"
    assert series_title["cover_aspect"] == "poster"
    assert book_title["cover_aspect"] == "square"

    assert _ask(host, token, film).status_code == 200
    assert _ask(host, token, book).status_code == 200

    # Revoke audiobook allowance and verify historical row still reports square cover_aspect.
    host.runtime.accounts.update(
        user_id,
        requests=[
            RequestAllowance("movie", True, 5),
            RequestAllowance("series", True, 3),
            RequestAllowance("audiobook", False, 5),
        ],
    )
    mine = {row["kind"]: row["cover_aspect"] for row in _get(host, token, "/api/v1/requests/mine")}
    assert mine == {"movie": "poster", "audiobook": "square"}
    listed = {
        row["kind"]: row["cover_aspect"]
        for row in host.client.get("/api/v1/requests", headers=HEADERS).json()
    }
    assert listed == {"movie": "poster", "audiobook": "square"}
    assert host.client.get("/api/v1/media-kinds", headers=_as(token)).status_code == 403


def test_viewer_and_editor_request_permission_matrix(host: Host) -> None:
    film = a_film(1)
    second_film = a_film(2)
    show = a_show()
    known(film)
    known(second_film)
    known(show)
    season_1 = host.seasons(show)[1]

    # Create historical movie and season requests, then demote the account to viewer.
    viewer_id, former_requester = host.person("vic", movie=5, series=5)
    movie_ask = _ask(host, former_requester, film)
    season_ask = _ask(host, former_requester, show, season_1)
    assert movie_ask.status_code == 200 and season_ask.status_code == 200
    (movie_row,) = movie_ask.json()
    (season_row,) = season_ask.json()
    host.runtime.accounts.update(viewer_id, role="viewer")
    viewer_token = host.runtime.accounts.open_session(viewer_id)

    viewer_remaining = {
        entry["kind"]: entry for entry in _get(host, viewer_token, "/api/v1/requests/remaining")
    }
    assert set(viewer_remaining) == {"movie", "series", "audiobook"}
    for entry in viewer_remaining.values():
        assert entry["can_request"] is False
        assert entry["weekly_limit"] is None
        assert entry["left"] is None

    assert _ask(host, viewer_token, second_film).status_code == 403
    for path in (
        "/api/v1/requests/mine",
        "/api/v1/requests",
        WINDOW,
        "/api/v1/requests/defaults",
    ):
        assert host.client.get(path, headers=_as(viewer_token)).status_code == 403, path
    for req_id in (movie_row["id"], season_row["id"]):
        assert (
            host.client.delete(f"/api/v1/requests/{req_id}", headers=_as(viewer_token)).status_code
            == 403
        )

    # Editor browses all enabled kinds even when unset, requests without limit, and owns only theirs.
    host.runtime.title_requests.defaults.set("audiobook", root_folder_key=None, profile_key=None)
    editor = host.runtime.accounts.create("ed", "s3cret-password", "editor")
    editor_token = host.runtime.accounts.open_session(editor.id)
    editor_remaining = {
        entry["kind"]: entry for entry in _get(host, editor_token, "/api/v1/requests/remaining")
    }
    assert editor_remaining["audiobook"] == {
        "kind": "audiobook",
        "set_up": False,
        "weekly_limit": None,
        "left": None,
        "can_request": True,
        "cover_aspect": "square",
    }
    assert editor_remaining["movie"]["can_request"] is True

    # Unset kind still refuses creation with 409 not_set_up.
    unset_ask = _ask(host, editor_token, a_book())
    assert unset_ask.status_code == 409
    assert unset_ask.json()["detail"]["code"] == "not_set_up"

    editor_ask = _ask(host, editor_token, second_film)
    assert editor_ask.status_code == 200, editor_ask.text
    (editor_row,) = editor_ask.json()
    assert [row["id"] for row in _get(host, editor_token, "/api/v1/requests/mine")] == [
        editor_row["id"]
    ]
    assert (
        host.client.delete(
            f"/api/v1/requests/{movie_row['id']}", headers=_as(editor_token)
        ).status_code
        == 404
    )
    assert (
        host.client.delete(
            f"/api/v1/requests/{editor_row['id']}", headers=_as(editor_token)
        ).status_code
        == 200
    )
    assert _get(host, editor_token, "/api/v1/requests/mine") == []
    for path in ("/api/v1/requests", WINDOW):
        assert host.client.get(path, headers=_as(editor_token)).status_code == 403, path
    editor_defaults = host.client.get("/api/v1/requests/defaults", headers=_as(editor_token))
    assert editor_defaults.status_code == 200, editor_defaults.text
    assert (
        host.client.put(
            "/api/v1/requests/defaults",
            headers=_as(editor_token),
            json={"kind": "movie", "root_folder_key": None, "profile_key": None},
        ).status_code
        == 403
    )

    # Admin sees everyone on /api/v1/requests and only own on /api/v1/requests/mine.
    admin = host.runtime.accounts.create("boss", "s3cret-password", "admin")
    admin_token = host.runtime.accounts.open_session(admin.id)
    assert _get(host, admin_token, "/api/v1/requests/mine") == []
    listed = _get(host, admin_token, "/api/v1/requests")
    assert {row["username"] for row in listed} == {"vic"}


def test_post_requests_override_fields_http_statuses(host: Host) -> None:
    alt = host.client.post("/api/v1/root-folders", headers=HEADERS, json={"path": "/alt"})
    assert alt.status_code in (200, 201), alt.text
    editor = host.runtime.accounts.create("ed-ovr", "s3cret-password", "editor")
    editor_token = host.runtime.accounts.open_session(editor.id)
    _, requester_token = host.person("req-ovr")
    film = a_film(801)
    body = {**_body(film), "root_folder": "/alt", "minimum_availability": "in_cinemas"}

    # Requester sending any override gets 403.
    denied = host.client.post("/api/v1/requests", headers=_as(requester_token), json=body)
    assert denied.status_code == 403, denied.text

    # Invalid override for Editor gets 422.
    bad = host.client.post(
        "/api/v1/requests",
        headers=_as(editor_token),
        json={**_body(film), "root_folder": "/does-not-exist"},
    )
    assert bad.status_code == 422, bad.text

    # Valid override for Editor succeeds and records the row.
    ok = host.client.post("/api/v1/requests", headers=_as(editor_token), json=body)
    assert ok.status_code == 200, ok.text
    (row,) = ok.json()
    assert row["title"] == film.title
    assert [r["id"] for r in _get(host, editor_token, "/api/v1/requests/mine")] == [row["id"]]
