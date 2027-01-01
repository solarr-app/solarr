"""API and isolation tests for title exploration and person pages."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import (
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_metadata_providers,
)
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    MetadataCandidate,
    MetadataCastMember,
    MetadataCollectionDetail,
    MetadataCrewMember,
    MetadataExploreQuery,
    MetadataExternalLink,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataPerson,
    MetadataPersonCredit,
    MetadataPersonLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    MetadataTitleExplore,
    PluginManifest,
    ProbeResult,
)

from .conftest import enable_audiobooks, enable_requests, entry_point
from .request_host import PASSWORD

ORIGIN = "http://testserver"
HEADERS = {"X-Api-Key": "api-secret"}
IMAGE = b"\xff\xd8\xff-portrait"
POSTER_URL = "https://images.invalid/poster.jpg"
PORTRAIT_URL = "https://images.invalid/portrait.jpg"
OLD = date(2020, 1, 1)


@dataclass
class _State:
    movies: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    series: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    explores: dict[MetadataKind, MetadataTitleExplore] = field(default_factory=dict)
    people: dict[MetadataIdentifier, MetadataPerson] = field(default_factory=dict)
    explore_error: Exception | None = None
    person_calls: list[MetadataIdentifier] = field(default_factory=list)
    fetched_urls: list[str] = field(default_factory=list)

    def reset(self) -> None:
        vars(self).update(vars(_State()))


_STATE = _State()


class _TmdbExploreStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ok")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        if request.kind is MetadataKind.MOVIE:
            return _STATE.movies.get(request.identifier)
        return None

    def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
        if _STATE.explore_error is not None:
            raise _STATE.explore_error
        return _STATE.explores.get(request.kind)

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        _STATE.person_calls.append(request.identifier)
        return _STATE.people.get(request.identifier)


class _TvdbExploreStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ok")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        return _STATE.series.get(request.identifier)

    def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
        del request
        return _STATE.explores.get(MetadataKind.SERIES)

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        _STATE.person_calls.append(request.identifier)
        return _STATE.people.get(request.identifier)


class _AudibleExploreStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ok")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        del request
        return None

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        _STATE.person_calls.append(request.identifier)
        return _STATE.people.get(request.identifier)


_TMDB_DEF = MetadataProviderDefinition(
    PluginManifest(
        "test.explore-tmdb",
        1,
        "1.0.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "movie",
                "tmdb",
                "explore:movie",
                "explore:series",
                "recommendations:movie",
                "recommendations:series",
                "person:tmdb",
            }
        ),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _TmdbExploreStub,
)
_TVDB_DEF = MetadataProviderDefinition(
    PluginManifest(
        "test.explore-tvdb",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "series", "tvdb", "explore:series", "person:tvdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _TvdbExploreStub,
)
_AUDIBLE_DEF = MetadataProviderDefinition(
    PluginManifest(
        "test.explore-audible",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "audiobook", "audible", "person:audible"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _AudibleExploreStub,
)


def _fetch(url: str) -> tuple[str, bytes]:
    _STATE.fetched_urls.append(url)
    return "image/jpeg", IMAGE


@contextmanager
def _host(tmp_path: Path) -> Generator[TestClient]:
    database = tmp_path / "explore.db"
    enable_requests(database)
    enable_audiobooks(database)
    metadata = discover_metadata_providers(
        (
            entry_point("t", f"{__name__}:_TMDB_DEF", "solarr.metadata_providers"),
            entry_point("s", f"{__name__}:_TVDB_DEF", "solarr.metadata_providers"),
            entry_point("a", f"{__name__}:_AUDIBLE_DEF", "solarr.metadata_providers"),
        )
    )
    plugins = HostPlugins(
        channel=InProcessPluginChannel(),
        metadata_providers=metadata,
        indexers=discover_indexers([]),
        download_clients=discover_download_clients([]),
    )
    app = create_app(database, "api-secret", plugins=plugins, artwork_fetch=_fetch)
    with TestClient(app) as client:
        for key, plugin_id in (
            ("tmdb-1", "test.explore-tmdb"),
            ("tvdb-1", "test.explore-tvdb"),
            ("aud-1", "test.explore-audible"),
        ):
            response = client.post(
                "/api/v1/metadata-providers",
                headers=HEADERS,
                json={
                    "key": key,
                    "name": key,
                    "plugin_id": plugin_id,
                    "config_schema_version": 1,
                    "enabled": True,
                    "configuration": {},
                },
            )
            assert response.status_code in (200, 201), response.text
        client.post(
            "/api/v1/users",
            headers=HEADERS,
            json={"username": "admin", "password": PASSWORD, "role": "admin"},
        )
        movie_folder = client.post(
            "/api/v1/root-folders",
            headers=HEADERS,
            json={"path": str(tmp_path / "movies")},
        )
        assert movie_folder.status_code in (200, 201), movie_folder.text
        series_folder = client.post(
            "/api/v1/root-folders",
            headers=HEADERS,
            json={"path": str(tmp_path / "tv")},
        )
        assert series_folder.status_code in (200, 201), series_folder.text
        profile = client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={"key": "hd", "name": "HD", "groups": [["webdl-1080p"]]},
        )
        assert profile.status_code in (200, 201), profile.text
        for kind, folder in (
            ("movie", movie_folder.json()["path"]),
            ("series", series_folder.json()["path"]),
        ):
            updated = client.put(
                "/api/v1/requests/defaults",
                headers=HEADERS,
                json={
                    "kind": kind,
                    "root_folder_key": folder,
                    "profile_key": profile.json()["key"],
                },
            )
            assert updated.status_code == 200, updated.text
        yield client


def _user(
    client: TestClient, name: str, allowed_kinds: tuple[str, ...]
) -> tuple[int, dict[str, str]]:
    created = client.post(
        "/api/v1/users",
        headers=HEADERS,
        json={
            "username": name,
            "password": PASSWORD,
            "role": "requester",
            "requests": [
                {"kind": kind, "allowed": kind in allowed_kinds, "weekly_limit": 5}
                for kind in ("movie", "series", "audiobook")
            ],
        },
    )
    assert created.status_code == 201, created.text
    user_id = int(created.json()["id"])
    client.cookies.clear()
    signed = client.post("/api/v1/session", json={"username": name, "password": PASSWORD})
    assert signed.status_code == 200, signed.text
    token = client.cookies.get("solarr_session")
    assert token
    client.cookies.clear()
    return user_id, {"Cookie": f"solarr_session={token}", "Origin": ORIGIN}


def test_explore_filters_kinds_sanitizes_links_and_serves_person_portraits(
    tmp_path: Path, any_root_folder: None
) -> None:
    del any_root_folder
    _STATE.reset()
    movie_id = MetadataIdentifier("tmdb", "603")
    _STATE.movies[movie_id] = MetadataResult(
        MetadataKind.MOVIE,
        "The Matrix",
        (movie_id, MetadataIdentifier("imdb", "tt0133093")),
        year=1999,
        digital_release=OLD,
    )
    _STATE.explores[MetadataKind.MOVIE] = MetadataTitleExplore(
        cast=(
            MetadataCastMember(
                MetadataIdentifier("tmdb", "6384"),
                "Keanu Reeves",
                character="Neo",
                image_url=PORTRAIT_URL,
            ),
        ),
        crew=(
            MetadataCrewMember(
                MetadataIdentifier("tmdb", "9340"), "Lana Wachowski", role="Director"
            ),
        ),
        collection=MetadataCollectionDetail(
            "Matrix Collection",
            MetadataIdentifier("tmdb", "2344"),
            items=(
                MetadataCandidate(MetadataKind.MOVIE, movie_id, "The Matrix", year=1999),
                MetadataCandidate(
                    MetadataKind.SERIES, MetadataIdentifier("tvdb", "1"), "Animatrix Show"
                ),
            ),
        ),
        recommendations=(
            MetadataCandidate(
                MetadataKind.MOVIE, MetadataIdentifier("tmdb", "604"), "Reloaded", year=2003
            ),
            MetadataCandidate(
                MetadataKind.SERIES, MetadataIdentifier("tvdb", "2"), "Disallowed Show"
            ),
        ),
        similar=(
            MetadataCandidate(
                MetadataKind.MOVIE,
                MetadataIdentifier("tmdb", "157336"),
                "Interstellar",
                year=2014,
                poster_url=POSTER_URL,
            ),
        ),
        tagline="Welcome to the Real World.",
        budget=63000000,
        revenue=463517383,
        external_links=(
            MetadataExternalLink("bad", "javascript:alert(1)"),
            MetadataExternalLink("tmdb", "https://www.themoviedb.org/movie/603"),
        ),
    )
    _STATE.people[MetadataIdentifier("tmdb", "6384")] = MetadataPerson(
        identifier=MetadataIdentifier("tmdb", "6384"),
        name="Keanu Reeves",
        biography="Actor.",
        image_url=PORTRAIT_URL,
        credits=(
            MetadataPersonCredit(
                MetadataCandidate(MetadataKind.MOVIE, movie_id, "The Matrix", year=1999),
                "cast",
                role="Neo",
                popularity=50.0,
            ),
            MetadataPersonCredit(
                MetadataCandidate(
                    MetadataKind.SERIES, MetadataIdentifier("tvdb", "9"), "Hidden TV Show"
                ),
                "cast",
                role="Self",
            ),
        ),
    )
    _STATE.people[MetadataIdentifier("tvdb", "200")] = MetadataPerson(
        identifier=MetadataIdentifier("tvdb", "200"),
        name="TV Only Actor",
    )
    _STATE.people[MetadataIdentifier("audible", "com:author:Ada")] = MetadataPerson(
        identifier=MetadataIdentifier("audible", "com:author:Ada"),
        name="Ada",
    )

    with _host(tmp_path) as client:
        mia_id, movie_only = _user(client, "mia", ("movie",))
        response = client.get("/api/v1/requests/titles/movie/tmdb/603/explore", headers=movie_only)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["tagline"] == "Welcome to the Real World."
        assert body["budget"] == 63000000
        assert body["cast"][0]["has_image"] is True
        assert body["cast"][0]["namespace"] == "tmdb"
        assert "image_url" not in body["cast"][0]
        # Only allowed movie items survive filtering.
        assert [i["title"] for i in body["collection"]["items"]] == ["The Matrix"]
        assert [i["title"] for i in body["recommendations"]] == ["Reloaded"]
        assert [i["title"] for i in body["similar"]] == ["Interstellar"]
        # Unsafe URLs are stripped and IMDb is merged from metadata.identifiers.
        assert [link["kind"] for link in body["external_links"]] == ["tmdb", "imdb"]

        # Person image is proxied same-origin from the LRU populated by /explore.
        portrait = client.get("/api/v1/requests/people/tmdb/6384/image", headers=movie_only)
        assert portrait.status_code == 200
        assert portrait.headers["content-type"] == "image/jpeg"
        assert portrait.headers["cache-control"] == "private"
        assert portrait.content == IMAGE
        assert _STATE.person_calls == []

        # Movie-only user sees only movie credits on the person page.
        person = client.get("/api/v1/requests/people/tmdb/6384", headers=movie_only)
        assert person.status_code == 200, person.text
        assert [c["title"]["title"] for c in person.json()["credits"]] == ["The Matrix"]

        # Movie-only user gets 404 for tvdb and audible people with zero provider calls.
        _STATE.person_calls.clear()
        assert client.get("/api/v1/requests/people/tvdb/200", headers=movie_only).status_code == 404
        assert (
            client.get(
                "/api/v1/requests/people/audible/com:author:Ada", headers=movie_only
            ).status_code
            == 404
        )
        assert _STATE.person_calls == []

        # Zero-allowance user viewing a past request sees cast names as plain text (no links/images).
        assert (
            client.post(
                "/api/v1/requests",
                headers=movie_only,
                json={"kind": "movie", "namespace": "tmdb", "value": "603", "parts": []},
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/v1/users/{mia_id}",
                headers=HEADERS,
                json={
                    "requests": [
                        {"kind": kind, "allowed": False, "weekly_limit": 5}
                        for kind in ("movie", "series", "audiobook")
                    ]
                },
            ).status_code
            == 200
        )
        revoked = client.get("/api/v1/requests/titles/movie/tmdb/603/explore", headers=movie_only)
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["cast"][0]["namespace"] is None
        assert revoked.json()["cast"][0]["value"] is None
        assert revoked.json()["cast"][0]["has_image"] is False
        assert (
            client.get("/api/v1/requests/people/tmdb/6384/image", headers=movie_only).status_code
            == 404
        )


def test_explore_returns_503_when_all_providers_fail(tmp_path: Path, any_root_folder: None) -> None:
    del any_root_folder
    _STATE.reset()
    movie_id = MetadataIdentifier("tmdb", "603")
    _STATE.movies[movie_id] = MetadataResult(
        MetadataKind.MOVIE, "The Matrix", (movie_id,), year=1999, digital_release=OLD
    )
    _STATE.explore_error = RuntimeError("upstream down")
    with _host(tmp_path) as client:
        _mia_id, mia = _user(client, "mia", ("movie",))
        response = client.get("/api/v1/requests/titles/movie/tmdb/603/explore", headers=mia)
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "source_unavailable"


def test_viewer_explores_and_reads_people_even_when_defaults_are_unset(
    tmp_path: Path, any_root_folder: None
) -> None:
    del any_root_folder
    _STATE.reset()
    movie_id = MetadataIdentifier("tmdb", "603")
    _STATE.movies[movie_id] = MetadataResult(
        MetadataKind.MOVIE, "The Matrix", (movie_id,), year=1999, digital_release=OLD
    )
    _STATE.explores[MetadataKind.MOVIE] = MetadataTitleExplore(
        cast=(
            MetadataCastMember(
                MetadataIdentifier("tmdb", "6384"),
                "Keanu Reeves",
                character="Neo",
                image_url=PORTRAIT_URL,
            ),
        ),
        recommendations=(
            MetadataCandidate(
                MetadataKind.SERIES, MetadataIdentifier("tvdb", "2"), "TV Recommendation"
            ),
        ),
    )
    _STATE.people[MetadataIdentifier("tmdb", "6384")] = MetadataPerson(
        identifier=MetadataIdentifier("tmdb", "6384"),
        name="Keanu Reeves",
        image_url=PORTRAIT_URL,
        credits=(
            MetadataPersonCredit(
                MetadataCandidate(MetadataKind.MOVIE, movie_id, "The Matrix", year=1999),
                "cast",
                role="Neo",
            ),
            MetadataPersonCredit(
                MetadataCandidate(MetadataKind.SERIES, MetadataIdentifier("tvdb", "9"), "TV Show"),
                "cast",
                role="Self",
            ),
        ),
    )
    with _host(tmp_path) as client:
        assert (
            client.put(
                "/api/v1/requests/defaults",
                headers=HEADERS,
                json={"kind": "series", "root_folder_key": None, "profile_key": None},
            ).status_code
            == 200
        )
        client.post(
            "/api/v1/users",
            headers=HEADERS,
            json={"username": "viewer", "password": PASSWORD, "role": "viewer"},
        )
        client.cookies.clear()
        signed = client.post("/api/v1/session", json={"username": "viewer", "password": PASSWORD})
        assert signed.status_code == 200, signed.text
        viewer = {
            "Cookie": f"solarr_session={client.cookies.get('solarr_session')}",
            "Origin": ORIGIN,
        }
        client.cookies.clear()

        explored = client.get("/api/v1/requests/titles/movie/tmdb/603/explore", headers=viewer)
        assert explored.status_code == 200, explored.text
        assert [item["title"] for item in explored.json()["recommendations"]] == [
            "TV Recommendation"
        ]
        person = client.get("/api/v1/requests/people/tmdb/6384", headers=viewer)
        assert person.status_code == 200, person.text
        assert [c["title"]["title"] for c in person.json()["credits"]] == [
            "The Matrix",
            "TV Show",
        ]
        portrait = client.get("/api/v1/requests/people/tmdb/6384/image", headers=viewer)
        assert portrait.status_code == 200 and portrait.content == IMAGE

        # Requester with series allowed but unset does not see series credits or recommendations.
        _mia_id, mia = _user(client, "mia", ("movie", "series"))
        mia_explore = client.get("/api/v1/requests/titles/movie/tmdb/603/explore", headers=mia)
        assert mia_explore.status_code == 200, mia_explore.text
        assert mia_explore.json()["recommendations"] == []
        mia_person = client.get("/api/v1/requests/people/tmdb/6384", headers=mia)
        assert mia_person.status_code == 200, mia_person.text
        assert [c["title"]["title"] for c in mia_person.json()["credits"]] == ["The Matrix"]
