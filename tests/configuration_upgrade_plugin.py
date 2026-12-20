"""Settings conversions, loaded only in a disposable child by the tests."""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Mapping
from pathlib import Path

from solarr_plugin_api import (
    INDEXER_KIND,
    ConfigField,
    ConfigurationUpgrade,
    Indexer,
    IndexerDefinition,
    IndexerQuery,
    PluginManifest,
    ProbeResult,
    Release,
)


def _factory(configuration: Mapping[str, str]) -> Indexer:
    raise NotImplementedError


def rename(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    """Version 1 called the address ``url``; version 2 calls it ``address``."""
    converted = dict(configuration)
    converted["address"] = converted.pop("url")
    converted["from"] = str(from_version)
    return converted


def hang(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    time.sleep(60)
    return configuration


def large(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    return {"blob": "x" * (512 * 1024)}


def oversized(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    return {"blob": "x" * (1024 * 1024 + 1)}


def not_text(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, object]:
    return {"port": 8080}


def refuse(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    raise ValueError("cannot read version 0 settings")


def noisy(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    print('{"configuration": {"forged": "yes"}}')
    print("a lot of logging " * 10_000)
    print("and some on stderr", file=sys.stderr)
    sys.stdout.flush()
    return {"kept": configuration["kept"]}


def exposure(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    """Where the settings could be seen from outside the child."""
    return {
        "command": Path("/proc/self/cmdline").read_text().replace("\0", " "),
        "environment": json.dumps(dict(os.environ)),
    }


class Converter:
    def convert(self, from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
        return configuration

    def build(self, configuration: Mapping[str, str]) -> Indexer:
        raise NotImplementedError


class Versions:
    @classmethod
    def convert(cls, from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
        return {"by": cls.__name__, **configuration}


def _manifest(plugin_id: str) -> PluginManifest:
    return PluginManifest(
        plugin_id, 1, "2.0", 2, frozenset(), (ConfigField("address"),), kind=INDEXER_KIND
    )


definition = IndexerDefinition(
    _manifest("example.upgrade"),
    _factory,
    upgrade_configuration=rename,
)
without_upgrade = IndexerDefinition(
    _manifest("example.plain"),
    _factory,
)
lambda_upgrade = IndexerDefinition(
    _manifest("example.lambda"),
    _factory,
    upgrade_configuration=lambda version, configuration: configuration,
)
bound_upgrade = IndexerDefinition(
    _manifest("example.bound"),
    _factory,
    upgrade_configuration=Converter().convert,
)
bound_factory = IndexerDefinition(_manifest("example.bound-factory"), Converter().build)
class_upgrade = IndexerDefinition(
    _manifest("example.class"),
    _factory,
    upgrade_configuration=Versions.convert,
)


# A plugin whose settings changed: version 1 had ``url`` and a secret
# ``token``; version 2 calls them ``address`` and ``key``.
SETTINGS_PLUGIN = "example.settings"


class Endpoint:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self.configuration = dict(configuration)

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ready")

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        return ()


def endpoint(configuration: Mapping[str, str]) -> Endpoint:
    return Endpoint(configuration)


def to_address(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    return {"address": configuration["url"], "key": configuration["token"]}


def leak(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    raise ValueError(configuration["token"])


def incomplete(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    return {"address": configuration["url"]}


def settings_definition(
    version: int, upgrade: ConfigurationUpgrade | None = None
) -> IndexerDefinition:
    fields = (
        (ConfigField("url"), ConfigField("token", secret=True))
        if version == 1
        else (ConfigField("address"), ConfigField("key", secret=True))
    )
    manifest = PluginManifest(
        SETTINGS_PLUGIN, 1, f"{version}.0", version, frozenset({"probe"}), fields, kind=INDEXER_KIND
    )
    return IndexerDefinition(manifest, endpoint, upgrade_configuration=upgrade)
