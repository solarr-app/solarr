"""A plugin's refusal of its settings reaches the person, redacted."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import quote_plus

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.indexers import IndexerService
from solarr.plugins.registry import (
    ActivationError,
    ConfigurationError,
    discover_download_clients,
    discover_indexers,
    discover_media_servers,
    discover_metadata_providers,
    discover_notifiers,
)
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import INDEXER_KIND
from tests import fake_indexer_plugin

_SECRET = "s3cret-value-123"
_Discover = Callable[[Iterable[EntryPoint]], Any]


def _entry(name: str, value: str, group: str) -> EntryPoint:
    return EntryPoint(name=name, value=value, group=group)


_KINDS: dict[str, tuple[_Discover, str, str]] = {
    "org.solarr.newznab": (
        discover_indexers,
        "solarr.builtins.newznab:definition",
        "solarr.indexers",
    ),
    "org.solarr.torznab": (
        discover_indexers,
        "solarr.builtins.torznab:definition",
        "solarr.indexers",
    ),
    "org.solarr.qbittorrent": (
        discover_download_clients,
        "solarr.builtins.qbittorrent:definition",
        "solarr.download_clients",
    ),
    "org.solarr.sabnzbd": (
        discover_download_clients,
        "solarr.builtins.sabnzbd:definition",
        "solarr.download_clients",
    ),
    "org.solarr.tmdb": (
        discover_metadata_providers,
        "solarr.builtins.tmdb:definition",
        "solarr.metadata_providers",
    ),
    "org.solarr.tvdb": (
        discover_metadata_providers,
        "solarr.builtins.tvdb:definition",
        "solarr.metadata_providers",
    ),
    "org.solarr.tvmaze": (
        discover_metadata_providers,
        "solarr.builtins.tvmaze:definition",
        "solarr.metadata_providers",
    ),
    "org.solarr.webhook": (
        discover_notifiers,
        "solarr.compat.webhook:definition",
        "solarr.notifiers",
    ),
    "org.solarr.jellyfin": (
        discover_media_servers,
        "solarr.builtins.jellyfin:definition",
        "solarr.media_servers",
    ),
    "org.solarr.audiobookshelf": (
        discover_media_servers,
        "solarr.builtins.audiobookshelf:definition",
        "solarr.media_servers",
    ),
}

# Every constructor check a bundled adapter makes, with the words it uses.
_REFUSALS: tuple[tuple[str, dict[str, str], str], ...] = (
    ("org.solarr.newznab", {"url": "indexer.example", "api_key": _SECRET}, "Newznab URL must be an http or https URL"),
    ("org.solarr.newznab", {"url": "https://indexer.example", "api_key": _SECRET, "timeout": "soon"}, "could not convert string to float: 'soon'"),
    ("org.solarr.torznab", {"url": "file:///etc/passwd", "api_key": _SECRET}, "Torznab URL must be an http or https URL"),
    ("org.solarr.qbittorrent", {"url": "qbit.local:8080", "username": "admin", "password": _SECRET}, "qBittorrent URL must be an http or https URL"),
    ("org.solarr.sabnzbd", {"url": "sab.local", "api_key": _SECRET}, "SABnzbd URL must be an http or https URL"),
    ("org.solarr.tmdb", {}, "exactly one TMDB API token or API key is required"),
    ("org.solarr.tmdb", {"api_token": _SECRET, "api_key": _SECRET}, "exactly one TMDB API token or API key is required"),
    ("org.solarr.tmdb", {"api_key": _SECRET, "base_url": "ftp://tmdb.example"}, "TMDB base URL must be an http or https URL"),
    ("org.solarr.tmdb", {"api_key": _SECRET, "image_base_url": "images.example"}, "TMDB image base URL must be an http or https URL"),
    ("org.solarr.tvdb", {}, "a TheTVDB API key is required"),
    ("org.solarr.tvdb", {"pin": _SECRET}, "a TheTVDB API key is required"),
    ("org.solarr.tvdb", {"api_key": _SECRET, "base_url": "tvdb.example"}, "TVDB base URL must be an http or https URL"),
    ("org.solarr.tvmaze", {"base_url": "tvmaze.example"}, "TVmaze base URL must be an http or https URL"),
    ("org.solarr.webhook", {"url": "hooks.example", "surface": "sonarr"}, "webhook URL must be an absolute HTTP URL"),
    ("org.solarr.webhook", {"url": "https://hooks.example", "surface": "sonarr", "header": "X-Secret"}, "webhook header requires a secret"),
    ("org.solarr.webhook", {"url": "https://hooks.example", "surface": "lidarr"}, "webhook surface must be sonarr, radarr or solarr"),
    ("org.solarr.jellyfin", {"base_url": "jellyfin.example.com", "api_key": _SECRET}, "Jellyfin base URL must be an http or https URL"),
    ("org.solarr.jellyfin", {"base_url": "https://jellyfin.example.com/?a=1", "api_key": _SECRET}, "Jellyfin base URL cannot contain a query or fragment"),
    ("org.solarr.jellyfin", {"base_url": f"https://admin:{_SECRET}@jellyfin.example.com", "api_key": _SECRET}, "invalid HTTP destination"),
    ("org.solarr.jellyfin", {"base_url": "https://jellyfin.example.com", "api_key": 'bad"key'}, "Jellyfin API key cannot contain quoted-header control characters"),
    ("org.solarr.audiobookshelf", {"base_url": "shelf.example.com", "api_key": _SECRET}, "Audiobookshelf base URL must be an http or https URL"),
    ("org.solarr.audiobookshelf", {"base_url": "https://shelf.example.com/?a=1", "api_key": _SECRET}, "Audiobookshelf base URL cannot contain a query or fragment"),
    ("org.solarr.audiobookshelf", {"base_url": f"https://admin:{_SECRET}@shelf.example.com", "api_key": _SECRET}, "invalid HTTP destination"),
    ("org.solarr.audiobookshelf", {"base_url": "https://shelf.example.com", "api_key": "bad\nkey"}, "Audiobookshelf API key contains characters that cannot be sent"),
)  # fmt: skip


@pytest.mark.parametrize(("plugin_id", "configuration", "message"), _REFUSALS)
def test_bundled_adapters_state_why_their_settings_are_refused(
    plugin_id: str, configuration: dict[str, str], message: str
) -> None:
    discover, value, group = _KINDS[plugin_id]
    registry = discover((_entry(plugin_id, value, group),))

    with pytest.raises(ConfigurationError) as caught:
        registry.activate(plugin_id, 1, configuration)

    assert str(caught.value) == message
    assert _SECRET not in str(caught.value)


def test_every_bundled_adapter_has_a_refusal_case() -> None:
    assert {plugin_id for plugin_id, _, _ in _REFUSALS} == set(_KINDS)


def test_a_plugin_refusal_is_redacted_and_other_failures_stay_generic() -> None:
    registry = discover_indexers(
        (
            _entry("refusing", "tests.fake_indexer_plugin:refusing_activation", "solarr.indexers"),
            _entry("broken", "tests.fake_indexer_plugin:broken_activation", "solarr.indexers"),
        )
    )

    with pytest.raises(ConfigurationError) as refused:
        registry.activate("example.refusing", 1, {"token": _SECRET})
    with pytest.raises(ActivationError) as broken:
        registry.activate("example.broken", 1, {"token": _SECRET})

    assert str(refused.value) == "token ******** is not accepted"
    assert str(broken.value) == "activation failed for plugin 'example.broken'"


def test_a_refused_provider_setting_is_a_422_naming_the_problem(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    configuration = {"base_url": "jellyfin.example.com", "api_key": _SECRET}

    with TestClient(app) as client:
        tested = client.post(
            "/api/v1/media-servers/test",
            headers=headers,
            json={"plugin_id": "org.solarr.jellyfin", "configuration": configuration},
        )
        added = client.post(
            "/api/v1/media-servers",
            headers=headers,
            json={
                "key": "jellyfin",
                "name": "Jellyfin",
                "plugin_id": "org.solarr.jellyfin",
                "configuration": configuration,
            },
        )
        listed = client.get("/api/v1/media-servers", headers=headers)

    expected = {"detail": "Jellyfin base URL must be an http or https URL"}
    assert (tested.status_code, tested.json()) == (422, expected)
    assert (added.status_code, added.json()) == (422, expected)
    assert listed.json() == []
    assert _SECRET not in tested.text + added.text


@pytest.mark.parametrize(
    ("secret", "echo"),
    (
        (" padded-secret-1 ", "[padded-secret-1]"),
        ("back\\slash'secret", repr("back\\slash'secret")),
        ("a secret&with=chars", quote_plus("a secret&with=chars")),
    ),
)
def test_a_refusal_echoing_a_transformed_secret_is_still_redacted(
    monkeypatch: pytest.MonkeyPatch, secret: str, echo: str
) -> None:
    def refuse(_configuration: Mapping[str, str]) -> NoReturn:
        raise ValueError(f"token {echo} is not accepted")

    monkeypatch.setattr(
        fake_indexer_plugin,
        "refusing_activation",
        replace(fake_indexer_plugin.refusing_activation, factory=refuse),
    )
    registry = discover_indexers(
        (_entry("refusing", "tests.fake_indexer_plugin:refusing_activation", "solarr.indexers"),)
    )

    with pytest.raises(ConfigurationError) as refused:
        registry.activate("example.refusing", 1, {"token": secret})

    assert secret.strip() not in str(refused.value)
    assert "********" in str(refused.value)


def test_a_codec_failure_in_a_factory_stays_generic(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_configuration: Mapping[str, str]) -> NoReturn:
        b"\xff".decode("utf-8")
        raise AssertionError("the decode raises first")

    monkeypatch.setattr(
        fake_indexer_plugin,
        "refusing_activation",
        replace(fake_indexer_plugin.refusing_activation, factory=broken),
    )
    registry = discover_indexers(
        (_entry("refusing", "tests.fake_indexer_plugin:refusing_activation", "solarr.indexers"),)
    )

    with pytest.raises(ActivationError, match="activation failed for plugin 'example.refusing'"):
        registry.activate("example.refusing", 1, {"token": _SECRET})


def test_a_stored_instance_refused_at_startup_reports_why_redacted(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = PluginInstanceStore(create_library_engine(database), kind=INDEXER_KIND)
    store.add(
        PluginInstance(None, "refusing", "Refusing", "example.refusing", 1, {"token": _SECRET})
    )
    registry = discover_indexers(
        (_entry("refusing", "tests.fake_indexer_plugin:refusing_activation", "solarr.indexers"),)
    )

    status = IndexerService(
        registry, store, WriteCoordinator(), channel=InProcessPluginChannel()
    ).get("refusing")

    assert (status.status, status.message) == ("unavailable", "token ******** is not accepted")
