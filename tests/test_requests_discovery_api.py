"""API tests for requester discovery, backdrops, part items, trailer validation, and isolation."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from solarr.accounts.service import RequestAllowance
from solarr_plugin_api import (
    DiscoveryFeed,
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataCollection,
    MetadataCredit,
    MetadataDiscoveryPage,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataRating,
    MetadataResult,
)

from .request_host import PASSWORD
from .test_request_browsing_discovery import (
    DUAL,
    FANART_URL,
    IMAGE,
    OLD,
    POSTER_URL,
    TRAILER_ID,
    DiscoveryHost,
    _film,
    _show,
    discovery_host,
)

ORIGIN = "http://testserver"
HEADERS = {"X-Api-Key": "api-secret"}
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


@pytest.fixture
def host(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> Generator[DiscoveryHost]:
    with discovery_host(tmp_path, monkeypatch) as started:
        yield started


def _as(token: str) -> dict[str, str]:
    return {"Cookie": f"solarr_session={token}", "Origin": ORIGIN}


def _sign_in(client: TestClient, username: str) -> str:
    client.cookies.clear()
    response = client.post("/api/v1/session", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    token = client.cookies.get("solarr_session")
    assert token
    client.cookies.clear()
    return token


def _assert_no_remote_urls(payload: object) -> None:
    if isinstance(payload, str):
        lowered = payload.lower()
        assert "http://" not in lowered and "https://" not in lowered, payload
    elif isinstance(payload, dict):
        for key, value in cast("dict[str, object]", payload).items():
            _assert_no_remote_urls(key)
            _assert_no_remote_urls(value)
    elif isinstance(payload, list):
        for item in cast("list[object]", payload):
            _assert_no_remote_urls(item)


def _field_names(payload: object) -> set[str]:
    if isinstance(payload, dict):
        entries = cast("dict[str, object]", payload)
        return set(entries) | {name for value in entries.values() for name in _field_names(value)}
    if isinstance(payload, list):
        return {name for item in cast("list[object]", payload) for name in _field_names(item)}
    return set()


def _seed_breaking_bad(host: DiscoveryHost) -> tuple[MetadataIdentifier, MetadataIdentifier, str]:
    tmdb_id = MetadataIdentifier("tmdb", "1396")
    tvdb_id = MetadataIdentifier("tvdb", "81189")
    show = _show(
        "81189",
        "Breaking Bad",
        certification="TV-MA",
        status="Ended",
        network="AMC",
        ratings=(MetadataRating("tvdb", 9.5, 4200),),
        genres=("Drama", "Crime"),
        runtime_minutes=47,
        overview="A chemistry teacher turns to cooking meth.",
    )
    DUAL.tvdb_series[tvdb_id] = show
    DUAL.tmdb_bridges[tmdb_id] = MetadataBridgeResult(
        "Breaking Bad",
        (tmdb_id, tvdb_id, MetadataIdentifier("imdb", "tt0903747")),
        year=2008,
        overview="A chemistry teacher turns to cooking meth.",
        images=(MetadataImage("poster", POSTER_URL), MetadataImage("fanart", FANART_URL)),
        trailer_id=TRAILER_ID,
        network="AMC",
        status="Ended",
    )
    DUAL.tmdb_pages[(MetadataKind.SERIES, DiscoveryFeed.TRENDING, 1)] = MetadataDiscoveryPage(
        (
            MetadataCandidate(
                MetadataKind.SERIES,
                tmdb_id,
                "Breaking Bad",
                year=2008,
                overview="Chemistry teacher turns chemist.",
                poster_url=POSTER_URL,
                backdrop_url=FANART_URL,
                rating=9.2,
            ),
        ),
        has_more=True,
    )
    DUAL.tvdb_candidates = [
        MetadataCandidate(
            MetadataKind.SERIES,
            tvdb_id,
            "Breaking Bad",
            year=2008,
            poster_url=POSTER_URL,
            backdrop_url=FANART_URL,
            rating=9.5,
        )
    ]
    return tmdb_id, tvdb_id, host.seasons(show)[1]


def test_discovered_tmdb_series_request_dedupes_with_tvdb_and_leaks_no_urls(
    host: DiscoveryHost,
) -> None:
    _, _, season_1 = _seed_breaking_bad(host)
    user, token = host.person(series=2)

    discover_resp = host.client.get(
        "/api/v1/requests/discover?feed=trending&kind=series&page=1", headers=_as(token)
    )
    assert discover_resp.status_code == 200, discover_resp.text
    discover = discover_resp.json()
    _assert_no_remote_urls(discover)
    assert not _field_names(discover) & _LIBRARY_FIELDS
    assert discover["has_more"] is True
    assert discover["unsupported_kinds"] == []
    assert discover["unavailable_kinds"] == []
    (card,) = discover["items"]
    assert (
        card["kind"],
        card["namespace"],
        card["value"],
        card["rating"],
        card["has_poster"],
        card["has_backdrop"],
        card["request_status"],
        card["holding"],
    ) == ("series", "tmdb", "1396", 9.2, True, True, None, None)

    detail_resp = host.client.get("/api/v1/requests/titles/series/tmdb/1396", headers=_as(token))
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    _assert_no_remote_urls(detail)
    assert not _field_names(detail) & _LIBRARY_FIELDS
    assert detail["requestable"] is True
    assert detail["has_backdrop"] is True
    assert detail["trailer_id"] == TRAILER_ID
    assert detail["certification"] == "TV-MA"
    assert detail["status"] == "Ended"
    assert detail["network"] == "AMC"
    assert detail["rating"] == 9.5
    assert detail["rating_votes"] == 4200

    backdrop_resp = host.client.get(
        "/api/v1/requests/titles/series/tmdb/1396/backdrop", headers=_as(token)
    )
    assert backdrop_resp.status_code == 200
    assert backdrop_resp.content == IMAGE
    assert backdrop_resp.headers["content-type"] == "image/jpeg"
    assert backdrop_resp.headers["cache-control"] == "private"
    assert "Cookie" in backdrop_resp.headers["vary"]

    part_items_resp = host.client.get(
        f"/api/v1/requests/titles/series/tmdb/1396/parts/{season_1}/items",
        headers=_as(token),
    )
    assert part_items_resp.status_code == 200, part_items_resp.text
    items = part_items_resp.json()
    _assert_no_remote_urls(items)
    assert [item["code"] for item in items] == ["S01E01", "S01E02"]
    assert items[0] == {
        "code": "S01E01",
        "number": 1,
        "title": "Episode S1E1",
        "air_date": "2001-01-01",
        "runtime_minutes": 45,
        "overview": "Overview S1E1",
        "has_image": True,
    }
    # The host serves the still itself; an episode without one, or not listed, has none.
    images = [
        host.client.get(
            f"/api/v1/requests/titles/series/tmdb/1396/parts/{season_1}/items/{code}/image",
            headers=_as(token),
        )
        for code in ("S01E01", "S01E02", "S09E09")
    ]
    assert [answer.status_code for answer in images] == [200, 404, 404]
    assert images[0].content == IMAGE
    assert images[0].headers["cache-control"] == "private"

    first = host.client.post(
        "/api/v1/requests",
        headers=_as(token),
        json={"kind": "series", "namespace": "tmdb", "value": "1396", "parts": [season_1]},
    )
    assert first.status_code == 200, first.text
    _assert_no_remote_urls(first.json())
    (first_row,) = first.json()
    assert len(host.held_titles()) == 1
    (target,) = host.held_titles()

    # Their list tells of it from what was stored, without asking a source.
    (mine,) = host.client.get("/api/v1/requests/mine", headers=_as(token)).json()
    assert mine["overview"] == "A chemistry teacher turns to cooking meth."
    assert mine["has_poster"] is True
    poster = host.client.get(
        f"/api/v1/requests/titles/{mine['kind']}/{mine['namespace']}/{mine['value']}/poster",
        headers=_as(token),
    )
    assert (poster.status_code, poster.content) == (200, IMAGE)
    # In the library its episodes are told of from the metadata stored with it.
    library = f"/api/v1/library/{target.owner}/{target.key}"
    told = host.client.get(f"{library}/descriptions", headers=HEADERS)
    assert told.status_code == 200, told.text
    _assert_no_remote_urls(told.json())
    with_image = next(row for row in told.json() if row["has_image"])
    without = next(row for row in told.json() if not row["has_image"])
    assert with_image["overview"].startswith("Overview S")
    still = host.client.get(f"{library}/items/{with_image['item']}/image", headers=HEADERS)
    assert (still.status_code, still.content) == (200, IMAGE)
    for item in (without["item"], "no-such-item"):
        missing = host.client.get(f"{library}/items/{item}/image", headers=HEADERS)
        assert missing.status_code == 404
    assert host.client.get("/api/v1/library/tv/none/descriptions", headers=HEADERS).json() == []
    meta_record = host.runtime.target_metadata.get(target)
    assert meta_record is not None
    assert meta_record.provider_instance_key == "tvdb-main"
    assert meta_record.result.identifiers == (MetadataIdentifier("tvdb", "81189"),)

    second = host.client.post(
        "/api/v1/requests",
        headers=_as(token),
        json={"kind": "series", "namespace": "tvdb", "value": "81189", "parts": [season_1]},
    )
    assert second.status_code == 200, second.text
    (second_row,) = second.json()
    assert second_row["id"] == first_row["id"]
    assert len(host.held_titles()) == 1
    series_quota = next(
        entry for entry in host.runtime.title_requests.remaining(user) if entry.kind == "series"
    )
    assert series_quota.left == 1

    search_resp = host.client.get(
        "/api/v1/requests/search?kind=all&term=Breaking", headers=_as(token)
    )
    assert search_resp.status_code == 200, search_resp.text
    found = search_resp.json()
    _assert_no_remote_urls(found)
    assert len(found) == 1
    assert found[0]["request_status"] == "not_found_yet"
    assert found[0]["has_backdrop"] is True


def test_discover_reports_unsupported_and_unavailable_kinds_and_search_kind_all(
    host: DiscoveryHost,
) -> None:
    film = MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", "10"),
        "Star Movie",
        year=2025,
        poster_url=POSTER_URL,
        backdrop_url=FANART_URL,
        rating=8.3,
    )
    show = MetadataCandidate(
        MetadataKind.SERIES,
        MetadataIdentifier("tmdb", "20"),
        "Star Series",
        year=2025,
        poster_url=POSTER_URL,
        backdrop_url=FANART_URL,
        rating=8.8,
    )
    DUAL.tmdb_pages[(MetadataKind.MOVIE, DiscoveryFeed.POPULAR, 1)] = MetadataDiscoveryPage(
        (film,), has_more=False
    )
    DUAL.tmdb_pages[(MetadataKind.SERIES, DiscoveryFeed.POPULAR, 1)] = MetadataDiscoveryPage(
        (show,), has_more=True
    )
    DUAL.tmdb_candidates = [film]
    DUAL.tvdb_candidates = [show]
    _, token = host.person()

    discover_resp = host.client.get(
        "/api/v1/requests/discover?feed=popular&kind=all&page=1", headers=_as(token)
    )
    assert discover_resp.status_code == 200, discover_resp.text
    discover = discover_resp.json()
    _assert_no_remote_urls(discover)
    assert [item["kind"] for item in discover["items"]] == ["movie", "series"]
    assert discover["has_more"] is True
    # Audible stub does not declare browse:audiobook.
    assert discover["unsupported_kinds"] == ["audiobook"]
    assert discover["unavailable_kinds"] == []

    search_resp = host.client.get("/api/v1/requests/search?kind=all&term=Star", headers=_as(token))
    assert search_resp.status_code == 200, search_resp.text
    found = search_resp.json()
    _assert_no_remote_urls(found)
    assert [item["kind"] for item in found] == ["movie", "series"]
    assert [item["rating"] for item in found] == [8.3, 8.8]
    assert [item["has_backdrop"] for item in found] == [True, True]

    DUAL.tmdb_browse_failure = RuntimeError("secret outage token")
    degraded_resp = host.client.get(
        "/api/v1/requests/discover?feed=top_rated&kind=all", headers=_as(token)
    )
    assert degraded_resp.status_code == 200, degraded_resp.text
    degraded = degraded_resp.json()
    assert degraded["items"] == []
    assert degraded["has_more"] is False
    assert degraded["unsupported_kinds"] == ["audiobook"]
    assert set(degraded["unavailable_kinds"]) == {"movie", "series"}
    assert "secret outage token" not in degraded_resp.text


def test_multiple_explicit_kinds_filter_discover_and_search(host: DiscoveryHost) -> None:
    film = MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", "101"),
        "Star Movie",
        year=2025,
    )
    show = MetadataCandidate(
        MetadataKind.SERIES,
        MetadataIdentifier("tmdb", "202"),
        "Star Show",
        year=2025,
    )
    DUAL.tmdb_pages[(MetadataKind.MOVIE, DiscoveryFeed.TRENDING, 1)] = MetadataDiscoveryPage(
        (film,), has_more=False
    )
    DUAL.tmdb_pages[(MetadataKind.SERIES, DiscoveryFeed.TRENDING, 1)] = MetadataDiscoveryPage(
        (show,), has_more=False
    )
    DUAL.tmdb_candidates = [film]
    DUAL.tvdb_candidates = [show]
    _, token = host.person()

    discover_resp = host.client.get(
        "/api/v1/requests/discover?feed=trending&kind=series&kind=movie&page=1",
        headers=_as(token),
    )
    assert discover_resp.status_code == 200, discover_resp.text
    discover = discover_resp.json()
    assert [item["kind"] for item in discover["items"]] == ["movie", "series"]
    # Audiobook was not requested, so it is not listed as unsupported.
    assert discover["unsupported_kinds"] == []
    assert discover["unavailable_kinds"] == []

    search_resp = host.client.get(
        "/api/v1/requests/search?kind=movie&kind=series&term=Star",
        headers=_as(token),
    )
    assert search_resp.status_code == 200, search_resp.text
    assert [item["kind"] for item in search_resp.json()] == ["movie", "series"]

    # Combining 'all' with a specific kind is invalid.
    mixed = host.client.get("/api/v1/requests/discover?kind=all&kind=movie", headers=_as(token))
    assert mixed.status_code == 422, mixed.text

    # Including a disallowed kind refuses the whole request with 404.
    movie_only = host.runtime.accounts.create(
        "movieonly",
        PASSWORD,
        "requester",
        requests=[
            RequestAllowance("movie", True, None),
            RequestAllowance("series", False, None),
            RequestAllowance("audiobook", False, None),
        ],
    )
    movie_only_token = host.runtime.accounts.open_session(movie_only.id)
    disallowed = host.client.get(
        "/api/v1/requests/discover?kind=movie&kind=series", headers=_as(movie_only_token)
    )
    assert disallowed.status_code == 404, disallowed.text


def test_unbridgeable_tmdb_series_is_read_only_and_bridge_failure_is_503(
    host: DiscoveryHost,
) -> None:
    unmatched = MetadataIdentifier("tmdb", "99999")
    DUAL.tmdb_bridges[unmatched] = MetadataBridgeResult(
        "Unmatched Show",
        (unmatched,),
        year=2026,
        overview="No TVDB match yet.",
        genres=("Sci-Fi",),
        runtime_minutes=52,
        rating=8.0,
        rating_votes=17,
        images=(MetadataImage("poster", POSTER_URL), MetadataImage("fanart", FANART_URL)),
        trailer_id=TRAILER_ID,
        network="Apple TV+",
        status="Upcoming",
    )
    _, token = host.person()

    detail_resp = host.client.get("/api/v1/requests/titles/series/tmdb/99999", headers=_as(token))
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    _assert_no_remote_urls(detail)
    assert detail["requestable"] is False
    assert detail["has_backdrop"] is True
    assert detail["trailer_id"] == TRAILER_ID
    assert detail["network"] == "Apple TV+"
    assert detail["status"] == "Upcoming"
    assert detail["rating"] == 8.0
    assert detail["rating_votes"] == 17
    assert detail["parts"] == []

    items_resp = host.client.get(
        "/api/v1/requests/titles/series/tmdb/99999/parts/season-1/items", headers=_as(token)
    )
    assert items_resp.status_code == 200 and items_resp.json() == []

    refused = host.client.post(
        "/api/v1/requests",
        headers=_as(token),
        json={"kind": "series", "namespace": "tmdb", "value": "99999"},
    )
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "not_requestable"

    DUAL.tmdb_bridge_failure = RuntimeError("bridge secret leak")
    for path in (
        "/api/v1/requests/titles/series/tmdb/55555",
        "/api/v1/requests/titles/series/tmdb/55555/backdrop",
        "/api/v1/requests/titles/series/tmdb/55555/parts/season-1/items",
    ):
        failed = host.client.get(path, headers=_as(token))
        assert failed.status_code == 503, (path, failed.text)
        assert failed.json() == {"detail": {"code": "source_unavailable"}}
        assert "bridge secret leak" not in failed.text


@pytest.mark.parametrize(
    "bad_trailer",
    [
        "",
        "short",
        "twelvechars!",
        "123456789012",
        "abcdefghijk\n",
        "javascript:alert(1)",
        "../embed/xx",
        "abc defghij",
    ],
)
def test_invalid_trailer_id_is_dropped_to_none(host: DiscoveryHost, bad_trailer: str) -> None:
    film = _film(101, trailer_id=bad_trailer)
    DUAL.tmdb_movies[film.identifiers[0]] = film
    _, token = host.person()

    response = host.client.get("/api/v1/requests/titles/movie/tmdb/101", headers=_as(token))
    assert response.status_code == 200, response.text
    assert response.json()["trailer_id"] is None


def test_extended_movie_and_audiobook_detail_fields(host: DiscoveryHost) -> None:
    film = _film(
        202,
        certification="PG-13",
        status="Released",
        studio="Legendary Pictures",
        trailer_id="dQw4w9WgXcQ",
        ratings=(MetadataRating("tmdb", 8.5, 9876),),
        collection=MetadataCollection("Dune Collection", MetadataIdentifier("tmdb", "726871")),
        theatrical_release=date(2024, 3, 1),
        digital_release=date(2024, 4, 16),
        physical_release=date(2024, 5, 14),
        website="https://dune.example.invalid",
    )
    DUAL.tmdb_movies[film.identifiers[0]] = film
    book = MetadataResult(
        MetadataKind.AUDIOBOOK,
        "Project Hail Mary",
        (MetadataIdentifier("audible", "us:B08G9PRS1K"),),
        year=2021,
        release_date=OLD,
        publisher="Audible Studios",
        abridged=False,
        collection=MetadataCollection(
            "Lone Astronauts", MetadataIdentifier("audible", "us:B0SERIES01"), position="2"
        ),
        ratings=(MetadataRating("audible", 0.0, 0),),
        credits=(
            MetadataCredit("author", "Andy Weir"),
            MetadataCredit("narrator", "Ray Porter"),
        ),
    )
    DUAL.audible_books[book.identifiers[0]] = book
    _, token = host.person()

    movie_detail = host.client.get(
        "/api/v1/requests/titles/movie/tmdb/202", headers=_as(token)
    ).json()
    _assert_no_remote_urls(movie_detail)
    assert movie_detail["certification"] == "PG-13"
    assert movie_detail["status"] == "Released"
    assert movie_detail["studio"] == "Legendary Pictures"
    assert movie_detail["publisher"] is None
    assert movie_detail["network"] is None
    assert movie_detail["abridged"] is None
    assert movie_detail["rating"] == 8.5
    assert movie_detail["rating_votes"] == 9876
    assert movie_detail["collection_title"] == "Dune Collection"
    assert movie_detail["collection_position"] is None
    assert movie_detail["theatrical_release"] == "2024-03-01"
    assert movie_detail["digital_release"] == "2024-04-16"
    assert movie_detail["physical_release"] == "2024-05-14"
    assert movie_detail["trailer_id"] == "dQw4w9WgXcQ"

    book_detail = host.client.get(
        "/api/v1/requests/titles/audiobook/audible/us:B08G9PRS1K", headers=_as(token)
    ).json()
    _assert_no_remote_urls(book_detail)
    assert book_detail["publisher"] == "Audible Studios"
    assert book_detail["abridged"] is False
    assert book_detail["collection_title"] == "Lone Astronauts"
    assert book_detail["collection_position"] == "2"
    assert book_detail["authors"] == ["Andy Weir"]
    assert book_detail["narrators"] == ["Ray Porter"]
    assert book_detail["rating"] is None
    assert book_detail["rating_votes"] is None


def test_new_routes_enforce_permissions_requests_off_and_bounds(host: DiscoveryHost) -> None:
    _seed_breaking_bad(host)
    user_id, requester_token = host.person("sam")
    host.runtime.accounts.update(
        user_id,
        requests=[
            RequestAllowance("movie", True, None),
            RequestAllowance("series", True, None),
        ],
    )
    host.runtime.accounts.create("viewer", PASSWORD, "viewer")
    host.runtime.accounts.create("editor", PASSWORD, "editor")
    admin_token = _sign_in(host.client, "admin")
    viewer_token = _sign_in(host.client, "viewer")
    editor_token = _sign_in(host.client, "editor")

    new_paths = (
        "/api/v1/requests/discover?feed=trending&kind=all&page=1",
        "/api/v1/requests/search?kind=all&term=Breaking",
        "/api/v1/requests/titles/series/tmdb/1396/backdrop",
        "/api/v1/requests/titles/series/tmdb/1396/parts/season-1/items",
    )

    for path in new_paths:
        assert host.client.get(path, headers={"Origin": ORIGIN}).status_code == 401, path
        for name, headers in (
            ("admin", _as(admin_token)),
            ("viewer", _as(viewer_token)),
            ("editor", _as(editor_token)),
        ):
            allowed = host.client.get(path, headers=headers)
            assert allowed.status_code == 200, (name, path, allowed.text)
        refused = host.client.get(path, headers=HEADERS)
        assert refused.status_code == 403, ("api-key", path, refused.text)
        assert isinstance(refused.json()["detail"], str), ("api-key", path, refused.json())

    for bad_path in (
        "/api/v1/requests/discover?page=0",
        "/api/v1/requests/discover?page=51",
        "/api/v1/requests/discover?feed=bogus",
        "/api/v1/requests/discover?kind=" + "k" * 33,
        "/api/v1/requests/titles/series/tmdb/1396/parts/" + "p" * 65 + "/items",
    ):
        assert host.client.get(bad_path, headers=_as(requester_token)).status_code == 422, bad_path

    # Disable requests: Requesters get 403 requests_off; viewers/editors keep browsing; api-key gets plain 403.
    switched = host.client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": False})
    assert switched.status_code == 200
    for path in new_paths:
        off = host.client.get(path, headers=_as(requester_token))
        assert off.status_code == 403, ("requester", path, off.text)
        assert off.json()["detail"]["code"] == "requests_off", ("requester", path, off.json())

        for name, headers in (("viewer", _as(viewer_token)), ("editor", _as(editor_token))):
            allowed = host.client.get(path, headers=headers)
            assert allowed.status_code == 200, (name, path, allowed.text)

        off_key = host.client.get(path, headers=HEADERS)
        assert off_key.status_code == 403, (path, off_key.text)
        assert isinstance(off_key.json()["detail"], str), (path, off_key.json())


def test_viewer_and_editor_browse_unset_kinds_and_viewer_sees_holdings_and_episodes(
    host: DiscoveryHost,
) -> None:
    _, tvdb_id, season_1 = _seed_breaking_bad(host)
    target = host.runtime.discovery.add(
        "series",
        tvdb_id,
        root_folder_key="/library",
        profile_key="web",
        monitored=True,
    ).target
    host.has_file(target, "S01E01")
    host.runtime.title_requests.defaults.set("series", root_folder_key=None, profile_key=None)
    host.runtime.media_types.switch("audiobook", on=False)

    _, requester_token = host.person("sam")
    host.runtime.accounts.create("viewer", PASSWORD, "viewer")
    host.runtime.accounts.create("editor", PASSWORD, "editor")
    viewer_token = _sign_in(host.client, "viewer")
    editor_token = _sign_in(host.client, "editor")

    for name, token in (("viewer", viewer_token), ("editor", editor_token)):
        discover = host.client.get(
            "/api/v1/requests/discover?feed=trending&kind=series&page=1", headers=_as(token)
        )
        assert discover.status_code == 200, (name, discover.text)
        assert [item["value"] for item in discover.json()["items"]] == ["1396"]

        search = host.client.get(
            "/api/v1/requests/search?kind=series&term=Breaking", headers=_as(token)
        )
        assert search.status_code == 200, (name, search.text)
        assert len(search.json()) == 1

        detail = host.client.get("/api/v1/requests/titles/series/tmdb/1396", headers=_as(token))
        assert detail.status_code == 200, (name, detail.text)
        body = detail.json()
        assert body["requestable"] is True
        assert body["holding"] == {
            "status": "partly_available",
            "so_far": False,
            "files": 1,
            "items": 5,
        }
        assert body["parts"][0]["holding"] == {
            "status": "partly_available",
            "so_far": False,
            "files": 1,
            "items": 2,
        }

        items = host.client.get(
            f"/api/v1/requests/titles/series/tmdb/1396/parts/{season_1}/items",
            headers=_as(token),
        )
        assert items.status_code == 200, (name, items.text)
        assert [item["code"] for item in items.json()] == ["S01E01", "S01E02"]

        for art_path in (
            "/api/v1/requests/titles/series/tmdb/1396/poster",
            "/api/v1/requests/titles/series/tmdb/1396/backdrop",
            f"/api/v1/requests/titles/series/tmdb/1396/parts/{season_1}/items/S01E01/image",
        ):
            art = host.client.get(art_path, headers=_as(token))
            assert art.status_code == 200, (name, art_path, art.text)
            assert art.content == IMAGE

        # Disabled kind remains hidden even for discover.browse roles.
        assert (
            host.client.get(
                "/api/v1/requests/search?kind=audiobook&term=Book", headers=_as(token)
            ).status_code
            == 404
        )

    # Requester cannot browse or open an unset kind even if allowed.
    for path in (
        "/api/v1/requests/discover?feed=trending&kind=series&page=1",
        "/api/v1/requests/search?kind=series&term=Breaking",
        "/api/v1/requests/titles/series/tmdb/1396",
    ):
        assert host.client.get(path, headers=_as(requester_token)).status_code == 404, path
