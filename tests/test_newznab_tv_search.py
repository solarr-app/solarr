"""Structured TV searches by the built-in Newznab/Torznab adapter.

Upstream's ``NewznabRequestGenerator`` and ``NewznabCapabilitiesProvider``
(Sonarr ``develop`` @ cab419a) decide each request from the indexer's caps:
identifiers first, the title only when they find nothing, ``season`` without
``ep`` for a season search. These tests read the URLs the adapter sends.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from urllib.parse import parse_qsl, urlparse

import pytest

from solarr.builtins._newznab import NewznabIndexer
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.indexers import IndexerService
from solarr.plugins.registry import discover_indexers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    CAPABILITIES_RETRY,
    CAPABILITIES_TTL,
    INDEXER_KIND,
    FeedRequest,
    IndexerQuery,
    MetadataIdentifier,
)

from .conftest import QuietHandler, entry_point, serve

_RESULT = b"""<?xml version="1.0"?>
<rss><channel><item>
  <title>Show.Name.S01.1080p.WEB-DL-GRP</title>
  <link>http://example.invalid/download/1</link>
</item></channel></rss>"""
_EMPTY = b'<?xml version="1.0"?><rss><channel></channel></rss>'

_IDS = (MetadataIdentifier("tvdb", "81189"), MetadataIdentifier("imdb", "tt0903747"))


def _caps(tv_search: str) -> bytes:
    return f'<?xml version="1.0"?><caps><searching>{tv_search}</searching></caps>'.encode()


@contextmanager
def _indexer(
    caps: bytes, *, found_by: str = ""
) -> Generator[tuple[NewznabIndexer, list[dict[str, str]]]]:
    """An adapter over a server that records every request but the caps.

    A search answers one release when ``found_by`` is one of its parameters,
    nothing otherwise, so the tier the adapter stops at is observable.
    """

    requests: list[dict[str, str]] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            query.pop("apikey", None)
            if query.get("t") == "caps":
                payload = caps
            else:
                requests.append(query)
                payload = _RESULT if found_by and found_by in query else _EMPTY
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with serve(Handler) as url:
        yield NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet"), requests


def _season(season: int = 1, episode: int | None = None) -> IndexerQuery:
    title = "The Show: Name"
    return IndexerQuery(
        f"{title} S{season:02d}",
        title=title,
        search_title="Show Name",
        season=season,
        episode=episode,
        identifiers=_IDS,
    )


def test_a_season_search_sends_every_supported_id_with_season_and_no_episode() -> None:
    caps = _caps('<tv-search available="yes" supportedParams="q,season,ep,tvdbid,imdbid"/>')
    with _indexer(caps, found_by="tvdbid") as (adapter, requests):
        releases = adapter.search(_season())
    assert requests == [
        {"t": "tvsearch", "tvdbid": "81189", "imdbid": "tt0903747", "season": "1", "limit": "100"}
    ]
    assert [release.title for release in releases] == ["Show.Name.S01.1080p.WEB-DL-GRP"]


def test_the_title_tier_runs_only_when_the_ids_find_nothing() -> None:
    caps = _caps('<tv-search available="yes" supportedParams="q,season,ep,tvdbid"/>')
    with _indexer(caps, found_by="q") as (adapter, requests):
        releases = adapter.search(_season())
    # Upstream's sphinx text engine sends the host's cleaned search_title.
    assert requests == [
        {"t": "tvsearch", "tvdbid": "81189", "season": "1", "limit": "100"},
        {"t": "tvsearch", "q": "Show Name", "season": "1", "limit": "100"},
    ]
    assert len(releases) == 1


def test_title_is_preferred_to_q_and_one_episode_sends_ep() -> None:
    caps = _caps('<tv-search available="yes" supportedParams="q,title,season,ep"/>')
    with _indexer(caps) as (adapter, requests):
        adapter.search(_season(episode=5))
    assert requests == [
        {"t": "tvsearch", "title": "The Show: Name", "season": "1", "ep": "5", "limit": "100"}
    ]


def test_caps_without_supported_params_mean_upstreams_defaults() -> None:
    # Defaults are q, rid, season, ep, one id at a time: no tvdbid, so the
    # title is the only tier; a special's season is `00`.
    with _indexer(_caps('<tv-search available="yes"/>')) as (adapter, requests):
        adapter.search(_season(season=0, episode=3))
    assert requests == [
        {"t": "tvsearch", "q": "Show Name", "season": "00", "ep": "3", "limit": "100"}
    ]


def test_without_aggregate_support_the_first_id_by_upstream_order_is_sent() -> None:
    caps = _caps('<tv-search available="yes" supportedParams="season,imdbid,tvmazeid"/>')
    ids = (MetadataIdentifier("tvmaze", "169"), MetadataIdentifier("imdb", "tt0903747"))
    query = IndexerQuery("Show S01", title="", season=1, identifiers=ids)
    with _indexer(caps, found_by="season") as (adapter, requests):
        adapter.search(query)
    # supportedParams stated, so aggregation applies: tvmaze is not IMDb.
    assert requests == [
        {"t": "tvsearch", "imdbid": "tt0903747", "tvmazeid": "169", "season": "1", "limit": "100"}
    ]
    with _indexer(_caps('<tv-search available="yes"/>')) as (adapter, requests):
        adapter.search(IndexerQuery("Show S01", season=1, identifiers=ids))
    # Defaults list no id this series has, and no title was given: free text.
    assert requests == [{"t": "search", "q": "Show S01", "limit": "100"}]


@pytest.mark.parametrize(
    "tv_search",
    (
        '<tv-search available="no" supportedParams="q,season,ep"/>',
        '<tv-search available="yes" supportedParams="q,ep"/>',
        "",
    ),
)
def test_a_search_the_caps_cannot_serve_falls_back_to_free_text(tv_search: str) -> None:
    with _indexer(_caps(tv_search)) as (adapter, requests):
        adapter.search(_season())
    assert requests == [{"t": "search", "q": "The Show: Name S01", "limit": "100"}]


def test_another_spelling_is_searched_only_where_the_text_is_sent() -> None:
    written = _season()
    spelled = replace(written, query="Show Name S01", respelled=True)
    with _indexer(_caps('<tv-search available="no"/>')) as (adapter, requests):
        adapter.search(written)
        adapter.search(spelled)
    assert [request["q"] for request in requests] == ["The Show: Name S01", "Show Name S01"]
    # Structured ID or exact-title searches already ran on the first query.
    with _indexer(_caps('<tv-search available="yes" supportedParams="q,season,tvdbid"/>')) as (
        adapter,
        requests,
    ):
        adapter.search(written)
        assert adapter.search(spelled) == ()
    assert requests == [
        {"t": "tvsearch", "tvdbid": "81189", "season": "1", "limit": "100"},
        {"t": "tvsearch", "q": "Show Name", "season": "1", "limit": "100"},
    ]
    with _indexer(_caps('<tv-search available="yes" supportedParams="q,title,season"/>')) as (
        adapter,
        requests,
    ):
        adapter.search(written)
        assert adapter.search(spelled) == ()
    assert requests == [{"t": "tvsearch", "title": "The Show: Name", "season": "1", "limit": "100"}]
    # On q-only tvsearch, the second query sends the other spelling (as written).
    with _indexer(_caps('<tv-search available="yes" supportedParams="q,season"/>')) as (
        adapter,
        requests,
    ):
        adapter.search(written)
        adapter.search(spelled)
    assert requests == [
        {"t": "tvsearch", "q": "Show Name", "season": "1", "limit": "100"},
        {"t": "tvsearch", "q": "The Show: Name", "season": "1", "limit": "100"},
    ]


def test_raw_engine_keeps_title_as_written_and_blank_search_title_falls_back() -> None:
    written = IndexerQuery(
        "C++: The Show S01",
        title="C++: The Show",
        search_title="C The Show",
        season=1,
    )
    spelled = replace(written, query="C The Show S01", respelled=True)
    with _indexer(
        _caps('<tv-search available="yes" supportedParams="q,season" searchEngine="raw"/>')
    ) as (adapter, requests):
        adapter.search(written)
        adapter.search(spelled)
    assert requests == [
        {"t": "tvsearch", "q": "C++: The Show", "season": "1", "limit": "100"},
        {"t": "tvsearch", "q": "C The Show", "season": "1", "limit": "100"},
    ]

    uncleaned = IndexerQuery("C++ S01", title="C++", season=1)
    with _indexer(_caps('<tv-search available="yes" supportedParams="q,season"/>')) as (
        adapter,
        requests,
    ):
        adapter.search(uncleaned)
        assert adapter.search(replace(uncleaned, respelled=True)) == ()
    assert requests == [{"t": "tvsearch", "q": "C++", "season": "1", "limit": "100"}]


def test_an_episode_search_needs_ep_in_the_caps() -> None:
    caps = _caps('<tv-search available="yes" supportedParams="q,season,tvdbid"/>')
    with _indexer(caps) as (adapter, requests):
        adapter.search(_season(episode=2))
        adapter.search(_season())
    assert requests == [
        {"t": "search", "q": "The Show: Name S01", "limit": "100"},
        {"t": "tvsearch", "tvdbid": "81189", "season": "1", "limit": "100"},
        {"t": "tvsearch", "q": "Show Name", "season": "1", "limit": "100"},
    ]


def test_a_plain_query_never_reads_the_caps_and_caps_are_read_once() -> None:
    reads: list[str] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            reads.append(dict(parse_qsl(urlparse(self.path).query))["t"])
            payload = (
                _caps('<tv-search available="yes" supportedParams="q,season"/>')
                if reads[-1] == "caps"
                else _EMPTY
            )
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="torrent")
        adapter.search(IndexerQuery("Blade Runner 1982"))
        adapter.search(_season())
        adapter.search(_season(season=2))
    assert reads == ["search", "caps", "tvsearch", "tvsearch"]


@pytest.mark.parametrize(
    ("caps", "logged"),
    [
        (
            b"<error code='100' description='Incorrect user credentials'/>",
            "indexer refused the capabilities request: Incorrect user credentials (code 100)",
        ),
        (b"<rss/>", "indexer capabilities answer is not a caps document"),
        (b"not xml", "indexer capabilities answer is not XML"),
    ],
)
def test_unreadable_caps_fall_back_to_free_text_with_the_indexers_reason(
    caps: bytes, logged: str, caplog: pytest.LogCaptureFixture
) -> None:
    """A divergence: upstream fails the search; Solarr keeps the text search that worked."""

    with _indexer(caps) as (adapter, requests):
        adapter.search(_season())
        adapter.search(_season(season=2))
    assert requests == [
        {"t": "search", "q": "The Show: Name S01", "limit": "100"},
        {"t": "search", "q": "The Show: Name S02", "limit": "100"},
    ]
    [record] = [record for record in caplog.records if "capabilities" in record.getMessage()]
    assert record.levelname == "WARNING"
    assert logged in record.getMessage()
    assert "apikey" not in record.getMessage()


# -- the host keeps the caps across bounded searches -------------------------


@contextmanager
def _service(
    caps: bytes, *, clock: Callable[[], float] = monotonic, held: tuple[Event, Event] | None = None
) -> Generator[tuple[IndexerService, list[str]]]:
    """A host running the built-in Newznab adapter over a server counting each ``t``."""

    asked: list[str] = []
    answer = [caps]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            asked.append(dict(parse_qsl(urlparse(self.path).query))["t"])
            if asked[-1] == "caps" and held is not None:
                held[0].set()
                assert held[1].wait(30)
            payload = (
                answer[0] if dict(parse_qsl(urlparse(self.path).query))["t"] == "caps" else _RESULT
            )
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with TemporaryDirectory() as folder, serve(Handler) as url:
        database = Path(folder) / "library.db"
        migrate(database)
        engine = create_library_engine(database)
        service = IndexerService(
            discover_indexers(
                (entry_point("newznab", "solarr.builtins.newznab:definition", "solarr.indexers"),)
            ),
            PluginInstanceStore(engine, kind=INDEXER_KIND),
            WriteCoordinator(),
            channel=InProcessPluginChannel(clock=clock),
        )
        service.add(
            PluginInstance(None, "nz", "NZ", "org.solarr.newznab", 1, {"url": url, "api_key": "k"})
        )
        try:
            yield service, asked
        finally:
            engine.dispose()


_CAPS = _caps('<tv-search available="yes" supportedParams="q,season,ep,tvdbid"/>')


def test_bounded_searches_read_the_caps_once_per_ttl() -> None:
    """The instance runtime keeps caps across calls and refreshes at the TTL."""

    clock = [1000.0]
    with _service(_CAPS, clock=lambda: clock[0]) as (service, asked):
        for season in (1, 2, 3):
            assert service.search_with_timeout("nz", _season(season), 20)
        assert asked == ["caps", "tvsearch", "tvsearch", "tvsearch"]

        clock[0] += CAPABILITIES_TTL.total_seconds() - 1
        service.search_with_timeout("nz", _season(), 20)
        assert asked.count("caps") == 1
        clock[0] += 2
        service.search_with_timeout("nz", _season(), 20)
        assert asked.count("caps") == 2


def test_a_search_never_waits_on_another_searchs_caps_read() -> None:
    entered, release = Event(), Event()
    with _service(_CAPS, held=(entered, release)) as (service, asked):
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(service.search_with_timeout, "nz", _season(), 20)
            try:
                assert entered.wait(30)
                assert service.search_with_timeout("nz", _season(), 20)
                assert asked == ["caps", "search"]
            finally:
                release.set()
            assert first.result(timeout=5)
        service.search_with_timeout("nz", _season(), 20)
        assert asked == ["caps", "search", "tvsearch", "tvsearch"]


def test_a_failed_caps_read_searches_by_text_and_retries_later(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = [1000.0]
    with _service(
        b"<error code='100' description='Incorrect user credentials'/>", clock=lambda: clock[0]
    ) as (
        service,
        asked,
    ):
        assert service.search_with_timeout("nz", _season(), 20)
        assert service.search_with_timeout("nz", _season(), 20)
        assert asked == ["caps", "search", "search"]
        assert "capabilities read failed" in caplog.text
        clock[0] += CAPABILITIES_RETRY.total_seconds() + 1
        service.search_with_timeout("nz", _season(), 20)
        assert asked.count("caps") == 2


def test_structured_query_fields_validate() -> None:
    assert IndexerQuery("Q") == IndexerQuery("Q", (), 100, "", None, None, ())
    with pytest.raises(ValueError, match="season"):
        IndexerQuery("Q", season=-1)
    with pytest.raises(ValueError, match="episode needs a season"):
        IndexerQuery("Q", episode=1)


def test_newznab_surfaces_error_xml_in_probe_search_and_recent() -> None:
    """<error> XML is never silently swallowed as zero results or a valid probe."""

    error_xml = b'<?xml version="1.0"?><error code="100" description="Incorrect user credentials"/>'

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(error_xml)))
            self.end_headers()
            self.wfile.write(error_xml)

    with serve(Handler) as url:
        indexer = NewznabIndexer({"url": url, "api_key": "bad"}, protocol="usenet")
        probe = indexer.probe()
        assert not probe.ok
        assert "Incorrect user credentials" in probe.message
        assert "100" in probe.message

        with pytest.raises(ValueError, match=r"Incorrect user credentials \(code 100\)"):
            indexer.search(IndexerQuery("Show"))

        with pytest.raises(ValueError, match=r"Incorrect user credentials \(code 100\)"):
            indexer.recent(FeedRequest((5000,), limit=10), timeout=5.0)


def test_newznab_reads_enclosure_and_attr_size_and_enclosure_url_fallback() -> None:
    """Size falls back to <enclosure length> and <attr name='size'>; link to <enclosure url>."""

    feed = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/"
     xmlns:torznab="http://torznab.com/schemas/2015/feed">
  <channel>
    <item>
      <title>Enclosure.Length.1080p-GRP</title>
      <guid>non-url-guid-1</guid>
      <enclosure url="http://example.invalid/dl/1" length="123456" type="application/x-nzb"/>
    </item>
    <item>
      <title>Newznab.Attr.Size.1080p-GRP</title>
      <link>http://example.invalid/dl/2</link>
      <newznab:attr name="size" value="234567"/>
    </item>
    <item>
      <title>Zero.Enclosure.Falls.Back.To.Torznab.Attr.1080p-GRP</title>
      <link>http://example.invalid/dl/3</link>
      <enclosure url="http://example.invalid/dl/3" length="0" type="application/x-bittorrent"/>
      <torznab:attr name="size" value="345678"/>
    </item>
  </channel>
</rss>"""

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(feed)))
            self.end_headers()
            self.wfile.write(feed)

    with serve(Handler) as url:
        indexer = NewznabIndexer({"url": url, "api_key": "k"}, protocol="torrent")
        releases = indexer.search(IndexerQuery("Show"))

    assert [(release.title, release.download_url, release.size) for release in releases] == [
        ("Enclosure.Length.1080p-GRP", "http://example.invalid/dl/1", 123456),
        ("Newznab.Attr.Size.1080p-GRP", "http://example.invalid/dl/2", 234567),
        (
            "Zero.Enclosure.Falls.Back.To.Torznab.Attr.1080p-GRP",
            "http://example.invalid/dl/3",
            345678,
        ),
    ]


def test_newznab_caps_oversized_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse indexer responses larger than _MAX_RESPONSE_BYTES."""

    from solarr.builtins import _newznab

    monkeypatch.setattr(_newznab, "_MAX_RESPONSE_BYTES", 1024)
    oversized = b"<rss>" + b"x" * 4096 + b"</rss>"

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(oversized)))
            self.end_headers()
            self.wfile.write(oversized)

    with serve(Handler) as url:
        indexer = NewznabIndexer({"url": url, "api_key": "k"}, protocol="torrent")
        with pytest.raises(ValueError, match="indexer response exceeded 1024 bytes"):
            indexer.search(IndexerQuery("Show"))
        probe = indexer.probe()

    assert (probe.ok, probe.message) == (False, "indexer probe failed")
