"""Recorded Prowlarr application-sync traffic replayed against the compatibility surfaces.

The fixtures under ``tests/fixtures/prowlarr_sync/`` are real traffic between a
real Prowlarr and a real Sonarr and Radarr (see
``docs/prowlarr-sync-capture.md``), and those under
``tests/fixtures/prowlarr_sync_readarr/`` between it and a real Readarr. Every
scenario is replayed here in the order it was recorded, against one host, and the answers are diffed against
the recorded upstream answers.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any, cast, override

import pytest
from fastapi.testclient import TestClient
from tools.extract_compat_indexer_schema import trim

from solarr.api.app import create_app
from solarr.compat import schema

from .conftest import QuietHandler, serve

FIXTURES = Path(__file__).parent / "fixtures" / "prowlarr_sync"
READARR_FIXTURES = FIXTURES.with_name("prowlarr_sync_readarr")
CAPTURED_PROWLARR = "http://prowlarr:9696"
API_KEY = "compat-secret"
HEADERS = {"X-Api-Key": API_KEY}

# Recorded in the order the capture ran, which is also the order the resources
# they read and write come into existence.
SCENARIOS = (
    "applications_test",
    "sync_create",
    "sync_resync_noop",
    "sync_update",
    "sync_delete",
    "force_save_retry",
)


class _CapsHandler(QuietHandler):
    """A minimal Newznab-shaped endpoint: enough for a bounded adapter probe."""

    def do_GET(self) -> None:
        payload = b'<?xml version="1.0"?><caps><server title="Controlled"/></caps>'
        self.send_response(200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def reachable_indexer() -> Iterator[str]:
    with serve(_CapsHandler) as url:
        yield url


def _scenario(name: str, fixtures: Path = FIXTURES) -> list[dict[str, Any]]:
    document = cast(dict[str, Any], json.loads((fixtures / f"{name}.json").read_text()))
    return cast(list[dict[str, Any]], document["exchanges"])


def _reachable(value: object, server: str) -> Any:
    """Point recorded payloads at the controlled indexer, keeping unreachable ones."""

    if isinstance(value, str):
        return value.replace(CAPTURED_PROWLARR, server)
    if isinstance(value, Mapping):
        return {
            key: _reachable(item, server) for key, item in cast(Mapping[str, Any], value).items()
        }
    if isinstance(value, list):
        return [_reachable(item, server) for item in cast(list[Any], value)]
    return value


def _without_options(value: object) -> Any:
    if isinstance(value, Mapping):
        return {
            key: _without_options(item)
            for key, item in cast(Mapping[str, Any], value).items()
            if key != "selectOptions"
        }
    if isinstance(value, list):
        return [_without_options(item) for item in cast(list[Any], value)]
    return value


def _rows(database: Path) -> list[tuple[Any, ...]]:
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
        return [
            *connection.execute("SELECT * FROM compat_indexer_resources ORDER BY id"),
            *connection.execute("SELECT * FROM plugin_instances ORDER BY id"),
        ]


def _send(client: TestClient, exchange: Mapping[str, Any], server: str) -> Any:
    request = cast(Mapping[str, Any], exchange["request"])
    path = f"/{exchange['surface']}{request['path']}"
    query = cast(str, request["query"])
    body = request.get("body")
    return client.request(
        cast(str, request["method"]),
        f"{path}?{query}" if query else path,
        headers=HEADERS,
        json=None if body is None else _reachable(body, server),
    )


def _assert_matches(exchange: Mapping[str, Any], answer: Any, server: str) -> None:
    recorded = cast(Mapping[str, Any], exchange["response"])
    label = f"{exchange['seq']} {exchange['surface']} {exchange['request']['method']}"
    assert answer.status_code == recorded["status"], f"{label}: {answer.text}"

    upstream_headers = {name.lower(): value for name, value in recorded["headers"]}
    if "location" in upstream_headers:
        expected = cast(str, upstream_headers["location"]).partition("/api/")[2]
        assert answer.headers["Location"].endswith(f"/{exchange['surface']}/api/{expected}"), label
    # Header-for-header, including the ones upstream omits on a given status.
    for name in (
        "X-Application-Version",
        "Server",
        "Cache-Control",
        "Content-Type",
        "Expires",
        "Pragma",
        "Vary",
    ):
        assert answer.headers.get(name) == upstream_headers.get(name.lower()), f"{label} {name}"

    recorded_body = recorded["body"]
    body = cast(object, answer.json())
    if isinstance(recorded_body, list) and recorded_body and "propertyName" in recorded_body[0]:
        assert isinstance(body, list) and body, label
        failure = cast(Mapping[str, Any], cast(list[Any], body)[0])
        assert set(failure) >= {"propertyName", "errorMessage", "severity", "isWarning"}, label
        assert failure["severity"] == "error" and failure["isWarning"] is False, label
        assert failure["propertyName"] == recorded_body[0]["propertyName"], label
        return
    if isinstance(recorded_body, list):
        assert isinstance(body, list), label
        answered = cast(list[Any], body)
        if cast(str, exchange["request"]["path"]).endswith("/schema"):
            # The surface offers the two implementations a syncing client
            # builds; upstream additionally lists indexers we do not host.
            offered = {entry["implementation"] for entry in answered}
            assert offered == {"Newznab", "Torznab"}, label
            assert offered <= {entry["implementation"] for entry in cast(list[Any], recorded_body)}
            return
        assert _without_options(answered) == _without_options(
            _reachable(cast(list[Any], recorded_body), server)
        ), label
        return
    if isinstance(recorded_body, str):
        # A probe answer the capture kept unparsed: an empty object either way.
        assert body == json.loads(recorded_body), label
        return
    if not isinstance(recorded_body, dict):
        return
    # The rendered resource must equal the one real upstream answered, down to
    # field order and per-field presentation — except the enumerated
    # `selectOptions` the schema asset deliberately drops.
    expected = _reachable(cast(Mapping[str, Any], recorded_body), server)
    assert _without_options(body) == _without_options(expected), label


def test_recorded_prowlarr_sync_replays_against_the_compatibility_surfaces(
    tmp_path: Path, reachable_indexer: str
) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, API_KEY)
    snapshots: dict[str, tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]] = {}
    instances: dict[str, list[str]] = {}
    native_instances: list[dict[str, Any]] = []
    duplicate: Any = None

    with TestClient(app) as client:
        for scenario in SCENARIOS:
            before = _rows(database)
            exchanges = _scenario(scenario)
            for exchange in exchanges:
                _assert_matches(
                    exchange, _send(client, exchange, reachable_indexer), reachable_indexer
                )
            snapshots[scenario] = (before, _rows(database))
            listed = client.get("/api/v1/indexers", headers=HEADERS)
            native = cast("list[dict[str, Any]]", listed.json())
            instances[scenario] = [item["key"] for item in native]
            if scenario == "sync_create":
                native_instances = native
                created = next(
                    exchange
                    for exchange in exchanges
                    if exchange["surface"] == "sonarr"
                    and exchange["request"]["method"] == "POST"
                    and exchange["request"]["path"] == "/api/v3/indexer"
                )
                duplicate = _send(client, created, reachable_indexer)

        unauthenticated = client.get("/sonarr/api/v3/indexer")
        missing = client.get("/sonarr/api/v3/indexer/99", headers=HEADERS)
        repeated_delete = client.delete("/radarr/api/v3/indexer/99", headers=HEADERS)
        missing_api_key = client.post(
            "/radarr/api/v3/indexer",
            headers=HEADERS,
            json={
                "id": 0,
                "name": "missing-api-key (Prowlarr)",
                "implementation": "Torznab",
                "fields": [
                    {"name": "baseUrl", "value": f"{reachable_indexer}/missing/"},
                ],
            },
        )

    # A full resync of unchanged indexers reads only; nothing is rewritten,
    # and an application test persists nothing at all.
    assert snapshots["sync_resync_noop"][0] == snapshots["sync_resync_noop"][1]
    assert snapshots["applications_test"][0] == snapshots["applications_test"][1] == []
    # One durable indexer instance per surface per Prowlarr indexer, and the
    # Sonarr and Radarr resources stay independent.
    assert instances["sync_create"] == [
        "sonarr:indexer:1",
        "sonarr:indexer:2",
        "radarr:indexer:1",
        "radarr:indexer:2",
    ]
    assert [
        (
            item["plugin_id"],
            item["name"],
            item["configuration"],
            item["provenance"],
        )
        for item in native_instances
    ] == [
        (
            "org.solarr.newznab",
            "capture-newznab (Prowlarr)",
            {
                "url": f"{reachable_indexer}/2",
                "api_path": "/api",
                "api_key": "********",
                "tv_categories": "5000",
                "anime_categories": "none",
                "movie_categories": "none",
                "audiobook_categories": "none",
            },
            "sonarr:1",
        ),
        (
            "org.solarr.torznab",
            "capture-torznab (Prowlarr)",
            {
                "url": f"{reachable_indexer}/1",
                "api_path": "/api",
                "api_key": "********",
                "minimum_seeders": "1",
                "tv_categories": "5000",
                "anime_categories": "none",
                "movie_categories": "none",
                "audiobook_categories": "none",
            },
            "sonarr:2",
        ),
        (
            "org.solarr.newznab",
            "capture-newznab (Prowlarr)",
            {
                "url": f"{reachable_indexer}/2",
                "api_path": "/api",
                "api_key": "********",
                "tv_categories": "none",
                "anime_categories": "none",
                "movie_categories": "2000",
                "audiobook_categories": "none",
            },
            "radarr:1",
        ),
        (
            "org.solarr.torznab",
            "capture-torznab (Prowlarr)",
            {
                "url": f"{reachable_indexer}/1",
                "api_path": "/api",
                "api_key": "********",
                "minimum_seeders": "1",
                "tv_categories": "none",
                "anime_categories": "none",
                "movie_categories": "2000",
                "audiobook_categories": "none",
            },
            "radarr:2",
        ),
    ]
    assert duplicate.status_code == 400
    assert duplicate.json()[0]["propertyName"] == "Name"
    assert duplicate.json()[0]["errorCode"] == "PredicateValidator"
    assert instances["sync_delete"] == ["sonarr:indexer:2", "radarr:indexer:2"]
    assert unauthenticated.status_code == 401
    assert missing.status_code == 404
    assert repeated_delete.status_code == 200
    failure = missing_api_key.json()
    assert missing_api_key.status_code == 400
    assert isinstance(failure, list) and failure
    assert failure[0]["propertyName"] == "apiKey"


def test_provisioned_indexers_survive_a_host_restart(
    tmp_path: Path, reachable_indexer: str
) -> None:
    database = tmp_path / "library.db"
    definition = {
        "id": 0,
        "enableRss": True,
        "name": "restarted (Prowlarr)",
        "implementation": "Newznab",
        "configContract": "NewznabSettings",
        "fields": [
            {"name": "baseUrl", "value": reachable_indexer},
            {"name": "apiKey", "value": "prowlarr-key"},
        ],
    }

    with TestClient(create_app(database, API_KEY)) as client:
        created = client.post("/sonarr/api/v3/indexer", headers=HEADERS, json=definition)

    # A second host over the same database: the resource, its remote id, its
    # secret and the activated instance all come back from storage alone.
    with TestClient(create_app(database, API_KEY)) as restarted:
        listed = restarted.get("/sonarr/api/v3/indexer", headers=HEADERS)
        fetched = restarted.get("/sonarr/api/v3/indexer/1", headers=HEADERS)
        native = restarted.get("/api/v1/indexers", headers=HEADERS)

    assert created.status_code == 201
    assert [item["id"] for item in listed.json()] == [1]
    assert fetched.json() == created.json()
    assert [item["key"] for item in native.json()] == ["sonarr:indexer:1"]
    assert native.json()[0]["enabled"] is True


def test_a_compatibility_indexer_name_is_unique_as_upstream_validates_it(
    tmp_path: Path, reachable_indexer: str
) -> None:
    """Upstream's provider rule: case-insensitive, per application, even when forced.

    ``ProviderControllerBase`` puts the rule in its shared validator, which a
    ``forceSave`` does not skip (that only skips the connection test), so the
    retry Prowlarr sends after a refusal is refused again rather than stored
    as a twin. Each surface is its own application: the same definition synced
    to both is two resources.
    """

    definition = {
        "id": 0,
        "enableRss": True,
        "name": "twin (Prowlarr)",
        "implementation": "Newznab",
        "configContract": "NewznabSettings",
        "fields": [
            {"name": "baseUrl", "value": reachable_indexer},
            {"name": "apiKey", "value": "prowlarr-key"},
        ],
    }
    recased = {**definition, "name": "TWIN (Prowlarr)"}

    def refusal(name: str) -> list[dict[str, object]]:
        return [
            {
                "isWarning": False,
                "propertyName": "Name",
                "errorMessage": "Should be unique",
                "attemptedValue": name,
                "severity": "error",
                "errorCode": "PredicateValidator",
                "formattedMessagePlaceholderValues": {
                    "propertyName": "Name",
                    "propertyValue": name,
                },
            }
        ]

    with TestClient(create_app(tmp_path / "library.db", API_KEY)) as client:
        first = client.post("/sonarr/api/v3/indexer", headers=HEADERS, json=definition)
        other_surface = client.post("/radarr/api/v3/indexer", headers=HEADERS, json=definition)
        twin = client.post("/sonarr/api/v3/indexer", headers=HEADERS, json=recased)
        forced = client.post("/sonarr/api/v3/indexer?forceSave=true", headers=HEADERS, json=recased)
        other = client.post(
            "/sonarr/api/v3/indexer", headers=HEADERS, json={**definition, "name": "other"}
        )
        onto = client.put(
            f"/sonarr/api/v3/indexer/{other.json()['id']}?forceSave=true",
            headers=HEADERS,
            json={**recased, "id": other.json()["id"]},
        )
        # Its own name in another case is still its own.
        own = client.put("/sonarr/api/v3/indexer/1", headers=HEADERS, json={**recased, "id": 1})
        # Validation precedes the connection test, so an unreachable twin is
        # still answered as a twin, and the test route applies the rule too.
        unreachable = {
            **recased,
            "fields": [
                {"name": "baseUrl", "value": "http://127.0.0.1:1"},
                {"name": "apiKey", "value": "prowlarr-key"},
            ],
        }
        offline_twin = client.post("/sonarr/api/v3/indexer", headers=HEADERS, json=unreachable)
        tested_twin = client.post("/sonarr/api/v3/indexer/test", headers=HEADERS, json=recased)
        tested_own = client.post(
            "/sonarr/api/v3/indexer/test", headers=HEADERS, json={**recased, "id": 1}
        )
        listed = client.get("/sonarr/api/v3/indexer", headers=HEADERS)

    assert (offline_twin.status_code, offline_twin.json()) == (400, refusal("TWIN (Prowlarr)"))
    assert (tested_twin.status_code, tested_twin.json()) == (400, refusal("TWIN (Prowlarr)"))
    assert tested_own.status_code == 200
    assert first.status_code == 201
    assert other_surface.status_code == 201
    assert (twin.status_code, twin.json()) == (400, refusal("TWIN (Prowlarr)"))
    assert (forced.status_code, forced.json()) == (400, refusal("TWIN (Prowlarr)"))
    assert other.status_code == 201
    assert (onto.status_code, onto.json()) == (400, refusal("TWIN (Prowlarr)"))
    assert own.status_code == 202
    assert sorted(item["name"] for item in listed.json()) == ["TWIN (Prowlarr)", "other"]


def test_compatibility_indexer_update_preserves_native_tag_scope(
    tmp_path: Path, reachable_indexer: str
) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, API_KEY)
    definition = {
        "id": 0,
        "enableRss": True,
        "name": "scoped (Prowlarr)",
        "implementation": "Newznab",
        "configContract": "NewznabSettings",
        "fields": [
            {"name": "baseUrl", "value": reachable_indexer},
            {"name": "apiKey", "value": "prowlarr-key"},
        ],
    }

    with TestClient(app) as client:
        created = client.post("/sonarr/api/v3/indexer", headers=HEADERS, json=definition)
        tag_id = client.post("/api/v1/tags", headers=HEADERS, json={"label": "Private"}).json()[
            "id"
        ]
        status = app.state.runtime.indexers.get("sonarr:indexer:1")
        app.state.runtime.indexers.replace(replace(status.instance, tag_ids=(tag_id,)))
        updated = client.put(
            "/sonarr/api/v3/indexer/1",
            headers=HEADERS,
            json={**definition, "id": 1, "name": "renamed (Prowlarr)"},
        )
        native = client.get("/api/v1/indexers/sonarr:indexer:1", headers=HEADERS)

    assert created.status_code == 201
    assert updated.status_code == 202
    assert native.json()["tag_ids"] == [tag_id]


def _configure(client: TestClient, key: str, **values: str) -> None:
    """Edit an indexer's settings as Settings → Indexers does, keeping the rest."""

    saved = client.get(f"/api/v1/indexers/{key}", headers=HEADERS).json()
    edited = client.put(
        f"/api/v1/indexers/{key}",
        headers=HEADERS,
        json={
            "key": key,
            "name": saved["name"],
            "plugin_id": saved["plugin_id"],
            "config_schema_version": saved["config_schema_version"],
            "configuration": {
                name: value
                for name, value in {**saved["configuration"], **values}.items()
                if name != "api_key"
            },
            "retain_secret_fields": ["api_key"],
        },
    )
    assert edited.status_code == 200, edited.text


def _configuration(client: TestClient, key: str) -> dict[str, str]:
    answer = client.get(f"/api/v1/indexers/{key}", headers=HEADERS)
    return cast("dict[str, str]", answer.json()["configuration"])


def test_a_recorded_sync_update_keeps_the_timeout_set_in_solarr(
    tmp_path: Path, reachable_indexer: str
) -> None:
    """Prowlarr sends no timeout, so its update must not reset one."""

    surfaces = ("sonarr", "radarr")
    keys = [f"{surface}:indexer:{remote_id}" for surface in surfaces for remote_id in (1, 2)]
    with TestClient(create_app(tmp_path / "library.db", API_KEY)) as client:
        for exchange in _scenario("sync_create"):
            _send(client, exchange, reachable_indexer)
        synced = {key: _configuration(client, key) for key in keys}
        for key in keys:
            # Prowlarr does send the path, so that edit is still undone.
            _configure(client, key, timeout="30", api_path="/edited")
        for exchange in _scenario("sync_update"):
            _assert_matches(exchange, _send(client, exchange, reachable_indexer), reachable_indexer)
        # The recording renames only the Torznab indexer; rename Newznab alike.
        for surface in surfaces:
            path = f"/{surface}/api/v3/indexer/1"
            document = client.get(path, headers=HEADERS).json()
            renamed = client.put(path, headers=HEADERS, json={**document, "name": "renamed"})
            assert renamed.status_code == 202, renamed.text
        updated = {key: _configuration(client, key) for key in keys}

    assert updated == {key: {**synced[key], "timeout": "30"} for key in keys}


def test_a_sync_update_still_defaults_a_field_prowlarr_could_have_sent(
    tmp_path: Path, reachable_indexer: str
) -> None:
    definition = {
        "id": 0,
        "enableRss": True,
        "name": "partial (Prowlarr)",
        "implementation": "Torznab",
        "configContract": "TorznabSettings",
        "fields": [
            {"name": "baseUrl", "value": reachable_indexer},
            {"name": "apiKey", "value": "prowlarr-key"},
            {"name": "minimumSeeders", "value": 5},
            {"name": "categories", "value": [5030]},
        ],
    }
    malformed = [
        *definition["fields"][:2],
        {"name": "minimumSeeders"},
        {"name": "categories", "value": ["5030"]},
    ]
    with TestClient(create_app(tmp_path / "library.db", API_KEY)) as client:
        client.post("/sonarr/api/v3/indexer", headers=HEADERS, json=definition)
        before = _configuration(client, "sonarr:indexer:1")
        updated = client.put(
            "/sonarr/api/v3/indexer/1",
            headers=HEADERS,
            json={**definition, "id": 1, "fields": malformed},
        )
        after = _configuration(client, "sonarr:indexer:1")

    assert updated.status_code == 202
    assert (before["minimum_seeders"], before["tv_categories"]) == ("5", "5030")
    assert "minimum_seeders" not in after
    assert "tv_categories" not in after


def test_a_sync_update_tests_the_connection_with_the_kept_timeout(tmp_path: Path) -> None:
    release = Event()

    class Slow(_CapsHandler):
        @override
        def do_GET(self) -> None:
            if self.path.startswith("/slow"):
                release.wait(3)
            with suppress(OSError):
                super().do_GET()

    with serve(Slow) as url, TestClient(create_app(tmp_path / "library.db", API_KEY)) as client:
        definition = {
            "id": 0,
            "enableRss": True,
            "name": "slow (Prowlarr)",
            "implementation": "Newznab",
            "configContract": "NewznabSettings",
            "fields": [
                {"name": "baseUrl", "value": url},
                {"name": "apiKey", "value": "prowlarr-key"},
            ],
        }
        slow = {
            **definition,
            "id": 1,
            "fields": [{"name": "baseUrl", "value": f"{url}/slow"}, definition["fields"][1]],
        }
        client.post("/sonarr/api/v3/indexer", headers=HEADERS, json=definition)
        _configure(client, "sonarr:indexer:1", timeout="1")
        # The answer takes longer than the kept timeout but less than the default.
        refused = client.put("/sonarr/api/v3/indexer/1", headers=HEADERS, json=slow)
        release.set()
        # The same update passes once the indexer answers in time.
        accepted = client.put("/sonarr/api/v3/indexer/1", headers=HEADERS, json=slow)

    assert (refused.status_code, accepted.status_code) == (400, 202)


def test_indexer_schema_asset_still_equals_the_capture() -> None:
    expected = trim(
        cast(object, json.loads((fixtures / "applications_test.json").read_text()))
        for fixtures in (FIXTURES, READARR_FIXTURES)
    )

    assert {surface: list(schema.entries(surface)) for surface in schema.surfaces()} == expected
    assert set(schema.surfaces()) == {"radarr", "readarr", "sonarr"}
