"""Built-in SABnzbd adapter definition."""

from __future__ import annotations

from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    ConfigField,
    DownloadClientDefinition,
    PluginManifest,
)

from ._sabnzbd import SabnzbdClient

definition = DownloadClientDefinition(
    PluginManifest(
        "org.solarr.sabnzbd",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "download", "usenet"}),
        (
            ConfigField(
                "url",
                label="URL",
                help="The address you open SABnzbd at.",
                example="http://localhost:8080",
            ),
            ConfigField(
                "api_key",
                secret=True,
                destination_fields=("url",),
                label="API key",
                help="Shown in SABnzbd under Config → General → Security.",
            ),
            ConfigField(
                "category",
                False,
                label="Category",
                help=(
                    "Marks the downloads that are Solarr's. It must exist in SABnzbd. Unused downloads and removing"
                    " finished ones need it."
                ),
                suggested="solarr",
            ),
            ConfigField(
                "timeout",
                False,
                label="Timeout",
                help="Seconds to wait for an answer, at most 30.",
                default="10",
            ),
        ),
        kind=DOWNLOAD_CLIENT_KIND,
        display_name="SABnzbd",
    ),
    SabnzbdClient,
)
