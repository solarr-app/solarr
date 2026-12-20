"""External-shaped test adapter loaded through import metadata entry points."""

from __future__ import annotations

from collections.abc import Mapping

from solarr_plugin_api import (
    INDEXER_KIND,
    ConfigField,
    IndexerDefinition,
    IndexerQuery,
    PluginManifest,
    ProbeResult,
    Release,
)


class FakeIndexer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._endpoint = configuration["endpoint"]
        self._token = configuration["token"]

    def probe(self) -> ProbeResult:
        return ProbeResult(True, f"ready at {self._endpoint} with {self._token}")

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        return (
            Release(
                f"{query.query}.1080p.WEB-DL-FAKE",
                f"{self._endpoint}/download/1?token={self._token}",
                size=1234,
                seeders=7,
                protocol="torrent",
            ),
        )

    def search_with_timeout(self, query: IndexerQuery, _timeout: float) -> tuple[Release, ...]:
        return self.search(query)


activation_count: int = 0


def _factory(configuration: Mapping[str, str]) -> FakeIndexer:
    global activation_count
    activation_count += 1
    return FakeIndexer(configuration)


definition = IndexerDefinition(
    PluginManifest(
        "example.external.fake",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search"}),
        (ConfigField("endpoint"), ConfigField("token", secret=True)),
        kind=INDEXER_KIND,
    ),
    _factory,
)

incompatible = IndexerDefinition(
    PluginManifest("example.incompatible", 99, "1.0.0", 1, frozenset(), (), kind=INDEXER_KIND),
    _factory,
)
malformed = object()


def _broken_factory(_configuration: Mapping[str, str]) -> FakeIndexer:
    raise RuntimeError("secret should never escape")


broken_activation = IndexerDefinition(
    PluginManifest(
        "example.broken",
        1,
        "1.0.0",
        1,
        frozenset(),
        (ConfigField("token", secret=True),),
        kind=INDEXER_KIND,
    ),
    _broken_factory,
)


def _refusing_factory(configuration: Mapping[str, str]) -> FakeIndexer:
    raise ValueError(f"token {configuration['token']} is not accepted")


refusing_activation = IndexerDefinition(
    PluginManifest(
        "example.refusing",
        1,
        "1.0.0",
        1,
        frozenset(),
        (ConfigField("token", secret=True),),
        kind=INDEXER_KIND,
    ),
    _refusing_factory,
)
