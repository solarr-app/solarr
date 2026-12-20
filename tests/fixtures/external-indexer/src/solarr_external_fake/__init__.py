"""Separately packaged Indexer used by installed-artifact qualification."""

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


class ExternalFakeIndexer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._endpoint = configuration["endpoint"]

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "external fake ready")

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        return (Release(f"{query.query}.FAKE", f"{self._endpoint}/download/1", protocol="torrent"),)

    def search_with_timeout(self, query: IndexerQuery, _timeout: float) -> tuple[Release, ...]:
        return self.search(query)


definition = IndexerDefinition(
    PluginManifest(
        "example.external.fake",
        1,
        "0.1.0",
        1,
        frozenset({"probe", "search"}),
        (ConfigField("endpoint"),),
        kind=INDEXER_KIND,
    ),
    ExternalFakeIndexer,
)
