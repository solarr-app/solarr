"""Built-in TMDB metadata provider definition."""

from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigField,
    MetadataProviderDefinition,
    PluginManifest,
)

from ._tmdb import TmdbMetadataProvider

definition = MetadataProviderDefinition(
    PluginManifest(
        "org.solarr.tmdb",
        1,
        "1.2.0",
        1,
        frozenset({"probe", "lookup", "search", "movie", "tmdb"}),
        (
            ConfigField(
                "api_token",
                False,
                secret=True,
                destination_fields=("base_url",),
                label="API read access token",
                help=(
                    "Optional. From your TMDB account's API settings; give this or an API key, "
                    "not both. With neither, Solarr's shared access is used."
                ),
            ),
            ConfigField(
                "api_key",
                False,
                secret=True,
                destination_fields=("base_url",),
                label="API key",
                help=(
                    "Optional. The older v3 key; give this or an access token, not both. "
                    "With neither, Solarr's shared access is used."
                ),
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
