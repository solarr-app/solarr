"""Every shipped adapter crosses the production process transport."""

# ruff: noqa: PLC0414 -- pytest fixtures are explicitly re-exported
from __future__ import annotations

from collections.abc import Generator
from typing import cast

import pytest

from solarr.plugins.channel import Generation, ProcessPluginChannel
from solarr.plugins.registry import HostPlugins
from solarr_plugin_api import (
    ActivitySnapshot,
    DownloadHandle,
    DownloadRequest,
    DownloadStatus,
    FeedRequest,
    IndexerQuery,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataResult,
    ProbeResult,
    Release,
)
from tests.test_download_client_conformance import qbittorrent_server as qbittorrent_server
from tests.test_download_client_conformance import sabnzbd_server as sabnzbd_server
from tests.test_indexer_conformance import newznab_server as newznab_server
from tests.test_media_server_conformance import jellyfin_server as jellyfin_server
from tests.test_metadata_provider_conformance import tmdb_server as tmdb_server
from tests.test_metadata_provider_conformance import tvdb_server as tvdb_server
from tests.test_metadata_provider_conformance import tvmaze_server as tvmaze_server
from tests.test_notifier_conformance import _event
from tests.test_notifier_conformance import webhook_server as webhook_server


@pytest.fixture
def channel() -> Generator[ProcessPluginChannel]:
    channel = ProcessPluginChannel()
    yield channel
    channel.shutdown()


@pytest.mark.parametrize("plugin", ["torznab", "newznab"])
def test_process_indexer(plugin: str, newznab_server: str, channel: ProcessPluginChannel) -> None:
    registry = HostPlugins().indexers
    generation = Generation(plugin)
    channel.activate(
        generation,
        registry.factory(f"org.solarr.{plugin}", 1),
        {"url": newznab_server, "api_key": "controlled-secret"},
        "indexer",
    )
    assert cast(ProbeResult, channel.call(generation, "probe")).ok
    releases = cast(
        tuple[Release, ...],
        channel.call(generation, "search", (IndexerQuery("Example Release", (2000,), 10),)),
    )
    assert releases and releases[0].title.startswith("Example")
    assert channel.call(generation, "recent", (FeedRequest(), 5.0)) == ()


@pytest.mark.parametrize("plugin", ["qbittorrent", "sabnzbd"])
def test_process_download_client(
    plugin: str, qbittorrent_server: str, sabnzbd_server: str, channel: ProcessPluginChannel
) -> None:
    registry = HostPlugins().download_clients
    generation = Generation(plugin)
    config = (
        {"url": qbittorrent_server, "username": "admin", "password": "controlled-secret"}
        if plugin == "qbittorrent"
        else {"url": sabnzbd_server, "api_key": "controlled-secret"}
    )
    channel.activate(
        generation, registry.factory(f"org.solarr.{plugin}", 1), config, "download client"
    )
    assert cast(ProbeResult, channel.call(generation, "probe")).ok
    url, protocol = (
        (f"{qbittorrent_server}/t/example.torrent", "torrent")
        if plugin == "qbittorrent"
        else (f"{sabnzbd_server}/t/example.nzb", "usenet")
    )
    request = DownloadRequest(
        Release("Example.Release.1080p.WEB-DL-GROUP", url, protocol=protocol), "solarr"
    )
    handle = channel.call(generation, "add", (request,))
    assert isinstance(handle, DownloadHandle)
    status = channel.call(generation, "status", (handle,))
    assert isinstance(status, DownloadStatus)
    # The seed goal crosses the process boundary: the controlled qBittorrent was
    # stopped with no share limit (so by hand), and a finished Usenet job is done.
    assert status.seed_goal_met is (plugin == "sabnzbd")
    assert isinstance(channel.call(generation, "inspect", (handle,)), DownloadStatus)
    # Configured without a category, so nothing marks a transfer as this host's.
    assert channel.call(generation, "transfers") is None
    assert channel.call(generation, "remove", (handle,), keywords={"delete_data": False}) is None


@pytest.mark.parametrize("plugin", ["tmdb", "tvdb", "tvmaze"])
def test_process_metadata(
    plugin: str,
    tmdb_server: str,
    tvdb_server: str,
    tvmaze_server: str,
    channel: ProcessPluginChannel,
) -> None:
    registry = HostPlugins().metadata_providers
    generation = Generation(plugin)
    config = {
        "tmdb": {"base_url": tmdb_server, "api_token": "controlled-secret"},
        "tvdb": {"base_url": tvdb_server, "api_key": "controlled-secret", "pin": "controlled-pin"},
        "tvmaze": {"base_url": tvmaze_server},
    }[plugin]
    channel.activate(
        generation, registry.factory(f"org.solarr.{plugin}", 1), config, "metadata provider"
    )
    assert cast(ProbeResult, channel.call(generation, "probe")).ok
    kind = MetadataKind.MOVIE if plugin == "tmdb" else MetadataKind.SERIES
    request = MetadataLookup(
        kind, MetadataIdentifier(plugin, {"tmdb": "603", "tvdb": "81189", "tvmaze": "169"}[plugin])
    )
    assert isinstance(channel.call(generation, "lookup", (request,)), MetadataResult)


def test_process_webhook(webhook_server: str, channel: ProcessPluginChannel) -> None:
    registry = HostPlugins().notifiers
    generation = Generation("webhook")
    channel.activate(
        generation,
        registry.factory("org.solarr.webhook", 1),
        {
            "url": webhook_server,
            "surface": "radarr",
            "secret": "controlled-secret",
            "header": "X-Controlled-Secret",
        },
        "notifier",
    )
    assert cast(ProbeResult, channel.call(generation, "probe")).ok
    assert channel.call(generation, "notify", (_event("radarr"),)) is None


def test_process_jellyfin(jellyfin_server: str, channel: ProcessPluginChannel) -> None:
    registry = HostPlugins().media_servers
    generation = Generation("jellyfin")
    channel.activate(
        generation,
        registry.factory("org.solarr.jellyfin", 1),
        {"base_url": jellyfin_server, "api_key": "controlled-secret"},
        "media server",
    )
    assert cast(ProbeResult, channel.call(generation, "probe")).ok
    assert isinstance(channel.call(generation, "snapshot"), ActivitySnapshot)
