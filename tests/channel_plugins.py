"""Importable process-channel fixtures; intentionally no host objects or shared memory."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from time import sleep

from solarr_plugin_api import (
    INDEXER_KIND,
    ConfigField,
    FeedRequest,
    IndexerDefinition,
    IndexerFactory,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
    PluginManifest,
    ProbeResult,
    Release,
    ReleaseFetchError,
    ReleaseNfo,
)


class ExpiredLinkError(ReleaseFetchError):
    """A plugin's own refinement, which the host has never imported."""


class ControlledPlugin:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self.configuration = configuration
        self.count = 0
        if path := configuration.get("entered"):
            Path(path).write_text("entered")
        if path := configuration.get("wait_for"):
            while not Path(path).exists():
                sleep(0.01)
        if configuration.get("activation") == "stall":
            sleep(60)
        if configuration.get("activation") == "refuse":
            raise ValueError("invalid setting")
        # A live adapter need not be picklable.
        self.unpicklable = lambda: None

    def probe(self) -> ProbeResult:
        if self.configuration.get("calls") == "stall":
            sleep(60)
        self.count += 1
        return ProbeResult(True, str(self.count))

    def lookup(self, request: object) -> object:
        if self.configuration.get("calls") == "stall":
            sleep(60)
        if request == "crash":
            os._exit(17)
        if request == "stall":
            sleep(60)
        if request == "late":
            sleep(0.15)
        if request == "invalid":
            return "wrong type"
        if request == "oversized":
            return MetadataResult(
                MetadataKind.MOVIE, "x" * (17 * 1024 * 1024), (MetadataIdentifier("tmdb", "1"),)
            )
        return None

    def add(self, request: object) -> object:
        if request == "dead link":
            raise ExpiredLinkError("HTTP 500")
        raise ConnectionError("client refused")

    def search(self, request: object) -> tuple[object, ...]:
        if request == "stall" or self.configuration.get("calls") == "stall":
            sleep(60)
        if request == "with_categories":
            return (
                Release(
                    "Audiobook.Title",
                    "https://example.invalid/download/1",
                    protocol="torrent",
                    categories=(3030,),
                ),
            )
        return ()

    def notify(self, event: object) -> None:
        if self.configuration.get("notify") == "stall":
            sleep(60)
        if path := self.configuration.get("record"):
            Path(path).write_text("delivered")

    def snapshot(self) -> object:
        sleep(60)
        return None


def factory(configuration: Mapping[str, str]) -> ControlledPlugin:
    return ControlledPlugin(configuration)


class UnscopedIndexer:
    """An indexer written before ``searches``."""

    def __init__(self, configuration: Mapping[str, str]) -> None:
        self.configuration = configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ready")

    def search(self, query: object) -> tuple[Release, ...]:
        return ()

    def recent(self, request: FeedRequest, timeout: float) -> tuple[Release, ...]:
        kind = getattr(request, "kind", "") or "video"
        return (Release(kind, "https://example.invalid/1", protocol="torrent"),)


class ScopedIndexer(UnscopedIndexer):
    def searches(self, kind: str) -> bool:
        if self.configuration.get("searches") == "crash":
            os._exit(17)
        return False


class NfoCapableIndexer(UnscopedIndexer):
    def read_nfo(self, release: Release, timeout: float) -> ReleaseNfo:
        if self.configuration.get("nfo") == "crash":
            os._exit(17)
        return ReleaseNfo("ok", lead_narrator="Scott Brick", runtime_minutes=1262)


def _indexer_definition(plugin_id: str, factory: IndexerFactory) -> IndexerDefinition:
    manifest = PluginManifest(
        plugin_id,
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search"}),
        (ConfigField("searches", False), ConfigField("nfo", False)),
        kind=INDEXER_KIND,
    )
    return IndexerDefinition(manifest, factory)


unscoped_definition = _indexer_definition("tests.channel.unscoped", UnscopedIndexer)
scoped_definition = _indexer_definition("tests.channel.scoped", ScopedIndexer)
nfo_definition = _indexer_definition("tests.channel.nfo", NfoCapableIndexer)
