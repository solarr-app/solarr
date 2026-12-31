"""Bundled Audiobookshelf connector definition: activity, and library scans when asked for."""

from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    ConfigField,
    MediaServerDefinition,
    PluginManifest,
)

from ._activity import update_library_field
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
            update_library_field(
                "Have Audiobookshelf scan the library when Solarr imports, renames or "
                "deletes a book's file."
            ),
        ),
        kind=MEDIA_SERVER_KIND,
        display_name="Audiobookshelf",
    ),
    AudiobookshelfMediaServer,
)
