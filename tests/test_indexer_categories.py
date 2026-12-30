"""Per-indexer categories by search kind.

Upstream's ``NewznabRequestGenerator`` sends a series search with the
indexer's Categories, an anime series search with its Anime Categories
(Sonarr) and a movie search with its Categories (Radarr), and makes no
request at all when that list is empty (``GetPagedRequests``). An anime-only
indexer synced from Prowlarr therefore never sees a standard series search.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

import pytest

from solarr.builtins._newznab import NewznabIndexer
from solarr.compat.indexers import _translate  # pyright: ignore[reportPrivateUsage]
from solarr.media import EpisodeRecord, LibraryTarget, MediaItem, TvModule, TvRecord
from solarr.storage.database import migrate
from solarr_parser import InterpretationShape
from solarr_plugin_api import (
    SEARCH_KIND_ANIME,
    SEARCH_KIND_MOVIE,
    SEARCH_KIND_TV,
    FeedRequest,
    IndexerQuery,
)

from .conftest import QuietHandler, serve

_EMPTY = b'<?xml version="1.0"?><rss><channel></channel></rss>'


@contextmanager
def _indexer(
    configuration: Mapping[str, str] | None = None,
) -> Generator[tuple[NewznabIndexer, list[dict[str, str]]]]:
    requests: list[dict[str, str]] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            query.pop("apikey", None)
            requests.append(query)
            self.send_response(200)
            self.send_header("Content-Length", str(len(_EMPTY)))
            self.end_headers()
            self.wfile.write(_EMPTY)

    with serve(Handler) as url:
        adapter = NewznabIndexer(
            {"url": url, "api_key": "k", **(configuration or {})}, protocol="torrent"
        )
        yield adapter, requests


def _query(kind: str, categories: tuple[int, ...] = (5000,)) -> IndexerQuery:
    return IndexerQuery("South Park S27", categories, kind=kind)


def test_an_anime_only_indexer_is_never_asked_for_a_standard_series() -> None:
    configuration = {
        "tv_categories": "none",
        "anime_categories": "5070",
        "movie_categories": "none",
    }
    with _indexer(configuration) as (adapter, requests):
        assert adapter.search(_query(SEARCH_KIND_TV)) == ()
        assert adapter.search_with_timeout(_query(SEARCH_KIND_MOVIE, (2000,)), 5.0) == ()
        adapter.search(_query(SEARCH_KIND_ANIME))

    assert requests == [{"t": "search", "q": "South Park S27", "cat": "5070", "limit": "100"}]


def test_a_kind_left_unconfigured_searches_the_querys_own_categories() -> None:
    with _indexer({"tv_categories": " 5030, 5040,5030 "}) as (adapter, requests):
        adapter.search(_query(SEARCH_KIND_TV))
        adapter.search(_query(SEARCH_KIND_MOVIE, (2000,)))
        adapter.search(_query(""))

    assert [request.get("cat") for request in requests] == ["5030,5040", "2000", "5000"]


def test_the_feed_reads_every_kinds_categories_at_once() -> None:
    feed = FeedRequest((5000, 2000))
    with _indexer() as (unconfigured, unconfigured_requests):
        unconfigured.recent(feed, 5.0)
    with _indexer({"anime_categories": "5070"}) as (partial, partial_requests):
        partial.recent(feed, 5.0)
    configured = {
        "tv_categories": "none",
        "anime_categories": "5070",
        "movie_categories": "2000",
    }
    with _indexer(configured) as (adapter, requests):
        adapter.recent(feed, 5.0)
    with _indexer({"movie_categories": "none"}) as (tv_only, tv_only_requests):
        tv_only.recent(feed, 5.0)
    off = {"tv_categories": "none", "anime_categories": "NONE", "movie_categories": "none"}
    with _indexer(off) as (silent, silent_requests):
        assert silent.recent(feed, 5.0) == ()

    assert [request["cat"] for request in unconfigured_requests] == ["5000,2000"]
    assert [request["cat"] for request in partial_requests] == ["5000,5070,2000"]
    assert [request["cat"] for request in requests] == ["5070,2000"]
    # A kind turned off stays out of the feed although the others are blank.
    assert [request["cat"] for request in tv_only_requests] == ["5000"]
    assert silent_requests == []


@pytest.mark.parametrize("value", ["tv", "5030;5040", "0", "-5030", "5030,,5040"])
def test_a_category_list_that_is_not_numbers_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="tv_categories"):
        NewznabIndexer(
            {"url": "http://indexer.invalid", "api_key": "k", "tv_categories": value},
            protocol="usenet",
        )


def test_an_absolute_numbered_series_searches_as_anime() -> None:
    def record(key: str, shape: InterpretationShape) -> TvRecord:
        target = LibraryTarget("tv", key)
        episodes = (EpisodeRecord(MediaItem(target, "s01e01"), 1, 1),)
        return TvRecord(target, key, (), episodes, shape)

    module = TvModule(
        "tv",
        (
            record("South Park", InterpretationShape.SEASON_EPISODE),
            record("Frieren", InterpretationShape.ABSOLUTE_EPISODE),
        ),
    )
    standard = module.search_queries((MediaItem(LibraryTarget("tv", "South Park"), "s01e01"),))
    anime = module.search_queries((MediaItem(LibraryTarget("tv", "Frieren"), "s01e01"),))

    assert {(query.kind, query.categories) for query in standard} == {(SEARCH_KIND_TV, (5000,))}
    assert {(query.kind, query.categories) for query in anime} == {(SEARCH_KIND_ANIME, (5000,))}


def _document(fields: Mapping[str, object]) -> dict[str, object]:
    return {
        "name": "AnimeZ (Prowlarr)",
        "implementation": "Torznab",
        "enableRss": True,
        "fields": [
            {"name": "baseUrl", "value": "http://prowlarr:9696/7/"},
            {"name": "apiKey", "value": "key"},
            *({"name": name, "value": value} for name, value in fields.items()),
        ],
    }


def test_a_sync_payloads_categories_configure_the_indexer() -> None:
    # Prowlarr syncs an anime-only tracker to Sonarr with no standard
    # categories; upstream's help text: "leave blank to disable".
    sonarr = _translate("sonarr", _document({"categories": [], "animeCategories": [5070]}))
    radarr = _translate("radarr", _document({"categories": [2000, 2000, 2040]}))
    unstated = _translate("sonarr", _document({"categories": "5000"}))

    def kinds(configuration: Mapping[str, str]) -> dict[str, str | None]:
        return {
            field: configuration.get(field)
            for field in ("tv_categories", "anime_categories", "movie_categories")
        }

    assert kinds(sonarr.configuration) == {
        "tv_categories": "none",
        "anime_categories": "5070",
        "movie_categories": "none",
    }
    assert kinds(radarr.configuration) == {
        "tv_categories": "none",
        "anime_categories": "none",
        "movie_categories": "2000,2040",
    }
    # A field not sent, or not a list, keeps the kind's default.
    assert kinds(unstated.configuration) == {
        "tv_categories": None,
        "anime_categories": None,
        "movie_categories": "none",
    }


def test_indexers_synced_before_categories_were_read_take_them(tmp_path: Path) -> None:
    """0043 carries the stored document's categories into the configuration."""

    from .conftest import downgrade_to
    from .test_storage import _migrate_to  # pyright: ignore[reportPrivateUsage]

    database = tmp_path / "library.db"
    _migrate_to(database, "0042_root_folder_path_keys")

    def document(fields: Mapping[str, object]) -> str:
        return json.dumps(_document(fields))

    # key: (surface, plugin, configuration, stored fields)
    rows: dict[str, tuple[str, str, dict[str, str], dict[str, object]]] = {
        "anime": (
            "sonarr",
            "org.solarr.torznab",
            {"url": "http://p"},
            {"categories": [], "animeCategories": [5070]},
        ),
        "movies": ("radarr", "org.solarr.newznab", {"url": "http://p"}, {"categories": [2000]}),
        "explicit": (
            "sonarr",
            "org.solarr.torznab",
            {"url": "http://p", "tv_categories": "5030"},
            {"categories": [5000], "animeCategories": []},
        ),
        "malformed": ("sonarr", "org.solarr.torznab", {"url": "http://p"}, {"categories": True}),
    }
    with sqlite3.connect(database) as connection:
        for remote_id, (key, (surface, plugin, configuration, fields)) in enumerate(
            rows.items(), start=1
        ):
            connection.execute(
                "INSERT INTO plugin_instances (instance_key, kind, name, plugin_id,"
                " config_schema_version, configuration_json, enabled)"
                " VALUES (?, 'indexer', ?, ?, 1, ?, 1)",
                (key, key, plugin, json.dumps(configuration)),
            )
            connection.execute(
                "INSERT INTO compat_indexer_resources (surface, remote_id, instance_key,"
                " document_json) VALUES (?, ?, ?, ?)",
                (surface, remote_id, key, document(fields)),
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
    downgrade_to(database, "0042_root_folder_path_keys")
    downgraded = configurations()

    assert upgraded == {
        "anime": {
            "url": "http://p",
            "tv_categories": "none",
            "anime_categories": "5070",
            "movie_categories": "none",
            "audiobook_categories": "none",
        },
        "movies": {
            "url": "http://p",
            "tv_categories": "none",
            "anime_categories": "none",
            "movie_categories": "2000",
            "audiobook_categories": "none",
        },
        "explicit": {
            "url": "http://p",
            "tv_categories": "5030",
            "anime_categories": "none",
            "movie_categories": "none",
            "audiobook_categories": "none",
        },
        "malformed": {
            "url": "http://p",
            "movie_categories": "none",
            "audiobook_categories": "none",
        },
    }
    assert downgraded == {key: rows[key][2] for key in rows if key != "explicit"} | {
        "explicit": {"url": "http://p"}
    }


def test_newznab_extracts_categories_from_attrs_and_category_elements() -> None:
    payload = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/"
     xmlns:torznab="http://torznab.com/schemas/2015/feed">
  <channel>
    <item>
      <title>Movie.Title.2024.1080p-GRP</title>
      <link>http://example.invalid/download/1</link>
      <newznab:attr name="category" value="2040"/>
      <torznab:attr name="category" value="2000"/>
      <category>2040</category>
      <category>Movies &gt; HD</category>
      <newznab:attr name="category" value="0"/>
      <torznab:attr name="category" value="-5"/>
      <newznab:attr name="category" value="not-a-number"/>
    </item>
  </channel>
</rss>"""

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="torrent")
        releases = adapter.recent(FeedRequest((2000,)), 5.0)

    assert len(releases) == 1
    assert releases[0].categories == (2040, 2000)


def test_newznab_ignores_oversized_category_ids() -> None:
    oversized = "9" * 5000
    payload = (
        '<?xml version="1.0"?>'
        '<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">'
        "<channel><item>"
        "<title>Movie.Title.2024.1080p-GRP</title>"
        "<link>http://example.invalid/download/1</link>"
        f'<newznab:attr name="category" value="{oversized}"/>'
        '<newznab:attr name="category" value="2040"/>'
        "</item></channel></rss>"
    ).encode()

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="torrent")
        releases = adapter.recent(FeedRequest((2000,)), 5.0)

    assert len(releases) == 1
    assert releases[0].categories == (2040,)
