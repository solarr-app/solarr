"""Built-in TMDB metadata provider definition."""

from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigField,
    MetadataProviderDefinition,
    PluginManifest,
)

from ._tmdb import TmdbMetadataProvider
from ._tmdb_shared import SHARED_READ_TOKEN

#: Said only by a build that has a shared token to fall back to (ADR-0083).
_NEITHER = " Optional: with neither, Solarr's shared access is used." if SHARED_READ_TOKEN else ""

definition = MetadataProviderDefinition(
    PluginManifest(
        "org.solarr.tmdb",
        1,
        "1.2.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "movie",
                "tmdb",
                "browse:movie",
                "browse:series",
                "bridge:series",
                "explore:movie",
                "explore:series",
                "recommendations:movie",
                "recommendations:series",
                "person:tmdb",
            }
        ),
        (
            ConfigField(
                "api_token",
                False,
                secret=True,
                destination_fields=("base_url",),
                label="API read access token",
                help=(
                    "From your TMDB account's API settings. Give this or an API key, not both."
                    + _NEITHER
                ),
            ),
            ConfigField(
                "api_key",
                False,
                secret=True,
                destination_fields=("base_url",),
                label="API key",
                help=("The older v3 key. Give this or an access token, not both." + _NEITHER),
            ),
            ConfigField(
                "base_url",
                False,
                label="API URL",
                help="Only change this to reach TMDB through a proxy.",
                default="https://api.themoviedb.org/3",
            ),
            ConfigField(
                "image_base_url",
                False,
                label="Image URL",
                help="Where posters and backdrops are fetched from.",
                default="https://image.tmdb.org/t/p/original",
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
        display_name="TMDB",
    ),
    TmdbMetadataProvider,
)
