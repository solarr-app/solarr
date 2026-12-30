"""Phase 3.3 daily actions and recovery, over the native API surface.

The web client's daily loop is exactly these operations, so they are driven
through HTTP in the shapes the browser sends: add a title, edit what is
monitored, search automatically or by hand, grab, import, review, recover a
failure, and remove a file or the target itself. One movie and one series walk
the whole journey, and a controlled failure is diagnosed and recovered from the
same surface — which is the PLAN's own acceptance sentence for this slice.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from time import sleep
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine

from .conftest import pipeline_plugins

HEADERS = {"X-Api-Key": "api-secret"}

#: Bluray-1080p is what the controlled indexer offers for an unqualified query,
#: so this is the profile that lets the automatic search accept anything at all.
PROFILE: dict[str, Any] = {"key": "hd", "name": "HD", "groups": [["bluray-1080p"]]}

#: A profile that allows nothing on offer, for the controlled failure.
NARROW: dict[str, Any] = {"key": "uhd", "name": "UHD only", "groups": [["bluray-2160p-remux"]]}


@pytest.fixture
def channel() -> ScriptedPluginChannel:
    return ScriptedPluginChannel()


@pytest.fixture
def client(tmp_path: Path, channel: ScriptedPluginChannel) -> Any:
    """One host with a metadata provider, an indexer and a download client."""

    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    plugins = replace(pipeline_plugins(), channel=channel)
    app = create_app(tmp_path / "library.db", "api-secret", library_root=library, plugins=plugins)
    with TestClient(app) as started:
        for profile in (PROFILE, NARROW):
            assert (
                started.post("/api/v1/quality-profiles", headers=HEADERS, json=profile).status_code
                == 201
            )
        assert (
            started.post(
                "/api/v1/root-folders",
                headers=HEADERS,
                json={"path": str(library)},
            ).status_code
            == 201
        )
        assert (
            started.post(
                "/api/v1/metadata-providers",
                headers=HEADERS,
                json={
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": {},
                },
            ).status_code
            == 200
        )
        assert (
            started.post(
                "/api/v1/indexers",
                headers=HEADERS,
                json={
                    "key": "indexer",
                    "name": "Controlled indexer",
                    "plugin_id": "example.pipeline.indexer",
                    "configuration": {
                        "endpoint": "http://controlled.invalid",
                        "protocol": "torrent",
                    },
                },
            ).status_code
            == 200
        )
        assert (
            started.post(
                "/api/v1/download-clients",
                headers=HEADERS,
                json={
                    "key": "client",
                    "name": "Client",
                    "plugin_id": "example.pipeline.client",
                    "configuration": {"directory": str(tmp_path / "downloads")},
                },
            ).status_code
            == 200
        )
        yield started


def _add(client: TestClient, kind: str, namespace: str, identifier: str) -> dict[str, Any]:
    added = client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": kind,
            "namespace": namespace,
            "id": identifier,
            "profile": "hd",
            "root_folder": client.get("/api/v1/root-folders", headers=HEADERS).json()[0]["path"],
        },
    )
    assert added.status_code == 201, added.text
    return added.json()


def _detail(client: TestClient, target: str) -> dict[str, Any]:
    read = client.get(f"/api/v1/library/{target}", headers=HEADERS)
    assert read.status_code == 200, read.text
    return read.json()


def test_a_movie_walks_add_search_grab_import_from_the_client_request_shapes(
    client: TestClient,
) -> None:
    added = _add(client, "movie", "tmdb", "78")
    target = added["target"]
    item = _detail(client, target)["items"][0]["key"]

    # The manual search: what the automatic one would have considered, shown
    # rather than acted on. Nothing is recorded by asking.
    candidates = client.get(
        "/api/v1/releases", headers=HEADERS, params={"target": target, "items": [item]}
    )
    assert client.get("/api/v1/queue", headers=HEADERS).json()["items"] == []
    listed = candidates.json()
    assert [(row["accepted"], row["grabbable"]) for row in listed] == [(True, True), (False, False)]
    assert listed[0]["quality"] == "bluray-1080p"
    assert listed[1]["reason"] == "no claim covers this target"

    grabbed = client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": listed[0]["id"]},
    )
    assert grabbed.status_code == 201, grabbed.text
    assert grabbed.json()["state"] == "grabbed"
    assert grabbed.json()["message"] == "transfer started"

    imported = client.post(f"/api/v1/acquisitions/{grabbed.json()['id']}/import", headers=HEADERS)
    assert imported.status_code == 200, imported.text
    assert imported.json()["state"] == "imported"
    assert Path(imported.json()["files"][0]).is_file()

    # The detail read the client re-fetches now shows the file it just imported.
    after = _detail(client, target)
    assert after["file_count"] == 1
    assert after["items"][0]["file"]["quality"] == "bluray-1080p"


def test_a_series_walks_add_search_grab_import_through_the_automatic_search(
    client: TestClient,
) -> None:
    added = _add(client, "series", "tvdb", "81189")
    target = added["target"]
    # The second episode: the controlled indexer's decoy is the same title at a
    # different episode, so asking for this one is what makes the claim check
    # observable in the queue entry.
    item = _detail(client, target)["items"][1]["key"]

    started = client.post(
        "/api/v1/acquisitions",
        headers=HEADERS,
        json={"target": target, "items": [item]},
    )
    assert started.status_code == 201, started.text
    assert started.json()["state"] == "grabbed"
    assert started.json()["quality"] == "bluray-1080p"
    # The decoy the controlled indexer offers claims a different episode, and
    # the queue entry says so rather than dropping it.
    assert [(row["reason"], row["category"]) for row in started.json()["rejections"]] == [
        ("no claim covers this target", "mismatch")
    ]

    imported = client.post(f"/api/v1/acquisitions/{started.json()['id']}/import", headers=HEADERS)
    assert imported.status_code == 200, imported.text
    assert imported.json()["state"] == "imported"
    assert Path(imported.json()["files"][0]).is_file()

    # The import is idempotent, which is why the browser retries it.
    assert (
        client.post(f"/api/v1/acquisitions/{started.json()['id']}/import", headers=HEADERS).json()
        == imported.json()
    )


def test_async_search_operation_is_recoverable_from_target_status(client: TestClient) -> None:
    added = _add(client, "movie", "tmdb", "78")
    target = added["target"]
    detail = _detail(client, target)
    item = detail["items"][0]["key"]

    submitted = client.post(
        "/api/v1/search-operations",
        headers=HEADERS,
        json={"target": target, "items": [item]},
    )

    assert submitted.status_code == 202, submitted.text
    operation_id = submitted.json()["id"]
    current = None
    for _ in range(50):
        current = client.get(f"/api/v1/search-operations/{operation_id}", headers=HEADERS)
        assert current.status_code == 200
        if current.json()["state"] in {"completed", "failed", "cancelled"}:
            break
        sleep(0.02)
    assert current is not None
    assert current.json()["state"] == "completed"
    assert current.json()["acquisition"] is not None

    recovered = client.get(
        "/api/v1/search-operations",
        headers=HEADERS,
        params=[("target", target)],
    )
    assert recovered.status_code == 200
    assert [operation["id"] for operation in recovered.json()] == [operation_id]
    # Named by the media module, like a queue row, for a reader with no detail.
    assert recovered.json()[0]["title"] == detail["title"]
    assert submitted.json()["title"] == detail["title"]
    # Without a target: only what is still in progress, across the library.
    active = client.get("/api/v1/search-operations", headers=HEADERS)
    assert active.status_code == 200
    assert active.json() == []

    terminal_cancel = client.post(
        f"/api/v1/search-operations/{operation_id}/cancel", headers=HEADERS
    )
    assert terminal_cancel.status_code == 200
    assert terminal_cancel.json()["state"] == "completed"


def test_superseded_mutations_and_status_return_stable_conflict_without_side_effects(
    client: TestClient, channel: ScriptedPluginChannel, tmp_path: Path
) -> None:
    external: list[tuple[str, str]] = []

    def observed(call: ScriptedCall) -> object:
        external.append((call.generation.instance, call.method))
        return call.proceed()

    for method in ("search", "add", "status", "inspect", "remove"):
        channel.scripts[("*", method)] = observed

    added = _add(client, "movie", "tmdb", "78")
    target = added["target"]
    item = _detail(client, target)["items"][0]["key"]
    canonical = client.post(
        "/api/v1/acquisitions",
        headers=HEADERS,
        json={"target": target, "items": [item]},
    ).json()
    runtime: Any = cast(Any, client.app).state.runtime
    store = AcquisitionStore(create_library_engine(tmp_path / "library.db"))
    record, layout = store.get(canonical["id"])
    alias = store.add(replace(record, id=""), layout)
    runtime.acquisitions.reconcile_duplicates(apply=True)

    # The canonical grab reached the plugins, so an empty list below is an answer.
    assert {method for _, method in external} >= {"search", "add"}
    external.clear()

    responses = (
        client.get(f"/api/v1/acquisitions/{alias.id}/download", headers=HEADERS),
        client.post(f"/api/v1/acquisitions/{alias.id}/import", headers=HEADERS),
        client.delete(f"/api/v1/acquisitions/{alias.id}", headers=HEADERS),
        client.post(f"/api/v1/acquisitions/{alias.id}/retry", headers=HEADERS),
    )

    for response in responses:
        assert response.status_code == 409
        assert response.json()["detail"] == {
            "code": "acquisition_superseded",
            "acquisition": alias.id,
            "canonical": canonical["id"],
        }
    assert external == [], "an alias must be rejected before external IO"


def test_a_controlled_failure_is_diagnosed_and_recovered_from_the_same_surface(
    client: TestClient,
) -> None:
    added = _add(client, "movie", "tmdb", "78")
    target = added["target"]
    item = _detail(client, target)["items"][0]["key"]
    # A profile that allows nothing on offer is the controlled failure: the
    # search runs, finds releases, and refuses every one of them.
    assert (
        client.put(
            "/api/v1/quality-profile-assignments",
            headers=HEADERS,
            json={"target": target, "profile": "uhd"},
        ).status_code
        == 200
    )

    failed = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": [item]}
    ).json()

    # Diagnosis: the state, the host's message, and every refused release with
    # the reason it was refused — all in the queue read the client already has.
    assert failed["state"] == "failed"
    assert failed["message"].endswith(" found, none accepted")
    reasons = {row["reason"]: row["category"] for row in failed["rejections"]}
    assert reasons["no claim covers this target"] == "mismatch"
    assert reasons["quality Bluray-1080p is not allowed by profile 'UHD only'"] == "quality"
    # The category is stored with the refusal, so the queue read states it too: a client groups by
    # it and never parses the reason.
    stored = next(
        row
        for row in client.get("/api/v1/queue", headers=HEADERS).json()["items"]
        if row["id"] == failed["id"]
    )
    assert {row["reason"]: row["category"] for row in stored["rejections"]} == reasons

    # Recovery, first attempt: retrying under the same profile fails the same
    # way, as a new entry, leaving the first where it was.
    retried = client.post(f"/api/v1/acquisitions/{failed['id']}/retry", headers=HEADERS).json()
    assert retried["id"] != failed["id"]
    assert retried["state"] == "failed"

    # Recovery, second attempt: overrule the profile by hand.
    listed = client.get(
        "/api/v1/releases", headers=HEADERS, params={"target": target, "items": [item]}
    ).json()
    refused = next(row for row in listed if row["grabbable"] and not row["accepted"])
    grabbed = client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": refused["id"]},
    )
    assert grabbed.status_code == 201, grabbed.text
    assert grabbed.json()["state"] == "grabbed"
    assert grabbed.json()["message"].startswith("grabbed over the profile:")
    imported = client.post(
        f"/api/v1/acquisitions/{grabbed.json()['id']}/import", headers=HEADERS
    ).json()
    assert imported["state"] == "imported"

    # And the two failed entries are cleared from the queue without erasing
    # what happened to them.
    for identifier in (failed["id"], retried["id"]):
        removed = client.delete(f"/api/v1/acquisitions/{identifier}", headers=HEADERS)
        assert removed.status_code == 200
        assert removed.json()["removed"] is True
    queue = client.get("/api/v1/queue", headers=HEADERS).json()
    assert [row["id"] for row in queue["items"]] == [grabbed.json()["id"]]
    history = client.get("/api/v1/history", headers=HEADERS).json()
    assert {row["acquisition"] for row in history["items"]} >= {failed["id"], retried["id"]}


def test_monitoring_file_removal_and_target_removal_close_the_daily_loop(
    client: TestClient,
) -> None:
    added = _add(client, "series", "tvdb", "81189")
    target = added["target"]
    detail = _detail(client, target)
    first, second = (row["key"] for row in detail["items"])

    edited = client.put(
        f"/api/v1/library/{target}/monitoring",
        headers=HEADERS,
        json={"monitored": True, "items": {second: False}},
    )
    assert edited.status_code == 200
    assert {row["key"]: row["monitored"] for row in edited.json()["items"]}[second] is False
    # The edit answers with the same document the detail read does, so the
    # client applies one response rather than re-reading the page.
    assert edited.json() == _detail(client, target)

    started = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": [first]}
    ).json()
    client.post(f"/api/v1/acquisitions/{started['id']}/import", headers=HEADERS)
    assert _detail(client, target)["file_count"] == 1

    forgotten = client.delete(f"/api/v1/item-files/{target}/{first}", headers=HEADERS)
    assert forgotten.status_code == 200
    assert _detail(client, target)["file_count"] == 0

    removed = client.delete(f"/api/v1/library/{target}", headers=HEADERS)
    assert removed.status_code == 200
    assert client.get(f"/api/v1/library/{target}", headers=HEADERS).status_code == 404
    # Every host-owned fact keyed on the target goes with it.
    assert (
        client.get(f"/api/v1/quality-profile-assignments/{target}", headers=HEADERS).json()[
            "assigned"
        ]
        is None
    )
    assert client.get("/api/v1/library", headers=HEADERS).json()["items"] == []
