"""The metadata sources a new host starts with (ADR-0083)."""

from __future__ import annotations

import logging
from contextlib import ExitStack

from sqlalchemy import Engine

from solarr.host import WriteCoordinator
from solarr.lifecycle import PreparedPlugin
from solarr.metadata import DEFAULT_PROVENANCE, MetadataProviderService
from solarr.plugins import ActivationError, ConfigurationError
from solarr.storage import HostSettingsStore, PluginInstance, is_new_host

__all__ = ["DEFAULT_SOURCES_MARKER", "offer_default_metadata_sources"]

logger = logging.getLogger(__name__)

DEFAULT_SOURCES_MARKER = "metadata.default_sources_offered"
#: Key, name, plugin, and whether the offer needs it. TheTVDB comes before TVmaze:
#: among the defaults the first added answers, and only TheTVDB has absolute numbers.
_SOURCES = (
    ("tmdb", "TMDB", "org.solarr.tmdb", True),
    ("tvdb", "TheTVDB", "org.solarr.tvdb", False),
    ("tvmaze", "TVmaze", "org.solarr.tvmaze", True),
    ("audible", "Audible", "org.solarr.audible", False),
)


def offer_default_metadata_sources(
    engine: Engine, writes: WriteCoordinator, providers: MetadataProviderService
) -> bool:
    """Give a new host TMDB, TheTVDB, TVmaze and Audible, so titles can be found at once.

    Offered once: the marker keeps a removed source removed, even on a host that
    looks new again. A build with no shared TheTVDB key offers the other three. One
    with no shared TMDB token offers nothing: series sources alone would tick the
    setup checklist's metadata step on a host that cannot look up a movie. Call it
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
        with ExitStack() as workers:
            sources: list[tuple[PluginInstance, PreparedPlugin]] = []
            for key, name, plugin, needed in _SOURCES:
                try:
                    version = providers.configuration_version(plugin)
                    prepared = workers.enter_context(providers.prepare_plugin(plugin, version, {}))
                except (ConfigurationError, LookupError):
                    if needed:
                        raise
                    continue
                source = PluginInstance(
                    None, key, name, plugin, version, {}, provenance=DEFAULT_PROVENANCE
                )
                sources.append((source, prepared))

            def add() -> None:
                # First, so a crash part-way leaves fewer sources, never a
                # second offer.
                mark()
                for source, prepared in sources:
                    providers.add(source, prepared=prepared)

            writes.run(add)
    except (ConfigurationError, LookupError):
        writes.run(mark)
        return False
    except ActivationError as error:
        # A plugin that failed to start may start next time, so nothing is marked.
        logger.warning("Could not add the default metadata sources: %s", error)
        return False
    logger.info(
        "Added %s as this new host's metadata sources",
        ", ".join(source.name for source, _prepared in sources),
    )
    return True
