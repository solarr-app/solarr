"""A new provider's key comes from its name when the caller gives none."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import INDEXER_KIND, MEDIA_SERVER_KIND

_HEADERS = {"X-Api-Key": "api-secret"}
_JELLYFIN = {"base_url": "https://jellyfin.example.com", "api_key": "token-123456"}


def _stores(tmp_path: Path) -> tuple[PluginInstanceStore, PluginInstanceStore]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    return (
        PluginInstanceStore(engine, kind=INDEXER_KIND),
        PluginInstanceStore(engine, kind=MEDIA_SERVER_KIND),
    )


def _instance(key: str) -> PluginInstance:
    return PluginInstance(None, key, key, "example.plugin", 1, {})


@pytest.mark.parametrize(
    ("name", "key"),
    (
        ("Jellyfin", "jellyfin"),
        ("  Living room Jellyfin!  ", "living-room-jellyfin"),
        ("Téléviseur Salon", "televiseur-salon"),
        ("Straße", "strasse"),
        ("電視", "media-server"),
        ("---", "media-server"),
        ("a" * 60 + " b", "a" * 48),
        ("a" * 47 + " b", "a" * 47),
    ),
)
def test_a_key_is_a_slug_of_the_name(tmp_path: Path, name: str, key: str) -> None:
    _, media_servers = _stores(tmp_path)

    assert media_servers.free_key(name) == key


def test_a_taken_key_is_disambiguated_across_every_kind(tmp_path: Path) -> None:
    indexers, media_servers = _stores(tmp_path)
    indexers.add(_instance("jellyfin"))
    indexers.add(_instance("jellyfin-2"))
    media_servers.add(_instance("media-server"))

    assert media_servers.free_key("Jellyfin") == "jellyfin-3"
    assert indexers.free_key("電視") == "indexer"
    assert media_servers.free_key("電視") == "media-server-2"


def _add(client: TestClient, **body: Any) -> Any:
    return client.post(
        "/api/v1/media-servers",
        headers=_HEADERS,
        json={"plugin_id": "org.solarr.jellyfin", "configuration": _JELLYFIN, **body},
    )


def test_an_instance_added_without_a_key_is_keyed_from_its_name(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        first = _add(client, name="Jellyfin")
        # Another name with the same slug: names are distinct within a kind, keys are distinct
        # across every kind.
        second = _add(client, name="Jellyfin!")
        fetched = client.get("/api/v1/media-servers/jellyfin-2", headers=_HEADERS)

    assert (first.status_code, first.json()["key"]) == (200, "jellyfin")
    assert (second.status_code, second.json()["key"]) == (200, "jellyfin-2")
    assert (fetched.status_code, fetched.json()["name"]) == (200, "Jellyfin!")
    # The plugin's own name travels with each instance, so a list can name it
    # without asking for every installed plugin (ADR-0065).
    assert first.json()["plugin_display_name"] == "Jellyfin"
    assert fetched.json()["plugin_display_name"] == "Jellyfin"


def test_a_caller_supplied_key_is_kept_and_still_unique(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        chosen = _add(client, key="den", name="Jellyfin")
        again = _add(client, key="den", name="Other")
        derived = _add(client, name="Den")

    assert (chosen.status_code, chosen.json()["key"]) == (200, "den")
    assert again.status_code == 409
    assert (derived.status_code, derived.json()["key"]) == (200, "den-2")


def test_an_update_still_requires_the_key(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        _add(client, name="Jellyfin")
        updated = client.put(
            "/api/v1/media-servers/jellyfin",
            headers=_HEADERS,
            json={
                "name": "Renamed",
                "plugin_id": "org.solarr.jellyfin",
                "configuration": _JELLYFIN,
            },
        )

    assert updated.status_code == 422


def test_a_null_key_is_derived_and_a_blank_one_refused(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        derived = _add(client, key=None, name="Jellyfin")
        blank = _add(client, key=" ", name="Other")

    assert (derived.status_code, derived.json()["key"]) == (200, "jellyfin")
    assert blank.status_code == 422


def test_a_key_taken_between_the_check_and_the_insert_is_a_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    indexers, media_servers = _stores(tmp_path)
    indexers.add(_instance("jellyfin"))

    # Another process's insert lands after the existence check has passed.
    def nothing_found(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr("sqlalchemy.orm.Session.scalar", nothing_found)

    with pytest.raises(FileExistsError):
        media_servers.add(_instance("jellyfin"))
