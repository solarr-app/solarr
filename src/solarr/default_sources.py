"""The metadata sources a new host starts with (ADR-0083)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import ExitStack

from sqlalchemy import Engine

from solarr.host import WriteCoordinator
from solarr.lifecycle import PreparedPlugin
from solarr.metadata import DEFAULT_PROVENANCE, MetadataProviderService
from solarr.plugins import ActivationError, ConfigurationError
from solarr.storage import HostSettingsStore, PluginInstance, is_new_host

__all__ = [
    "DEFAULT_SOURCES_MARKER",
    "offer_default_metadata_sources",
    "offer_kind_metadata_source",
]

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
#: The source an optional kind brings: offered at start only while the kind is on,
#: and otherwise the first time it is switched on.
_KIND_SOURCES = {"audiobook": "audible"}
_KIND_MARKER = "metadata.default_source_offered."


def offer_default_metadata_sources(
    engine: Engine,
    writes: WriteCoordinator,
    providers: MetadataProviderService,
    *,
    enabled: Callable[[str], bool] = lambda _owner: False,
) -> bool:
    """Give a new host TMDB, TheTVDB and TVmaze, so titles can be found at once.

    An optional kind's source is among them only where ``enabled`` says it is on.

    Offered once: the marker keeps a removed source removed, even on a host that
    looks new again. A build with no shared TheTVDB key offers the others. One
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
            withheld = {key for owner, key in _KIND_SOURCES.items() if not enabled(owner)}
            for key, name, plugin, needed in _SOURCES:
                if key in withheld:
                    continue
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


def offer_kind_metadata_source(
    engine: Engine,
    writes: WriteCoordinator,
    providers: MetadataProviderService,
    owner: str,
    capability: str,
) -> None:
    """Give a kind just switched on its default source, once.

    None is added beside a source that already serves ``capability``, and one a
    person removes stays removed. Never raises: the switch stands whatever
    becomes of the source, and a failed one is offered again next time.
    """

    key = _KIND_SOURCES.get(owner)
    if key is None:
        return
    settings = HostSettingsStore(engine)
    marker = _KIND_MARKER + owner
    if settings.get(marker) is not None:
        return

    def mark() -> None:
        settings.set(marker, "true")

    _, name, plugin, _needed = next(source for source in _SOURCES if source[0] == key)
    try:
        if providers.has_source(capability) or any(
            status.instance.plugin_id == plugin for status in providers.list()
        ):
            writes.run(mark)
            return
        version = providers.configuration_version(plugin)
        with providers.prepare_plugin(plugin, version, {}) as prepared:
            source = PluginInstance(
                None, key, name, plugin, version, {}, provenance=DEFAULT_PROVENANCE
            )

            def add() -> None:
                providers.add(source, prepared=prepared)
                mark()

            writes.run(add)
    except Exception as error:  # noqa: BLE001 -- the switch never fails over its source
        logger.warning("Could not add %s as a metadata source: %s", name, error)
        return
    logger.info("Added %s as a metadata source", name)
