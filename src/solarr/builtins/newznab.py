"""Built-in Newznab adapter definition."""

from __future__ import annotations

from collections.abc import Mapping

from solarr_plugin_api import (
    INDEXER_KIND,
    ConfigField,
    IndexerDefinition,
    PluginManifest,
)

from ._newznab import CATEGORY_CONFIG_FIELDS, NewznabIndexer


def _factory(configuration: Mapping[str, str]) -> NewznabIndexer:
    return NewznabIndexer(configuration, protocol="usenet")


definition = IndexerDefinition(
    PluginManifest(
        "org.solarr.newznab",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search", "rss"}),
        (
            ConfigField(
                "url",
                label="URL",
                help="Where the Newznab indexer answers, without the API path.",
                example="https://indexer.example",
            ),
            ConfigField(
                "api_key",
                secret=True,
                destination_fields=("url",),
                label="API key",
                help="Shown in your account settings on the indexer.",
            ),
            ConfigField(
                "api_path",
                False,
                label="API path",
                help="Only change this when the indexer serves its API elsewhere.",
                default="/api",
            ),
            *CATEGORY_CONFIG_FIELDS,
            ConfigField(
                "timeout",
                False,
                label="Timeout",
                help="Seconds to wait for an answer, at most 90.",
                default="10",
                answer_timeout=True,
            ),
        ),
        kind=INDEXER_KIND,
        display_name="Newznab",
    ),
    _factory,
)
