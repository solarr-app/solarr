"""What a new host (ADR-0083) and a media kind switched on (ADR-0093) start with."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from contextlib import ExitStack

from sqlalchemy import Engine

from solarr.host import WriteCoordinator
from solarr.media_kinds import saved_on
from solarr.plugins.lifecycle import PreparedPlugin
from solarr.plugins.metadata import DEFAULT_PROVENANCE, MetadataProviderService
from solarr.plugins.registry import ActivationError, ConfigurationError
from solarr.policy.profiles import QualityProfileService
from solarr.quality.definitions import QualityProfile
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.new_host import is_new_host
from solarr.storage.plugins import PluginInstance

__all__ = [
    "DEFAULT_SOURCES_MARKER",
    "offer_default_metadata_sources",
    "offer_kind_metadata_source",
    "offer_kind_quality_profile",
    "offer_missed_quality_profiles",
]

logger = logging.getLogger(__name__)

DEFAULT_SOURCES_MARKER = "metadata.default_sources_offered"
#: A new host's sources: key, name, plugin, and whether the offer needs it. TheTVDB
#: comes before TVmaze: among the defaults the first added answers, and only TheTVDB
#: has absolute numbers.
_SOURCES = (
    ("tmdb", "TMDB", "org.solarr.tmdb", True),
    ("tvdb", "TheTVDB", "org.solarr.tvdb", False),
    ("tvmaze", "TVmaze", "org.solarr.tvmaze", True),
)
#: The source an optional media kind brings, by key: name and plugin. A new host
#: has none of those kinds on.
_KIND_SOURCES = {"audible": ("Audible", "org.solarr.audible")}
#: An owner's own source is offered the first time its kind is switched on. The
#: marker says it was.
_KIND_MARKER = "metadata.default_source_offered."
#: Says that a kind was offered its quality profile, so a restart offers it no more.
_PROFILE_MARKER = "quality.default_profile_offered."


def offer_default_metadata_sources(
    engine: Engine,
    writes: WriteCoordinator,
    providers: MetadataProviderService,
) -> bool:
    """Give a new host TMDB, TheTVDB and TVmaze, so titles can be found at once.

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

    name, plugin = _KIND_SOURCES[key]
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


def offer_kind_quality_profile(
    engine: Engine,
    writes: WriteCoordinator,
    profiles: QualityProfileService,
    owner: str,
    domain: str,
) -> None:
    """Give a kind just switched on its default quality profile, where it has none.

    Offered at every switch-on, unlike the source: no title can be added without
    one. Never raises: the switch stands whatever becomes of the profile.
    """

    def add() -> QualityProfile | None:
        stored = profiles.store_default(domain)
        HostSettingsStore(engine).set(_PROFILE_MARKER + owner, "true")
        return stored

    try:
        stored = writes.run(add)
    except Exception as error:  # noqa: BLE001 -- the switch never fails over its profile
        logger.warning("Could not add a default %s quality profile: %s", domain, error)
        return
    if stored is not None:
        logger.info("Added %s as a quality profile", stored.name)


def offer_missed_quality_profiles(
    engine: Engine,
    writes: WriteCoordinator,
    profiles: QualityProfileService,
    domains: Mapping[str, str],
) -> None:
    """Offer the profile to the kinds v0.9.0 switched on without one, once.

    ``domains`` is the quality domain of each optional kind. Call it as a host
    starts; a profile a person removes later stays removed.
    """

    settings = HostSettingsStore(engine)
    for owner, domain in domains.items():
        if saved_on(settings, owner) and settings.get(_PROFILE_MARKER + owner) is None:
            offer_kind_quality_profile(engine, writes, profiles, owner, domain)
