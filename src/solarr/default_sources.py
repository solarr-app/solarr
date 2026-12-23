"""The metadata sources a new host starts with (ADR-0083)."""

from __future__ import annotations

import logging

from sqlalchemy import Engine

from solarr.builtins import _tmdb_shared, tmdb, tvmaze
from solarr.host import WriteCoordinator
from solarr.storage import PluginInstance, offer_default_instances
from solarr_plugin_api import METADATA_PROVIDER_KIND, PluginManifest

__all__ = ["DEFAULT_SOURCES_MARKER", "offer_default_metadata_sources"]

logger = logging.getLogger(__name__)

DEFAULT_SOURCES_MARKER = "metadata.default_sources_offered"


def _source(key: str, manifest: PluginManifest) -> PluginInstance:
    return PluginInstance(
        None,
        key,
        manifest.display_name or key,
        manifest.plugin_id,
        manifest.config_schema_version,
        {},
    )


def offer_default_metadata_sources(engine: Engine, writes: WriteCoordinator) -> bool:
    """Give a new host TMDB and TVmaze, so movies and series can be found at once.

    A build without a shared TMDB token adds neither: TVmaze alone would tick
    the setup checklist's metadata step on a host that cannot look up a movie.
    Call it before the metadata service reads its instances and before a
    configured first administrator is created.
    """

    sources = (
        (_source("tmdb", tmdb.definition.manifest), _source("tvmaze", tvmaze.definition.manifest))
        if _tmdb_shared.SHARED_READ_TOKEN
        else ()
    )
    added = writes.run(
        lambda: offer_default_instances(
            engine, kind=METADATA_PROVIDER_KIND, marker=DEFAULT_SOURCES_MARKER, instances=sources
        )
    )
    if added:
        logger.info("Added TMDB and TVmaze as this new host's metadata sources")
    return added
