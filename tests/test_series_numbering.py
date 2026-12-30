"""How a series is numbered: the choice, the proposal from metadata and the review (ADR-0098)."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    TvModule,
    TvRecord,
)
from solarr.media.tv_anime import looks_like_anime
from solarr_parser import InterpretationShape
from solarr_plugin_api import MetadataIdentifier, MetadataResult

from .request_host import HEADERS, Host, a_film, a_show, known, running_host


@pytest.fixture
def host(tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch) -> Generator[Host]:
    with running_host(tmp_path, monkeypatch) as started:
        yield started


def anime(number: int = 900, title: str = "The Show") -> MetadataResult:
    return replace(
        a_show(),
        title=title,
        identifiers=(MetadataIdentifier("tvdb", str(number)),),
        genres=("Animation",),
        original_language="ja",
    )


@pytest.mark.parametrize(
    ("genres", "language", "expected"),
    (
        # TVDB and TVmaze name the genre, whatever the language they state.
        (("Drama", "Anime"), "", True),
        (("anime",), "en", True),
        # TMDB says only "Animation"; providers state a code or the name.
        (("Animation",), "ja", True),
        (("ANIMATION",), "jpn", True),
        (("Animation",), "Japanese", True),
        (("Animation",), "en", False),
        (("Animation",), "", False),
        (("Drama",), "ja", False),
        ((), "ja", False),
    ),
)
def test_what_metadata_describes_as_anime(
    genres: tuple[str, ...], language: str, expected: bool
) -> None:
    metadata = replace(a_show(), genres=genres, original_language=language)

    assert looks_like_anime(metadata) is expected


@pytest.mark.parametrize(
    ("shape", "current", "suggested"),
    (
        (None, "standard", "anime"),
        (InterpretationShape.SEASON_EPISODE, "standard", "anime"),
        (InterpretationShape.UNNUMBERED, "standard", "anime"),
        (InterpretationShape.DATED_EPISODE, "daily", "anime"),
        (InterpretationShape.ABSOLUTE_EPISODE, "anime", None),
    ),
)
def test_the_module_reads_a_stored_shape_and_suggests_only_a_change(
    shape: InterpretationShape | None, current: str, suggested: str | None
) -> None:
    target = LibraryTarget("tv", "show")
    record = TvRecord(
        target,
        "Show",
        (),
        (EpisodeRecord(MediaItem(target, "s01e01"), 1, 1),),
        preferred_shape=shape,
    )
    module = TvModule("tv", (record,))

    read = module.numbering(target, anime())
    assert (read.current, read.suggested) == (current, suggested)
    assert read.choices == ("standard", "daily", "anime")
    assert module.numbering(target, a_show()).suggested is None
    assert module.numbering(target, None).suggested is None


def _add(host: Host, metadata: MetadataResult, **body: object) -> Any:
    identifier = known(metadata)
    return host.client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": metadata.kind.value,
            "namespace": identifier.namespace,
            "id": identifier.value,
            "root_folder": "/library",
            "profile": "web",
            **body,
        },
    )


def _added(host: Host, metadata: MetadataResult, **body: object) -> str:
    answer = _add(host, metadata, **body)
    assert answer.status_code == 201, answer.text
    return str(answer.json()["target"])


def _read(host: Host, target: str) -> dict[str, Any]:
    answer = host.client.get(f"/api/v1/library/{target}", headers=HEADERS)
    assert answer.status_code == 200, answer.text
    return cast("dict[str, Any]", answer.json())


def _current(host: Host, target: str) -> str:
    return str(_read(host, target)["numbering"]["current"])


def _search_kinds(host: Host, target: str) -> set[str]:
    owner, _, key = target.partition("/")
    held = LibraryTarget(owner, key)
    module = host.runtime.library.tv_module("tv", host.runtime.naming.values("tv"))
    return {query.kind for query in module.search_queries(module.expand(held)[1:2])}


def test_an_add_takes_the_numbering_stated_else_what_its_metadata_suggests(host: Host) -> None:
    proposed = _added(host, anime(900, "Proposed"))
    plain = _added(host, replace(a_show(), identifiers=(MetadataIdentifier("tvdb", "901"),)))
    stated = _added(host, anime(902, "Stated"), numbering="standard")
    daily = _added(host, replace(anime(903, "Daily"), genres=()), numbering="daily")

    assert _current(host, proposed) == "anime"
    assert _current(host, plain) == "standard"
    assert _current(host, stated) == "standard"
    assert _current(host, daily) == "daily"
    # What the numbering is for: an indexer's anime categories are asked.
    assert _search_kinds(host, proposed) == {"anime"}
    assert _search_kinds(host, plain) == {"tv"}


def test_a_requested_series_gets_the_proposal(host: Host) -> None:
    _, token = host.person()
    show = anime()

    (request,) = host.request(token, show, host.seasons(show)[1])

    assert request.target is not None
    assert _current(host, f"{request.target.owner}/{request.target.key}") == "anime"


def test_a_numbering_a_kind_does_not_offer_is_refused_before_anything_lands(host: Host) -> None:
    unknown = _add(host, anime(), numbering="weekly")
    movie = _add(host, a_film(), numbering="anime")

    assert (unknown.status_code, movie.status_code) == (422, 422)
    assert unknown.json()["detail"] == "numbering must be one of: standard, daily, anime"
    assert movie.json()["detail"] == "a movie has no choice of numbering"
    assert host.client.get("/api/v1/library", headers=HEADERS).json()["items"] == []


def test_a_numbering_is_edited_on_its_own(host: Host) -> None:
    series = _added(host, a_show())
    movie = _added(host, a_film())

    def put(target: str, numbering: str) -> Any:
        return host.client.put(
            f"/api/v1/library/{target}/numbering", headers=HEADERS, json={"numbering": numbering}
        )

    before = _read(host, series)
    edited = put(series, "anime")
    assert edited.status_code == 200, edited.text
    assert edited.json()["numbering"] == {
        "current": "anime",
        "choices": ["standard", "daily", "anime"],
        "suggested": None,
    }
    assert {**_read(host, series), "numbering": before["numbering"]} == before
    assert _search_kinds(host, series) == {"anime"}

    assert put(series, "weekly").status_code == 422
    assert put("tv/absent", "anime").status_code == 404
    assert _read(host, movie)["numbering"] is None
    assert put(movie, "anime").status_code == 422
    assert _current(host, series) == "anime"
    assert put(series, "standard").json()["numbering"]["current"] == "standard"
    assert _search_kinds(host, series) == {"tv"}


def test_a_held_series_keeps_its_numbering_and_is_offered_for_review(host: Host) -> None:
    """Metadata that starts to name a series anime changes nothing by itself."""

    show = a_show()
    target = _added(host, show)
    other = _added(host, replace(a_show(), identifiers=(MetadataIdentifier("tvdb", "901"),)))
    movie = _added(host, a_film())

    def review(**filters: str) -> list[str]:
        answer = host.client.get(
            "/api/v1/library", headers=HEADERS, params={"numbering_suggested": "true", **filters}
        )
        assert answer.status_code == 200, answer.text
        assert answer.json()["total"] == len(answer.json()["items"])
        return [row["target"] for row in answer.json()["items"]]

    assert review() == []
    known(replace(show, genres=("Anime",)))
    assert host.client.post(f"/api/v1/library/{target}/refresh", headers=HEADERS).status_code == 200

    assert _read(host, target)["numbering"] == {
        "current": "standard",
        "choices": ["standard", "daily", "anime"],
        "suggested": "anime",
    }
    assert review() == [target]
    assert review(kind="movie") == []

    edit = host.client.post(
        "/api/v1/library/bulk-edit",
        headers=HEADERS,
        json={"targets": [target, other, movie], "numbering": "anime", "monitored": False},
    ).json()

    assert (edit["applied"], edit["failed"]) == (2, 1)
    (refused,) = [row for row in edit["outcomes"] if not row["applied"]]
    assert refused == {
        "target": movie,
        "applied": False,
        "error": "this title has no choice of numbering",
    }
    assert (_current(host, target), _current(host, other)) == ("anime", "anime")
    assert _read(host, target)["monitored"] is False
    # A title refused for its numbering is left as it was altogether.
    assert _read(host, movie)["monitored"] is True
    assert review() == []


def test_a_refresh_and_a_full_update_keep_the_choice(host: Host) -> None:
    show = anime()
    target = _added(host, show, numbering="daily")
    key = target.partition("/")[2]

    assert host.client.post(f"/api/v1/library/{target}/refresh", headers=HEADERS).status_code == 200
    assert _current(host, target) == "daily"

    def update(**stated: object) -> None:
        held = host.client.get(f"/api/v1/series/{key}", headers=HEADERS).json()
        body = {
            "key": key,
            "title": held["title"],
            "episodes": [
                {name: episode[name] for name in ("key", "season", "number")}
                for episode in held["episodes"]
            ],
            **stated,
        }
        answer = host.client.put(f"/api/v1/series/{key}", headers=HEADERS, json=body)
        assert answer.status_code == 200, answer.text

    update()
    assert _current(host, target) == "daily"
    update(preferred_shape="absolute-episode")
    assert _current(host, target) == "anime"
    update(preferred_shape=None)
    assert _current(host, target) == "standard"


@pytest.mark.parametrize(
    ("change", "reason"),
    (
        (
            {"numbering": "anime", "profile": "gone"},
            "unknown quality profile: 'gone'; video quality profiles: 'web'",
        ),
        (
            {"numbering": "weekly", "profile": None},
            "numbering must be one of: standard, daily, anime",
        ),
    ),
)
def test_a_title_a_bulk_edit_reports_as_failed_is_left_as_it_was(
    host: Host, change: dict[str, object], reason: str
) -> None:
    target = _added(host, a_show())
    before = _read(host, target)

    edit = host.client.post(
        "/api/v1/library/bulk-edit",
        headers=HEADERS,
        json={"targets": [target], "monitored": False, **change},
    ).json()

    assert edit["outcomes"] == [{"target": target, "applied": False, "error": reason}]
    assert _read(host, target) == before
