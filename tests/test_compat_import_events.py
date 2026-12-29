"""Import events project what the compatibility surfaces read, through a real host."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from solarr.compat import library_reads
from solarr.compat.import_events import CompatImportEvents, ImportReads
from solarr.events import EventBus, ImportCompleted
from solarr.queue import AcquisitionRecord
from solarr_plugin_api import ImportNotificationPayload

from .conftest import calls_of
from .test_daily_actions import (  # noqa: F401 -- channel and client are fixtures
    HEADERS,
    _add,
    _detail,
    channel,
    client,
)


def _runtime(started: TestClient) -> Any:
    return cast(Any, started.app).state.runtime


def _imported(started: TestClient, kind: str, namespace: str, identifier: str) -> AcquisitionRecord:
    """A title's acquisition after a real grab and import of its second (or only) item."""

    target = _add(started, kind, namespace, identifier)["target"]
    items = _detail(started, target)["items"]
    grabbed = started.post(
        "/api/v1/acquisitions",
        headers=HEADERS,
        json={"target": target, "items": [items[-1 if kind == "movie" else 1]["key"]]},
    )
    assert grabbed.status_code == 201, grabbed.text
    imported = started.post(f"/api/v1/acquisitions/{grabbed.json()['id']}/import", headers=HEADERS)
    assert imported.json()["state"] == "imported", imported.text
    return _runtime(started).acquisitions.get(grabbed.json()["id"])


def _read(started: TestClient, path: str, **params: object) -> Any:
    answer = started.get(path, headers=HEADERS, params=cast(Any, params))
    assert answer.status_code == 200, answer.text
    return answer.json()


def _adapter(started: TestClient) -> tuple[CompatImportEvents, EventBus]:
    events = EventBus()
    return CompatImportEvents(events, lambda: cast(ImportReads, _runtime(started))), events


def test_import_events_project_only_the_addressed_surface_and_items(
    client: TestClient,  # noqa: F811
) -> None:
    record = _imported(client, "series", "tvdb", "81189")
    adapter, events = _adapter(client)
    sonarr: list[Mapping[str, Any]] = []
    radarr: list[Mapping[str, Any]] = []
    unsubscribe_sonarr = adapter.subscribe("sonarr", sonarr.append)
    unsubscribe_radarr = adapter.subscribe("radarr", radarr.append)

    events.publish(ImportCompleted(record))
    unsubscribe_sonarr()
    unsubscribe_radarr()

    series = _read(client, "/sonarr/api/v3/series")[0]
    episodes = _read(client, "/sonarr/api/v3/episode", seriesId=series["id"])
    assert len(episodes) > 1
    imported = [episode for episode in episodes if episode["hasFile"]]
    assert [(message["name"], message["body"]["action"]) for message in sonarr] == [
        ("episode", "updated")
    ]
    assert sonarr[0]["body"]["resource"]["id"] == imported[0]["id"]
    assert len(imported) == 1
    assert radarr == []


def test_movie_import_uses_the_committed_compat_read_projection(
    client: TestClient,  # noqa: F811
) -> None:
    record = _imported(client, "movie", "tmdb", "78")
    adapter, events = _adapter(client)
    received: list[Mapping[str, Any]] = []
    unsubscribe = adapter.subscribe("radarr", received.append)

    events.publish(ImportCompleted(record))
    unsubscribe()

    movie = _read(client, "/radarr/api/v3/movie")[0]
    assert received == [{"body": {"action": "updated", "resource": movie}, "name": "movie"}]
    assert movie["hasFile"] is True


def test_notification_uses_neutral_values_and_surface_ids(
    client: TestClient,  # noqa: F811
) -> None:
    record = _imported(client, "movie", "tmdb", "78")
    created = client.post(
        "/api/v1/custom-formats",
        headers=HEADERS,
        json={
            "key": "format",
            "name": "Release Group",
            "specifications": [{"kind": "release-title", "parameters": {"pattern": ".*"}}],
        },
    )
    assert created.status_code in {200, 201}, created.text
    # A format upstream cannot state (ADR-0074): the compat collection leaves
    # it out, so the notification does not name an id a client cannot read.
    native_only = client.post(
        "/api/v1/custom-formats",
        headers=HEADERS,
        json={
            "key": "subs",
            "name": "English Subs",
            "specifications": [
                {
                    "kind": "subtitle-language",
                    "parameters": {"language": "english", "others_only": "false"},
                }
            ],
        },
    )
    assert native_only.status_code in {200, 201}, native_only.text
    adapter, _events = _adapter(client)

    notification = adapter.notification(
        ImportCompleted(
            replace(record, matched_formats=("format", "subs"), format_score=10),
            True,
            "/downloads/Movie.2026.1080p-GROUP.mkv",
        )
    )

    movie = _read(client, "/radarr/api/v3/movie")[0]
    formats = _read(client, "/radarr/api/v3/customformat")
    assert notification is not None
    payload = notification.payload
    assert isinstance(payload, ImportNotificationPayload)
    assert payload.subject.id == movie["id"]
    assert payload.subject.identifiers == {"tmdb": "78", "imdb": "tt0083658"}
    assert payload.file.id == movie["movieFile"]["id"]
    assert payload.file.path == movie["movieFile"]["path"]
    assert payload.file.files == (payload.file.path,)
    assert payload.file.source_path == "/downloads/Movie.2026.1080p-GROUP.mkv"
    assert payload.application_url == ""
    assert payload.download.client == "Client"
    # Upstream reports the indexer's name, never this host's key for it.
    assert payload.release.indexer == "Controlled indexer"
    assert payload.download.client_type == "Torrent"
    assert payload.is_upgrade is True
    assert [(item.id, item.name) for item in payload.custom_formats] == [
        (formats[0]["id"], "Release Group")
    ]
    assert [row["name"] for row in formats] == ["Release Group"]
    assert payload.custom_format_score == 10


def test_a_format_deleted_since_the_grab_is_left_out_of_the_notification(
    client: TestClient,  # noqa: F811
) -> None:
    """Recyclarr may delete a format between a grab and its import;
    the notification still goes out, naming the formats that remain."""

    record = _imported(client, "movie", "tmdb", "78")
    for key, name in (("kept", "Kept"), ("gone", "Gone")):
        created = client.post(
            "/api/v1/custom-formats",
            headers=HEADERS,
            json={
                "key": key,
                "name": name,
                "specifications": [{"kind": "release-title", "parameters": {"pattern": ".*"}}],
            },
        )
        assert created.status_code in {200, 201}, created.text
    gone = next(
        row for row in _read(client, "/radarr/api/v3/customformat") if row["name"] == "Gone"
    )
    deleted = client.delete(f"/radarr/api/v3/customformat/{gone['id']}", headers=HEADERS)
    assert deleted.status_code == 200, deleted.text
    adapter, _events = _adapter(client)

    notification = adapter.notification(
        ImportCompleted(
            replace(record, matched_formats=("gone", "kept"), format_score=10),
            True,
            "/downloads/Movie.2026.1080p-GROUP.mkv",
        )
    )

    assert notification is not None
    payload = notification.payload
    assert isinstance(payload, ImportNotificationPayload)
    assert [item.name for item in payload.custom_formats] == ["Kept"]
    assert payload.custom_format_score == 10


def test_an_import_event_reads_only_the_imported_title(
    client: TestClient,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Building every title's resource to describe one made each
    # import cost time in step with the library's size.
    movie = _imported(client, "movie", "tmdb", "78")
    series = _imported(client, "series", "tvdb", "81189")
    every_movie = calls_of(monkeypatch, library_reads._movies)
    every_series = calls_of(monkeypatch, library_reads._series)
    adapter, events = _adapter(client)
    received: list[Mapping[str, Any]] = []
    unsubscribe = [adapter.subscribe(surface, received.append) for surface in ("radarr", "sonarr")]

    for record in (movie, series):
        events.publish(ImportCompleted(record))
        assert adapter.notification(ImportCompleted(record, False, "/downloads/source.mkv"))
    for stop in unsubscribe:
        stop()

    assert every_movie == []
    assert every_series == []
    assert [message["name"] for message in received] == ["movie", "episode"]
