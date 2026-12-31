"""Built-in TVDB metadata provider definition."""

from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigField,
    MetadataProviderDefinition,
    PluginManifest,
)

from ._tvdb import TvdbMetadataProvider
from ._tvdb_shared import SHARED_API_KEY

#: Said only by a build that has a shared key to fall back to (ADR-0083).
_WITHOUT = " Without one, Solarr's shared access is used." if SHARED_API_KEY else ""

definition = MetadataProviderDefinition(
    PluginManifest(
        "org.solarr.tvdb",
        1,
        "1.2.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "series",
                "episodes",
                "tvdb",
                "updates",
                "explore:series",
                "person:tvdb",
            }
        ),
        (
            ConfigField(
                "api_key",
                False,
                secret=True,
                destination_fields=("base_url",),
                label="API key",
                help="From your TheTVDB account's API keys page." + _WITHOUT,
            ),
            ConfigField(
                "pin",
                False,
                secret=True,
                destination_fields=("base_url",),
                label="Subscriber PIN",
                help="Only for an API key of your own that requires a subscriber PIN.",
            ),
            ConfigField(
                "base_url",
                False,
                label="API URL",
                help="Only change this to reach TheTVDB through a proxy.",
                default="https://api4.thetvdb.com/v4",
            ),
            ConfigField(
                "timeout",
                False,
                label="Timeout",
                help="Seconds to wait for an answer.",
                default="10",
            ),
        ),
        kind=METADATA_PROVIDER_KIND,
        display_name="TheTVDB",
    ),
    TvdbMetadataProvider,
)
