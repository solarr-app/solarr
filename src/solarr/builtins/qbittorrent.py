"""Built-in qBittorrent adapter definition."""

from __future__ import annotations

from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    ConfigField,
    DownloadClientDefinition,
    PluginManifest,
)

from ._qbittorrent import QbittorrentClient

definition = DownloadClientDefinition(
    PluginManifest(
        "org.solarr.qbittorrent",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "download", "torrent"}),
        (
            ConfigField(
                "url",
                label="Web UI URL",
                help="The address of qBittorrent's Web UI.",
                example="http://localhost:8080",
            ),
            ConfigField("username", label="Username"),
            ConfigField(
                "password",
                secret=True,
                destination_fields=("url",),
                label="Password",
            ),
            ConfigField(
                "category",
                False,
                label="Category",
                help=(
                    "Marks the downloads that are Solarr's. Unused downloads and removing"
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
        display_name="qBittorrent",
    ),
    QbittorrentClient,
)
