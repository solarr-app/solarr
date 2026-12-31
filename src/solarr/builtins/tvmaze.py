"""Built-in TVmaze metadata provider definition."""

from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigField,
    MetadataProviderDefinition,
    PluginManifest,
)

from ._tvmaze import TvmazeMetadataProvider

definition = MetadataProviderDefinition(
    PluginManifest(
        "org.solarr.tvmaze",
        1,
        "1.0.0",
        1,
        # `tvdb` and `imdb` are advertised because TVmaze resolves both through
        # its own lookup endpoint, not because it is either service.
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "series",
                "episodes",
                "tvmaze",
                "tvdb",
                "imdb",
                "explore:series",
                "person:tvmaze",
            }
        ),
        (
            ConfigField(
                "base_url",
                False,
                label="API URL",
                help="Only change this to reach TVmaze through a proxy.",
                default="https://api.tvmaze.com",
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
        display_name="TVmaze",
    ),
    TvmazeMetadataProvider,
)
