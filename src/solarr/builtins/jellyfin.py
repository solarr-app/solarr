"""Bundled Jellyfin connector definition: activity, and library updates when asked for."""

from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    ConfigChoice,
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
        frozenset({"probe", "activity", "library-update", "movie", "series", "jellyfin"}),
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
            ConfigField(
                "update_library",
                False,
                label="Update library",
                help="Tell Jellyfin which folder to read again when Solarr imports, renames or "
                "deletes a file.",
                choices=(ConfigChoice("no", "Off"), ConfigChoice("yes", "After each change")),
                default="no",
            ),
            ConfigField(
                "map_from",
                False,
                label="Folder in Solarr",
                help="Only when Jellyfin sees your library under another path: the folder as "
                "Solarr sees it.",
                example="/data/media",
            ),
            ConfigField(
                "map_to",
                False,
                label="Same folder in Jellyfin",
                help="That folder as Jellyfin sees it.",
                example="/media",
            ),
        ),
        kind=MEDIA_SERVER_KIND,
        display_name="Jellyfin",
    ),
    JellyfinMediaServer,
)
