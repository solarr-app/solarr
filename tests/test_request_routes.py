"""The request routes as a browser and an admin call them (issue #106).

The host, its stores and its stubs are those of ``test_title_requests``.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from solarr.accounts import RequestAllowance
from solarr_plugin_api import (
    MetadataCandidate,
    MetadataCredit,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataRating,
    MetadataResult,
)

from . import test_title_requests as stubs
from .test_title_requests import (
    HEADERS,
    _book,  # pyright: ignore[reportPrivateUsage]
    _film,  # pyright: ignore[reportPrivateUsage]
    _Host,  # pyright: ignore[reportPrivateUsage]
    _known,  # pyright: ignore[reportPrivateUsage]
    _show,  # pyright: ignore[reportPrivateUsage]
    _started,  # pyright: ignore[reportPrivateUsage]
)

IMAGE = b"\xff\xd8\xff-poster"
POSTER = MetadataImage("poster", "https://images.invalid/78.jpg")
ORIGIN = "http://testserver"
TITLE = "/api/v1/requests/titles/movie/tmdb/78"
WINDOW = "/api/v1/requests/calendar?start=1900-01-01&end=3000-01-01"
REFUSED = "This could not be requested. Ask your admin."


def _fetch(url: str) -> tuple[str, bytes]:
    del url
    return "image/jpeg", IMAGE


@contextmanager
def _browsing(path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[_Host]:
    path.mkdir(exist_ok=True)
    stubs.SOURCE = type(stubs.SOURCE)()
    with _started(path, monkeypatch, artwork_fetch=_fetch) as started:
        yield started


@pytest.fixture
def host(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> Generator[_Host]:
    with _browsing(tmp_path, monkeypatch) as started:
        yield started


def _as(token: str) -> dict[str, str]:
    return {"Cookie": f"solarr_session={token}", "Origin": ORIGIN}


def _body(result: MetadataResult, *parts: str) -> dict[str, object]:
    identifier = _known(result)
    return {
        "kind": result.kind.value,
        "namespace": identifier.namespace,
        "value": identifier.value,
        "parts": list(parts),
    }


def _get(host: _Host, token: str, path: str) -> Any:
    answer = host.client.get(path, headers=_as(token))
    assert answer.status_code == 200, (path, answer.text)
    return answer.json()


def _ask(host: _Host, token: str, result: MetadataResult, *parts: str) -> Any:
    return host.client.post("/api/v1/requests", headers=_as(token), json=_body(result, *parts))


def _listed(title: str = "Film 78") -> None:
    stubs.SOURCE.candidates = [
        MetadataCandidate(
            MetadataKind.MOVIE,
            MetadataIdentifier("tmdb", "78"),
            title,
            year=2001,
            poster_url=POSTER.remote_url,
        )
    ]


def test_a_title_is_searched_opened_requested_and_followed(host: _Host) -> None:
    film = _film(
        images=(POSTER,),
        overview="A film.",
        genres=("Drama",),
        runtime_minutes=117,
        ratings=(MetadataRating("tmdb", 8.1, 5),),
    )
    _known(film)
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


def test_a_series_and_a_book_name_their_parts_and_people(host: _Host) -> None:
    show = _show()
    book = _book(
        credits=(MetadataCredit("author", "A. Writer"), MetadataCredit("narrator", "A. Voice"))
    )
    _known(show)
    _known(book)
    _, token = host.person()

    title = _get(host, token, "/api/v1/requests/titles/series/tvdb/900")
    assert [part["number"] for part in title["parts"]] == [1, 2, 3]
    seasons = host.seasons(show)
    rows = _ask(host, token, show, seasons[1], seasons[2]).json()
    assert [row["part"] for row in rows] == [seasons[1], seasons[2]]
    assert all(row["part_label"] for row in rows)

    heard = _get(host, token, "/api/v1/requests/titles/audiobook/audible/us:B000000001")
    assert (heard["authors"], heard["narrators"]) == (["A. Writer"], ["A. Voice"])


def test_requests_of_a_switched_off_type_are_left_out(host: _Host) -> None:
    _, token = host.person()
    assert _ask(host, token, _book()).status_code == 200
    assert _ask(host, token, _film()).status_code == 200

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


def test_request_answers_hold_no_library_facts(host: _Host) -> None:
    for path, body in (
        ("/api/v1/root-folders", {"path": "/zz-private-folder"}),
        (
            "/api/v1/quality-profiles",
            {"key": "zz-private-profile", "name": "Zz", "groups": [["webdl-1080p"]]},
        ),
    ):
        assert host.client.post(path, headers=HEADERS, json=body).status_code in (200, 201)
    film = _film(images=(POSTER,))
    target = host.runtime.discovery.add(
        "movie",
        _known(film),
        root_folder_key="/zz-private-folder",
        profile_key="zz-private-profile",
        monitored=True,
    ).target
    _listed()
    _, other = host.person("zz-other-person")
    assert _ask(host, other, film).status_code == 200
    _, token = host.person()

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
        with _browsing(tmp_path / str(held), monkeypatch) as host:
            film = _film(images=(POSTER,))
            if held:
                target = host.add(_film(title="Stored Name", images=(POSTER,)))
                served = host.client.get(
                    f"/api/v1/library/{target.owner}/{target.key}/poster", headers=HEADERS
                )
                assert served.content == IMAGE
                host.has_file(target, next(iter(host.items(target))))
            _known(film)
            _listed()
            _, token = host.person()
            seen: list[object] = []
            for path in (
                "/api/v1/requests/search?kind=movie&term=film",
                TITLE,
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


def _refused(host: _Host, token: str, result: MetadataResult, *parts: str) -> object:
    answer = _ask(host, token, result, *parts)
    assert answer.status_code == 409, answer.text
    return answer.json()


@pytest.mark.parametrize(
    ("result", "word"),
    [(_film(), "Movie"), (_show(), "TV"), (_book(), "Audiobook")],
    ids=["movie", "tv", "audiobook"],
)
def test_a_type_that_is_not_set_up_is_named(host: _Host, result: MetadataResult, word: str) -> None:
    host.runtime.title_requests.defaults.set(
        result.kind.value, root_folder_key=None, profile_key=None
    )
    _, token = host.person()

    assert _refused(host, token, result) == _refusal(
        "not_set_up", f"{word} requests are not set up yet. Ask your admin."
    )


def test_refusals_name_their_code_only(host: _Host) -> None:
    user, token = host.person(movie=1)

    assert _ask(host, token, _film(1)).status_code == 200
    assert _refused(host, token, _film(2)) == _refusal(
        "limit_reached", "This is over your weekly limit.", left=0
    )

    host.runtime.accounts.update(user, requests=[RequestAllowance("movie", True, None)])
    stubs.SOURCE.failure = OSError("zz-secret /zz/path")
    failed = host.client.post(
        "/api/v1/requests",
        headers=_as(token),
        json={"kind": "movie", "namespace": "tmdb", "value": "3"},
    )
    assert (failed.status_code, failed.json()) == (409, _refusal("not_requestable", REFUSED))
    stubs.SOURCE.failure = None

    host.runtime.accounts.update(user, requests=[RequestAllowance("series", False, None)])
    assert _refused(host, token, _show(), "1") == _refusal("kind_not_allowed", REFUSED)


def test_what_may_not_be_read_or_found_answers_alike(host: _Host) -> None:
    user, token = host.person()
    host.runtime.accounts.update(user, requests=[RequestAllowance("series", False, None)])
    _known(_show())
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


def test_a_failing_source_is_only_unavailable(host: _Host) -> None:
    _, token = host.person()
    stubs.SOURCE.failure = OSError("zz-secret /zz/path")

    for path in ("/api/v1/requests/search?kind=movie&term=film", TITLE, f"{TITLE}/poster"):
        answer = host.client.get(path, headers=_as(token))
        assert (answer.status_code, answer.json()) == (
            503,
            {"detail": {"code": "source_unavailable"}},
        ), path


def test_a_bug_answers_no_exception_text(host: _Host, monkeypatch: pytest.MonkeyPatch) -> None:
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


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "m" * 33},
        {"namespace": "n" * 65},
        {"value": "v" * 257},
        {"value": " "},
        {"parts": ["1"] * 101},
        {"parts": ["p" * 65]},
        {"extra": True},
    ],
    ids=["kind", "namespace", "value", "blank", "parts", "part", "extra"],
)
def test_a_request_is_bounded(host: _Host, change: dict[str, object]) -> None:
    _, token = host.person()
    body = _body(_film()) | change

    answer = host.client.post("/api/v1/requests", headers=_as(token), json=body)

    assert answer.status_code == 422, answer.text
    assert host.store.everyone() == ()


def test_what_is_read_is_bounded(host: _Host) -> None:
    _, token = host.person()

    for path in (
        "/api/v1/requests/search?kind=movie&term=" + "t" * 201,
        "/api/v1/requests/search?kind=movie&term=%20",
        "/api/v1/requests/titles/movie/tmdb/" + "v" * 257,
        "/api/v1/requests/titles/movie/" + "n" * 65 + "/78",
        "/api/v1/requests/calendar?start=2001-01-02&end=2001-01-01",
    ):
        assert host.client.get(path, headers=_as(token)).status_code == 422, path


def _defaults(host: _Host) -> dict[str, dict[str, Any]]:
    answer = host.client.get("/api/v1/requests/defaults", headers=HEADERS)
    assert answer.status_code == 200, answer.text
    return {entry["kind"]: entry for entry in answer.json()}


def test_the_admin_reads_and_sets_the_defaults(host: _Host) -> None:
    def put(kind: str, folder: str | None, profile: str | None) -> int:
        body = {"kind": kind, "root_folder_key": folder, "profile_key": profile}
        return host.client.put("/api/v1/requests/defaults", headers=HEADERS, json=body).status_code

    assert put("movie", None, None) == 200
    assert _defaults(host)["movie"] == {
        "kind": "movie",
        "root_folder_key": None,
        "profile_key": None,
        "set_up": False,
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


def test_a_removed_title_stays_listed_without_a_link(host: _Host) -> None:
    _, token = host.person()
    assert _ask(host, token, _film()).status_code == 200
    (target,) = host.held_titles()
    removed = host.client.delete(f"/api/v1/library/{target.owner}/{target.key}", headers=HEADERS)
    assert removed.status_code == 200, removed.text

    (listed,) = host.client.get("/api/v1/requests", headers=HEADERS).json()

    assert (listed["status"], listed["owner"], listed["key"]) == ("removed", None, None)
