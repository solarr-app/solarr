"""The compat queue answers what Sonarr's and Radarr's queue would.

Upstream's ``GET queue`` lists tracked downloads still in a client, on the
surface that owns their title, with the client's own status, size left and
time left, one row per episode on Sonarr. Seerr's download tracker reads
exactly that (``server/lib/downloadtracker.ts``) to show progress; the last
test reads the queue the way it does.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from threading import enumerate as enumerate_threads
from time import monotonic, sleep
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

import solarr.compat.queue as compat_queue
from solarr.api.app import create_app
from solarr.plugins.channel import ScriptedPluginChannel
from solarr.plugins.registry import ActivationError
from solarr.queue import ImportFailure
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus, DownloadTelemetry

from .conftest import pipeline_plugins

HEADERS = {"X-Api-Key": "api-secret"}
PROFILE: dict[str, Any] = {"key": "hd", "name": "HD", "groups": [["bluray-1080p", "webdl-1080p"]]}

Status = Callable[..., DownloadStatus]


def _start(tmp_path: Path, catalog: str = "") -> Iterator[TestClient]:
    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    app = create_app(
        tmp_path / "library.db", "api-secret", library_root=library, plugins=pipeline_plugins()
    )
    with TestClient(app) as started:
        for path, body in (
            ("/api/v1/quality-profiles", PROFILE),
            ("/api/v1/root-folders", {"path": str(library)}),
            (
                "/api/v1/metadata-providers",
                {
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": dict[str, str](),
                },
            ),
            (
                "/api/v1/indexers",
                {
                    "key": "indexer",
                    "name": "Controlled indexer",
                    "plugin_id": "example.pipeline.indexer",
                    "configuration": {
                        "endpoint": "http://controlled.invalid",
                        "protocol": "torrent",
                    }
                    | ({"catalog": catalog} if catalog else dict[str, str]()),
                },
            ),
            (
                "/api/v1/download-clients",
                {
                    "key": "client",
                    "name": "Client",
                    "plugin_id": "example.pipeline.client",
                    "configuration": {"directory": str(tmp_path / "downloads")},
                },
            ),
        ):
            response = started.post(path, headers=HEADERS, json=body)
            assert response.status_code in {200, 201}, response.text
        yield started


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _start(tmp_path)


@pytest.fixture
def pack_client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _start(tmp_path, "packsizes:2000")


def _add(client: TestClient, kind: str, namespace: str, identifier: str) -> tuple[str, list[str]]:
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
    target = added.json()["target"]
    detail = client.get(f"/api/v1/library/{target}", headers=HEADERS).json()
    return target, [row["key"] for row in detail["items"]]


def _grab(client: TestClient, target: str, items: list[str]) -> dict[str, Any]:
    started = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": items}
    )
    assert started.status_code == 201, started.text
    assert started.json()["state"] == "grabbed", started.json()
    return started.json()


def _runtime(client: TestClient) -> Any:
    return cast(Any, client.app).state.runtime


def _handle(client: TestClient, grabbed: dict[str, Any]) -> str:
    return _runtime(client).acquisitions.get(grabbed["id"]).handle


def _client_reports(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    state: DownloadState,
    telemetry: DownloadTelemetry | None = None,
    message: str = "",
    *,
    stalled: bool = False,
) -> None:
    def status(
        _key: str, handle: DownloadHandle, *, details: bool = False, timeout: float
    ) -> DownloadStatus:
        del details, timeout
        return DownloadStatus(handle, state, message, telemetry=telemetry, stalled=stalled)

    for method in ("status", "inspect"):
        cast(ScriptedPluginChannel, _runtime(client).download_clients.channel).scripts[
            ("*", method)
        ] = lambda call: status(
            call.generation.instance,
            cast(DownloadHandle, call.arguments[0]),
            details=call.method == "inspect",
            timeout=call.timeout,
        )


def _queue(client: TestClient, surface: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"/{surface}/api/v3/queue", headers=HEADERS, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _surface_id(client: TestClient, resource: str) -> int:
    surface = "radarr" if resource == "movie" else "sonarr"
    rows = client.get(f"/{surface}/api/v3/{resource}", headers=HEADERS).json()
    assert len(rows) == 1
    return rows[0]["id"]


def _episode_ids(client: TestClient, series_id: int) -> dict[int, int]:
    rows = client.get(
        "/sonarr/api/v3/episode", headers=HEADERS, params={"seriesId": series_id}
    ).json()
    return {row["episodeNumber"]: row["id"] for row in rows}


# -- surfaces and lifecycle -----------------------------------------------------


def test_each_surface_lists_only_its_own_live_downloads(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    series, episodes = _add(client, "series", "tvdb", "81189")
    movie, editions = _add(client, "movie", "tmdb", "78")
    imported = _grab(client, series, [episodes[0]])
    # The fake client reports every transfer complete, so this imports it.
    assert _runtime(client).imports.import_completed(imported["id"]).state.value == "imported"
    live_episode = _grab(client, series, [episodes[1]])
    live_movie = _grab(client, movie, editions)
    _client_reports(client, monkeypatch, DownloadState.DOWNLOADING)
    series_id = _surface_id(client, "series")
    movie_id = _surface_id(client, "movie")

    sonarr = _queue(client, "sonarr")["records"]
    radarr = _queue(client, "radarr")["records"]

    # The imported download is history, and neither surface shows the other's.
    assert [row["id"] for row in sonarr] == [int(live_episode["id"])]
    assert sonarr[0]["seriesId"] == series_id
    assert sonarr[0]["episodeId"] == _episode_ids(client, series_id)[2]
    assert sonarr[0]["seasonNumber"] == 1
    assert "movieId" not in sonarr[0]
    assert [row["id"] for row in radarr] == [int(live_movie["id"])]
    assert radarr[0]["movieId"] == movie_id
    assert "seriesId" not in radarr[0] and "episodeId" not in radarr[0]


def test_a_failed_download_leaves_the_queue(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    movie, editions = _add(client, "movie", "tmdb", "78")
    grabbed = _grab(client, movie, editions)
    _client_reports(client, monkeypatch, DownloadState.FAILED, message="tracker gone")

    pending = _queue(client, "radarr")["records"]
    # Upstream's `TrackedDownload.Fail`: failedPending with error until settled.
    assert [
        (row["status"], row["trackedDownloadState"], row["trackedDownloadStatus"])
        for row in pending
    ] == [("failed", "failedPending", "error")]
    assert pending[0]["errorMessage"] == "tracker gone"

    assert _runtime(client).imports.import_completed(grabbed["id"]).state.value == "failed"
    assert _queue(client, "radarr")["records"] == []


# -- client fields ---------------------------------------------------------------


def test_size_left_and_time_left_come_from_the_client(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    movie, editions = _add(client, "movie", "tmdb", "78")
    grabbed = _grab(client, movie, editions)
    _client_reports(
        client,
        monkeypatch,
        DownloadState.DOWNLOADING,
        DownloadTelemetry(
            name="Blade.Runner.Client.Name",
            total_bytes=1000,
            remaining_bytes=250,
            eta_seconds=93_725,
        ),
    )
    before = datetime.now(UTC)

    (row,) = _queue(client, "radarr")["records"]
    after = datetime.now(UTC)

    assert row["size"] == 1000
    assert row["sizeleft"] == 250
    assert row["timeleft"] == "1.02:02:05"
    eta = datetime.fromisoformat(row["estimatedCompletionTime"])
    left = timedelta(seconds=93_725)
    # The answer is in whole seconds.
    assert before + left - timedelta(seconds=1) <= eta <= after + left + timedelta(seconds=1)
    assert (row["status"], row["trackedDownloadState"], row["trackedDownloadStatus"]) == (
        "downloading",
        "downloading",
        "ok",
    )
    assert row["title"] == "Blade.Runner.Client.Name"
    assert row["downloadId"] == _handle(client, grabbed)
    assert row["downloadClient"] == "Client"
    assert row["indexer"] == "Controlled indexer"
    assert row["protocol"] == "torrent"
    assert row["added"]
    assert "errorMessage" not in row


def test_progress_alone_derives_size_left_and_no_eta_omits_the_times(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    movie, editions = _add(client, "movie", "tmdb", "78")
    grabbed = _grab(client, movie, editions)
    _client_reports(client, monkeypatch, DownloadState.QUEUED, DownloadTelemetry(progress=0.4))

    (row,) = _queue(client, "radarr")["records"]

    size = grabbed["release"]["size"]
    assert row["size"] == size
    assert row["sizeleft"] == round(size * 0.6)
    assert "timeleft" not in row and "estimatedCompletionTime" not in row
    assert (row["status"], row["trackedDownloadState"]) == ("queued", "downloading")


def test_a_completed_download_awaits_import(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, movie, editions)
    _client_reports(client, monkeypatch, DownloadState.COMPLETED)

    (row,) = _queue(client, "radarr")["records"]

    assert (row["status"], row["trackedDownloadState"], row["trackedDownloadStatus"]) == (
        "completed",
        "importPending",
        "ok",
    )
    assert row["sizeleft"] == 0 and row["timeleft"] == "00:00:00"


def test_a_partly_placed_import_is_upstreams_import_blocked_warning(
    tmp_path: Path, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``CompletedDownloadService.Import`` blocks an import that left files behind."""

    movie, editions = _add(client, "movie", "tmdb", "78")
    grabbed = _grab(client, movie, editions)
    store = AcquisitionStore(create_library_engine(tmp_path / "library.db"))
    record, _layout = store.get(grabbed["id"])
    store.update(
        replace(
            record,
            message="import incomplete, retrying: b.mkv: denied; a.mkv: full",
            import_failures=(ImportFailure("b.mkv", "denied"), ImportFailure("a.mkv", "full")),
        )
    )
    _client_reports(client, monkeypatch, DownloadState.COMPLETED)

    (row,) = _queue(client, "radarr")["records"]

    assert (row["status"], row["trackedDownloadState"], row["trackedDownloadStatus"]) == (
        "completed",
        "importBlocked",
        "warning",
    )
    assert row["statusMessages"] == [
        {
            "title": "One or more movies expected in this release were not imported or missing",
            "messages": [],
        },
        {"title": "a.mkv", "messages": ["full"]},
        {"title": "b.mkv", "messages": ["denied"]},
    ]
    assert "errorMessage" not in row


@pytest.mark.parametrize(
    ("observed", "expected"),
    [
        (DownloadState.QUEUED, ("queued", "downloading", "ok")),
        (DownloadState.DOWNLOADING, ("downloading", "downloading", "ok")),
        (DownloadState.COMPLETED, ("completed", "importPending", "ok")),
        (DownloadState.FAILED, ("failed", "failedPending", "error")),
        (
            "download client did not answer in time",
            ("downloadClientUnavailable", "downloading", "warning"),
        ),
    ],
)
def test_status_vocabulary_is_upstreams(
    observed: DownloadState | str, expected: tuple[str, str, str]
) -> None:
    value = (
        DownloadStatus(DownloadHandle("h"), observed, "client says")
        if isinstance(observed, DownloadState)
        else observed
    )
    status, state, tracked, _messages, _error = compat_queue._states(value)
    assert (status, state, tracked) == expected


def test_a_stalled_download_is_upstreams_warning_row(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-0064: the client item warns; the tracked download stays ok."""

    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, movie, editions)
    stalled = "The download is stalled with no connections"
    _client_reports(client, monkeypatch, DownloadState.DOWNLOADING, message=stalled, stalled=True)

    (row,) = _queue(client, "radarr")["records"]

    assert (row["status"], row["trackedDownloadStatus"], row["trackedDownloadState"]) == (
        "warning",
        "ok",
        "downloading",
    )
    assert row["errorMessage"] == stalled
    assert row["statusMessages"] == []


def test_a_stalled_queued_download_stays_queued_with_its_message() -> None:
    value = DownloadStatus(
        DownloadHandle("h"),
        DownloadState.QUEUED,
        "qBittorrent is downloading metadata",
        stalled=True,
    )

    status, state, tracked, messages, error = compat_queue._states(value)  # pyright: ignore[reportPrivateUsage]

    assert (status, state, tracked, messages, error) == (
        "queued",
        "downloading",
        "ok",
        (),
        "qBittorrent is downloading metadata",
    )
    # An ordinary queued transfer's client wording stays out of the row.
    plain = DownloadStatus(DownloadHandle("h"), DownloadState.QUEUED, "client state: queuedDL")
    assert compat_queue._states(plain)[4] == ""  # pyright: ignore[reportPrivateUsage]


def test_an_unanswering_client_keeps_its_rows_as_a_warning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    movie, editions = _add(client, "movie", "tmdb", "78")
    grabbed = _grab(client, movie, editions)

    def refuse(*_args: object, **_kwargs: object) -> DownloadStatus:
        raise ActivationError("download client 'Client' status failed: refused")

    for method in ("status", "inspect"):
        cast(ScriptedPluginChannel, _runtime(client).download_clients.channel).scripts[
            ("*", method)
        ] = lambda call: refuse()

    (row,) = _queue(client, "radarr")["records"]

    assert row["id"] == int(grabbed["id"])
    assert (row["status"], row["trackedDownloadStatus"]) == ("downloadClientUnavailable", "warning")
    assert row["statusMessages"][0]["messages"] == [
        "download client 'Client' status failed: ActivationError: download client 'Client' status failed: refused"
    ]
    assert row["sizeleft"] == row["size"] == grabbed["release"]["size"]


def test_a_client_that_does_not_answer_in_time_is_shown_unavailable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, movie, editions)

    def late(*_args: object, **_kwargs: object) -> DownloadStatus:
        raise TimeoutError

    for method in ("status", "inspect"):
        cast(ScriptedPluginChannel, _runtime(client).download_clients.channel).scripts[
            ("*", method)
        ] = lambda call: late()

    (row,) = _queue(client, "radarr")["records"]

    assert row["status"] == "downloadClientUnavailable"
    assert row["errorMessage"] == "download client did not answer in time"


# -- Sonarr's one row per episode ------------------------------------------------


def test_a_season_pack_is_one_row_per_episode_and_removes_as_one(
    pack_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = pack_client
    series, episodes = _add(client, "series", "tvdb", "81189")
    grabbed = _grab(client, series, episodes)
    assert len(_runtime(client).acquisitions.get(grabbed["id"]).item_keys) == 2
    _client_reports(client, monkeypatch, DownloadState.DOWNLOADING)
    series_id = _surface_id(client, "series")
    numbers = _episode_ids(client, series_id)

    page = _queue(client, "sonarr", includeEpisode="true", includeSeries="true")
    rows = page["records"]

    assert page["totalRecords"] == 2
    assert sorted(row["episodeId"] for row in rows) == sorted(numbers.values())
    assert len({row["id"] for row in rows}) == 2
    assert all(row["downloadId"] == _handle(client, grabbed) for row in rows)
    assert all(row["seriesId"] == series_id and row["series"]["id"] == series_id for row in rows)
    assert sorted(row["episode"]["episodeNumber"] for row in rows) == [1, 2]
    assert all(row["episode"]["seasonNumber"] == 1 for row in rows)
    # The ids are stable across reads.
    assert [row["id"] for row in _queue(client, "sonarr", includeEpisode="true")["records"]] == [
        row["id"] for row in rows
    ]

    removed = client.delete(
        f"/sonarr/api/v3/queue/{rows[1]['id']}",
        headers=HEADERS,
        params={"removeFromClient": "false"},
    )
    assert removed.status_code == 200, removed.text
    assert _queue(client, "sonarr")["records"] == []


def test_bulk_removal_of_a_packs_episode_rows_removes_the_download_once(
    pack_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = pack_client
    series, episodes = _add(client, "series", "tvdb", "81189")
    grabbed = _grab(client, series, episodes)
    _client_reports(client, monkeypatch, DownloadState.DOWNLOADING)
    ids = [row["id"] for row in _queue(client, "sonarr")["records"]]

    response = client.request(
        "DELETE",
        "/sonarr/api/v3/queue/bulk",
        headers=HEADERS,
        params={"removeFromClient": "false"},
        json={"ids": ids},
    )

    assert response.status_code == 200, response.text
    assert _queue(client, "sonarr")["records"] == []
    with pytest.raises(LookupError):
        _runtime(client).acquisitions.get(grabbed["id"])


def test_embedding_is_opt_in(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    series, episodes = _add(client, "series", "tvdb", "81189")
    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, series, [episodes[0]])
    _grab(client, movie, editions)
    _client_reports(client, monkeypatch, DownloadState.DOWNLOADING)

    (bare_episode,) = _queue(client, "sonarr")["records"]
    (bare_movie,) = _queue(client, "radarr")["records"]
    (movie_row,) = _queue(client, "radarr", includeMovie="true")["records"]

    assert "series" not in bare_episode and "episode" not in bare_episode
    assert "movie" not in bare_movie
    assert movie_row["movie"]["id"] == movie_row["movieId"]
    assert movie_row["movie"]["tmdbId"] == 78


# -- envelope --------------------------------------------------------------------


def test_the_envelope_and_paging_follow_upstream(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    series, episodes = _add(client, "series", "tvdb", "81189")
    first = _grab(client, series, [episodes[0]])
    second = _grab(client, series, [episodes[1]])
    etas = {_handle(client, first): 600, _handle(client, second): 60}

    def status(
        _key: str, handle: DownloadHandle, *, details: bool = False, timeout: float
    ) -> DownloadStatus:
        del details, timeout
        return DownloadStatus(
            handle,
            DownloadState.DOWNLOADING,
            telemetry=DownloadTelemetry(eta_seconds=etas[handle.id]),
        )

    for method in ("status", "inspect"):
        cast(ScriptedPluginChannel, _runtime(client).download_clients.channel).scripts[
            ("*", method)
        ] = lambda call: status(
            call.generation.instance,
            cast(DownloadHandle, call.arguments[0]),
            details=call.method == "inspect",
            timeout=call.timeout,
        )

    default = _queue(client, "sonarr")
    # PagingResource: page 1, pageSize 10, a missing direction is descending,
    # and an unknown sort key is the controller's "timeleft".
    assert {key: default[key] for key in ("page", "pageSize", "sortKey", "sortDirection")} == {
        "page": 1,
        "pageSize": 10,
        "sortKey": "timeleft",
        "sortDirection": "descending",
    }
    assert default["totalRecords"] == 2
    assert [row["id"] for row in default["records"]] == [int(first["id"]), int(second["id"])]
    ascending = _queue(client, "sonarr", sortKey="nonsense", sortDirection="ascending")
    assert ascending["sortKey"] == "timeleft"
    assert [row["id"] for row in ascending["records"]] == [int(second["id"]), int(first["id"])]
    second_page = _queue(client, "sonarr", pageSize=1, page=2, sortDirection="ascending")
    assert [row["id"] for row in second_page["records"]] == [int(first["id"])]
    # Past the end, upstream answers its last page (by integer division).
    clamped = _queue(client, "sonarr", pageSize=1, page=9, sortDirection="ascending")
    assert clamped["page"] == 2 and len(clamped["records"]) == 1
    series_id = _surface_id(client, "series")
    assert _queue(client, "sonarr", seriesIds=series_id + 1)["records"] == []
    assert _queue(client, "sonarr", status="downloading")["totalRecords"] == 2
    assert _queue(client, "sonarr", status="completed")["totalRecords"] == 0
    assert _queue(client, "sonarr", protocol="usenet")["totalRecords"] == 0
    bad = client.get("/sonarr/api/v3/queue", headers=HEADERS, params={"includeEpisode": "maybe"})
    assert bad.status_code == 400


# -- the consumer ----------------------------------------------------------------


def test_seerrs_download_tracker_sees_progress(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What `downloadtracker.ts` builds from both queues, field for field."""

    series, episodes = _add(client, "series", "tvdb", "81189")
    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, series, [episodes[1]])
    _grab(client, movie, editions)
    _client_reports(
        client,
        monkeypatch,
        DownloadState.DOWNLOADING,
        DownloadTelemetry(total_bytes=4000, remaining_bytes=1000, eta_seconds=120),
    )
    tvdb_series = _surface_id(client, "series")
    tmdb_movie = _surface_id(client, "movie")

    tracked: dict[str, list[dict[str, Any]]] = {}
    for surface, external in (("sonarr", "seriesId"), ("radarr", "movieId")):
        # Seerr posts RefreshMonitoredDownloads, then reads one page.
        refreshed = client.post(
            f"/{surface}/api/v3/command",
            headers=HEADERS,
            json={"name": "RefreshMonitoredDownloads"},
        )
        assert refreshed.status_code in {200, 201}
        records = _queue(client, surface, includeEpisode="true")["records"]
        tracked[surface] = [
            {
                "externalId": item[external],
                "estimatedCompletionTime": item["estimatedCompletionTime"],
                "size": item["size"],
                "sizeLeft": item["sizeleft"],
                "status": item["status"],
                "timeLeft": item["timeleft"],
                "title": item["title"],
                "downloadId": item["downloadId"],
                "episode": item.get("episode"),
            }
            for item in records
        ]

    (show,) = tracked["sonarr"]
    (film,) = tracked["radarr"]
    assert show["externalId"] == tvdb_series and film["externalId"] == tmdb_movie
    assert show["episode"]["seasonNumber"] == 1 and show["episode"]["episodeNumber"] == 2
    for item in (show, film):
        assert (item["size"], item["sizeLeft"], item["timeLeft"]) == (4000, 1000, "00:02:00")
        assert item["status"] == "downloading"
        assert datetime.fromisoformat(item["estimatedCompletionTime"])


# -- review follow-ups -----------------------------------------------------------


def test_the_queue_is_served_from_cached_client_answers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Upstream reads its tracked-download cache; Seerr's minute poll must not hit the client."""

    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, movie, editions)
    calls: list[str] = []
    remaining = {"bytes": 900}

    def status(
        _key: str, handle: DownloadHandle, *, details: bool = False, timeout: float
    ) -> DownloadStatus:
        del details, timeout
        calls.append(handle.id)
        return DownloadStatus(
            handle,
            DownloadState.DOWNLOADING,
            telemetry=DownloadTelemetry(total_bytes=1000, remaining_bytes=remaining["bytes"]),
        )

    for method in ("status", "inspect"):
        cast(ScriptedPluginChannel, _runtime(client).download_clients.channel).scripts[
            ("*", method)
        ] = lambda call: status(
            call.generation.instance,
            cast(DownloadHandle, call.arguments[0]),
            details=call.method == "inspect",
            timeout=call.timeout,
        )

    assert _queue(client, "radarr")["records"][0]["sizeleft"] == 900
    remaining["bytes"] = 400
    assert _queue(client, "radarr")["records"][0]["sizeleft"] == 900
    assert len(calls) == 1


def test_polling_another_surface_does_not_evict_cached_queue_answers(client: TestClient) -> None:
    """Alternating Radarr/Sonarr queue polls must keep each surface's cache warm."""

    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, movie, editions)
    calls: list[str] = []
    remaining = {"bytes": 900}

    def status(
        _key: str, handle: DownloadHandle, *, details: bool = False, timeout: float
    ) -> DownloadStatus:
        del details, timeout
        calls.append(handle.id)
        return DownloadStatus(
            handle,
            DownloadState.DOWNLOADING,
            telemetry=DownloadTelemetry(total_bytes=1000, remaining_bytes=remaining["bytes"]),
        )

    for method in ("status", "inspect"):
        cast(ScriptedPluginChannel, _runtime(client).download_clients.channel).scripts[
            ("*", method)
        ] = lambda call: status(
            call.generation.instance,
            cast(DownloadHandle, call.arguments[0]),
            details=call.method == "inspect",
            timeout=call.timeout,
        )

    assert _queue(client, "radarr")["records"][0]["sizeleft"] == 900
    assert _queue(client, "sonarr")["records"] == []
    remaining["bytes"] = 400
    assert _queue(client, "radarr")["records"][0]["sizeleft"] == 900
    assert len(calls) == 1


# -- status cache timing -----------------------------------------------------------


class _Reads:
    """A download client whose answer is the remaining byte count it is set to."""

    def __init__(self, stall: float = 0.0) -> None:
        self.remaining = 900
        self.calls = 0
        self._stall = stall
        self.released = Event()

    def download_status_with_timeout(
        self, _key: str, handle: DownloadHandle, *, timeout: float
    ) -> DownloadStatus:
        del timeout
        self.calls += 1
        self.released.wait(self._stall)
        return DownloadStatus(
            handle,
            DownloadState.DOWNLOADING,
            telemetry=DownloadTelemetry(total_bytes=1000, remaining_bytes=self.remaining),
        )


def _observe(cache: compat_queue.StatusCache, reads: _Reads) -> DownloadStatus | str:
    from solarr.media import LibraryTarget
    from solarr.queue import AcquisitionRecord, AcquisitionState

    record = AcquisitionRecord(
        "1",
        LibraryTarget("movie", "film"),
        ("default",),
        AcquisitionState.GRABBED,
        "q",
        "",
        download_client="client",
        handle="handle",
    )
    writes = cast(compat_queue.CompatQueue, SimpleNamespace(download_clients=reads))
    return cache.observe(writes, [record])["1"]


def _remaining(observed: DownloadStatus | str) -> int | None:
    assert isinstance(observed, DownloadStatus)
    assert observed.telemetry is not None
    return observed.telemetry.remaining_bytes


def test_a_fresh_answer_is_served_and_a_stale_one_refreshed_in_the_background() -> None:
    now = [0.0]
    cache = compat_queue.StatusCache(
        clock=lambda: now[0], timing=compat_queue.QueueTiming(fresh_for=10.0, stale_for=100.0)
    )
    reads = _Reads()
    assert _remaining(_observe(cache, reads)) == 900

    # Younger than fresh_for: served as is.
    reads.remaining = 400
    now[0] = 9.0
    assert _remaining(_observe(cache, reads)) == 900
    assert reads.calls == 1

    # Past fresh_for: still served, while one background read refreshes it.
    now[0] = 11.0
    assert _remaining(_observe(cache, reads)) == 900
    deadline = monotonic() + 30
    while reads.calls < 2 and monotonic() < deadline:
        sleep(0.01)
    assert reads.calls == 2
    deadline = monotonic() + 30
    while _remaining(_observe(cache, reads)) != 400 and monotonic() < deadline:
        sleep(0.01)
    assert _remaining(_observe(cache, reads)) == 400
    assert reads.calls == 2

    # Past stale_for since that refresh: nothing cached is served, the client
    # is read inline.
    reads.remaining = 100
    now[0] = 11.0 + 100.0
    assert _remaining(_observe(cache, reads)) == 100
    assert reads.calls == 3


def test_closing_the_cache_ends_its_background_thread_and_allows_another_start() -> None:
    """The refresh thread outlived the closed host."""

    # Threads other tests left behind may end at any moment, so only new ones count.
    already = set(enumerate_threads())

    def refreshing() -> list[str]:
        return [
            t.name
            for t in enumerate_threads()
            if t not in already and "compat-queue-refresh" in t.name
        ]

    now = [0.0]
    cache = compat_queue.StatusCache(
        clock=lambda: now[0], timing=compat_queue.QueueTiming(fresh_for=1.0, stale_for=100.0)
    )
    reads = _Reads()
    for starts in (1, 2):
        _observe(cache, reads)
        now[0] += 2.0
        _observe(cache, reads)
        assert refreshing(), starts

        cache.close()

        # A request outliving the host starts nothing again.
        _observe(cache, reads)
        assert not refreshing()
        cache.open()
        now[0] += 200.0


def test_closing_the_host_closes_its_queue_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed: list[compat_queue.StatusCache] = []
    real = compat_queue.StatusCache.close

    def close(self: compat_queue.StatusCache) -> None:
        closed.append(self)
        real(self)

    monkeypatch.setattr(compat_queue.StatusCache, "close", close)
    with TestClient(create_app(tmp_path / "closing.db", "api-secret")):
        assert closed == []
    assert len(closed) == 2


def test_a_slow_client_cannot_hold_a_page_past_its_deadline() -> None:
    cache = compat_queue.StatusCache(timing=compat_queue.QueueTiming(deadline=0.2))

    reads = _Reads(stall=2.0)
    started = monotonic()
    observed = _observe(cache, reads)
    elapsed = monotonic() - started
    reads.released.set()

    assert elapsed < 1.5
    assert observed == "download client did not answer in time"


def test_the_host_queue_timing_keeps_seerr_s_minute_poll_cached_and_bounded() -> None:
    """Seerr polls every minute: a 30 s fresh window answers alternate polls
    from the cache, 5 min of staleness covers a slow client, and no page waits
    more than 6 s for its inline reads."""

    assert compat_queue.QueueTiming() == compat_queue.QueueTiming(
        fresh_for=30.0, stale_for=300.0, deadline=6.0
    )


def test_quality_and_language_filters_follow_upstream(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    movie, editions = _add(client, "movie", "tmdb", "78")
    _grab(client, movie, editions)
    _client_reports(client, monkeypatch, DownloadState.DOWNLOADING)
    (row,) = _queue(client, "radarr")["records"]
    quality_id = row["quality"]["quality"]["id"]

    assert _queue(client, "radarr", quality=quality_id)["totalRecords"] == 1
    assert _queue(client, "radarr", quality=[quality_id + 1000, quality_id])["totalRecords"] == 1
    assert _queue(client, "radarr", quality=quality_id + 1000)["totalRecords"] == 0
    # No row states a language, so upstream's `Languages.Any(...)` matches none.
    assert _queue(client, "radarr", languages=1)["totalRecords"] == 0
    bad = client.get("/radarr/api/v3/queue", headers=HEADERS, params={"quality": "hd"})
    assert bad.status_code == 400
    # Upstream writes no null: an unknown output path is absent.
    assert "outputPath" not in row


def test_derived_ids_are_disjoint_and_an_acquisitions_own_id_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.media import LibraryTarget
    from solarr.queue import AcquisitionRecord, AcquisitionState

    def record(identifier: str, keys: tuple[str, ...]) -> AcquisitionRecord:
        return AcquisitionRecord(
            identifier, LibraryTarget("tv", "show"), keys, AcquisitionState.GRABBED, "q", ""
        )

    pack = record("5", ("s01e01", "s01e02"))
    single = record("7", ("s01e03",))

    class Live:
        def live(self) -> tuple[AcquisitionRecord, ...]:
            return (pack, single)

    acquisitions = cast(Any, Live())
    derived = [compat_queue._episode_queue_id("5", key) for key in pack.item_keys]
    # Disjoint from autoincrement ids, for any acquisition and episode.
    assert all(
        1 << 30 <= compat_queue._episode_queue_id(str(n), f"s01e{n:02d}") < 1 << 31
        for n in range(256)
    )
    assert compat_queue.acquisition_ids(acquisitions, [*derived, 7]) == ["5", "7"]

    # A derived id equal to a live acquisition's own id resolves to that acquisition.
    def colliding(_acquisition: str, _key: str) -> int:
        return 7

    monkeypatch.setattr(compat_queue, "_episode_queue_id", colliding)
    assert compat_queue.acquisition_ids(acquisitions, [7]) == ["7"]
