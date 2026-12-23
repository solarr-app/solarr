"""The metadata sources a new host starts with (ADR-0083)."""

from __future__ import annotations

import logging

from sqlalchemy import Engine

from solarr.host import WriteCoordinator
from solarr.metadata import DEFAULT_PROVENANCE, MetadataProviderService
from solarr.plugins import ActivationError, ConfigurationError
from solarr.storage import HostSettingsStore, PluginInstance, is_new_host

__all__ = ["DEFAULT_SOURCES_MARKER", "offer_default_metadata_sources"]

logger = logging.getLogger(__name__)

DEFAULT_SOURCES_MARKER = "metadata.default_sources_offered"
_MOVIES = ("tmdb", "TMDB", "org.solarr.tmdb")
_SERIES = ("tvmaze", "TVmaze", "org.solarr.tvmaze")


def offer_default_metadata_sources(
    engine: Engine, writes: WriteCoordinator, providers: MetadataProviderService
) -> bool:
    """Give a new host TMDB and TVmaze, so movies and series can be found at once.

    Offered once: the marker keeps a removed source removed, even on a host that
    looks new again. Both or neither: when TMDB cannot run without a credential
    (a build with no shared token), TVmaze alone would tick the setup
    checklist's metadata step on a host that cannot look up a movie. Call it
    before a configured first administrator is created. Returns whether it added
    them.
    """

    settings = HostSettingsStore(engine)
    if settings.get(DEFAULT_SOURCES_MARKER) is not None:
        return False

    def mark() -> None:
        settings.set(DEFAULT_SOURCES_MARKER, "true")

    if not is_new_host(engine):
        writes.run(mark)
        return False
    try:
        movies, series = (
            PluginInstance(
                None,
                key,
                name,
                plugin,
                providers.configuration_version(plugin),
                {},
                provenance=DEFAULT_PROVENANCE,
            )
            for key, name, plugin in (_MOVIES, _SERIES)
        )
        with (
            providers.prepare_plugin(movies.plugin_id, movies.config_schema_version, {}) as first,
            providers.prepare_plugin(series.plugin_id, series.config_schema_version, {}) as second,
        ):

            def add() -> None:
                # First, so a crash between the two leaves fewer sources, never
                # a second offer.
                mark()
                providers.add(movies, prepared=first)
                providers.add(series, prepared=second)

            writes.run(add)
    except (ConfigurationError, LookupError):
        writes.run(mark)
        return False
    except ActivationError as error:
        # A plugin that failed to start may start next time, so nothing is marked.
        logger.warning("Could not add the default metadata sources: %s", error)
        return False
    logger.info("Added TMDB and TVmaze as this new host's metadata sources")
    return True
