"""Bundled read-only Jellyfin activity connector definition."""

from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    ConfigField,
    MediaServerDefinition,
    PluginManifest,
)

from ._jellyfin import JellyfinMediaServer

definition = MediaServerDefinition(
    PluginManifest(
        "org.solarr.jellyfin",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "activity", "movie", "series", "jellyfin"}),
        (
            ConfigField(
                "base_url",
                label="Server URL",
                help="The address you open Jellyfin at.",
                example="http://jellyfin.local:8096",
            ),
            ConfigField(
                "api_key",
                secret=True,
                destination_fields=("base_url",),
                label="API key",
                help="Create one in Jellyfin under Dashboard → API Keys.",
            ),
        ),
        kind=MEDIA_SERVER_KIND,
        display_name="Jellyfin",
    ),
    JellyfinMediaServer,
)
