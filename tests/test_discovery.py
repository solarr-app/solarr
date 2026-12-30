"""Phase 3.3 unified metadata search and add, over the native API surface.

The web client's add journey is exactly these two operations: one search that
does not care whether the answer is a film or a series, and one add that commits
whichever was chosen. Both are driven through HTTP rather than in isolation,
because the generated client is generated from the routes.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.library.discovery import MAX_SEARCH_RESULTS, DiscoveryService, KindBinding
from solarr.media import EpisodeChoice, LibraryTarget, chosen_episode
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.metadata import MetadataProviderService, NoMetadataSource
from solarr.plugins.registry import HostPlugins, discover_metadata_providers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    EpisodeMetadata,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataQuery,
    MetadataResult,
)
from tests.test_metadata_provider_conformance import _TvdbHandler

from .conftest import enable_audiobooks, entry_point, serve

HEADERS = {"X-Api-Key": "api-secret"}

PROFILE: dict[str, Any] = {
    "key": "web",
    "name": "Web",
    "groups": [["webdl-1080p"]],
}


def _provider() -> Any:
    return entry_point(
        "controlled-metadata",
        "tests.discovery_provider:definition",
        "solarr.metadata_providers",
    )


@pytest.fixture
def client(tmp_path: Path, any_root_folder: None) -> Any:
    """A host whose only metadata provider is the controlled two-kind one."""

    with _host(tmp_path) as started:
        yield started


@contextmanager
def _host(tmp_path: Path, **app: Any) -> Generator[TestClient]:
    provider = _provider()
    enable_audiobooks(tmp_path / "library.db")
    with TestClient(
        create_app(
            tmp_path / "library.db",
            "api-secret",
            plugins=HostPlugins(
                metadata_providers=discover_metadata_providers((provider,)),
                channel=InProcessPluginChannel(),
            ),
            **app,
        )
    ) as started:
        assert (
            started.post("/api/v1/quality-profiles", headers=HEADERS, json=PROFILE).status_code
            == 201
        )
        assert (
            started.post(
                "/api/v1/root-folders",
                headers=HEADERS,
                json={"path": "/library"},
            ).status_code
            == 201
        )
        assert (
            started.post(
                "/api/v1/metadata-providers",
                headers=HEADERS,
                json={
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": {},
                },
            ).status_code
            == 200
        )
        yield started


def test_one_search_answers_across_every_media_kind(client: TestClient) -> None:
    unauthenticated = client.get("/api/v1/metadata/search", params={"query": "blade"})
    unified = client.get("/api/v1/metadata/search", headers=HEADERS, params={"query": "b"})
    movie = client.get("/api/v1/metadata/search", headers=HEADERS, params={"query": "blade"})
    series = client.get("/api/v1/metadata/search", headers=HEADERS, params={"query": "breaking"})
    narrowed = client.get(
        "/api/v1/metadata/search",
        headers=HEADERS,
        params={"query": "breaking", "kind": "movie"},
    )
    unknown_kind = client.get(
        "/api/v1/metadata/search", headers=HEADERS, params={"query": "blade", "kind": "album"}
    )
    blank = client.get("/api/v1/metadata/search", headers=HEADERS, params={"query": "   "})
    bounded = client.get(
        "/api/v1/metadata/search", headers=HEADERS, params={"query": "b", "limit": 1}
    )
    over_max = client.get(
        "/api/v1/metadata/search",
        headers=HEADERS,
        params={"query": "b", "limit": MAX_SEARCH_RESULTS + 500},
    )

    assert unauthenticated.status_code == 401
    assert movie.status_code == 200
    # One unnarrowed question, both media kinds in one answer: the client asks
    # once and never assembles a movie search beside a series search.
    assert [item["kind"] for item in unified.json()["candidates"]] == ["movie", "series"]
    assert [item["title"] for item in unified.json()["candidates"]] == [
        "Blade Runner",
        "Breaking Bad",
    ]
    assert [item["kind"] for item in movie.json()["candidates"]] == ["movie"]
    assert [item["kind"] for item in series.json()["candidates"]] == ["series"]
    assert movie.json()["candidates"][0]["id"] == "78"
    assert movie.json()["candidates"][0]["namespace"] == "tmdb"
    assert movie.json()["candidates"][0]["year"] == 1982
    # The controlled provider knows no audiobooks, and the answer says so.
    assert [row["kind"] for row in movie.json()["unavailable"]] == ["audiobook"]
    assert movie.json()["unavailable"][0]["no_source"] is True
    # Which kinds were asked, so no results can be told from nobody to ask.
    assert (unified.json()["searched"], narrowed.json()["searched"]) == (
        ["movie", "series"],
        ["movie"],
    )
    # Narrowing to one kind is a real filter, not a hint.
    assert narrowed.json()["candidates"] == []
    assert unknown_kind.status_code == 404
    assert blank.status_code == 422
    assert len(bounded.json()["candidates"]) == 1
    assert len(over_max.json()["candidates"]) == 2


def test_a_kind_without_a_configured_provider_is_named_rather_than_silently_empty(
    tmp_path: Path,
) -> None:
    """A movie-only host says so instead of answering "nothing matched"."""

    provider = entry_point("tmdb", "solarr.builtins.tmdb:definition", "solarr.metadata_providers")
    enable_audiobooks(tmp_path / "library.db")
    with TestClient(
        create_app(
            tmp_path / "library.db",
            "api-secret",
            plugins=HostPlugins(
                metadata_providers=discover_metadata_providers((provider,)),
                channel=InProcessPluginChannel(),
            ),
        )
    ) as started:
        answer = started.get(
            "/api/v1/metadata/search", headers=HEADERS, params={"query": "anything"}
        )

    assert answer.status_code == 200
    body = answer.json()
    assert body["candidates"] == []
    # Every kind is reported here: the TMDB plugin is installed but no instance
    # of it is configured, so no kind has a running searchable provider.
    assert [item["kind"] for item in body["unavailable"]] == ["audiobook", "movie", "series"]
    assert "no enabled metadata provider" in body["unavailable"][0]["reason"]
    assert [item["no_source"] for item in body["unavailable"]] == [True, True, True]
    assert body["searched"] == []


@pytest.mark.parametrize(
    ("kind", "namespace", "identifier", "owner", "expected_items"),
    (
        ("movie", "tmdb", "78", "movie", 1),
        ("series", "tvdb", "81189", "tv", 2),
    ),
)
def test_adding_a_discovered_title_commits_it_and_is_safe_to_repeat(
    client: TestClient,
    kind: str,
    namespace: str,
    identifier: str,
    owner: str,
    expected_items: int,
) -> None:
    body = {
        "kind": kind,
        "namespace": namespace,
        "id": identifier,
        "root_folder": "/library",
        "profile": "web",
    }

    created = client.post("/api/v1/library", headers=HEADERS, json=body)
    repeated = client.post("/api/v1/library", headers=HEADERS, json=body)

    assert created.status_code == 201
    assert created.json()["created"] is True
    assert created.json()["kind"] == kind
    assert created.json()["owner"] == owner
    # The retry is the same request, not a conflict: same target, created false.
    assert repeated.status_code == 200
    assert repeated.json()["created"] is False
    assert repeated.json()["target"] == created.json()["target"]

    target = created.json()["target"]
    detail = client.get(f"/api/v1/library/{target}", headers=HEADERS)
    library = client.get("/api/v1/library", headers=HEADERS)

    assert detail.status_code == 200
    assert detail.json()["kind"] == kind
    assert detail.json()["item_count"] == expected_items
    assert detail.json()["monitored"] is True
    assert detail.json()["effective_profile"] == "web"
    assert detail.json()["details"]["path"].startswith("/library/")
    # The add is visible in exactly the reads the client invalidates.
    assert [row["target"] for row in library.json()["items"]] == [target]


def test_an_add_refuses_an_unknown_title_root_folder_profile_or_kind(
    client: TestClient,
) -> None:
    def add(**overrides: object) -> Any:
        body: dict[str, object] = {
            "kind": "movie",
            "namespace": "tmdb",
            "id": "78",
            "root_folder": "/library",
            "profile": "web",
        }
        return client.post("/api/v1/library", headers=HEADERS, json={**body, **overrides})

    assert add(id="999").status_code == 404
    assert add(root_folder="missing").status_code == 404
    assert add(profile="missing").status_code == 404
    assert add(kind="album").status_code == 404
    assert add(namespace="unknown").status_code == 404


def test_an_unmonitored_add_is_stored_unmonitored_with_the_requested_path(
    client: TestClient,
) -> None:
    added = client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": "movie",
            "namespace": "tmdb",
            "id": "78",
            "root_folder": "/library",
            "profile": "web",
            "monitored": False,
            "path": "/library/Films/Blade Runner",
        },
    )

    assert added.status_code == 201
    detail = client.get(f"/api/v1/library/{added.json()['target']}", headers=HEADERS)
    assert detail.json()["monitored"] is False
    assert detail.json()["details"]["path"] == "/library/Films/Blade Runner"


def test_an_add_commits_the_chosen_minimum_availability_with_the_title(
    client: TestClient,
) -> None:
    """The stage is the add's own write (ADR-0060): one the kind does not offer
    is refused before anything lands, and a series offers none."""

    def add(kind: str, identifier: str, stage: str) -> Any:
        return client.post(
            "/api/v1/library",
            headers=HEADERS,
            json={
                "kind": kind,
                "namespace": "tmdb" if kind == "movie" else "tvdb",
                "id": identifier,
                "root_folder": "/library",
                "profile": "web",
                "minimum_availability": stage,
            },
        )

    unknown = add("movie", "78", "soon")
    series = add("series", "81189", "released")
    assert (unknown.status_code, series.status_code) == (422, 422)
    assert "announced, in_cinemas, released" in unknown.json()["detail"]
    assert series.json()["detail"] == "a series has no minimum availability"
    assert client.get("/api/v1/library", headers=HEADERS).json()["items"] == []

    added = add("movie", "78", "in_cinemas")
    assert added.status_code == 201, added.text
    detail = client.get(f"/api/v1/library/{added.json()['target']}", headers=HEADERS)
    assert detail.json()["availability"]["minimum"] == "in_cinemas"


def test_a_search_names_the_titles_already_in_the_library(client: TestClient) -> None:
    """An owned title is opened, not offered to be added again."""

    def search() -> list[Any]:
        answer = client.get("/api/v1/metadata/search", headers=HEADERS, params={"query": "b"})
        return [candidate["held"] for candidate in answer.json()["candidates"]]

    assert search() == [None, None]
    added = client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": "series",
            "namespace": "tvdb",
            "id": "81189",
            "root_folder": "/library",
            "profile": "web",
        },
    ).json()
    assert search() == [None, {"owner": added["owner"], "key": added["key"]}]


def test_a_held_title_is_found_by_an_id_only_its_key_states(client: TestClient) -> None:
    """TVmaze's id has no column of its own, and is what its search answers with."""

    host = cast("Any", client.app).state.runtime
    tvmaze = MetadataIdentifier("tvmaze", "169")
    tvdb = MetadataIdentifier("tvdb", "81189")
    record = host.library_writes.add_series(
        MetadataResult(
            MetadataKind.SERIES,
            title="Breaking Bad",
            original_title="Breaking Bad",
            year=2008,
            identifiers=(tvmaze, tvdb),
            episodes=(EpisodeMetadata(MetadataIdentifier("tvmaze", "1"), 1, 1, "Pilot"),),
        ),
        owner="tv",
        provider_instance_key="controlled",
        refreshed=datetime.now(UTC),
        root_folder_key="/library",
        profile_key="web",
        path="/library/Breaking Bad",
    )

    found = host.library_writes.held("tv", (tvmaze, tvdb, MetadataIdentifier("tvmaze", "170")))
    assert found == {tvmaze: record.target, tvdb: record.target}
    assert host.library_writes.held("movie", (tvmaze, tvdb)) == {}


def test_an_add_monitors_the_episodes_chosen(client: TestClient) -> None:
    def add(kind: str, identifier: str, monitor: str) -> Any:
        return client.post(
            "/api/v1/library",
            headers=HEADERS,
            json={
                "kind": kind,
                "namespace": "tmdb" if kind == "movie" else "tvdb",
                "id": identifier,
                "root_folder": "/library",
                "profile": "web",
                "monitor": monitor,
            },
        )

    unknown = add("series", "81189", "some")
    movie = add("movie", "78", "all")
    assert (unknown.status_code, movie.status_code) == (422, 422)
    assert "all, future, recent, first_season, latest_season, pilot" in unknown.json()["detail"]
    assert movie.json()["detail"] == "a movie has no choice of items to monitor"

    added = add("series", "81189", "pilot")
    assert added.status_code == 201, added.text
    detail = client.get(f"/api/v1/library/{added.json()['target']}", headers=HEADERS).json()
    assert detail["monitored"] is True
    assert {item["label"]: item["monitored"] for item in detail["items"]} == {
        "S01E01": True,
        "S01E02": False,
    }


@pytest.mark.parametrize(
    ("choice", "monitored"),
    [
        (EpisodeChoice.ALL, ["s1e1", "s1e2", "s2e1", "s2e2", "s2e3"]),
        (EpisodeChoice.FUTURE, ["s2e2", "s2e3"]),
        (EpisodeChoice.RECENT, ["s2e1", "s2e2", "s2e3"]),
        (EpisodeChoice.FIRST_SEASON, ["s1e1", "s1e2"]),
        (EpisodeChoice.LATEST_SEASON, ["s2e1", "s2e2", "s2e3"]),
        (EpisodeChoice.PILOT, ["s1e1"]),
    ],
)
def test_each_choice_takes_its_episodes_and_never_the_specials(
    choice: EpisodeChoice, monitored: list[str]
) -> None:
    today = date(2026, 12, 2)
    catalog = {
        "special": (0, 1, date(2026, 12, 24)),
        "s1e1": (1, 1, date(2020, 1, 1)),
        "s1e2": (1, 2, date(2020, 1, 8)),
        "s2e1": (2, 1, date(2026, 11, 25)),
        "s2e2": (2, 2, today),
        "s2e3": (2, 3, None),
    }
    seasons = {season for season, _number, _aired in catalog.values()}
    assert [
        name
        for name, (season, number, aired) in catalog.items()
        if chosen_episode(choice, season, number, aired, seasons=seasons, today=today)
    ] == monitored


def test_provider_level_deduplication_keeps_one_row_per_identifier(tmp_path: Path) -> None:
    """Two providers holding the same title answer once, not twice."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    providers = MetadataProviderService(
        discover_metadata_providers((_provider(),)),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        writes,
        channel=InProcessPluginChannel(),
    )
    for key in ("first", "second"):
        providers.add(PluginInstance(None, key, key.title(), "test.controlled-metadata", 1, {}))

    found = providers.discover(MetadataQuery(MetadataKind.MOVIE, "blade"))

    assert found == (
        MetadataCandidate(
            MetadataKind.MOVIE,
            MetadataIdentifier("tmdb", "78"),
            "Blade Runner",
            year=1982,
            overview="A blade runner hunts replicants.",
            poster_url="https://images.invalid/78.jpg",
        ),
    )
    engine.dispose()


def _hit(namespace: str, identifier: str, year: int | None = 2008) -> MetadataCandidate:
    title = "Breaking Bad" if namespace == "tvdb" else "BREAKING  BAD"
    return MetadataCandidate(
        MetadataKind.SERIES, MetadataIdentifier(namespace, identifier), title, year=year
    )


@pytest.mark.parametrize(
    ("found", "held", "offered"),
    (
        # The source asked first is the one offered.
        ((_hit("tvdb", "5"), _hit("tvmaze", "9")), (), ["tvdb:5"]),
        ((_hit("tvmaze", "9"), _hit("tvdb", "5")), (), ["tvmaze:9"]),
        # A title in the library is offered as held, whichever source was asked first:
        # hidden, it would look new and be added twice.
        ((_hit("tvdb", "5"), _hit("tvmaze", "9")), ("tvmaze",), ["tvmaze:9"]),
        ((_hit("tvmaze", "9"), _hit("tvdb", "5")), ("tvdb",), ["tvdb:5"]),
        # Added from TVmaze, a title holds TheTVDB's id too, and is still one title.
        ((_hit("tvdb", "5"), _hit("tvmaze", "9")), ("tvdb", "tvmaze"), ["tvdb:5"]),
        # Another year, or none stated, may be another series.
        ((_hit("tvdb", "5", 1999), _hit("tvmaze", "9")), (), ["tvdb:5", "tvmaze:9"]),
        ((_hit("tvdb", "5", None), _hit("tvmaze", "9")), (), ["tvdb:5", "tvmaze:9"]),
        # One source's own namesakes both stay.
        ((_hit("tvdb", "5"), _hit("tvdb", "6"), _hit("tvmaze", "9")), (), ["tvdb:5", "tvdb:6"]),
    ),
)
def test_a_title_two_sources_list_is_offered_once(
    found: tuple[MetadataCandidate, ...], held: tuple[str, ...], offered: list[str]
) -> None:
    class Providers:
        def discover(self, _request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
            return found

    target = LibraryTarget("tv", "breaking-bad")
    service = DiscoveryService(
        cast("Any", Providers()),
        cast("Any", None),
        {MetadataKind.SERIES: KindBinding("tv", cast("Any", None))},
        lambda owner, identifiers: {
            identifier: target
            for identifier in identifiers
            if owner == "tv" and identifier.namespace in held
        },
    )

    answer = service.search("breaking bad")

    assert [
        f"{hit.identifier.namespace}:{hit.identifier.value}" for hit in answer.candidates
    ] == offered
    assert [hit for hit in answer.candidates if hit in answer.held] == [
        hit for hit in answer.candidates if hit.identifier.namespace in held
    ]


def test_two_library_titles_with_one_name_and_year_are_both_offered() -> None:
    hits = (_hit("tvdb", "5"), _hit("tvmaze", "9"))

    class Providers:
        def discover(self, _request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
            return hits

    service = DiscoveryService(
        cast("Any", Providers()),
        cast("Any", None),
        {MetadataKind.SERIES: KindBinding("tv", cast("Any", None))},
        lambda owner, identifiers: {
            identifier: LibraryTarget(owner, identifier.namespace) for identifier in identifiers
        },
    )

    assert service.search("breaking bad").candidates == hits


@pytest.mark.usefixtures("any_root_folder")
def test_adding_through_a_refused_shared_key_says_what_to_do(
    tmp_path: Path, shared_tvdb_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reason reaches a person at the route they used, never as a bare 500."""

    advice = "Add your own TheTVDB API key under Settings → Metadata sources."
    monkeypatch.setattr(_TvdbHandler, "login_status", 401)
    app = create_app(tmp_path / "library.db", "api-secret")
    with serve(_TvdbHandler) as url, TestClient(app, headers=HEADERS) as client:
        client.post("/api/v1/quality-profiles", json=PROFILE).raise_for_status()
        client.post("/api/v1/root-folders", json={"path": "/library"}).raise_for_status()
        client.post(
            "/api/v1/metadata-providers",
            json={
                "key": "tvdb",
                "name": "TheTVDB",
                "plugin_id": "org.solarr.tvdb",
                "configuration": {"base_url": f"{url}/v4"},
            },
        ).raise_for_status()

        added = client.post(
            "/api/v1/library",
            json={
                "kind": "series",
                "namespace": "tvdb",
                "id": "81189",
                "root_folder": "/library",
                "profile": "web",
            },
        )
        # Sonarr answers a lookup its metadata server failed with a 503.
        looked_up = client.get("/sonarr/api/v3/series/lookup?term=tvdb:81189")

    assert added.status_code == 502
    assert advice in added.json()["detail"]
    assert looked_up.status_code == 503
    assert advice in looked_up.json()["message"]
    assert shared_tvdb_key not in added.text + looked_up.text


def test_a_host_without_an_audiobook_source_is_told_so_and_can_add_audible(
    tmp_path: Path,
) -> None:
    """A host from before audiobooks was never offered Audible: a search naming
    no kind says audiobooks have no source, and Audible is there to be added."""

    providers = discover_metadata_providers(
        (
            entry_point("tmdb", "solarr.builtins.tmdb:definition", "solarr.metadata_providers"),
            entry_point(
                "audible", "solarr.builtins.audible:definition", "solarr.metadata_providers"
            ),
        )
    )
    enable_audiobooks(tmp_path / "library.db")
    with TestClient(
        create_app(
            tmp_path / "library.db",
            "api-secret",
            plugins=HostPlugins(metadata_providers=providers, channel=InProcessPluginChannel()),
        )
    ) as started:

        def audiobooks() -> tuple[str, bool]:
            answer = started.get(
                "/api/v1/metadata/search", headers=HEADERS, params={"query": "dune"}
            )
            assert answer.status_code == 200
            row = {row["kind"]: row for row in answer.json()["unavailable"]}["audiobook"]
            return row["reason"], row["no_source"]

        before, unsourced = audiobooks()
        added = started.post(
            "/api/v1/metadata-providers",
            headers=HEADERS,
            json={
                "key": "audible",
                "name": "Audible",
                "plugin_id": "org.solarr.audible",
                # Nothing listens here: the test asks no real marketplace.
                "configuration": {"base_url": "http://127.0.0.1:9"},
            },
        )
        after, still_unsourced = audiobooks()

    assert before == "no enabled metadata provider is configured for audiobook search"
    assert added.status_code == 200, added.text
    assert after != before
    # Audible is a source now, one that fails: that is not the same as having none.
    assert (unsourced, still_unsourced) == (True, False)


def test_a_source_that_is_not_running_is_a_failed_source_not_a_missing_one(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = PluginInstanceStore(create_library_engine(database), kind=METADATA_PROVIDER_KIND)
    providers = MetadataProviderService(
        discover_metadata_providers((_provider(),)),
        store,
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    search = MetadataQuery(MetadataKind.MOVIE, "blade")
    with pytest.raises(NoMetadataSource):
        providers.discover(search)

    # Stored but never started, as an instance whose plugin would not start is.
    store.add(PluginInstance(None, "c", "C", "test.controlled-metadata", 1, {}))

    with pytest.raises(LookupError) as refused:
        providers.discover(search)
    assert not isinstance(refused.value, NoMetadataSource)


def test_the_app_asks_thexem_while_resolving_a_series(
    tmp_path: Path, any_root_folder: None
) -> None:
    asked: list[str] = []

    def fetch(url: str) -> bytes:
        asked.append(url)
        return b'{"result": "success", "data": []}'

    with _host(tmp_path, scene_numbering_fetch=fetch) as started:
        runtime = cast("Any", started.app).state.runtime
        runtime.discovery.resolve("series", MetadataIdentifier("tvdb", "81189"))

    assert any("havemap" in url for url in asked)
