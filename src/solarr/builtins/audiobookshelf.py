"""Bundled Audiobookshelf connector definition: activity, and library scans when asked for."""

from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    ConfigChoice,
    ConfigField,
    MediaServerDefinition,
    PluginManifest,
)

from ._audiobookshelf import AudiobookshelfMediaServer

definition = MediaServerDefinition(
    PluginManifest(
        "org.solarr.audiobookshelf",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "activity", "library-update", "audiobook", "audiobookshelf"}),
        (
            ConfigField(
                "base_url",
                label="Server URL",
                help="The address you open Audiobookshelf at.",
                example="http://audiobookshelf.local:13378",
            ),
            ConfigField(
                "api_key",
                secret=True,
                destination_fields=("base_url",),
                label="API key",
                help="An administrator's key, from Audiobookshelf under Settings → API Keys.",
            ),
            ConfigField(
                "update_library",
                False,
                label="Update library",
                help="Have Audiobookshelf scan the library when Solarr imports, renames or "
                "deletes a book's file.",
                choices=(ConfigChoice("no", "Off"), ConfigChoice("yes", "After each change")),
                default="no",
            ),
        ),
        kind=MEDIA_SERVER_KIND,
        display_name="Audiobookshelf",
    ),
    AudiobookshelfMediaServer,
)
