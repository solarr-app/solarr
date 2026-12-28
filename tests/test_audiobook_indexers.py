"""Indexers asked for audiobooks, and the ones that are not."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from solarr.api import create_app
from solarr.host import WriteCoordinator
from solarr.indexers import IndexerService
from solarr.media import (
    AudiobookModule,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    TvModule,
    TvRecord,
)
from solarr.plugin_channel import ProcessPluginChannel, ScriptedCall
from solarr.plugins import discover_indexers
from solarr.provisioning import IndexerRequest
from solarr.queue import SearchFailure
from solarr.routes.kernel import Runtime
from solarr.rss_sync import RssSync, RssSyncSettings
from solarr.search_sweep import SearchSweep, SearchSweepSettings, SweepConfiguration
from solarr.storage import (
    HostSettingsStore,
    PluginInstance,
    PluginInstanceStore,
    SearchSweepStore,
    create_library_engine,
    migrate,
)
from solarr_parser import InterpretationShape
from solarr_plugin_api import (
    INDEXER_KIND,
    SEARCH_KIND_AUDIOBOOK,
    SEARCH_KIND_MOVIE,
    SEARCH_KIND_TV,
    FeedRequest,
    IndexerQuery,
    Release,
)

from . import test_audiobook_host as host
from .conftest import downgrade_to, entry_point, serve
from .test_audiobook_matching import _book  # pyright: ignore[reportPrivateUsage]
from .test_indexer_categories import _indexer  # pyright: ignore[reportPrivateUsage]
from .test_prowlarr_sync import _CapsHandler  # pyright: ignore[reportPrivateUsage]
from .test_rss_sync import (
    DUNE_MOVIE,
    _build_domain_host,  # pyright: ignore[reportPrivateUsage]
)
from .test_search_sweep import Clock, FakeAcquisitions, FakeModule, FakeUnmet, day
from .test_storage import _migrate_to  # pyright: ignore[reportPrivateUsage]

HEADERS = {"X-Api-Key": "api-secret"}


def _audiobook_query(categories: tuple[int, ...] = (3030,)) -> IndexerQuery:
    return IndexerQuery(
        "Frank Herbert Dune",
        categories,
        title="Dune",
        author="Frank Herbert",
        kind=SEARCH_KIND_AUDIOBOOK,
    )


# -- the adapter ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("configured", "sent"), [("", "3030"), ("3030,3040", "3030,3040"), ("none", None)]
)
def test_audiobook_kind_is_searched_in_its_own_categories(
    configured: str, sent: str | None
) -> None:
    with _indexer({"audiobook_categories": configured, "tv_categories": "none"}) as (
        adapter,
        requests,
    ):
        adapter.search(_audiobook_query())
        searches = adapter.searches(SEARCH_KIND_AUDIOBOOK)
        assert adapter.searches(SEARCH_KIND_TV) is False
        assert adapter.searches(SEARCH_KIND_MOVIE) is True
        assert adapter.searches("") is True

    assert searches is (sent is not None)
    assert [request["cat"] for request in requests] == ([] if sent is None else [sent])


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("Dune", "Frank Herbert Dune"),
        ("Dune: Deluxe Edition", "Frank Herbert Dune"),
        ("Dune (Dune Chronicles, Book 1)", "Frank Herbert Dune"),
        ("(Un)Dune", "Frank Herbert (Un)Dune"),
    ],
)
def test_a_book_is_searched_by_its_first_author_and_main_title(title: str, text: str) -> None:
    record = replace(_book(title=title), authors=("Frank Herbert", "Brian Herbert"))
    module = AudiobookModule("audiobook", (record,))

    (query,) = module.search_queries((MediaItem(record.target, "default"),))

    assert (query.query, query.title, query.author, query.kind, query.categories) == (
        text,
        title,
        "Frank Herbert",
        SEARCH_KIND_AUDIOBOOK,
        (3030,),
    )


def test_the_video_feed_request_is_unchanged() -> None:
    with _indexer({"tv_categories": "5030"}) as (adapter, requests):
        adapter.recent(FeedRequest((2000, 5000)), 5.0)

    assert [request["cat"] for request in requests] == ["5030,5000,2000"]


@pytest.mark.parametrize(
    ("configuration", "sent"),
    [
        ({}, "3030"),
        ({"tv_categories": "5030"}, "3030"),
        ({"audiobook_categories": "3030,3040"}, "3030,3040"),
        ({"audiobook_categories": "none"}, None),
    ],
)
def test_audiobook_feed_is_a_request_of_its_own(
    configuration: Mapping[str, str], sent: str | None
) -> None:
    with _indexer(configuration) as (adapter, requests):
        adapter.recent(FeedRequest((3030,)), 5.0)

    assert [request["cat"] for request in requests] == ([] if sent is None else [sent])


@pytest.mark.parametrize("stated", ["3040", "none"])
def test_stated_audiobook_categories_leave_the_video_feed_alone(stated: str) -> None:
    with _indexer({"audiobook_categories": stated}) as (adapter, requests):
        adapter.recent(FeedRequest((2000, 5000)), 5.0)
    with _indexer({"audiobook_categories": stated, "tv_categories": "5030"}) as (tv, tv_requests):
        tv.recent(FeedRequest((2000, 5000)), 5.0)

    assert [request["cat"] for request in requests] == ["2000,5000"]
    assert [request["cat"] for request in tv_requests] == ["5030,5000,2000"]


# -- the worker ----------------------------------------------------------------


def test_searches_crosses_a_real_worker(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    channel = ProcessPluginChannel()
    try:
        indexers = IndexerService(
            discover_indexers(
                tuple(
                    entry_point(name, f"tests.channel_plugins:{name}_definition", "x")
                    for name in ("unscoped", "scoped")
                )
            ),
            PluginInstanceStore(engine, kind=INDEXER_KIND),
            WriteCoordinator(),
            channel=channel,
        )
        for key, plugin, configuration in (
            ("old", "unscoped", {}),
            ("new", "scoped", {}),
            ("dead", "scoped", {"searches": "crash"}),
        ):
            indexers.add(
                PluginInstance(None, key, key, f"tests.channel.{plugin}", 1, configuration)
            )

        answers = {key: indexers.searches(key, "audiobook") for key in ("old", "new", "dead")}
    finally:
        channel.shutdown()

    assert answers == {"old": True, "new": False, "dead": True}


# -- RSS -----------------------------------------------------------------------


@dataclass
class _Sources:
    """Records each feed request and back-off outcome."""

    failing: frozenset[tuple[int, ...]] = frozenset()
    declined: frozenset[str] = frozenset()
    requests: list[tuple[int, ...]] = field(default_factory=list[tuple[int, ...]])
    outcomes: list[str] = field(default_factory=list[str])

    def capable_selection(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None
    ) -> tuple[tuple[str, ...], bool]:
        return ("feed",), True

    def searches(self, key: str, kind: str) -> bool:
        return kind not in self.declined

    def recent_with_timeout(
        self, key: str, request: FeedRequest, timeout: float
    ) -> tuple[Release, ...]:
        self.requests.append(request.categories)
        if request.categories in self.failing:
            raise TimeoutError("external call deadline exceeded")
        return ()

    def answer_limit(self, key: str, usual: float) -> float:
        return usual

    def display_name(self, key: str) -> str:
        return key

    def blocked(self, keys: Sequence[str]) -> Mapping[str, datetime]:
        return {}

    def record_success(self, key: str) -> None:
        self.outcomes.append("success")

    def record_failure(self, key: str) -> None:
        self.outcomes.append("failure")


class _Nothing:
    def monitored_upgradable(self) -> tuple[Any, ...]:
        return ()

    def live(self) -> tuple[Any, ...]:
        return ()


def _libraries(films: bool, series: bool, books: bool) -> tuple[Any, ...]:
    film = LibraryTarget("movie", "your-name")
    show = LibraryTarget("tv", "frieren")
    return (
        MovieModule(
            "movie",
            (
                MovieRecord(
                    film,
                    "Your Name",
                    (),
                    2016,
                    (MovieEdition(MediaItem(film, "default"), is_default=True),),
                ),
            )
            if films
            else (),
        ),
        TvModule(
            "tv",
            (
                TvRecord(
                    show,
                    "Frieren",
                    (),
                    (EpisodeRecord(MediaItem(show, "s01e01"), 1, 1),),
                    InterpretationShape.ABSOLUTE_EPISODE,
                ),
            )
            if series
            else (),
        ),
        AudiobookModule("audiobook", (_book(),) if books else ()),
    )


def _sync(
    modules: tuple[Any, ...],
    sources: _Sources,
    *,
    acquisition_enabled: Callable[[str], bool] = lambda _owner: True,
) -> None:
    nothing = _Nothing()
    RssSync(
        lambda: modules,
        sources,
        nothing,
        cast(Any, nothing),
        lambda _target: (),
        cast(RssSyncSettings, None),
        acquisition_enabled=acquisition_enabled,
    ).run()


@pytest.mark.parametrize(
    ("films", "series"), [(False, False), (True, False), (False, True), (True, True)]
)
@pytest.mark.parametrize("books", [False, True])
def test_rss_video_request_is_the_same_for_every_library(
    films: bool, series: bool, books: bool
) -> None:
    sources = _Sources()

    _sync(_libraries(films, series, books), sources)

    assert sources.requests == [(2000, 5000)] + ([(3030,)] if books else [])
    assert sources.outcomes == ["success"]


@pytest.mark.parametrize(
    ("sources", "enabled", "requests", "outcomes"),
    [
        (_Sources(failing=frozenset({(3030,)})), True, [(2000, 5000), (3030,)], ["success"]),
        (_Sources(failing=frozenset({(2000, 5000)})), True, [(2000, 5000)], ["failure"]),
        (_Sources(declined=frozenset({"audiobook"})), True, [(2000, 5000)], ["success"]),
        (_Sources(), False, [(2000, 5000)], ["success"]),
    ],
    ids=["books-failed", "video-failed", "books-declined", "books-opted-out"],
)
def test_the_audiobook_feed_never_touches_the_back_off(
    sources: _Sources,
    enabled: bool,
    requests: list[tuple[int, ...]],
    outcomes: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    sources = replace(sources, requests=[], outcomes=[])

    with caplog.at_level(logging.WARNING, logger="solarr"):
        _sync(
            _libraries(True, True, True),
            sources,
            acquisition_enabled=lambda owner: enabled or owner != "audiobook",
        )

    assert sources.requests == requests
    assert sources.outcomes == outcomes
    assert bool(caplog.records) is bool(sources.failing)


def test_a_full_page_of_books_costs_no_film_its_grab(tmp_path: Path) -> None:
    title = "Dune.2021.1080p.BluRay.x264-GRP"
    film = Release(title, "http://feed.invalid/t/dune.torrent", protocol="torrent")
    books = tuple(
        Release(
            f"Other Book {number} M4B",
            f"http://feed.invalid/b/{number}",
            protocol="torrent",
            categories=(3030,),
        )
        for number in range(100)
    )
    domain = _build_domain_host(tmp_path, ())

    def recent(call: ScriptedCall) -> tuple[Release, ...]:
        request = cast(FeedRequest, call.arguments[0])
        return books if request.categories == (3030,) else (film,)

    domain.channel.scripts[("*", "recent")] = recent

    summary = domain.sync.run()

    assert domain.grabbed() == [(DUNE_MOVIE, ("default",), title, "feed")]
    assert summary.startswith("read 101 releases from 1 of 1 indexer")


# -- provisioned indexers ------------------------------------------------------


def _categories(client: TestClient) -> dict[str, str]:
    listed = client.get("/api/v1/indexers", headers=HEADERS).json()
    return {item["key"]: item["configuration"].get("audiobook_categories", "") for item in listed}


def test_sync_keeps_audiobook_categories(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    def definition(url: str, surface: str) -> dict[str, object]:
        return {
            "name": f"{surface} (Prowlarr)",
            "implementation": "Torznab",
            "enableRss": True,
            "fields": [
                {"name": "baseUrl", "value": f"{url}/1/"},
                {"name": "apiKey", "value": "key"},
                {"name": "categories", "value": [5000]},
            ],
        }

    with serve(_CapsHandler) as url:
        app = create_app(database, "api-secret")
        with TestClient(app) as client:
            runtime = cast(Runtime, app.state.runtime)
            for surface in ("sonarr", "radarr"):
                path = f"/{surface}/api/v3/indexer"
                created = client.post(path, headers=HEADERS, json=definition(url, surface))
                assert created.status_code == 201, created.text
            created_as = _categories(client)
            for key in created_as:
                current = runtime.indexers.get(key).instance
                runtime.indexers.replace(
                    replace(
                        current,
                        configuration={**current.configuration, "audiobook_categories": "3030"},
                    )
                )
            for surface in ("sonarr", "radarr"):
                updated = client.put(
                    f"/{surface}/api/v3/indexer/1",
                    headers=HEADERS,
                    json={**definition(url, surface), "id": 1},
                )
                assert updated.status_code == 202, updated.text
            synced = _categories(client)
        with TestClient(create_app(database, "api-secret")) as restarted:
            after = _categories(restarted)

    keys = ("sonarr:indexer:1", "radarr:indexer:1")
    assert created_as == dict.fromkeys(keys, "none")
    assert synced == after == dict.fromkeys(keys, "3030")


def test_creation_defaults_are_part_of_what_is_probed(tmp_path: Path) -> None:
    probed: list[Mapping[str, str]] = []
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        provisioning = runtime.provisioning["sonarr"]
        original = provisioning.test

        def record(plugin_id: str, configuration: Mapping[str, str]) -> None:
            probed.append(configuration)

        provisioning.test = record
        try:
            provisioning.provision(
                IndexerRequest(
                    "synced",
                    "org.solarr.torznab",
                    {"url": "http://127.0.0.1:1", "api_key": "k"},
                    "{}",
                    creation_defaults={"audiobook_categories": "none"},
                )
            )
        finally:
            provisioning.test = original

    assert [configuration["audiobook_categories"] for configuration in probed] == ["none"]


def test_0066_opts_provisioned_indexers_out(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _migrate_to(database, "0064_manual_import_journal")
    url = {"url": "http://p"}
    # key: (plugin, configuration, joined to a resource, provenance)
    rows: dict[str, tuple[str, dict[str, str], bool, str | None]] = {
        "synced": ("org.solarr.torznab", url, True, "sonarr:1"),
        "unmarked": ("org.solarr.newznab", url, True, None),
        "stated": ("org.solarr.torznab", {**url, "audiobook_categories": "3030"}, True, None),
        "by-hand": ("org.solarr.torznab", url, False, None),
        "other": ("example.indexer", url, True, None),
    }
    with sqlite3.connect(database) as connection:
        for remote_id, (key, (plugin, configuration, joined, provenance)) in enumerate(
            rows.items(), start=1
        ):
            connection.execute(
                "INSERT INTO plugin_instances (instance_key, kind, name, plugin_id,"
                " config_schema_version, configuration_json, enabled, provenance)"
                " VALUES (?, 'indexer', ?, ?, 1, ?, 1, ?)",
                (key, key, plugin, json.dumps(configuration), provenance),
            )
            if joined:
                connection.execute(
                    "INSERT INTO compat_indexer_resources (surface, remote_id, instance_key,"
                    " document_json) VALUES ('sonarr', ?, ?, '{}')",
                    (remote_id, key),
                )

    def configurations() -> dict[str, dict[str, str]]:
        with sqlite3.connect(database) as connection:
            return {
                key: json.loads(value)
                for key, value in connection.execute(
                    "SELECT instance_key, configuration_json FROM plugin_instances"
                )
            }

    migrate(database)
    upgraded = configurations()
    migrate(database)
    again = configurations()
    downgrade_to(database, "0064_manual_import_journal")
    downgraded = configurations()

    off = {**url, "audiobook_categories": "none"}
    assert (
        upgraded
        == again
        == {
            "synced": off,
            "unmarked": off,
            "stated": {**url, "audiobook_categories": "3030"},
            "by-hand": url,
            "other": url,
        }
    )
    assert downgraded == dict.fromkeys(rows, url)


# -- saying why no indexer was asked -------------------------------------------

_KIND_MESSAGE = "no indexer searches for this kind of title; set its categories in Settings"


def _torznab_app(tmp_path: Path) -> Any:
    plugins = replace(
        host._plugins(),  # pyright: ignore[reportPrivateUsage]
        indexers=discover_indexers(
            (entry_point("torznab", "solarr.builtins.torznab:definition", "solarr.indexers"),)
        ),
    )
    return create_app(tmp_path / "library.db", "api-secret", plugins=plugins)


def test_no_indexer_for_the_kind_is_said(tmp_path: Path) -> None:
    host._reset_recordings()  # pyright: ignore[reportPrivateUsage]
    database = tmp_path / "library.db"
    host._configure_providers(database)  # pyright: ignore[reportPrivateUsage]
    app = _torznab_app(tmp_path)
    with TestClient(app) as client:
        runtime = cast(Runtime, app.state.runtime)
        object.__setattr__(runtime.media_types.get("audiobook"), "acquisition_enabled", True)
        movie, book = host._seed_dune_pair(app, tmp_path / "library")  # pyright: ignore[reportPrivateUsage]
        module = runtime.media_types.module_for("audiobook")
        assert module is not None
        item = module.expand(book)[0].key
        query = {"target": f"{book.owner}/{book.key}", "items": item}

        def releases() -> Any:
            return client.get("/api/v1/releases", headers=HEADERS, params=query)

        def searched() -> tuple[SearchFailure | None, str]:
            record = runtime.acquisitions.start(book, (item,))
            return record.search_failure, record.message

        # No indexer at all.
        assert releases().json() == []
        assert searched() == (SearchFailure.NO_CANDIDATES, "no indexer returned candidates")

        indexer = PluginInstance(
            None,
            "torznab",
            "Torznab",
            "org.solarr.torznab",
            1,
            {
                "url": "http://127.0.0.1:1",
                "api_key": "k",
                "audiobook_categories": "none",
                "movie_categories": "none",
            },
        )
        runtime.indexers.add(indexer)
        declined = releases()
        assert declined.status_code == 404
        assert declined.json()["detail"] == {
            "code": "no_indexer_for_kind",
            "message": _KIND_MESSAGE,
        }
        assert searched() == (SearchFailure.NO_ELIGIBLE_INDEXERS, _KIND_MESSAGE)

        films = runtime.media_types.module_for("movie")
        assert films is not None
        film = {"target": f"{movie.owner}/{movie.key}", "items": films.expand(movie)[0].key}
        answer = client.get("/api/v1/releases", headers=HEADERS, params=film)
        assert answer.json()["detail"]["code"] == "no_indexer_for_kind"

        runtime.scheduler.run_due()
        summary = client.get("/api/v1/settings/search-sweep", headers=HEADERS).json()
        assert "2 with no indexer for their kind" in summary["last_summary"]

        private = runtime.tags.add("private")
        other = runtime.tags.add("other")
        runtime.indexers.replace(replace(indexer, tag_ids=(private.id,)))
        runtime.tags.replace(book, (other.id,))
        excluded = releases()
        assert excluded.status_code == 404
        assert excluded.json()["detail"] == "no eligible indexers for target tags"
        assert searched()[1] == "no eligible indexers for target tags"

        configuration = {"url": "http://127.0.0.1:1", "api_key": "k"}
        runtime.indexers.replace(replace(indexer, configuration=configuration))
        assert releases().json() == []
        assert searched()[0] is SearchFailure.INDEXERS_UNAVAILABLE


# -- the sweep -----------------------------------------------------------------


class _QueryingModule(FakeModule):
    kind = ""

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        return (IndexerQuery(items[0].key, kind=self.kind),)


@dataclass
class _Selection:
    keys: tuple[str, ...]
    declined: frozenset[tuple[str, str]]

    def capable_selection(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None
    ) -> tuple[tuple[str, ...], bool]:
        return self.keys, bool(self.keys)

    def searches(self, key: str, kind: str) -> bool:
        return (key, kind) not in self.declined


@pytest.mark.parametrize(
    ("indexers", "searched", "skipped"),
    [
        (_Selection(("a", "b"), frozenset({("a", "audiobook"), ("b", "audiobook")})), ["film"], 3),
        (_Selection(("a", "b"), frozenset({("a", "audiobook")})), ["book0", "book1", "book2"], 0),
        (_Selection((), frozenset()), ["book0", "book1", "book2"], 0),
    ],
    ids=["all-decline", "one-serves", "no-indexer"],
)
def test_books_no_indexer_searches_do_not_use_up_a_sweep(
    tmp_path: Path, indexers: _Selection, searched: list[str], skipped: int
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine: Engine = create_library_engine(database)
    shelf = LibraryTarget("audiobook", "shelf")
    film = LibraryTarget("movie", "film")
    books = _QueryingModule("audiobook", {shelf: {f"book{n}": day(-1) for n in range(3)}})
    books.kind = "audiobook"
    films = _QueryingModule("movie", {film: {"film": day(-30)}})
    films.kind = "movie"
    unmet = FakeUnmet([(shelf, f"book{n}") for n in range(3)] + [(film, "film")])
    acquisitions = FakeAcquisitions()
    store = SearchSweepStore(engine)
    settings = SearchSweepSettings(HostSettingsStore(engine))
    settings.update(SweepConfiguration(True, 6, 3))
    sweep = SearchSweep(
        lambda: cast(Any, (books, films)),
        unmet,
        acquisitions,
        store,
        settings,
        clock=Clock(),
        indexers=indexers,
    )

    summary = sweep.run()

    assert [key for _, key, _ in acquisitions.searched] == searched
    assert {key for _, key in store.all()} == set(searched)
    assert ("with no indexer for their kind" in summary) is bool(skipped)
    if skipped:
        assert f"{skipped} with no indexer for their kind" in summary
