"""The metadata sources a new host starts with (ADR-0083)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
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
#: An owner's own source is offered at start only while its kind is on, and
#: otherwise the first time it is switched on. The marker says it was.
_KIND_MARKER = "metadata.default_source_offered."


def offer_default_metadata_sources(
    engine: Engine,
    writes: WriteCoordinator,
    providers: MetadataProviderService,
    *,
    kind_sources: Mapping[str, str],
    enabled: Callable[[str], bool],
) -> bool:
    """Give a new host TMDB, TheTVDB and TVmaze, so titles can be found at once.

    ``kind_sources`` names, by owner, the source a media kind brings with it: it
    is among them only where ``enabled`` says the kind is on.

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
            withheld = {key for owner, key in kind_sources.items() if not enabled(owner)}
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
                added = {source.key for source, _prepared in sources}
                for owner, key in kind_sources.items():
                    if key in added:
                        settings.set(_KIND_MARKER + owner, "true")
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
    key: str,
) -> None:
    """Give a kind just switched on its default source ``key``, once; "" is none.

    None is added beside a source that already serves ``capability``, and one a
    person removes stays removed. Never raises: the switch stands whatever
    becomes of the source, and a failed one is offered again next time.
    """

    if not key:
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
