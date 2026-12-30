from __future__ import annotations

from collections.abc import Iterator
from importlib.metadata import entry_points
from urllib.parse import parse_qs, urlparse

import pytest

from solarr.plugins.registry import discover_indexers
from solarr_plugin_api import IndexerQuery, Release

from .conftest import QuietHandler, entry_point, serve


class _NewznabHandler(QuietHandler):
    def do_GET(self) -> None:
        query = parse_qs(urlparse(self.path).query)
        if query.get("apikey") != ["controlled-secret"]:
            self.send_response(401)
            self.end_headers()
            return
        if query.get("t") == ["caps"]:
            payload = b'<?xml version="1.0"?><caps><server title="Controlled"/></caps>'
        else:
            payload = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">
  <channel><item>
    <title>Example.Release.1080p.WEB-DL-GROUP</title>
    <link>http://example.invalid/download/1</link>
    <comments>http://example.invalid/details/1</comments>
    <size>123456</size>
    <newznab:attr name="seeders" value="9"/>
  </item></channel>
</rss>"""
        self.send_response(200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def newznab_server() -> Iterator[str]:
    with serve(_NewznabHandler) as url:
        yield url


@pytest.mark.parametrize(
    ("plugin_id", "configuration", "protocol"),
    (
        (
            "org.solarr.torznab",
            {"url": "{server}", "api_key": "controlled-secret"},
            "torrent",
        ),
        (
            "org.solarr.newznab",
            {"url": "{server}", "api_key": "controlled-secret"},
            "usenet",
        ),
        (
            "example.external.fake",
            {"endpoint": "http://example.invalid", "token": "controlled-secret"},
            "torrent",
        ),
    ),
)
def test_every_indexer_crosses_the_same_probe_and_search_contract(
    plugin_id: str,
    configuration: dict[str, str],
    protocol: str,
    newznab_server: str,
) -> None:
    candidates = (
        *entry_points(group="solarr.indexers"),
        entry_point("external-fake", "tests.fake_indexer_plugin:definition", "solarr.indexers"),
    )
    registry = discover_indexers(candidates)
    resolved = {
        name: value.replace("{server}", newznab_server) for name, value in configuration.items()
    }
    adapter, normalized = registry.activate(plugin_id, 1, resolved)

    probe = adapter.probe()
    releases = adapter.search(IndexerQuery("Example Release", (2000,), 10))

    assert probe.ok
    assert normalized == resolved
    assert releases
    assert all(isinstance(release, Release) for release in releases)
    assert releases[0].title.startswith("Example")
    assert releases[0].download_url.startswith("http")
    assert releases[0].size in (1234, 123456)
    assert releases[0].protocol == protocol


def test_release_categories_defaults_empty_and_accepts_positive_ints() -> None:
    assert Release("t", "https://x", protocol="torrent").categories == ()
    assert Release("t", "https://x", protocol="torrent", categories=(2000, 2040)).categories == (
        2000,
        2040,
    )
    assert Release(
        "t", "https://x", protocol="torrent", categories=(2040, 2000, 2040)
    ).categories == (2040, 2000)


@pytest.mark.parametrize(
    "bad_categories",
    [
        (0,),
        (-1,),
        (2000, 0),
        (True,),
        (False,),
        (2000, True),
        ("2000",),
        [2000],
    ],
)
def test_release_categories_rejects_non_positive_or_bool(bad_categories: object) -> None:
    with pytest.raises((ValueError, TypeError), match="categories"):
        Release("t", "https://x", protocol="torrent", categories=bad_categories)  # ty: ignore[invalid-argument-type] -- asserts runtime refusal
