"""Audiobook indexers synced by a client that takes this host for Readarr (ADR-0100)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr_plugin_api import (
    SEARCH_KIND_ANIME,
    SEARCH_KIND_AUDIOBOOK,
    SEARCH_KIND_MOVIE,
    SEARCH_KIND_TV,
)

from .conftest import enable_audiobooks, serve
from .test_prowlarr_sync import (
    API_KEY,
    HEADERS,
    READARR_FIXTURES,
    SCENARIOS,
    _assert_matches,  # pyright: ignore[reportPrivateUsage]
    _CapsHandler,  # pyright: ignore[reportPrivateUsage]
    _configuration,  # pyright: ignore[reportPrivateUsage]
    _rows,  # pyright: ignore[reportPrivateUsage]
    _scenario,  # pyright: ignore[reportPrivateUsage]
    _send,  # pyright: ignore[reportPrivateUsage]
)

INDEXERS = "/readarr/api/v1/indexer"
KINDS = (SEARCH_KIND_TV, SEARCH_KIND_ANIME, SEARCH_KIND_MOVIE, SEARCH_KIND_AUDIOBOOK)
# What the client's Readarr application syncs unless a person changes it.
DEFAULT_CATEGORIES = [7000, 3030, 7010, 7020, 7030, 7040, 7050, 7060]


@pytest.fixture
def source() -> Iterator[str]:
    with serve(_CapsHandler) as url:
        yield url


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "library.db", API_KEY)) as opened:
        yield opened


def _definition(source: str, categories: list[int], **changes: object) -> dict[str, Any]:
    return {
        "id": 0,
        "enableRss": True,
        "enableAutomaticSearch": True,
        "enableInteractiveSearch": True,
        "name": "books (Prowlarr)",
        "implementation": "Torznab",
        "configContract": "TorznabSettings",
        "fields": [
            {"name": "baseUrl", "value": f"{source}/1/"},
            {"name": "apiPath", "value": "/api"},
            {"name": "apiKey", "value": "prowlarr-key"},
            {"name": "categories", "value": categories},
        ],
        **changes,
    }


def _create(client: TestClient, definition: dict[str, Any], path: str = INDEXERS) -> int:
    created = client.post(path, headers=HEADERS, json=definition)
    assert created.status_code == 201, created.text
    return cast(int, created.json()["id"])


def _update(client: TestClient, remote_id: int, definition: dict[str, Any]) -> None:
    updated = client.put(
        f"{INDEXERS}/{remote_id}", headers=HEADERS, json={**definition, "id": remote_id}
    )
    assert updated.status_code == 202, updated.text


def _audiobooks(client: TestClient, key: str = "readarr:indexer:1") -> str | None:
    return _configuration(client, key).get("audiobook_categories")


def _searched(client: TestClient, key: str) -> set[str]:
    runtime = cast(Runtime, cast(Any, client.app).state.runtime)
    return {kind for kind in KINDS if runtime.indexers.searches(key, kind)}


@pytest.mark.parametrize("audiobooks", [True, False])
def test_recorded_sync_replays_against_the_readarr_surface(
    tmp_path: Path, source: str, audiobooks: bool
) -> None:
    """The same answers whether audiobooks are on or off: off, nothing is refused."""

    database = tmp_path / "library.db"
    if audiobooks:
        enable_audiobooks(database)
    keys: dict[str, list[str]] = {}
    with TestClient(create_app(database, API_KEY)) as client:
        for name in SCENARIOS:
            before = _rows(database)
            for exchange in _scenario(name, READARR_FIXTURES):
                _assert_matches(exchange, _send(client, exchange, source), source)
            if name in {"applications_test", "sync_resync_noop"}:
                assert _rows(database) == before
            listed = client.get("/api/v1/indexers", headers=HEADERS).json()
            keys[name] = [item["key"] for item in listed]
            if name == "sync_create":
                assert [item["provenance"] for item in listed] == ["readarr:1", "readarr:2"]
                assert _configuration(client, "readarr:indexer:2") == {
                    "url": f"{source}/1",
                    "api_path": "/api",
                    "api_key": "********",
                    "minimum_seeders": "1",
                    "tv_categories": "none",
                    "anime_categories": "none",
                    "movie_categories": "none",
                    "audiobook_categories": "3030",
                }
                assert _searched(client, "readarr:indexer:2") == {SEARCH_KIND_AUDIOBOOK}

    assert keys["applications_test"] == []
    assert keys["sync_create"] == ["readarr:indexer:1", "readarr:indexer:2"]
    assert keys["sync_delete"] == ["readarr:indexer:2"]


@pytest.mark.parametrize(
    ("sent", "searched"),
    [
        (DEFAULT_CATEGORIES, "3030"),
        ([7000, 7020], "none"),
        ([], "none"),
        # A person added these to the application's sync categories.
        ([3030, 3010, 7020, 8010, 100042], "3030,3010,8010,100042"),
    ],
)
def test_book_categories_are_never_searched(
    client: TestClient, source: str, sent: list[int], searched: str
) -> None:
    _create(client, _definition(source, sent))

    assert _audiobooks(client) == searched
    kinds = set() if searched == "none" else {SEARCH_KIND_AUDIOBOOK}
    assert _searched(client, "readarr:indexer:1") == kinds
    # The client compares what it reads back with what it would send, so the
    # definition is answered as it was sent.
    [listed] = client.get(INDEXERS, headers=HEADERS).json()
    fields = {field["name"]: field.get("value") for field in listed["fields"]}
    assert fields["categories"] == sent


@pytest.mark.parametrize("chosen", ["none", "3030", "3030,3040", ""])
def test_a_sync_keeps_what_a_person_set(client: TestClient, source: str, chosen: str) -> None:
    remote_id = _create(client, _definition(source, [3030, 3010]))
    key = f"readarr:indexer:{remote_id}"
    tag = client.post("/api/v1/tags", headers=HEADERS, json={"label": "Books"}).json()["id"]
    saved = client.get(f"/api/v1/indexers/{key}", headers=HEADERS).json()
    settings = {**saved["configuration"], "timeout": "45", "audiobook_categories": chosen}
    tagged = client.put(
        f"/api/v1/indexers/{key}",
        headers=HEADERS,
        json={
            **{name: saved[name] for name in ("key", "name", "plugin_id", "config_schema_version")},
            "configuration": {
                name: value for name, value in settings.items() if value and name != "api_key"
            },
            "retain_secret_fields": ["api_key"],
            "tag_ids": [tag],
        },
    )
    assert tagged.status_code == 200, tagged.text

    # These state every choice above once, which is no reason to
    # forget that a person made it.
    for categories in ([3030, 3040, 7020], [3030], [7020], [3030, 8010]):
        renamed = f"renamed {len(categories)} (Prowlarr)"
        _update(client, remote_id, _definition(source, categories, name=renamed))
    [listed] = client.get(INDEXERS, headers=HEADERS).json()
    assert "solarrAudiobooksEdited" not in listed

    kept = client.get(f"/api/v1/indexers/{key}", headers=HEADERS).json()
    assert (kept["configuration"].get("audiobook_categories") or "") == chosen
    assert kept["configuration"]["timeout"] == "45"
    assert kept["tag_ids"] == [tag]


def test_untouched_categories_follow_the_sync(client: TestClient, source: str) -> None:
    remote_id = _create(client, _definition(source, [7000, 7020]))
    seen = [_audiobooks(client)]
    for categories in ([7000, 3030, 7020], [3030, 3010], [7020]):
        _update(client, remote_id, _definition(source, categories))
        seen.append(_audiobooks(client))

    assert seen == ["none", "3030", "3030,3010", "none"]


def test_an_indexer_synced_as_every_application_searches_each_kind_once(
    client: TestClient, source: str
) -> None:
    series = _definition(source, [5000])
    series["fields"].append({"name": "animeCategories", "value": []})
    _create(client, series, "/sonarr/api/v3/indexer")
    _create(client, _definition(source, [2000]), "/radarr/api/v3/indexer")
    _create(client, _definition(source, DEFAULT_CATEGORIES))

    assert {
        surface: _searched(client, f"{surface}:indexer:1")
        for surface in ("sonarr", "radarr", "readarr")
    } == {
        "sonarr": {SEARCH_KIND_TV},
        "radarr": {SEARCH_KIND_MOVIE},
        "readarr": {SEARCH_KIND_AUDIOBOOK},
    }


def test_the_surface_answers_only_the_indexer_sync(client: TestClient) -> None:
    status = client.get("/readarr/api/v1/system/status", headers=HEADERS)
    # Upstream's paths ignore case and a trailing slash.
    folded = client.get("/readarr/api/v1/Indexer/", headers=HEADERS)
    refused = client.get(INDEXERS)
    absent = [
        client.get(path, headers=HEADERS)
        for path in ("/readarr/api/v1/book", "/readarr/api/v1/tag", "/readarr/api/v3/indexer")
    ]

    assert status.status_code == 200
    assert (status.json()["appName"], status.json()["version"]) == ("Readarr", "0.4.18.2805")
    assert status.headers["X-Application-Version"] == "0.4.18.2805"
    assert (folded.status_code, folded.json()) == (200, [])
    assert refused.status_code == 401
    assert [(answer.status_code, answer.content) for answer in absent] == [(404, b"")] * 3


def test_the_recorded_application_test_offers_the_default_categories() -> None:
    """Guards the list above against a client whose defaults change."""

    exchanges = json.loads((READARR_FIXTURES / "applications_test.json").read_text())["exchanges"]
    [tested] = [item for item in exchanges if item["request"]["method"] == "POST"]
    fields = {field["name"]: field.get("value") for field in tested["request"]["body"]["fields"]}

    assert fields["categories"] == DEFAULT_CATEGORIES
