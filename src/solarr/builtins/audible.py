"""Built-in Audible metadata provider definition."""

from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigChoice,
    ConfigField,
    MetadataProviderDefinition,
    PluginManifest,
)

from ._audible import AUDIBLE_REGIONS, AudibleMetadataProvider

definition = MetadataProviderDefinition(
    PluginManifest(
        "org.solarr.audible",
        1,
        "1.0.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "audiobook",
                "audible",
                "browse:audiobook",
                "explore:audiobook",
                "recommendations:audiobook",
                "person:audible",
            }
        ),
        (
            ConfigField(
                "region",
                False,
                label="Marketplace region",
                help="Which Audible storefront catalog to search and resolve identifiers from.",
                default="com",
                choices=tuple(ConfigChoice(code, label) for code, label in AUDIBLE_REGIONS),
            ),
            ConfigField(
                "base_url",
                False,
                label="API URL",
                help="Only change this to reach Audible through a proxy. Defaults to the selected region.",
                example="https://api.audible.com",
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
        display_name="Audible",
    ),
    AudibleMetadataProvider,
)
