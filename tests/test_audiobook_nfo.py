"""Tests for audiobook release NFO fetching, caching, rate limiting and enrichment (#118)."""

from __future__ import annotations

import logging
import pickle
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qsl, urlparse

import pytest

from solarr.acquisition.contract import TransferLifecycle
from solarr.acquisition.judging import ReleaseJudge
from solarr.acquisition.rss_sync import RssSync, RssSyncSettings
from solarr.acquisition.service import AcquisitionService
from solarr.builtins._http import active_deadline_timer_count
from solarr.builtins._newznab import NewznabIndexer
from solarr.host import WriteCoordinator
from solarr.media import (
    DEFAULT_AUDIOBOOK_READER,
    AudiobookModule,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
)
from solarr.plugins._nfo import NfoCache, NfoPolicy
from solarr.plugins.channel import InProcessPluginChannel, ProcessPluginChannel
from solarr.plugins.indexers import IndexerService
from solarr.plugins.provider_status import ProviderStatusService
from solarr.plugins.registry import discover_indexers
from solarr.policy.decision import DecisionPolicy
from solarr.quality.definitions import (
    AUDIOBOOK_DEFINITIONS,
    AUDIOBOOK_DOMAIN,
    DEFAULT_AUDIOBOOK_PROFILE,
    DEFAULT_PROFILE,
    QualityRegistry,
)
from solarr.queue import AcquisitionState, RejectionCategory
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.files import ItemFileStore
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.provider_status import ProviderStatusStore
from solarr_plugin_api import (
    INDEXER_KIND,
    SEARCH_KIND_AUDIOBOOK,
    ConfigField,
    DownloadHandle,
    FeedRequest,
    IndexerDefinition,
    IndexerQuery,
    PluginManifest,
    ProbeResult,
    Release,
    ReleaseNfo,
)

from .conftest import QuietHandler, entry_point, serve
from .test_audiobook_matching import _book, _running

# -- Newznab adapter -----------------------------------------------------------


def _usenet_release(
    *,
    title: str = "Frank Herbert - Dune [M4B]",
    guid: str = "rel-1",
    download_url: str = "http://example.invalid/getnzb/rel-1.nzb",
    info_url: str | None = None,
    has_nfo: bool | None = None,
    protocol: str = "usenet",
) -> Release:
    return Release(
        title,
        download_url,
        info_url=info_url,
        protocol=protocol,
        guid=guid,
        has_nfo=has_nfo,
        categories=(3030,),
    )


def _rss_with_nfo_attrs(protocol: str) -> tuple[Release, ...]:
    payload = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">
  <channel>
    <item>
      <title>Book One [M4B]</title>
      <guid>elem-guid-1</guid>
      <link>http://example.invalid/dl/1</link>
      <newznab:attr name="guid" value="attr-guid-1"/>
      <newznab:attr name="nfo" value="1"/>
    </item>
    <item>
      <title>Book Two [M4B]</title>
      <guid>elem-guid-2</guid>
      <link>http://example.invalid/dl/2</link>
      <newznab:attr name="hasnfo" value="false"/>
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
        adapter = NewznabIndexer({"url": url, "api_key": "secret-key"}, protocol=protocol)
        return adapter.search(IndexerQuery("Book", (3030,), kind=SEARCH_KIND_AUDIOBOOK))


def test_newznab_reads_guid_and_has_nfo_for_usenet_only() -> None:
    usenet = _rss_with_nfo_attrs("usenet")
    assert [(r.guid, r.has_nfo) for r in usenet] == [
        ("attr-guid-1", True),
        ("elem-guid-2", False),
    ]
    torrent = _rss_with_nfo_attrs("torrent")
    assert [(r.guid, r.has_nfo) for r in torrent] == [
        ("attr-guid-1", None),
        ("elem-guid-2", None),
    ]


def test_newznab_read_nfo_raw_cp437_banner_and_picklable() -> None:
    nfo_bytes = (
        "<=== SCENE NFO ===>\r\n"
        "╔══════════════════════════════╗\r\n"
        "║ Narrator...: Scott Brick     ║\r\n"
        "║ Duration...: 21:02:04        ║\r\n"
        "║ Audio......: M4B, Unabridged ║\r\n"
        "║ ASIN.......: b002v1of70      ║\r\n"
        "╚══════════════════════════════╝\r\n"
    ).encode("cp437")
    seen: list[dict[str, str]] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            seen.append(query)
            self.send_response(200)
            self.send_header("Content-Length", str(len(nfo_bytes)))
            self.end_headers()
            self.wfile.write(nfo_bytes)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "secret-key"}, protocol="usenet")
        assert pickle.dumps(adapter)
        nfo = adapter.read_nfo(_usenet_release(guid="abc123"), 5.0)
        assert pickle.dumps(adapter)

    assert seen == [{"t": "getnfo", "id": "abc123", "raw": "1", "apikey": "secret-key"}]
    assert nfo == ReleaseNfo(
        "ok",
        lead_narrator="Scott Brick",
        runtime_minutes=1262,
        abridged=False,
        asin="B002V1OF70",
    )


def test_newznab_read_nfo_parses_xml_nfo_and_item_with_conservative_attrs() -> None:
    xml_nfo = b"<nfo>Narrator: Scott Brick\nTotal Time: 10h 00m</nfo>"
    rss_item = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">
  <channel>
    <item>
      <description><![CDATA[Abridged: No]]></description>
      <newznab:attr name="narrator" value="Michael J. Sullivan"/>
      <newznab:attr name="runtime" value="1262"/>
      <newznab:attr name="asin" value="B002V1OF70"/>
    </item>
  </channel>
</rss>"""
    responses = [xml_nfo, rss_item]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            payload = responses.pop(0)
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "secret-key"}, protocol="usenet")
        first = adapter.read_nfo(_usenet_release(guid="1"), 5.0)
        second = adapter.read_nfo(_usenet_release(guid="2"), 5.0)

    assert first == ReleaseNfo("ok", lead_narrator="Scott Brick", runtime_minutes=600)
    # Bare integer runtime attr without units is ignored conservatively.
    assert second == ReleaseNfo(
        "ok",
        lead_narrator="Michael J. Sullivan",
        runtime_minutes=None,
        abridged=False,
        asin="B002V1OF70",
    )


@pytest.mark.parametrize(
    ("first_status", "first_body"),
    [
        (200, b'<error code="202" description="No such function"/>'),
        (200, b'<error code="203" description="Function not available"/>'),
        (400, b""),
        (404, b""),
        (405, b""),
        (501, b""),
    ],
)
def test_newznab_falls_back_from_getnfo_to_info_and_locks_mode(
    first_status: int, first_body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    from solarr.builtins import _newznab

    monkeypatch.setattr(_newznab, "_NFO_FALLBACK_DELAY", 0.0)
    calls: list[str] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            calls.append(query["t"])
            if query["t"] == "getnfo":
                body, status = first_body, first_status
            else:
                body, status = b"<nfo>Narrator: Scott Brick</nfo>", 200
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        first = adapter.read_nfo(_usenet_release(guid="1"), 5.0)
        second = adapter.read_nfo(_usenet_release(guid="2"), 5.0)

    assert calls == ["getnfo", "info", "info"]
    assert first.status == second.status == "ok"
    assert first.lead_narrator == second.lead_narrator == "Scott Brick"


def test_newznab_stops_asking_when_both_endpoints_unsupported_and_keeps_active_on_300(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.builtins import _newznab

    monkeypatch.setattr(_newznab, "_NFO_FALLBACK_DELAY", 0.0)
    calls: list[str] = []
    mode = ["missing"]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            calls.append(query["t"])
            if mode[0] == "missing":
                body = b'<error code="300" description="No such item"/>'
            else:
                body = b'<error code="202" description="No such function"/>'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert adapter.read_nfo(_usenet_release(guid="1"), 5.0).status == "missing"
        assert adapter.read_nfo(_usenet_release(guid="2"), 5.0).status == "missing"
        assert calls == ["getnfo", "getnfo"]

        mode[0] = "unsupported"
        assert adapter.read_nfo(_usenet_release(guid="3"), 5.0).status == "unsupported"
        assert adapter.read_nfo(_usenet_release(guid="4"), 5.0).status == "unsupported"
        assert calls == ["getnfo", "getnfo", "getnfo", "info"]


def test_newznab_skips_torznab_and_has_nfo_false_with_zero_http_calls() -> None:
    calls: list[str] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            calls.append(self.path)
            self.send_response(500)
            self.end_headers()

    with serve(Handler) as url:
        torznab = NewznabIndexer({"url": url, "api_key": "k"}, protocol="torrent")
        assert torznab.read_nfo(_usenet_release(protocol="torrent"), 5.0).status == "unsupported"
        usenet = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert usenet.read_nfo(_usenet_release(has_nfo=False), 5.0).status == "missing"

    assert calls == []


@pytest.mark.parametrize(
    ("guid", "download_url", "info_url", "expected_id"),
    [
        ("raw-id.nzb", "http://x/dl", None, "raw-id"),
        ("http://x/details/url-guid-1.nfo", "http://x/dl", None, "url-guid-1"),
        ("", "http://x/api?t=get&id=dl-query-id", None, "dl-query-id"),
        ("", "http://x/getnzb/dl-path-id.nzb", None, "dl-path-id"),
        ("", "http://x/other", "http://x/details/info-path-id", "info-path-id"),
        ("", "http://x/other", "http://x/view?guid=info-q", "info-q"),
    ],
)
def test_newznab_extracts_release_id_from_multiple_shapes(
    guid: str, download_url: str, info_url: str | None, expected_id: str
) -> None:
    ids: list[str] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            ids.append(query["id"])
            body = b"Narrator: Scott Brick"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert (
            adapter.read_nfo(
                _usenet_release(guid=guid, download_url=download_url, info_url=info_url), 5.0
            ).status
            == "ok"
        )

    assert ids == [expected_id]


def test_newznab_rate_limits_and_cleans_up_http_error_timers() -> None:
    http_date = format_datetime(datetime.now(UTC) + timedelta(seconds=45), usegmt=True)
    cases: list[tuple[int, dict[str, str], bytes]] = [
        (429, {"Retry-After": "12"}, b""),
        (429, {"Retry-After": http_date}, b""),
        (503, {"Retry-After": "30"}, b""),
        (200, {}, b'<error code="500" description="Request limit reached"/>'),
    ]
    calls: list[str] = []

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            calls.append(query["t"])
            code, headers, body = cases.pop(0)
            self.send_response(code)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        first = adapter.read_nfo(_usenet_release(guid="1"), 5.0)
        second = adapter.read_nfo(_usenet_release(guid="2"), 5.0)
        third = adapter.read_nfo(_usenet_release(guid="3"), 5.0)
        fourth = adapter.read_nfo(_usenet_release(guid="4"), 5.0)

    assert calls == ["getnfo", "getnfo", "getnfo", "getnfo"]
    assert first == ReleaseNfo("rate_limited", retry_after_seconds=12.0)
    assert second.status == "rate_limited"
    assert second.retry_after_seconds is not None and 20.0 <= second.retry_after_seconds <= 50.0
    assert third == ReleaseNfo("rate_limited", retry_after_seconds=30.0)
    assert fourth == ReleaseNfo("rate_limited")
    assert active_deadline_timer_count() == 0


def test_newznab_caps_oversized_nfo_and_refuses_cross_origin_redirect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.builtins import _newznab

    monkeypatch.setattr(_newznab, "_MAX_NFO_BYTES", 128)
    oversized = b"x" * 512

    class BigHandler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(oversized)))
            self.end_headers()
            self.wfile.write(oversized)

    with serve(BigHandler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "super-secret"}, protocol="usenet")
        with pytest.raises(ValueError, match="indexer NFO response exceeded 128 bytes"):
            adapter.read_nfo(_usenet_release(guid="1"), 5.0)

    class RedirectHandler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", "http://other.invalid/nfo")
            self.end_headers()

    with serve(RedirectHandler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "super-secret"}, protocol="usenet")
        with pytest.raises(ValueError, match="cross-origin redirect"):
            adapter.read_nfo(_usenet_release(guid="2"), 5.0)


# -- Host NFO cache, rate limiter & worker conformance -------------------------


def test_nfo_cache_pacing_cooldown_unsupported_eviction_and_raw_text_parsing() -> None:
    now = [100.0]
    slept: list[float] = []
    calls: list[str] = []
    responses: list[ReleaseNfo | None] = [
        ReleaseNfo("ok", text="Narrator: Scott Brick\nDuration: 10:00:00"),
        ReleaseNfo("missing"),
        ReleaseNfo("rate_limited", retry_after_seconds=20.0),
        ReleaseNfo("ok", lead_narrator="Simon Vance"),
        ReleaseNfo("unsupported"),
    ]

    def pause(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    policy = NfoPolicy(
        clock=lambda: now[0],
        pause=pause,
        min_interval=2.0,
        cache_ttl=100.0,
        missing_ttl=50.0,
        unsupported_ttl=500.0,
        max_entries=2,
    )
    cache = NfoCache(policy)

    def invoke(release: Release) -> Callable[[float], ReleaseNfo | None]:
        def run(_budget: float) -> ReleaseNfo | None:
            calls.append(release.guid)
            return responses.pop(0)

        return run

    r1, r2, r3, r4 = (
        _usenet_release(guid="1"),
        _usenet_release(guid="2"),
        _usenet_release(guid="3"),
        _usenet_release(guid="4"),
    )

    first = cache.read("ix", r1, 5.0, invoke(r1), "IX")
    assert first == ReleaseNfo("ok", lead_narrator="Scott Brick", runtime_minutes=600)
    assert first.text == ""
    # Cache hit skips pacing and network.
    assert cache.read("ix", r1, 5.0, invoke(r1), "IX") == first
    assert slept == []
    assert calls == ["1"]

    # Second fetch paces by min_interval.
    missing = cache.read("ix", r2, 5.0, invoke(r2), "IX")
    assert missing == ReleaseNfo("missing")
    assert slept == [2.0]
    assert calls == ["1", "2"]

    # Rate limit pauses subsequent misses while keeping cached hits readable.
    # Reading r1 refreshes it in the LRU, so r2 becomes the oldest entry.
    now[0] += 5.0
    assert cache.read("ix", r3, 5.0, invoke(r3), "IX") is None
    assert cache.read("ix", r4, 5.0, invoke(r4), "IX") is None
    assert cache.cached("ix", r1) == first
    assert calls == ["1", "2", "3"]

    # After cooldown expires, requests resume.
    now[0] += 21.0
    fetched_r3 = cache.read("ix", r3, 5.0, invoke(r3), "IX")
    assert fetched_r3 == ReleaseNfo("ok", lead_narrator="Simon Vance")
    # LRU max_entries=2 evicted r2 (least recently used) when r3 was stored.
    assert cache.cached("ix", r2) is None
    assert cache.cached("ix", r1) == first

    # Unsupported stops further uncached reads until forget().
    assert cache.read("ix", r4, 5.0, invoke(r4), "IX") is None
    assert cache.read("ix", r2, 5.0, invoke(r2), "IX") is None
    assert calls == ["1", "2", "3", "3", "4"]
    cache.forget("ix")
    responses.append(ReleaseNfo("ok", lead_narrator="Orlagh Cassidy"))
    assert cache.read("ix", r2, 5.0, invoke(r2), "IX") == ReleaseNfo(
        "ok", lead_narrator="Orlagh Cassidy"
    )


class _FlakyNfoIndexer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self.mode = configuration.get("mode", "fail")

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ok")

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        return ()

    def read_nfo(self, release: Release, timeout: float) -> ReleaseNfo:
        _FLAKY_CALLS.append(self.mode)
        if self.mode == "fail":
            raise RuntimeError("http://indexer.invalid/api?apikey=my-secret-token boom")
        if self.mode == "unsupported":
            return ReleaseNfo("unsupported")
        return ReleaseNfo("ok", lead_narrator="Scott Brick")


_FLAKY_CALLS: list[str] = []
flaky_nfo_definition = IndexerDefinition(
    PluginManifest(
        "tests.flaky.nfo",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search"}),
        (ConfigField("mode", False),),
        kind=INDEXER_KIND,
    ),
    _FlakyNfoIndexer,
)


def test_indexer_service_read_nfo_never_records_failure_and_forgets_on_replace_remove(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    now = [100.0]
    _FLAKY_CALLS.clear()
    registry = discover_indexers(
        (entry_point("flaky", "tests.test_audiobook_nfo:flaky_nfo_definition", "solarr.indexers"),)
    )
    status = ProviderStatusService(
        ProviderStatusStore(engine, kind=INDEXER_KIND), kind_label="indexer"
    )
    service = IndexerService(
        registry,
        PluginInstanceStore(engine, kind=INDEXER_KIND),
        WriteCoordinator(),
        status=status,
        channel=InProcessPluginChannel(),
        nfo_policy=NfoPolicy(clock=lambda: now[0], pause=lambda s: None, min_interval=0.0),
    )
    instance = service.add(
        PluginInstance(None, "ix", "IX", "tests.flaky.nfo", 1, {"mode": "fail"})
    ).instance
    try:
        with caplog.at_level(logging.WARNING, logger="solarr"):
            assert service.read_nfo("ix", _usenet_release(guid="1")) is None
        assert "my-secret-token" not in caplog.text
        assert status.get("ix").escalation_level == 0
        assert service.blocked(["ix"]) == {}

        # Unsupported is remembered until replace() clears it.
        service.replace(replace(instance, configuration={"mode": "unsupported"}))
        assert service.read_nfo("ix", _usenet_release(guid="2")) is None
        assert service.read_nfo("ix", _usenet_release(guid="3")) is None
        assert _FLAKY_CALLS == ["fail", "unsupported"]

        service.replace(replace(instance, configuration={"mode": "ok"}))
        assert service.read_nfo("ix", _usenet_release(guid="2")) == ReleaseNfo(
            "ok", lead_narrator="Scott Brick"
        )
        assert _FLAKY_CALLS == ["fail", "unsupported", "ok"]

        service.remove("ix")
        assert service.cached_nfo("ix", _usenet_release(guid="2")) is None
    finally:
        engine.dispose()


def test_read_nfo_crosses_a_real_worker(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    channel = ProcessPluginChannel()
    try:
        indexers = IndexerService(
            discover_indexers(
                tuple(
                    entry_point(name, f"tests.channel_plugins:{name}_definition", "x")
                    for name in ("unscoped", "nfo")
                )
            ),
            PluginInstanceStore(engine, kind=INDEXER_KIND),
            WriteCoordinator(),
            channel=channel,
            nfo_policy=NfoPolicy(min_interval=0.0),
        )
        for key, plugin, config in (
            ("old", "unscoped", {}),
            ("cap", "nfo", {}),
            ("dead", "nfo", {"nfo": "crash"}),
        ):
            indexers.add(PluginInstance(None, key, key, f"tests.channel.{plugin}", 1, config))

        assert indexers.read_nfo("old", _usenet_release(guid="1")) is None
        assert indexers.read_nfo("cap", _usenet_release(guid="1")) == ReleaseNfo(
            "ok", lead_narrator="Scott Brick", runtime_minutes=1262
        )
        assert indexers.read_nfo("dead", _usenet_release(guid="1")) is None
    finally:
        channel.shutdown()
        engine.dispose()


# -- End-to-end acquisition & RSS sync -----------------------------------------


@dataclass
class _HarnessIndexers:
    releases: Mapping[str, tuple[Release, ...]]
    nfos: Mapping[tuple[str, str], ReleaseNfo | None]
    nfo_calls: list[tuple[str, str]]
    cache: NfoCache
    _fail_on: frozenset[tuple[str, str]] = frozenset()

    def capable_selection(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None
    ) -> tuple[tuple[str, ...], bool]:
        return tuple(self.releases), bool(self.releases)

    def searches(self, key: str, kind: str) -> bool:
        return True

    def blocked(self, keys: Sequence[str]) -> Mapping[str, datetime]:
        return {}

    def answer_limit(self, key: str, usual: float) -> float:
        return usual

    def search_with_timeout(
        self, key: str, query: IndexerQuery, timeout: float
    ) -> tuple[Release, ...]:
        return self.releases.get(key, ())

    def recent_with_timeout(
        self, key: str, request: FeedRequest, timeout: float
    ) -> tuple[Release, ...]:
        if request.kind == SEARCH_KIND_AUDIOBOOK:
            return (
                tuple(r for group in self.releases.values() for r in group)
                if key in self.releases
                else ()
            )
        return ()

    def record_success(self, key: str) -> None:
        pass

    def record_failure(self, key: str) -> None:
        pass

    def display_name(self, key: str) -> str:
        return key.upper()

    def minimum_seeders(self, key: str) -> int:
        return 0

    def cached_nfo(self, key: str, release: Release) -> ReleaseNfo | None:
        return self.cache.cached(key, release)

    def read_nfo(self, key: str, release: Release, timeout: float = 5.0) -> ReleaseNfo | None:
        def invoke(_budget: float) -> ReleaseNfo | None:
            self.nfo_calls.append((key, release.guid))
            if (key, release.guid) in self._fail_on:
                return None
            return self.nfos.get((key, release.guid), ReleaseNfo("missing"))

        return self.cache.read(key, release, timeout, invoke, self.display_name(key))


def _audiobook_policy() -> DecisionPolicy:
    registry = QualityRegistry(AUDIOBOOK_DEFINITIONS, domain=AUDIOBOOK_DOMAIN)
    return DecisionPolicy(registry, DEFAULT_AUDIOBOOK_PROFILE, reader=DEFAULT_AUDIOBOOK_READER)


def _video_policy() -> DecisionPolicy:
    return DecisionPolicy(QualityRegistry(), DEFAULT_PROFILE)


def _judge(
    tmp_path: Path,
    module: Any,
    indexers: _HarnessIndexers,
    *,
    max_nfo_lookups: int = 10,
    policy: DecisionPolicy | None = None,
    clock: Callable[[], float] | None = None,
) -> tuple[ReleaseJudge, AcquisitionStore]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = AcquisitionStore(engine)
    files = ItemFileStore(engine)
    chosen = _audiobook_policy() if policy is None else policy
    kwargs: dict[str, Any] = {}
    if clock is not None:
        kwargs["clock"] = clock
    judge = ReleaseJudge(
        module_for=lambda owner: module if owner == module.owner else None,
        policy_for=lambda _target: chosen,
        indexers=cast(Any, indexers),
        store=store,
        files=files,
        max_nfo_lookups=max_nfo_lookups,
        **kwargs,
    )
    return judge, store


def test_judge_rejects_wrong_narrator_and_runtime_and_prefers_matching_nfo(
    tmp_path: Path,
) -> None:
    record = _running(_book("dune", narrator="Scott Brick"), 1262)
    module = AudiobookModule("audiobook", (record,))
    target, item = record.target, "default"

    wrong_narrator = _usenet_release(guid="wrong-n", download_url="http://x/1")
    wrong_runtime = _usenet_release(guid="wrong-r", download_url="http://x/2")
    right_narrator = _usenet_release(guid="right-n", download_url="http://x/3")
    no_nfo = _usenet_release(guid="no-nfo", download_url="http://x/4", has_nfo=False)
    indexers = _HarnessIndexers(
        releases={"ix": (wrong_narrator, wrong_runtime, right_narrator, no_nfo)},
        nfos={
            ("ix", "wrong-n"): ReleaseNfo("ok", lead_narrator="Simon Vance"),
            ("ix", "wrong-r"): ReleaseNfo("ok", runtime_minutes=480),
            ("ix", "right-n"): ReleaseNfo("ok", lead_narrator="Scott Brick"),
        },
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    judge, _ = _judge(tmp_path, module, indexers)

    assessment = judge.assess(target, (item,))
    by_guid = {entry.release.guid: entry for entry in assessment.graded}

    assert by_guid["wrong-n"].grade is None
    assert by_guid["wrong-n"].category is RejectionCategory.MISMATCH
    assert "Simon Vance" in by_guid["wrong-n"].reason
    assert by_guid["wrong-r"].grade is None
    assert by_guid["wrong-r"].category is RejectionCategory.MISMATCH
    assert by_guid["right-n"].grade is not None
    assert by_guid["no-nfo"].grade is not None
    # Matching NFO narrator beats unlabeled release.
    assert assessment.graded[0].release.guid == "right-n"
    assert ("ix", "no-nfo") not in indexers.nfo_calls


def test_namesake_disambiguation_and_manual_grab_reuse_cache_without_extra_fetch(
    tmp_path: Path,
) -> None:
    brick = _running(_book("brick", narrator="Scott Brick", asin="B002V1OF70"), 1262)
    vance = _running(_book("vance", narrator="Simon Vance", asin="B0000547CO"), 480)
    module = AudiobookModule("audiobook", (brick, vance))
    release = _usenet_release(guid="same-1")
    indexers = _HarnessIndexers(
        releases={"ix": (release,)},
        nfos={("ix", "same-1"): ReleaseNfo("ok", lead_narrator="Scott Brick")},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    judge, store = _judge(tmp_path, module, indexers)

    class _FakeClients:
        def capable_keys(self, required: frozenset[str]) -> tuple[str, ...]:
            return ("sab",)

        def start_download_with_timeout(self, *_args: Any, **_kwargs: Any) -> DownloadHandle:
            return DownloadHandle("h-1")

    service = AcquisitionService(
        judging=judge,
        file_facts=lambda _t, _q, _r: None,
        indexers=cast(Any, indexers),
        download_clients=cast(Any, _FakeClients()),
        store=store,
        writes=WriteCoordinator(),
        transfer_lifecycle=TransferLifecycle(),
    )

    candidates = service.candidates(brick.target, ("default",))
    assert len(candidates) == 1
    assert candidates[0].accepted is True
    assert indexers.nfo_calls == [("ix", "same-1")]

    # Grabbing the held candidate uses the enriched release without re-fetching NFO.
    grabbed = service.grab_candidate(candidates[0].id)
    assert grabbed.state is AcquisitionState.GRABBED
    assert indexers.nfo_calls == [("ix", "same-1")]


def test_clear_releases_and_video_searches_and_failures_make_minimal_or_no_nfo_calls(
    tmp_path: Path,
) -> None:
    record = _running(_book("dune", narrator="Scott Brick", asin="B002V1OF70"), 1262)
    module = AudiobookModule("audiobook", (record,))
    clear_title = _usenet_release(
        title="Frank Herbert - Dune read by Scott Brick [M4B]",
        guid="clear-t",
        download_url="http://x/1",
    )
    clear_asin = _usenet_release(
        title="Frank Herbert - Dune B002V1OF70 [M4B]",
        guid="clear-a",
        download_url="http://x/2",
    )
    clear_desc = replace(
        _usenet_release(guid="clear-d", download_url="http://x/3"),
        lead_narrator="Scott Brick",
    )
    unclear = _usenet_release(guid="unclear", download_url="http://x/4")
    indexers = _HarnessIndexers(
        releases={"ix": (clear_title, clear_asin, clear_desc, unclear)},
        nfos={},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
        _fail_on=frozenset({("ix", "unclear")}),
    )
    judge, _ = _judge(tmp_path, module, indexers)

    assessment = judge.assess(record.target, ("default",))
    assert indexers.nfo_calls == [("ix", "unclear")]
    # Failed NFO never blocks the search.
    assert all(entry.grade is not None for entry in assessment.graded)

    # Movie search never triggers NFO reads.
    movie_target = LibraryTarget("movie", "dune-2021")
    movie_module = MovieModule(
        "movie",
        (
            MovieRecord(
                movie_target,
                "Dune",
                (),
                2021,
                (MovieEdition(MediaItem(movie_target, "default"), is_default=True),),
            ),
        ),
    )
    movie_indexers = _HarnessIndexers(
        releases={"ix": (_usenet_release(title="Dune.2021.1080p.WEB-DL-GRP", guid="m1"),)},
        nfos={},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    movie_judge, _ = _judge(
        tmp_path / "movie", movie_module, movie_indexers, policy=_video_policy()
    )
    movie_judge.assess(movie_target, ("default",))
    assert movie_indexers.nfo_calls == []


def test_nfo_lookup_cap_prioritizes_best_ranked_and_cache_hits_are_free(tmp_path: Path) -> None:
    record = _running(_book("dune", narrator="Scott Brick"), 1262)
    module = AudiobookModule("audiobook", (record,))
    best = _usenet_release(
        title="Frank Herbert - Dune [FLAC]", guid="best", download_url="http://x/1"
    )
    mid = _usenet_release(title="Frank Herbert - Dune [M4B]", guid="mid", download_url="http://x/2")
    low = _usenet_release(title="Frank Herbert - Dune [MP3]", guid="low", download_url="http://x/3")
    cache = NfoCache(NfoPolicy(min_interval=0.0))
    # Pre-warm cache for `low`.
    cache.read(
        "ix",
        low,
        5.0,
        lambda _b: ReleaseNfo("ok", lead_narrator="Simon Vance"),
        "IX",
    )
    indexers = _HarnessIndexers(
        releases={"ix": (low, mid, best)},
        nfos={
            ("ix", "best"): ReleaseNfo("ok", lead_narrator="Scott Brick"),
            ("ix", "mid"): ReleaseNfo("ok", lead_narrator="Scott Brick"),
        },
        nfo_calls=[],
        cache=cache,
    )
    judge, _ = _judge(tmp_path, module, indexers, max_nfo_lookups=1)

    assessment = judge.assess(record.target, ("default",))
    # Only the best release consumes the 1 uncached lookup budget.
    assert indexers.nfo_calls == [("ix", "best")]
    by_guid = {entry.release.guid: entry for entry in assessment.graded}
    # Cached hit for `low` still applied despite the cap!
    assert by_guid["low"].grade is None
    assert by_guid["low"].category is RejectionCategory.MISMATCH


def test_rss_sync_disambiguates_namesake_and_rejects_wrong_narrator_via_nfo(
    tmp_path: Path,
) -> None:
    from solarr.acquisition.upgrades import UpgradeCandidate

    brick = _running(_book("brick", narrator="Scott Brick", asin="B002V1OF70"), 1262)
    vance = _running(_book("vance", narrator="Simon Vance", asin="B0000547CO"), 480)
    module = AudiobookModule("audiobook", (brick, vance))
    feed_release = _usenet_release(guid="rss-1")
    cache = NfoCache(NfoPolicy(min_interval=0.0))
    indexers = _HarnessIndexers(
        releases={"ix": (feed_release,)},
        nfos={("ix", "rss-1"): ReleaseNfo("ok", lead_narrator="Scott Brick")},
        nfo_calls=[],
        cache=cache,
    )

    class _Wanted:
        def monitored_upgradable(self) -> tuple[UpgradeCandidate, ...]:
            return (
                UpgradeCandidate(brick.target, "default", "ab", None, "missing"),
                UpgradeCandidate(vance.target, "default", "ab", None, "missing"),
            )

    submitted: list[
        tuple[LibraryTarget, tuple[str, ...], Sequence[tuple[Release, str]] | None]
    ] = []

    class _FakeAcquisitions:
        def start(
            self,
            target: LibraryTarget,
            item_keys: tuple[str, ...],
            category: str = "",
            *,
            quiet: bool = False,
            candidates: Sequence[tuple[Release, str]] | None = None,
        ) -> Any:
            submitted.append((target, item_keys, candidates))
            return replace(
                _dummy_record(target, item_keys),
                state=AcquisitionState.GRABBED,
            )

        def live(self) -> tuple[Any, ...]:
            return ()

    database = tmp_path / "rss.db"
    migrate(database)
    engine = create_library_engine(database)
    rss = RssSync(
        lambda: (module,),
        cast(Any, indexers),
        _Wanted(),
        _FakeAcquisitions(),
        lambda _t: (),
        RssSyncSettings(HostSettingsStore(engine)),
    )
    rss.run()
    assert len(submitted) == 1
    assert submitted[0][0] == brick.target
    assert indexers.nfo_calls == [("ix", "rss-1")]

    # Single-target feed release with wrong NFO narrator is rejected by ReleaseJudge.
    single_module = AudiobookModule("audiobook", (vance,))
    single_indexers = _HarnessIndexers(
        releases={"ix": (_usenet_release(guid="rss-wrong"),)},
        nfos={("ix", "rss-wrong"): ReleaseNfo("ok", lead_narrator="Scott Brick")},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    judge, _ = _judge(tmp_path / "single", single_module, single_indexers)
    assessment = judge.assess(
        vance.target, ("default",), supplied=((_usenet_release(guid="rss-wrong"), "ix"),)
    )
    assert assessment.graded[0].grade is None
    assert assessment.graded[0].category is RejectionCategory.MISMATCH
    assert "Scott Brick" in assessment.graded[0].reason


def test_judge_settles_missing_production_label_via_nfo(tmp_path: Path) -> None:
    drama = replace(
        _book("drama", "Dune [Dramatized Adaptation]", narrator="Ann Lee", asin="B0DRAMA001"),
        publisher="GraphicAudio",
    )
    module = AudiobookModule("audiobook", (drama,))
    release = _usenet_release(guid="prod-1")
    indexers = _HarnessIndexers(
        releases={"ix": (release,)},
        nfos={("ix", "prod-1"): ReleaseNfo("ok", lead_narrator="Ann Lee")},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    judge, _ = _judge(tmp_path, module, indexers)

    assessment = judge.assess(drama.target, ("default",))
    assert assessment.graded[0].grade is not None
    assert indexers.nfo_calls == [("ix", "prod-1")]


def _dummy_record(target: LibraryTarget, item_keys: tuple[str, ...]) -> Any:
    from solarr.queue import AcquisitionRecord

    return AcquisitionRecord("1", target, item_keys, AcquisitionState.FAILED, "Dune", "")


def test_newznab_404_on_both_endpoints_returns_missing_without_disabling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.builtins import _newznab

    monkeypatch.setattr(_newznab, "_NFO_FALLBACK_DELAY", 0.0)
    calls: list[tuple[str, str]] = []
    mode = ["missing"]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            calls.append((query["t"], query["id"]))
            if mode[0] == "missing":
                status, body = 404, b""
            else:
                status, body = 200, b"Narrator: Scott Brick"
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert adapter.read_nfo(_usenet_release(guid="1"), 5.0).status == "missing"
        mode[0] = "ok"
        assert adapter.read_nfo(_usenet_release(guid="2"), 5.0) == ReleaseNfo(
            "ok", lead_narrator="Scott Brick"
        )

    assert calls == [("getnfo", "1"), ("info", "1"), ("getnfo", "2")]


def test_newznab_conflicting_body_and_attr_facts_cancel_and_501_xml_is_unsupported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.builtins import _newznab

    monkeypatch.setattr(_newznab, "_NFO_FALLBACK_DELAY", 0.0)
    conflict_xml = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">
  <channel>
    <item>
      <description><![CDATA[Narrator: Simon Vance\nASIN: B0000547CO\nAbridged: Yes]]></description>
      <newznab:attr name="narrator" value="Scott Brick"/>
      <newznab:attr name="asin" value="B002V1OF70"/>
      <newznab:attr name="abridged" value="no"/>
    </item>
  </channel>
</rss>"""
    not_impl = b'<error code="501" description="Not Implemented"/>'
    responses: list[tuple[int, bytes]] = [(200, conflict_xml), (501, not_impl), (501, not_impl)]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            status, body = responses.pop(0)
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert adapter.read_nfo(_usenet_release(guid="1"), 5.0) == ReleaseNfo("ok")
        other = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert other.read_nfo(_usenet_release(guid="2"), 5.0).status == "unsupported"


def test_torrent_releases_never_trigger_nfo_reads_and_forget_blocks_stale_writeback() -> None:
    from threading import Event, Thread

    torrent = _usenet_release(guid="tor-1", protocol="torrent")
    record = _running(_book("dune", narrator="Scott Brick"), 1262)
    module = AudiobookModule("audiobook", (record,))
    indexers = _HarnessIndexers(
        releases={"ix": (torrent,)},
        nfos={("ix", "tor-1"): ReleaseNfo("ok", lead_narrator="Simon Vance")},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        judge, _ = _judge(Path(folder), module, indexers)
        judge.assess(record.target, ("default",))
    assert indexers.nfo_calls == []

    # In-flight read finishing after forget() must not repopulate the cache.
    entered, release_wait = Event(), Event()
    cache = NfoCache(NfoPolicy(min_interval=0.0))
    req = _usenet_release(guid="race-1")

    def slow_invoke(_budget: float) -> ReleaseNfo:
        entered.set()
        assert release_wait.wait(5)
        return ReleaseNfo("ok", lead_narrator="Scott Brick")

    worker = Thread(target=lambda: cache.read("ix", req, 5.0, slow_invoke, "IX"))
    worker.start()
    assert entered.wait(5)
    cache.forget("ix")
    release_wait.set()
    worker.join(timeout=5)
    assert cache.cached("ix", req) is None


def test_judge_exhausted_network_budget_still_applies_later_cached_nfo(tmp_path: Path) -> None:
    record = _running(_book("dune", narrator="Scott Brick"), 1262)
    module = AudiobookModule("audiobook", (record,))
    best = _usenet_release(
        title="Frank Herbert - Dune [FLAC]", guid="best", download_url="http://x/1"
    )
    low = _usenet_release(title="Frank Herbert - Dune [MP3]", guid="low", download_url="http://x/2")
    cache = NfoCache(NfoPolicy(min_interval=0.0))
    cache.read("ix", low, 5.0, lambda _b: ReleaseNfo("ok", lead_narrator="Simon Vance"), "IX")
    indexers = _HarnessIndexers(
        releases={"ix": (low, best)},
        nfos={("ix", "best"): ReleaseNfo("ok", lead_narrator="Scott Brick")},
        nfo_calls=[],
        cache=cache,
    )
    # 1) Exhausted operation_guard (31.0s <= NFO_MIN_OPERATION_HEADROOM).
    judge_op, _ = _judge(tmp_path / "op", module, indexers)
    assessment_op = judge_op.assess(record.target, ("default",), operation_guard=lambda: 31.0)
    by_guid_op = {entry.release.guid: entry for entry in assessment_op.graded}
    assert indexers.nfo_calls == []
    assert by_guid_op["low"].grade is None
    assert by_guid_op["low"].category is RejectionCategory.MISMATCH
    assert "Simon Vance" in by_guid_op["low"].reason

    # 2) Exhausted pass_deadline.
    ticks = iter([0.0, 20.0, 20.0])
    judge_pass, _ = _judge(tmp_path / "pass", module, indexers, clock=lambda: next(ticks, 20.0))
    assessment_pass = judge_pass.assess(
        record.target, ("default",), supplied=((low, "ix"), (best, "ix"))
    )
    by_guid_pass = {entry.release.guid: entry for entry in assessment_pass.graded}
    assert indexers.nfo_calls == []
    assert by_guid_pass["low"].grade is None
    assert by_guid_pass["low"].category is RejectionCategory.MISMATCH
    assert "Simon Vance" in by_guid_pass["low"].reason


def test_newznab_code_300_nfo_not_available_stays_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.builtins import _newznab

    monkeypatch.setattr(_newznab, "_NFO_FALLBACK_DELAY", 0.0)
    calls: list[tuple[str, str]] = []
    mode = ["missing"]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            calls.append((query["t"], query["id"]))
            if mode[0] == "missing":
                body = b'<error code="300" description="NFO not available"/>'
            else:
                body = b"Narrator: Scott Brick"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert adapter.read_nfo(_usenet_release(guid="1"), 5.0).status == "missing"
        mode[0] = "ok"
        assert adapter.read_nfo(_usenet_release(guid="2"), 5.0) == ReleaseNfo(
            "ok", lead_narrator="Scott Brick"
        )

    assert calls == [("getnfo", "1"), ("getnfo", "2")]


def test_nfo_cache_queued_reads_do_not_bypass_replacement_cooldown() -> None:
    from threading import Event, Thread

    now = [100.0]
    first_entered, release_first = Event(), Event()
    queued_done = Event()
    invoked: list[str] = []
    cache = NfoCache(NfoPolicy(clock=lambda: now[0], pause=lambda _s: None, min_interval=0.0))
    r1 = _usenet_release(guid="1")
    r2 = _usenet_release(guid="2")
    r3 = _usenet_release(guid="3")

    def slow_first(_budget: float) -> ReleaseNfo:
        first_entered.set()
        assert release_first.wait(5)
        return ReleaseNfo("ok", lead_narrator="Scott Brick")

    def queued_invoke(_budget: float) -> ReleaseNfo:
        invoked.append("queued")
        return ReleaseNfo("ok", lead_narrator="Simon Vance")

    t1 = Thread(target=lambda: cache.read("ix", r1, 5.0, slow_first, "IX"))
    t2 = Thread(
        target=lambda: (
            cache.read("ix", r2, 5.0, queued_invoke, "IX"),
            queued_done.set(),
        )
    )
    t1.start()
    assert first_entered.wait(5)
    t2.start()
    # Give t2 a moment to block on state.lock, then replace state and install cooldown.
    import time

    time.sleep(0.05)
    cache.forget("ix")
    assert (
        cache.read(
            "ix", r3, 5.0, lambda _b: ReleaseNfo("rate_limited", retry_after_seconds=80.0), "IX"
        )
        is None
    )
    release_first.set()
    t1.join(timeout=5)
    t2.join(timeout=5)
    assert queued_done.is_set()
    assert invoked == []

    # Same protection across pause() sleep when forget() happens mid-pause.
    pause_entered, release_pause = Event(), Event()

    def blocking_pause(_seconds: float) -> None:
        pause_entered.set()
        assert release_pause.wait(5)

    p_cache = NfoCache(NfoPolicy(clock=lambda: now[0], pause=blocking_pause, min_interval=1.0))
    assert p_cache.read("ix", r1, 5.0, lambda _b: ReleaseNfo("ok", lead_narrator="A B"), "IX")
    p_invoked: list[str] = []

    def p_invoke(_budget: float) -> ReleaseNfo:
        p_invoked.append("paused-queued")
        return ReleaseNfo("ok", lead_narrator="C D")

    tp = Thread(target=lambda: p_cache.read("ix", r2, 5.0, p_invoke, "IX"))
    tp.start()
    assert pause_entered.wait(5)
    p_cache.forget("ix")
    release_pause.set()
    tp.join(timeout=5)
    assert p_invoked == []


def test_newznab_probe_fallback_pacing_and_hour_long_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.builtins import _newznab

    slept: list[float] = []
    monkeypatch.setattr(_newznab, "_NFO_FALLBACK_DELAY", 1.0)
    monkeypatch.setattr(_newznab, "sleep", lambda seconds: slept.append(seconds))
    calls: list[str] = []
    responses: list[tuple[int, dict[str, str], bytes]] = [
        (200, {}, b'<error code="202" description="No such function"/>'),
        (200, {}, b"<nfo>Narrator: Scott Brick</nfo>"),
        (429, {"Retry-After": "3600"}, b""),
    ]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            query = dict(parse_qsl(urlparse(self.path).query))
            calls.append(query["t"])
            code, headers, body = responses.pop(0)
            self.send_response(code)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert adapter.read_nfo(_usenet_release(guid="1"), 5.0) == ReleaseNfo(
            "ok", lead_narrator="Scott Brick"
        )
        assert slept == [1.0]
        assert calls == ["getnfo", "info"]

        limited = adapter.read_nfo(_usenet_release(guid="2"), 5.0)
        assert limited == ReleaseNfo("rate_limited", retry_after_seconds=3600.0)

        # Tight budget <= fallback delay aborts before sending info, yet remembers info mode.
        tight_adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        responses.append((200, {}, b'<error code="202" description="No such function"/>'))
        with pytest.raises(TimeoutError):
            tight_adapter.read_nfo(_usenet_release(guid="3"), 0.5)
        assert tight_adapter._nfo_mode == "info"

    # Host NfoCache honors the full 3600s cooldown without clamping to 900s.
    now = [100.0]
    cache = NfoCache(NfoPolicy(clock=lambda: now[0], pause=lambda _s: None, min_interval=0.0))
    r1 = _usenet_release(guid="rl-1")
    r2 = _usenet_release(guid="rl-2")
    assert cache.read("ix", r1, 5.0, lambda _b: limited, "IX") is None
    now[0] += 1800.0
    later_calls: list[str] = []
    assert (
        cache.read(
            "ix",
            r2,
            5.0,
            lambda _b: (later_calls.append("called"), ReleaseNfo("ok"))[1],
            "IX",
        )
        is None
    )
    assert later_calls == []
    now[0] += 1801.0
    assert cache.read("ix", r2, 5.0, lambda _b: ReleaseNfo("ok"), "IX") == ReleaseNfo("ok")


def test_full_cast_description_merges_personal_nfo_narrator(tmp_path: Path) -> None:
    plain = _running(_book("dune", narrator="Scott Brick"), 1262)
    plain_module = AudiobookModule("audiobook", (plain,))
    full_cast_release = replace(_usenet_release(guid="fc-1"), lead_narrator="Full Cast")
    indexers = _HarnessIndexers(
        releases={"ix": (full_cast_release,)},
        nfos={("ix", "fc-1"): ReleaseNfo("ok", lead_narrator="Simon Vance")},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    judge, _ = _judge(tmp_path / "plain", plain_module, indexers)
    assessment = judge.assess(plain.target, ("default",))
    assert indexers.nfo_calls == [("ix", "fc-1")]
    assert assessment.graded[0].grade is None
    assert "Simon Vance" in assessment.graded[0].reason

    drama = replace(
        _book("drama", "Dune [Dramatized Adaptation]", narrator="Ann Lee", asin="B0DRAMA001"),
        publisher="GraphicAudio",
    )
    drama_module = AudiobookModule("audiobook", (drama,))
    drama_release = replace(_usenet_release(guid="fc-2"), lead_narrator="Full Cast")
    drama_indexers = _HarnessIndexers(
        releases={"ix": (drama_release,)},
        nfos={("ix", "fc-2"): ReleaseNfo("ok", lead_narrator="Ann Lee")},
        nfo_calls=[],
        cache=NfoCache(NfoPolicy(min_interval=0.0)),
    )
    drama_judge, _ = _judge(tmp_path / "drama", drama_module, drama_indexers)
    drama_assessment = drama_judge.assess(drama.target, ("default",))
    assert drama_indexers.nfo_calls == [("ix", "fc-2")]
    assert drama_assessment.graded[0].grade is not None


def test_newznab_multi_item_selection_and_large_body_attr_conflict() -> None:
    unrelated_multi = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">
  <channel>
    <item>
      <guid>other-a</guid>
      <description><![CDATA[Narrator: Scott Brick]]></description>
    </item>
    <item>
      <guid>other-b</guid>
      <description><![CDATA[Duration: 12:00:00]]></description>
    </item>
  </channel>
</rss>"""
    matched_multi = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">
  <channel>
    <item>
      <guid>wrong-id</guid>
      <description><![CDATA[Narrator: Simon Vance]]></description>
    </item>
    <item>
      <newznab:attr name="guid" value="target-id"/>
      <description><![CDATA[Narrator: Scott Brick
Duration: 10:00:00]]></description>
    </item>
  </channel>
</rss>"""
    huge_desc = "x" * 70000
    huge_conflict = (
        '<?xml version="1.0"?>'
        '<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">'
        "<channel><item>"
        f"<description><![CDATA[Narrator: Simon Vance\n{huge_desc}]]></description>"
        '<newznab:attr name="narrator" value="Scott Brick"/>'
        "</item></channel></rss>"
    ).encode()
    payloads = [unrelated_multi, matched_multi, huge_conflict]

    class Handler(QuietHandler):
        def do_GET(self) -> None:
            body = payloads.pop(0)
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serve(Handler) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "k"}, protocol="usenet")
        assert adapter.read_nfo(_usenet_release(guid="target-id"), 5.0) == ReleaseNfo("missing")
        assert adapter.read_nfo(_usenet_release(guid="target-id"), 5.0) == ReleaseNfo(
            "ok", lead_narrator="Scott Brick", runtime_minutes=600
        )
        assert adapter.read_nfo(_usenet_release(guid="conflict-id"), 5.0) == ReleaseNfo("ok")
