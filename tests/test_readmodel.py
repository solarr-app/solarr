"""The Phase 3.2 joined operational reads, over the native API surface.

These exercise what the web client actually depends on: one library list that
holds both media types, one detail read that needs no follow-up, a bounded
calendar window, paged queue and history, and an operational home. The read
model is driven through the routes rather than in isolation, because a page
answer that never reaches HTTP is not the contract the client generates from.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast, get_args, override

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from solarr.acquisition.upgrades import ItemFileService, UpgradeService
from solarr.api.acquisitions.models import RejectedReleaseResponse
from solarr.api.app import create_app
from solarr.api.library.payloads import library_entry_payload
from solarr.files.records import ItemFile, ItemFilePart
from solarr.library.artwork import LocalPosterIndex
from solarr.library.readmodel import (
    LIBRARY_FIELDS,
    MAX_PAGE_SIZE,
    LibraryReadModel,
    UnknownSortError,
    calendar_state,
    paged,
)
from solarr.library.service import LibraryDetailService
from solarr.media import LibraryTarget, MediaItem
from solarr.media.movie import MovieEdition, MovieModule, MovieRecord
from solarr.media.presentation import unreleased
from solarr.media.tv import EpisodeRecord, TvModule, TvRecord
from solarr.policy.formats import CustomFormat, ReleaseTitleSpecification
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import QualityGroup, QualityProfile, QualityRegistry
from solarr.queue import AcquisitionRecord, AcquisitionState, RejectedRelease, RejectionCategory
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import LibraryStore, create_library_engine
from solarr.storage.details import ItemMonitoringStore, TargetDetails, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.library_summaries import LibrarySummaryStore
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.tags import TagStore
from solarr_parser import Revision
from solarr_plugin_api import (
    MetadataAlternateTitle,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataRating,
    MetadataResult,
    Release,
)

from .held_reads import warm_held_reads

HEADERS = {"X-Api-Key": "api-secret"}

MOVIE: dict[str, Any] = {
    "key": "blade-runner",
    "title": "Blade Runner",
    "year": 1982,
    "editions": [
        {"key": "default", "aliases": [], "is_default": True},
        {"key": "final-cut", "aliases": ["Final Cut"], "is_default": False},
    ],
}

SERIES: dict[str, Any] = {
    "key": "babylon-5",
    "title": "Babylon 5",
    "episodes": [
        {"key": "s01e02", "season": 1, "number": 2, "air_date": "1994-01-31"},
        {"key": "s01e01", "season": 1, "number": 1, "air_date": "1994-01-26"},
    ],
}


def _seed(client: TestClient) -> None:
    assert client.post("/api/v1/movies", headers=HEADERS, json=MOVIE).status_code == 200
    assert client.post("/api/v1/series", headers=HEADERS, json=SERIES).status_code == 200


def test_the_combined_library_reads_both_media_types_in_one_paged_answer(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        unauthenticated = client.get("/api/v1/library")
        _seed(client)
        _record_metadata(app.state.runtime, LibraryTarget("movie", "blade-runner"))
        everything = client.get("/api/v1/library", headers=HEADERS)
        movies_only = client.get("/api/v1/library", headers=HEADERS, params={"kind": "movie"})
        searched = client.get("/api/v1/library", headers=HEADERS, params={"query": "babylon"})
        first_page = client.get("/api/v1/library", headers=HEADERS, params={"page_size": 1})
        past_the_end = client.get(
            "/api/v1/library", headers=HEADERS, params={"page_size": 1, "page": 99}
        )

    assert unauthenticated.status_code == 401
    body = everything.json()
    # Sorted by the module-supplied sort title, so both kinds interleave by name
    # rather than arriving in two blocks.
    assert [entry["title"] for entry in body["items"]] == ["Babylon 5", "Blade Runner"]
    assert [entry["kind"] for entry in body["items"]] == ["series", "movie"]
    assert (body["page"], body["pages"], body["total"]) == (1, 1, 2)
    assert [entry["item_count"] for entry in body["items"]] == [2, 2]
    assert all(entry["file_count"] == 0 for entry in body["items"])
    assert all(entry["missing_count"] == entry["item_count"] for entry in body["items"])
    assert all(entry["monitored"] for entry in body["items"])
    assert all("metadata" not in entry for entry in body["items"])
    assert [entry["title"] for entry in movies_only.json()["items"]] == ["Blade Runner"]
    assert [entry["title"] for entry in searched.json()["items"]] == ["Babylon 5"]
    assert (first_page.json()["pages"], first_page.json()["total"]) == (2, 2)
    assert [entry["title"] for entry in first_page.json()["items"]] == ["Babylon 5"]
    # A page number past the end answers with the last page rather than an error
    # about a page that existed a moment ago.
    assert past_the_end.json()["page"] == 2
    assert [entry["title"] for entry in past_the_end.json()["items"]] == ["Blade Runner"]


def test_library_filters_sorts_and_descends_on_host_stated_facets(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _seed(client)
        client.put(
            "/api/v1/series/babylon-5",
            headers=HEADERS,
            json={**SERIES, "details": {"monitored": False}},
        )
        monitored = client.get("/api/v1/library", headers=HEADERS, params={"monitored": True})
        unmonitored = client.get("/api/v1/library", headers=HEADERS, params={"monitored": False})
        descending = client.get("/api/v1/library", headers=HEADERS, params={"descending": True})
        by_missing = client.get(
            "/api/v1/library", headers=HEADERS, params={"sort": "missing", "descending": True}
        )
        by_added = client.get("/api/v1/library", headers=HEADERS, params={"sort": "added"})
        unmet = client.get("/api/v1/cutoff-unmet", headers=HEADERS)

    assert [entry["title"] for entry in monitored.json()["items"]] == ["Blade Runner"]
    assert [entry["title"] for entry in unmonitored.json()["items"]] == ["Babylon 5"]
    assert unmonitored.json()["items"][0]["monitored"] is False
    assert [entry["title"] for entry in descending.json()["items"]] == ["Blade Runner", "Babylon 5"]
    # An unmonitored series' episodes are not wanted, so it has nothing missing.
    assert [(entry["title"], entry["missing_count"]) for entry in by_missing.json()["items"]] == [
        ("Blade Runner", 2),
        ("Babylon 5", 0),
    ]
    assert len(by_added.json()["items"]) == 2
    # The upgrade loop reads no monitoring, so it still sweeps the unmonitored
    # series. The read surfaces narrow that deliberately: they state what the
    # host would act on for a person, not what the loop would touch.
    assert len(unmet.json()) == 4


def test_one_target_reads_as_a_joined_detail_page(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _seed(client)
        movie = client.get("/api/v1/library/movie/blade-runner", headers=HEADERS)
        series = client.get("/api/v1/library/tv/babylon-5", headers=HEADERS)
        unknown = client.get("/api/v1/library/movie/nothing", headers=HEADERS)
        unowned = client.get("/api/v1/library/music/nothing", headers=HEADERS)

    body = movie.json()
    assert body["kind"] == "movie"
    assert body["title"] == "Blade Runner"
    assert body["year"] == 1982
    assert body["monitored"] is True
    assert body["effective_profile"]
    assert body["assigned_profile"] is None
    assert (body["item_count"], body["file_count"], body["missing_count"]) == (2, 0, 2)
    # The default edition is named by the work; a named one by its first alias.
    assert [item["label"] for item in body["items"]] == ["Blade Runner", "Final Cut"]
    assert [item["file"] for item in body["items"]] == [None, None]
    assert [item["wanted_reason"] for item in body["items"]] == [
        "no file is present",
        "no file is present",
    ]
    assert [item["acquisition"] for item in body["items"]] == [None, None]
    episodes = series.json()
    # Episodes arrive in season/number order however they were written.
    assert [item["label"] for item in episodes["items"]] == ["S01E01", "S01E02"]
    assert [item["dated"] for item in episodes["items"]] == ["1994-01-26", "1994-01-31"]
    assert episodes["year"] is None
    assert episodes["items"][0]["monitored"] is True
    assert episodes["metadata"] is None
    assert unknown.status_code == 404
    assert unowned.status_code == 404


def test_a_target_is_sectioned_by_its_own_media_type_or_not_at_all(tmp_path: Path) -> None:
    """Grouping is a media-type facet, so core never states one (ADR-0036).

    The series divides into seasons and states season zero as specials; the
    movie divides into nothing, because its editions are alternative cuts of
    one work rather than a run split into parts. Neither answer is core's, and
    the read surface carries whichever it was handed.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    series: dict[str, Any] = {
        "key": "babylon-5",
        "title": "Babylon 5",
        "episodes": [
            {"key": "s02e01", "season": 2, "number": 1},
            {"key": "s00e01", "season": 0, "number": 1},
            {"key": "s01e01", "season": 1, "number": 1},
        ],
    }

    with TestClient(app) as client:
        assert client.post("/api/v1/movies", headers=HEADERS, json=MOVIE).status_code == 200
        assert client.post("/api/v1/series", headers=HEADERS, json=series).status_code == 200
        episodes = client.get("/api/v1/library/tv/babylon-5", headers=HEADERS).json()
        editions = client.get("/api/v1/library/movie/blade-runner", headers=HEADERS).json()

    # Sections read in the order the items inside them do: season zero first.
    assert [item["group"]["key"] for item in episodes["items"]] == [
        "specials",
        "season-1",
        "season-2",
    ]
    assert episodes["items"][0]["group"] == {
        "key": "specials",
        "kind": "specials",
        "number": None,
        "label": "Specials",
        "order": 0,
    }
    # The numbered half travels beside the words, so a client renders "Season 1"
    # in its reader's language rather than reading the host's English.
    assert episodes["items"][1]["group"] == {
        "key": "season-1",
        "kind": "season",
        "number": 1,
        "label": "Season 1",
        "order": 1,
    }
    assert [item["group"] for item in editions["items"]] == [None, None]


def test_the_calendar_answers_only_inside_a_stated_window(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _seed(client)
        window = {"start": "1994-01-01", "end": "1994-12-31"}
        full = client.get("/api/v1/calendar", headers=HEADERS, params=window)
        narrow = client.get(
            "/api/v1/calendar", headers=HEADERS, params={"start": "1994-01-27", "end": "1994-02-01"}
        )
        outside = client.get(
            "/api/v1/calendar", headers=HEADERS, params={"start": "2020-01-01", "end": "2020-12-31"}
        )
        movies_only = client.get(
            "/api/v1/calendar", headers=HEADERS, params={**window, "kind": "movie"}
        )
        unbounded = client.get("/api/v1/calendar", headers=HEADERS)
        backwards = client.get(
            "/api/v1/calendar", headers=HEADERS, params={"start": "1994-12-31", "end": "1994-01-01"}
        )

    entries = full.json()["entries"]
    assert (full.json()["start"], full.json()["end"]) == ("1994-01-01", "1994-12-31")
    assert [(entry["date"], entry["label"]) for entry in entries] == [
        ("1994-01-26", "S01E01"),
        ("1994-01-31", "S01E02"),
    ]
    assert all(entry["kind"] == "series" for entry in entries)
    assert all(entry["monitored"] and not entry["has_file"] for entry in entries)
    # Aired long before the host's today, with no file: missing.
    assert {entry["state"] for entry in entries} == {"missing"}
    assert [entry["label"] for entry in narrow.json()["entries"]] == ["S01E02"]
    assert outside.json()["entries"] == []
    # A movie with no provider release dates is dated by nothing, which is not
    # an error — it simply contributes no rows.
    assert movies_only.json()["entries"] == []
    assert unbounded.status_code == 422
    assert backwards.status_code == 422


@pytest.mark.parametrize(
    ("monitored", "has_file", "offset", "state"),
    [
        (True, False, 1, "upcoming"),
        # Dated today: a date has no time of day, so the sweep does not search it.
        (True, False, 0, "awaiting"),
        (True, False, -1, "missing"),
        (True, True, -1, "present"),
        (True, True, 1, "present"),
        # Never late, whatever its date or file.
        (False, False, -1, "not_monitored"),
        (False, True, 1, "not_monitored"),
    ],
)
def test_a_calendar_rows_state_is_decided_against_the_hosts_date(
    monitored: bool, has_file: bool, offset: int, state: str
) -> None:
    """The host's date, as the sweep's ``unreleased`` rule reads it."""

    today = date(2026, 11, 27)
    on = date.fromordinal(today.toordinal() + offset)

    assert calendar_state(monitored, has_file, on, today) == state
    if monitored and not has_file:
        # The sweep searches exactly the rows the calendar calls missing.
        assert (state == "missing") == (not unreleased(on, True, today))


def test_the_calendar_dates_a_movie_by_its_provider_release_dates(tmp_path: Path) -> None:
    """Each stored release date inside the window is one labelled entry.

    The dates come from one read of every stored document; a date outside the
    window, or a title with no document, adds nothing.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    movie = LibraryTarget("movie", "blade-runner")

    with TestClient(app) as client:
        _seed(client)
        runtime = app.state.runtime
        _record_metadata(runtime, movie)
        stored = runtime.target_metadata.get(movie)
        assert stored is not None
        runtime.target_metadata.record(
            replace(
                stored,
                result=replace(
                    stored.result,
                    theatrical_release=date(1982, 6, 25),
                    digital_release=date(1982, 6, 30),
                    physical_release=date(1983, 1, 10),
                ),
            )
        )
        summer = client.get(
            "/api/v1/calendar",
            headers=HEADERS,
            params={"start": "1982-06-01", "end": "1982-07-31", "kind": "movie"},
        )
        winter = client.get(
            "/api/v1/calendar",
            headers=HEADERS,
            params={"start": "1983-01-01", "end": "1983-01-31", "kind": "movie"},
        )

    assert [
        (entry["date"], entry["label"], entry["target"]) for entry in summer.json()["entries"]
    ] == [
        ("1982-06-25", "theatrical", "movie/blade-runner"),
        ("1982-06-30", "digital", "movie/blade-runner"),
    ]
    assert [(entry["date"], entry["label"]) for entry in winter.json()["entries"]] == [
        ("1983-01-10", "physical")
    ]


def test_the_queue_and_history_are_paged_and_joined_to_their_target(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _seed(client)
        # No indexer is configured, so each acquisition fails; the durable
        # record and its transition are what these reads are about.
        first = client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "movie/blade-runner", "items": ["default"]},
        )
        second = client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "tv/babylon-5", "items": ["s01e01"]},
        )
        queue = client.get("/api/v1/queue", headers=HEADERS)
        newest_only = client.get("/api/v1/queue", headers=HEADERS, params={"page_size": 1})
        failed = client.get("/api/v1/queue", headers=HEADERS, params={"state": "failed"})
        imported = client.get("/api/v1/queue", headers=HEADERS, params={"state": "imported"})
        scoped = client.get(
            "/api/v1/queue", headers=HEADERS, params={"target": "movie/blade-runner"}
        )
        nonsense = client.get("/api/v1/queue", headers=HEADERS, params={"state": "elsewhere"})
        history = client.get("/api/v1/history", headers=HEADERS)
        scoped_history = client.get(
            "/api/v1/history", headers=HEADERS, params={"target": "tv/babylon-5"}
        )
        overview = client.get("/api/v1/overview", headers=HEADERS)
        transitions = client.get("/api/v1/acquisition-history", headers=HEADERS)
        removed = client.delete(f"/api/v1/acquisitions/{first.json()['id']}", headers=HEADERS)
        queue_after_removal = client.get("/api/v1/queue", headers=HEADERS)
        history_after_removal = client.get("/api/v1/history", headers=HEADERS)
        removed_target_history = client.get(
            "/api/v1/history", headers=HEADERS, params={"target": "movie/blade-runner"}
        )

    identifiers = [first.json()["id"], second.json()["id"]]
    # Newest first: the durable queue is read as an activity stream.
    assert [record["id"] for record in queue.json()["items"]] == list(reversed(identifiers))
    assert [record["title"] for record in queue.json()["items"]] == [
        "Babylon 5",
        "Blade Runner",
    ]
    assert [record["item_labels"] for record in queue.json()["items"]] == [
        ["S01E01"],
        ["Blade Runner"],
    ]
    assert queue.json()["total"] == 2
    assert [record["id"] for record in newest_only.json()["items"]] == [identifiers[1]]
    assert newest_only.json()["pages"] == 2
    assert len(failed.json()["items"]) == 2
    assert imported.json()["items"] == []
    assert [record["id"] for record in scoped.json()["items"]] == [identifiers[0]]
    assert nonsense.status_code == 422
    rows = history.json()["items"]
    # Every row carries the target and title it happened to, so a reader needs
    # no second read to know what a transition was about.
    assert [row["title"] for row in rows] == ["Babylon 5", "Blade Runner"]
    assert [row["target"] for row in rows] == ["tv/babylon-5", "movie/blade-runner"]
    assert [row["state"] for row in rows] == ["failed", "failed"]
    assert [row["position"] for row in rows] == sorted(
        (row["position"] for row in rows), reverse=True
    )
    assert [row["target"] for row in scoped_history.json()["items"]] == ["tv/babylon-5"]
    # A title's own history is narrowed by the host, so its total and
    # pages count that title's events, not one global page filtered after.
    assert (scoped_history.json()["total"], scoped_history.json()["pages"]) == (1, 1)
    assert [
        (row["acquisition"], row["title"], row["items"]) for row in scoped_history.json()["items"]
    ] == [(identifiers[1], "Babylon 5", ["s01e01"])]
    for row in (second.json(), queue.json()["items"][0], rows[0]):
        assert (row["target"], row["owner"], row["key"]) == (
            "tv/babylon-5",
            "tv",
            "babylon-5",
        )
    sample = next(row for row in overview.json()["failures"] if row["owner"] == "tv")
    assert (sample["owner"], sample["key"], sample["title"]) == (
        "tv",
        "babylon-5",
        "Babylon 5",
    )
    recorded = rows[0]["recorded"]
    assert isinstance(recorded, str)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", recorded)
    assert datetime.strptime(recorded, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) <= datetime.now(
        UTC
    )
    assert transitions.json()[0]["recorded"] == rows[-1]["recorded"]
    assert removed.status_code == 200
    assert [record["id"] for record in queue_after_removal.json()["items"]] == [identifiers[1]]
    orphan = next(
        row for row in history_after_removal.json()["items"] if row["acquisition"] == identifiers[0]
    )
    # Removing the queue entry leaves its history whole, on every history and on
    # the title's own; only ``removed`` tells the two apart.
    before = next(row for row in rows if row["acquisition"] == identifiers[0])
    assert (before["title"], before["items"], before["removed"]) == (
        "Blade Runner",
        ["default"],
        False,
    )
    assert orphan == {**before, "removed": True}
    assert removed_target_history.json()["items"] == [orphan]


def test_what_is_not_out_yet_is_not_missing(tmp_path: Path) -> None:
    """The title page and the Library count the same episodes, as Wanted lists them."""

    ahead = (datetime.now(UTC).date() + timedelta(days=30)).isoformat()
    show = {
        "key": "returning",
        "title": "Returning",
        "episodes": [
            {"key": "s01e01", "season": 1, "number": 1, "air_date": "2020-01-01"},
            {"key": "s01e02", "season": 1, "number": 2, "air_date": "2020-01-08"},
            {"key": "s02e01", "season": 2, "number": 1, "air_date": ahead},
            # Announced without a date, in a series that dates its episodes.
            {"key": "s02e02", "season": 2, "number": 2},
        ],
    }
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        assert client.post("/api/v1/series", headers=HEADERS, json=show).status_code == 200

        def counts() -> tuple[int, int, int]:
            (row,) = client.get("/api/v1/library", headers=HEADERS).json()["items"]
            detail = client.get("/api/v1/library/tv/returning", headers=HEADERS).json()
            wanted = client.get("/api/v1/wanted", headers=HEADERS).json()["total"]
            return row["missing_count"], detail["missing_count"], wanted

        detail = client.get("/api/v1/library/tv/returning", headers=HEADERS).json()
        assert [item["unreleased"] for item in detail["items"]] == [False, False, True, True]
        # When it returns and when it last aired, as the Library states them.
        assert (detail["release"], detail["aired"]) == (ahead, "2020-01-08")
        assert counts() == (2, 2, 2)
        monitoring = "/api/v1/library/tv/returning/monitoring"
        client.put(monitoring, headers=HEADERS, json={"items": {"s01e01": False}})
        assert counts() == (1, 1, 1)
        client.put(monitoring, headers=HEADERS, json={"monitored": False})
        assert counts() == (0, 0, 0)


def test_an_episode_is_named_wherever_a_read_lists_it(tmp_path: Path) -> None:
    """The stored episode title, and nothing where there is none."""

    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")) as client:
        _seed(client)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE tv_episodes SET title = 'Midnight on the Firing Line'"
            " WHERE season = 1 AND number = 1"
        )
        connection.execute("UPDATE tv_targets SET year = 1994")
    connection.close()

    with TestClient(create_app(database, "api-secret")) as client:
        grabbed = client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "tv/babylon-5", "items": ["s01e01"]},
        )
        detail = client.get("/api/v1/library/tv/babylon-5", headers=HEADERS).json()
        wanted = client.get("/api/v1/wanted", headers=HEADERS).json()["items"]
        calendar = client.get(
            "/api/v1/calendar",
            headers=HEADERS,
            params={"start": "1994-01-01", "end": "1994-12-31"},
        ).json()["entries"]
        (queued,) = client.get("/api/v1/queue", headers=HEADERS).json()["items"]
        (history,) = client.get("/api/v1/history", headers=HEADERS).json()["items"]

    # The year its metadata stated, in the heading and the Library alike.
    assert detail["year"] == 1994
    assert grabbed.status_code == 201
    names = {"S01E01": "Midnight on the Firing Line", "S01E02": None}
    assert {item["label"]: item["name"] for item in detail["items"]} == names
    for rows in (wanted, calendar):
        shown = {row["label"]: row["name"] for row in rows if row["owner"] == "tv"}
        assert shown.items() <= names.items() and "S01E01" in shown
        assert all(row["name"] is None for row in rows if row["owner"] == "movie")
    for row in (queued, history):
        assert row["item_summary"] == "S01E01 · Midnight on the Firing Line"


def test_a_removed_download_keeps_its_release_and_quality_in_history(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    with TestClient(app) as client:
        _seed(client)
        record = AcquisitionStore(create_library_engine(database)).add(
            AcquisitionRecord(
                "",
                LibraryTarget("movie", "blade-runner"),
                ("default",),
                AcquisitionState.FAILED,
                "Blade Runner",
                "no video file",
                quality="bluray-1080p",
                release=Release(
                    "Blade.Runner.1982.1080p.BluRay",
                    "https://indexer.invalid/1",
                    protocol="torrent",
                ),
            ),
            None,
        )
        client.delete(f"/api/v1/acquisitions/{record.id}", headers=HEADERS).raise_for_status()
        (row,) = client.get("/api/v1/history", headers=HEADERS).json()["items"]
        upstream = client.get("/radarr/api/v3/history", headers={"X-Api-Key": "api-secret"})

    assert (row["title"], row["quality"], row["release_title"], row["removed"]) == (
        "Blade Runner",
        "bluray-1080p",
        "Blade.Runner.1982.1080p.BluRay",
        True,
    )
    # Upstream's row keeps its own title too.
    assert upstream.json()["records"][0]["sourceTitle"] == "Blade Runner"


def test_a_download_removed_before_history_kept_it_is_still_listed(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    with TestClient(app) as client:
        # What migration 0052 finds for an entry removed earlier: its transitions alone.
        with sqlite3.connect(database) as connection:
            connection.execute(
                "INSERT INTO acquisition_history (acquisition_id, state, message)"
                " VALUES (7, 'failed', 'no video file')"
            )
        (row,) = client.get("/api/v1/history", headers=HEADERS).json()["items"]

    assert (row["target"], row["title"], row["items"], row["removed"]) == (None, "", [], True)
    assert row["message"] == "no video file"


def test_history_keeps_alias_context_after_duplicate_reconciliation(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    with TestClient(app) as client:
        _seed(client)
        store = AcquisitionStore(create_library_engine(database))
        record = AcquisitionRecord(
            "",
            LibraryTarget("movie", "blade-runner"),
            ("default",),
            AcquisitionState.GRABBED,
            "Blade Runner",
            "transfer started",
            release=Release(
                "Blade.Runner.1982.1080p.BluRay",
                "https://indexer.invalid/download",
                protocol="torrent",
            ),
            download_client="client",
            handle="duplicate",
        )
        canonical = store.add(record, None)
        alias = store.add(record, None)
        app.state.runtime.acquisitions.reconcile_duplicates(apply=True)

        history = client.get("/api/v1/history", headers=HEADERS)

    assert history.status_code == 200
    rows = history.json()["items"]
    assert {row["acquisition"] for row in rows} == {canonical.id, alias.id}
    assert {row["title"] for row in rows} == {"Blade Runner"}


def test_the_queue_answers_any_of_several_states_with_a_truthful_total(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _seed(client)
        failed = client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "movie/blade-runner", "items": ["default"]},
        ).json()["id"]
        # A newer, settled one: Downloads asks for work still in flight or
        # failed, and filtering on the host keeps the pages honest. A
        # failed record never becomes imported, so it is stored so.
        imported = AcquisitionStore(create_library_engine(tmp_path / "library.db")).add(
            AcquisitionRecord(
                "",
                LibraryTarget("tv", "babylon-5"),
                ("s01e01",),
                AcquisitionState.IMPORTED,
                "Babylon 5 S01E01",
                "import complete",
            ),
            None,
        )
        ids = [failed, imported.id]
        unfinished = client.get(
            "/api/v1/queue",
            headers=HEADERS,
            params=[("state", "grabbed"), ("state", "failed"), ("page_size", 1)],
        )
        everything = client.get("/api/v1/queue", headers=HEADERS)
        one_bad = client.get(
            "/api/v1/queue", headers=HEADERS, params=[("state", "failed"), ("state", "elsewhere")]
        )

    assert [record["id"] for record in unfinished.json()["items"]] == [ids[0]]
    assert (unfinished.json()["total"], unfinished.json()["pages"]) == (1, 1)
    assert everything.json()["total"] == 2
    assert one_bad.status_code == 422


def test_the_current_queue_drops_failures_nobody_needs_to_act_on(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    movie = LibraryTarget("movie", "blade-runner")
    series = LibraryTarget("tv", "babylon-5")
    release = Release("Some.Release.1080p", "https://indexer.invalid/download", protocol="torrent")

    with TestClient(app) as client:
        _seed(client)
        store = AcquisitionStore(create_library_engine(database))

        def add(
            target: LibraryTarget, items: tuple[str, ...], state: AcquisitionState, *, grabbed: bool
        ) -> str:
            record = AcquisitionRecord(
                "", target, items, state, "query", "", release=release if grabbed else None
            )
            return store.add(record, None).id

        retried = add(movie, ("default",), AcquisitionState.FAILED, grabbed=True)
        add(movie, ("default",), AcquisitionState.IMPORTED, grabbed=True)
        searched = add(movie, ("final-cut",), AcquisitionState.FAILED, grabbed=False)
        partly_retried = add(series, ("s01e01", "s01e02"), AcquisitionState.FAILED, grabbed=True)
        latest_failure = add(series, ("s01e01",), AcquisitionState.FAILED, grabbed=True)
        searched_again = add(series, ("s01e01",), AcquisitionState.FAILED, grabbed=False)
        unfinished = (("state", "grabbed"), ("state", "failed"))

        default = client.get(
            "/api/v1/queue", headers=HEADERS, params=(*unfinished, ("current", "true"))
        )
        every_failure = client.get("/api/v1/queue", headers=HEADERS, params=unfinished)

    # A search that grabbed nothing was never a download, and a failure every
    # item of which was grabbed again since is resolved: neither is Downloads'
    # default view. A later imported attempt counts as a retry even
    # though the state filter leaves it out; a later empty search does not.
    assert [row["id"] for row in default.json()["items"]] == [latest_failure, partly_retried]
    assert default.json()["total"] == 2
    assert [row["id"] for row in every_failure.json()["items"]] == [
        searched_again,
        latest_failure,
        partly_retried,
        searched,
        retried,
    ]


def test_the_wire_states_every_rejection_category_the_host_records() -> None:
    # The wire models import nothing from the domain, so the literal restates
    # the enum; a category added to one and not the other fails here.
    field = RejectedReleaseResponse.model_fields["category"]

    assert set(get_args(field.annotation)) == {category.value for category in RejectionCategory}


def test_queue_keeps_opaque_ids_and_adds_module_owned_display_labels(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        movie = client.post(
            "/api/v1/movies",
            headers=HEADERS,
            json={
                "key": "movie:v1",
                "title": "Readable Movie",
                "editions": [{"key": "item:v1", "is_default": True}],
            },
        )
        series = client.post(
            "/api/v1/series",
            headers=HEADERS,
            json={
                "key": "series:v1",
                "title": "Readable Series",
                "episodes": [{"key": "episode:v1", "season": 3, "number": 7}],
            },
        )
        assert movie.status_code == 200
        assert series.status_code == 200
        client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "movie/movie:v1", "items": ["item:v1"]},
        )
        client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "tv/series:v1", "items": ["episode:v1"]},
        )
        queue = client.get("/api/v1/queue", headers=HEADERS).json()["items"]

    by_target = {row["target"]: row for row in queue}
    assert by_target["movie/movie:v1"]["items"] == ["item:v1"]
    assert by_target["movie/movie:v1"]["title"] == "Readable Movie"
    assert by_target["movie/movie:v1"]["item_labels"] == ["Readable Movie"]
    assert by_target["tv/series:v1"]["items"] == ["episode:v1"]
    assert by_target["tv/series:v1"]["title"] == "Readable Series"
    assert by_target["tv/series:v1"]["item_labels"] == ["S03E07"]


def test_queue_survives_an_orphaned_target_without_using_opaque_item_labels(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")

    with TestClient(app) as client:
        store = AcquisitionStore(create_library_engine(database))
        stored = store.add(
            AcquisitionRecord(
                "",
                LibraryTarget("movie", "deleted:v1"),
                ("item:v1",),
                AcquisitionState.GRABBED,
                "Deleted Movie",
                "transfer started",
                release=Release(
                    "Deleted.Movie.2024.1080p.WEB-DL",
                    "https://indexer.invalid/download",
                    protocol="torrent",
                ),
                download_client="client",
                handle="transfer",
            ),
            None,
        )
        queue = client.get("/api/v1/queue", headers=HEADERS)

    assert queue.status_code == 200
    row = queue.json()["items"][0]
    assert row["id"] == stored.id
    assert row["items"] == ["item:v1"]
    assert row["title"] == "Deleted.Movie.2024.1080p.WEB-DL"
    assert row["item_labels"] == []


def test_the_operational_home_hides_a_failure_superseded_by_an_active_retry(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")

    with TestClient(app) as client:
        _seed(client)
        failed = client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "movie/blade-runner", "items": ["default"]},
        ).json()
        initial_overview = client.get("/api/v1/overview", headers=HEADERS).json()
        # A retry is a new acquisition: this one started its transfer.
        store = AcquisitionStore(create_library_engine(database))
        retry_record = store.add(
            AcquisitionRecord(
                "",
                LibraryTarget("movie", "blade-runner"),
                ("default",),
                AcquisitionState.GRABBED,
                failed["query"],
                "transfer started",
                handle="controlled-transfer",
            ),
            None,
        )
        retry = {"id": retry_record.id}

        queue = client.get("/api/v1/queue", headers=HEADERS).json()
        overview = client.get("/api/v1/overview", headers=HEADERS).json()

    assert [record["id"] for record in queue["items"]] == [retry["id"], failed["id"]]
    assert (initial_overview["targets"], initial_overview["monitored_targets"]) == (2, 2)
    assert (initial_overview["items"], initial_overview["items_with_files"]) == (4, 0)
    assert (initial_overview["missing"], initial_overview["upgradeable"]) == (4, 0)
    assert (initial_overview["downloading"], initial_overview["failed"]) == (0, 1)
    assert initial_overview["active"] == []
    assert [record["title"] for record in initial_overview["failures"]] == ["Blade Runner"]
    assert initial_overview["upcoming"] == []
    assert (overview["downloading"], overview["failed"]) == (1, 0)
    assert [record["id"] for record in overview["active"]] == [retry["id"]]
    assert overview["failures"] == []


def test_overview_does_not_wait_for_local_artwork(tmp_path: Path) -> None:
    class UnavailablePosters(LocalPosterIndex):
        @override
        def has(self, directory: str | None) -> bool:
            raise AssertionError("overview must not contact the media filesystem for artwork")

    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        _seed(client)
        runtime = app.state.runtime
        today = datetime.now(UTC).date()
        expected = runtime.reads.overview(today)
        reads = LibraryReadModel(
            lambda: (runtime.library.movie_module("movie"), runtime.library.tv_module("tv")),
            runtime.details,
            runtime.item_files,
            runtime.profiles,
            runtime.upgrades,
            runtime.acquisitions,
            runtime.target_metadata,
            UnavailablePosters(),
            runtime.tags,
        )
        assert reads.overview(today) == expected
        assert (expected.targets, expected.items, expected.missing) == (2, 4, 4)


def test_the_wanted_read_names_each_item_and_why_the_host_wants_it(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _seed(client)
        wanted = client.get("/api/v1/wanted", headers=HEADERS)
        movies_only = client.get("/api/v1/wanted", headers=HEADERS, params={"kind": "movie"})
        first_page = client.get("/api/v1/wanted", headers=HEADERS, params={"page_size": 1})
        unauthenticated = client.get("/api/v1/wanted")
        client.put(
            "/api/v1/series/babylon-5",
            headers=HEADERS,
            json={**SERIES, "details": {"monitored": False}},
        )
        monitored = client.get("/api/v1/wanted", headers=HEADERS)
        unmet = client.get("/api/v1/cutoff-unmet", headers=HEADERS)

    assert unauthenticated.status_code == 401
    body = wanted.json()
    assert (body["total"], body["pages"]) == (4, 1)
    # Every row names its target and its item, and carries the host's own
    # reason: a list that only says an item is wanted is a list a person has to
    # open every target to understand.
    assert {(row["title"], row["label"]) for row in body["items"]} == {
        ("Blade Runner", "Blade Runner"),
        ("Blade Runner", "Final Cut"),
        ("Babylon 5", "S01E01"),
        ("Babylon 5", "S01E02"),
    }
    assert {row["reason"] for row in body["items"]} == {"no file is present"}
    assert all(row["present"] is None for row in body["items"])
    assert all(row["profile"] for row in body["items"])
    assert {row["kind"] for row in movies_only.json()["items"]} == {"movie"}
    assert (first_page.json()["pages"], first_page.json()["total"]) == (4, 4)
    assert len(first_page.json()["items"]) == 1
    assert {row["title"] for row in monitored.json()["items"]} == {"Blade Runner"}
    assert len(unmet.json()) == 4


def test_wanted_states_an_upgrade_reason_and_can_be_narrowed_to_what_is_absent(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")

    with TestClient(app) as client:
        _seed(client)
        client.put(
            "/api/v1/quality-profiles/any",
            headers=HEADERS,
            json={
                "key": "any",
                "name": "Any",
                "groups": [["hdtv-720p"], ["bluray-1080p"]],
                "upgrade_allowed": True,
                "cutoff": "bluray-1080p",
            },
        )

    # No native write records a file, so the file this upgrade is measured
    # against is recorded where the host records it: through the store, after
    # the host that owns the database has released it.
    target = LibraryTarget("movie", "blade-runner")
    engine = create_library_engine(database)
    ItemFileStore(engine).record(
        ItemFile(
            None,
            target,
            "default",
            "/library/movies/Blade Runner (1982)/Blade Runner (1982).mkv",
            "hdtv-720p",
            Revision(),
            900_000_000,
            0,
            "Blade.Runner.1982.720p.HDTV.x264-GRP",
            None,
        )
    )
    engine.dispose()

    with TestClient(create_app(database, "api-secret")) as client:
        everything = client.get("/api/v1/wanted", headers=HEADERS)
        absent = client.get("/api/v1/wanted", headers=HEADERS, params={"missing_only": True})

    upgrades = [row for row in everything.json()["items"] if row["present"] is not None]
    assert [(row["item"], row["label"]) for row in upgrades] == [("default", "Blade Runner")]
    assert upgrades[0]["reason"] == "the present HDTV-720p file is below the cutoff"
    assert upgrades[0]["present"]["quality"] == "hdtv-720p"
    # "What do I not have" is a different question from "what could be better".
    assert all(row["present"] is None for row in absent.json()["items"])
    assert "default" not in {row["item"] for row in absent.json()["items"]}


def test_wanted_counts_each_title_and_names_the_item_where_it_wants_one(tmp_path: Path) -> None:
    """One row per title, with the items of one title a read away."""

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _seed(client)
        runtime = app.state.runtime
        cutoff = QualityProfile(
            None,
            "best",
            "Best there is",
            (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",))),
            None,
            {},
            0,
            "bluray-1080p",
        )
        runtime.profiles.add(cutoff)
        series = LibraryTarget("tv", "babylon-5")
        runtime.profiles.assign(series, "best")
        path = tmp_path / "e1.mkv"
        path.write_bytes(b"episode")
        runtime.item_files.record(ItemFile(None, series, "s01e01", str(path), "hdtv-720p"))

        def titles(**params: object) -> list[tuple[str, int, int, str | None]]:
            answer = client.get(
                "/api/v1/wanted-titles", headers=HEADERS, params=cast(Any, params)
            ).json()
            assert answer["total"] == len(answer["items"])
            return [
                (
                    row["title"],
                    row["missing"],
                    row["cutoff_unmet"],
                    None if row["only"] is None else row["only"]["label"],
                )
                for row in answer["items"]
            ]

        every = titles()
        absent = titles(missing_only=True)
        below = titles(cutoff_unmet=True)
        series_row = client.get(
            "/api/v1/wanted-titles", headers=HEADERS, params={"kind": "series"}
        ).json()["items"][0]
        items = client.get(
            "/api/v1/wanted", headers=HEADERS, params={"target": "tv/babylon-5"}
        ).json()["items"]
        gone = client.get("/api/v1/wanted", headers=HEADERS, params={"target": "tv/gone"})
        malformed = client.get("/api/v1/wanted", headers=HEADERS, params={"target": "tv"})

    assert every == [("Blade Runner", 2, 0, None), ("Babylon 5", 1, 1, None)]
    assert absent == [("Blade Runner", 2, 0, None), ("Babylon 5", 1, 0, "S01E02")]
    assert below == [("Babylon 5", 0, 1, "S01E01")]
    # The name a person gave the profile, not the key it is stored under.
    assert (series_row["profile"], series_row["profile_name"]) == ("best", "Best there is")
    assert [(row["label"], row["group"]["number"]) for row in items] == [
        ("S01E01", 1),
        ("S01E02", 1),
    ]
    assert (gone.status_code, gone.json()["items"]) == (200, [])
    assert malformed.status_code == 422


def test_wanted_and_home_follow_upstream_cutoff_unmet_while_rss_keeps_format_upgrades(
    tmp_path: Path,
) -> None:
    """Wanted → Cutoff Unmet is quality alone, and nothing without upgrades.

    Upstream's ``EpisodeCutoffService``/``MovieCutoffService`` cut off at the
    first allowed quality when a profile allows no upgrades and ignore the
    custom-format score; the RSS sync still grabs a format upgrade, as
    upstream's ``UpgradeDiskSpecification`` does.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        _seed(client)
        runtime = app.state.runtime
        runtime.formats.add(
            CustomFormat(None, "hevc", "HEVC", (ReleaseTitleSpecification("x265"),))
        )
        groups = (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",)))
        runtime.profiles.add(
            QualityProfile(
                None, "locked", "Locked", groups, cutoff="bluray-1080p", upgrade_allowed=False
            )
        )
        runtime.profiles.add(
            QualityProfile(
                None, "scored", "Scored", groups, None, {"hevc": 100}, 0, "hdtv-720p", 100
            )
        )
        runtime.profiles.assign(LibraryTarget("movie", "blade-runner"), "locked")
        runtime.profiles.assign(LibraryTarget("tv", "babylon-5"), "scored")
        for target, item, title in (
            (LibraryTarget("movie", "blade-runner"), "default", "Blade.Runner.720p.HDTV.x264"),
            (LibraryTarget("tv", "babylon-5"), "s01e01", "Babylon.5.S01E01.720p.HDTV.x264"),
        ):
            runtime.item_files.record(
                ItemFile(
                    None, target, item, f"/{item}.mkv", "hdtv-720p", Revision(), release_title=title
                )
            )
        wanted = client.get("/api/v1/wanted", headers=HEADERS).json()
        overview = client.get("/api/v1/overview", headers=HEADERS).json()
        upgradable = runtime.upgrades.monitored_upgradable()

    # Below the locked profile's cutoff, but it allows no upgrades; at the
    # scored profile's cutoff quality, short only of its format score.
    assert [row for row in wanted["items"] if row["present"] is not None] == []
    assert overview["upgradeable"] == 0
    # RSS still judges the locked file, for a proper or repack only.
    assert [(c.item_key, c.reason) for c in upgradable if c.present is not None] == [
        ("default", "only a proper or repack may replace the present file"),
        ("s01e01", "the present HDTV-720p file scores 0, below the 100 cutoff format score"),
    ]


def test_a_disallowed_file_without_upgrades_is_wanted_but_only_a_revision_replaces_it(
    tmp_path: Path,
) -> None:
    """Upstream lists a quality below the first allowed one as cutoff unmet.

    With upgrades off only a proper or repack of its quality may replace it, so RSS sync judges it
    for nothing else.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        _seed(client)
        runtime = app.state.runtime
        groups = (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",)))
        runtime.profiles.add(
            QualityProfile(
                None, "locked", "Locked", groups, cutoff="bluray-1080p", upgrade_allowed=False
            )
        )
        target = LibraryTarget("movie", "blade-runner")
        runtime.profiles.assign(target, "locked")
        runtime.item_files.record(
            ItemFile(
                None,
                target,
                "default",
                "/default.mkv",
                "sdtv",
                Revision(),
                release_title="Blade.Runner.SDTV.x264",
            )
        )
        wanted = client.get("/api/v1/wanted", headers=HEADERS).json()
        upgradable = runtime.upgrades.monitored_upgradable()

    assert [(row["item"], row["reason"]) for row in wanted["items"] if row["present"]] == [
        (
            "default",
            "the present SDTV file is not allowed by the profile and ranks below the cutoff",
        )
    ]
    assert [(c.item_key, c.reason) for c in upgradable if c.present is not None] == [
        ("default", "only a proper or repack may replace the present file")
    ]


def test_tv_wanted_lists_leave_out_unaired_episodes_and_specials_below_cutoff(
    tmp_path: Path,
) -> None:
    """Sonarr's Missing lists aired episodes only, specials included
    (``EpisodesWithoutFiles(pagingSpec, true)``); its Cutoff Unmet leaves season
    0 out (``EpisodesWhereCutoffUnmet(.., false)``). The sweep searches the same
    lists; a target's detail page and RSS sync still see every item."""

    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        series = {
            "key": "specials",
            "title": "Specials",
            "episodes": [
                {"key": "s00e01", "season": 0, "number": 1, "air_date": "2020-01-01"},
                {"key": "s00e02", "season": 0, "number": 2, "air_date": "2020-01-02"},
                {"key": "s01e01", "season": 1, "number": 1, "air_date": "2020-01-03"},
                {"key": "s01e02", "season": 1, "number": 2, "air_date": "2020-01-04"},
                {"key": "s01e03", "season": 1, "number": 3, "air_date": "2999-01-01"},
                {"key": "s01e04", "season": 1, "number": 4},
            ],
        }
        assert client.post("/api/v1/series", headers=HEADERS, json=series).status_code == 200
        runtime = app.state.runtime
        target = LibraryTarget("tv", "specials")
        groups = (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",)))
        runtime.profiles.add(QualityProfile(None, "open", "Open", groups, cutoff="bluray-1080p"))
        runtime.profiles.assign(target, "open")
        for item in ("s00e02", "s01e02"):
            runtime.item_files.record(
                ItemFile(None, target, item, f"/{item}.mkv", "hdtv-720p", Revision())
            )
        wanted = client.get("/api/v1/wanted", headers=HEADERS).json()
        overview = client.get("/api/v1/overview", headers=HEADERS).json()
        cutoff_unmet = client.get(
            "/api/v1/cutoff-unmet", headers=HEADERS, params={"target": "tv/specials"}
        ).json()
        filtered = client.get(
            "/api/v1/library", headers=HEADERS, params={"cutoff_unmet": True}
        ).json()
        swept = runtime.upgrades.monitored_cutoff_unmet()
        detail = runtime.reads.presence(target)
        rss = runtime.upgrades.monitored_upgradable()

    listed = [(row["item"], row["present"] is not None) for row in wanted["items"]]
    assert listed == [("s00e01", False), ("s01e01", False), ("s01e02", True)]
    assert (overview["missing"], overview["upgradeable"]) == (2, 1)
    assert [row["item"] for row in cutoff_unmet] == ["s00e01", "s01e01", "s01e02"]
    assert [entry["title"] for entry in filtered["items"]] == ["Specials"]
    assert [candidate.item_key for candidate in swept] == ["s00e01", "s01e01", "s01e02"]
    # The detail page still says why each item is wanted, as RSS still judges it.
    assert {item.presentation.item.key for item in detail.items if item.wanted_reason} == {
        "s00e01",
        "s00e02",
        "s01e01",
        "s01e02",
        "s01e03",
        "s01e04",
    }
    assert {candidate.item_key for candidate in rss} == {
        "s00e01",
        "s00e02",
        "s01e01",
        "s01e02",
        "s01e03",
        "s01e04",
    }


def test_the_library_cutoff_filter_leaves_out_a_series_wanting_only_a_special(
    tmp_path: Path,
) -> None:
    """The filter agrees with Wanted → Cutoff Unmet."""

    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        series = {
            "key": "specials",
            "title": "Specials",
            "episodes": [{"key": "s00e01", "season": 0, "number": 1, "air_date": "2020-01-01"}],
        }
        assert client.post("/api/v1/series", headers=HEADERS, json=series).status_code == 200
        runtime = app.state.runtime
        target = LibraryTarget("tv", "specials")
        groups = (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",)))
        runtime.profiles.add(QualityProfile(None, "open", "Open", groups, cutoff="bluray-1080p"))
        runtime.profiles.assign(target, "open")
        runtime.item_files.record(
            ItemFile(None, target, "s00e01", "/s00e01.mkv", "hdtv-720p", Revision())
        )
        filtered = client.get(
            "/api/v1/library", headers=HEADERS, params={"cutoff_unmet": True}
        ).json()

    assert filtered["items"] == []


def test_a_page_request_is_clamped_rather_than_rejected() -> None:
    values = tuple(range(500))

    assert paged(values, 1, 10).items == tuple(range(10))
    assert paged(values, 0, 10).page == 1
    assert paged(values, -5, 10).page == 1
    assert paged(values, 10_000, 10).page == 50
    # "Give me everything" is exactly the request bounded rendering refuses.
    assert paged(values, 1, 10_000).page_size == MAX_PAGE_SIZE
    assert paged(values, 1, 0).page_size == 1
    assert paged((), 1, 10).pages == 1
    assert paged((), 1, 10).total == 0


def _record_metadata(runtime: Any, target: LibraryTarget) -> None:
    """Store one provider answer for a target, as an add from a provider does."""

    runtime.target_metadata.record(
        StoredTargetMetadata(
            target,
            MetadataResult(
                kind=MetadataKind.MOVIE,
                title="Blade Runner",
                identifiers=(
                    MetadataIdentifier("tmdb", "78"),
                    MetadataIdentifier("imdb", "tt0083658"),
                ),
                original_title="Blade Runner",
                original_language="en",
                year=1982,
                overview="A blade runner must pursue and terminate four replicants.",
                runtime_minutes=117,
                genres=("Science Fiction", "Drama"),
                alternate_titles=(MetadataAlternateTitle("Blade Runner: Final Cut", "tmdb"),),
                status="Released",
                network="",
                studio="The Ladd Company",
                certification="R",
                ratings=(MetadataRating("tmdb", 7.9, 13_000),),
            ),
            "tmdb-main",
            datetime(2026, 8, 25, 9, 41, tzinfo=UTC),
        )
    )


def test_the_detail_read_answers_the_metadata_a_provider_gave_for_the_target(
    tmp_path: Path,
) -> None:
    """Stored presentation metadata is already persisted; the read now says so.

    Everything asserted here was written by a provider and kept verbatim,
    including whose answer it is and when it was fetched: a page showing a
    rating without its age is showing a number only the host can date.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    target = LibraryTarget("movie", "blade-runner")

    with TestClient(app) as client:
        _seed(client)
        _record_metadata(app.state.runtime, target)
        detail = client.get("/api/v1/library/movie/blade-runner", headers=HEADERS)

    metadata = detail.json()["metadata"]
    assert metadata["overview"] == "A blade runner must pursue and terminate four replicants."
    assert metadata["genres"] == ["Science Fiction", "Drama"]
    assert metadata["status"] == "Released"
    assert metadata["studio"] == "The Ladd Company"
    assert metadata["certification"] == "R"
    assert metadata["runtime_minutes"] == 117
    assert metadata["original_title"] == "Blade Runner"
    assert metadata["original_language"] == "en"
    assert metadata["ratings"] == [{"source": "tmdb", "value": 7.9, "votes": 13000}]
    assert metadata["alternate_titles"] == [{"title": "Blade Runner: Final Cut", "source": "tmdb"}]
    # Namespace and value apart, so no client splits a string on a separator
    # this host never promised.
    assert metadata["identifiers"] == [
        {"namespace": "tmdb", "value": "78"},
        {"namespace": "imdb", "value": "tt0083658"},
    ]
    assert metadata["provider"] == "tmdb-main"
    assert metadata["refreshed"] == "2026-08-25T09:41:00Z"
    # A blank the provider itself gave is kept as a blank, not turned back into
    # an absence: this movie has no network, and that is the provider's answer.
    assert metadata["network"] == ""


@pytest.mark.parametrize("missing_only", [False, True])
@pytest.mark.parametrize("cutoff_unmet", [False, True])
def test_the_library_list_costs_the_same_whatever_the_collection_holds(
    tmp_path: Path, missing_only: bool, cutoff_unmet: bool
) -> None:
    """A page of a large library is a fixed number of host reads.

    The Phase 3 qualification run renders a ten-thousand-target library, and a
    read that asks the store once per row turns that page into a wait. Counting
    statements rather than timing them keeps the claim exact: the same page of a
    ten-times-larger library must cost the same reads, not merely feel fast on
    the machine that ran the test.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    statements: list[str] = []

    def record(*args: Any) -> None:
        statements.append(str(args[2]))

    with TestClient(app) as client:
        # Count this read only, without unrelated watchdog expiry queries.
        app.state.runtime.search_operations.shutdown()
        for index in range(5):
            assert (
                client.post(
                    "/api/v1/movies",
                    headers=HEADERS,
                    json={**MOVIE, "key": f"small-{index}", "title": f"Small {index}"},
                ).status_code
                == 200
            )
        warm_held_reads(app.state.runtime)
        event.listen(Engine, "before_cursor_execute", record)
        try:
            small = client.get(
                "/api/v1/library",
                headers=HEADERS,
                params={"missing_only": missing_only, "cutoff_unmet": cutoff_unmet},
            )
            cost_of_five = len(statements)
            statements.clear()
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        for index in range(5, 50):
            assert (
                client.post(
                    "/api/v1/movies",
                    headers=HEADERS,
                    json={**MOVIE, "key": f"small-{index}", "title": f"Small {index}"},
                ).status_code
                == 200
            )
        warm_held_reads(app.state.runtime)
        event.listen(Engine, "before_cursor_execute", record)
        try:
            large = client.get(
                "/api/v1/library",
                headers=HEADERS,
                params={"missing_only": missing_only, "cutoff_unmet": cutoff_unmet},
            )
            cost_of_fifty = len(statements)
        finally:
            event.remove(Engine, "before_cursor_execute", record)

    assert small.json()["total"] == (0 if cutoff_unmet else 5)
    assert large.json()["total"] == (0 if cutoff_unmet else 50)
    assert cost_of_fifty == cost_of_five


def test_the_wanted_sweep_costs_the_same_whatever_the_library_holds(tmp_path: Path) -> None:
    """The wanted list and the sweep read the library a fixed number of times.

    A read per target (its policy and every format) and per item (its file)
    held the wanted list for ten minutes on a real library and blocked the
    search sweep the same way. Counting statements keeps the claim exact: ten
    times the targets, items and files must cost the same reads.
    """

    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    statements: list[str] = []

    def record(*args: Any) -> None:
        # The listener is process-wide: count only this host's database.
        if args[0].engine.url.database == str(database):
            statements.append(str(args[2]))

    with TestClient(app) as client:
        runtime = app.state.runtime
        # Count these reads only, without the watchdog's expiry queries or the
        # download monitor's reconcile passes landing inside a window.
        runtime.search_operations.shutdown()
        runtime.acquisition_monitor.shutdown()
        runtime.formats.add(
            CustomFormat(None, "hevc", "HEVC", (ReleaseTitleSpecification("x265"),))
        )
        runtime.profiles.add(
            QualityProfile(
                None,
                "scored",
                "Scored",
                (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",))),
                None,
                {"hevc": 10},
                0,
                "hdtv-720p",
                10,
            )
        )

        def grow(start: int, stop: int) -> None:
            for index in range(start, stop):
                movie = LibraryTarget("movie", f"movie-{index}")
                series = LibraryTarget("tv", f"series-{index}")
                assert (
                    client.post(
                        "/api/v1/movies",
                        headers=HEADERS,
                        json={**MOVIE, "key": movie.key, "title": f"Movie {index}"},
                    ).status_code
                    == 200
                )
                assert (
                    client.post(
                        "/api/v1/series",
                        headers=HEADERS,
                        json={**SERIES, "key": series.key, "title": f"Series {index}"},
                    ).status_code
                    == 200
                )
                runtime.profiles.assign(series, "scored")
                for target, item, release in (
                    (movie, "default", f"Movie.{index}.2001.720p.HDTV.x265-GRP"),
                    (series, "s01e01", f"Series.{index}.S01E01.720p.HDTV.x265-GRP"),
                ):
                    runtime.item_files.record(
                        ItemFile(
                            None,
                            target,
                            item,
                            f"/{target.key}/{item}.mkv",
                            "hdtv-720p",
                            Revision(),
                            release_title=release,
                        )
                    )

        def cost() -> tuple[int, int, int]:
            event.listen(Engine, "before_cursor_execute", record)
            try:
                statements.clear()
                wanted = client.get("/api/v1/wanted", headers=HEADERS, params={"page_size": 1})
                unmet = runtime.upgrades.monitored_cutoff_unmet()
                return len(statements), wanted.json()["total"], len(unmet)
            finally:
                event.remove(Engine, "before_cursor_execute", record)

        # The held whole-table reads are bounded on their own: read in full
        # once, then for the targets a write changed (ADR-0079). Warmed, both
        # counts pay for the wanted reads alone.
        grow(0, 3)
        warm_held_reads(runtime)
        small, small_total, small_unmet = cost()
        grow(3, 30)
        warm_held_reads(runtime)
        large, large_total, large_unmet = cost()

    # Per target: both editions of the movie (the filed one is below the default
    # profile's cutoff) and the series' unfiled episode; its filed one scores
    # the format and meets the cutoff.
    assert (small_total, small_unmet) == (9, 9)
    assert (large_total, large_unmet) == (90, 90)
    assert large == small


def test_lists_read_rejections_only_for_the_records_they_return(tmp_path: Path) -> None:
    """A list decides over every acquisition but hydrates only its answer.

    The deployed host held about 150 rejections per acquisition, and each queue,
    history and home read decoded all of them to show one page. Statement counts
    cannot catch this, because the reads are chunked: what must stay bounded is
    the set of acquisitions a rejection read asks for.
    """

    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    asked: list[set[int]] = []

    def record(*args: Any) -> None:
        if "FROM acquisition_rejections" in args[2] and args[0].engine.url.database == str(
            database
        ):
            asked.append({value for value in args[3] if isinstance(value, int)})

    def read(path: str) -> tuple[dict[str, Any], set[int]]:
        asked.clear()
        event.listen(Engine, "before_cursor_execute", record)
        try:
            response = client.get(path, headers=HEADERS)
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return response.json(), set().union(*asked)

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.search_operations.shutdown()
        runtime.acquisition_monitor.shutdown()
        _seed(client)
        store = AcquisitionStore(create_library_engine(database))
        ids = [
            store.add(
                AcquisitionRecord(
                    "",
                    LibraryTarget("movie", "blade-runner"),
                    ("default",),
                    AcquisitionState.FAILED,
                    f"query {index}",
                    "no release",
                    rejections=(RejectedRelease(f"Rejected {index}", "indexer", "why"),),
                ),
                None,
            ).id
            for index in range(6)
        ]

        queue, queue_asked = read("/api/v1/queue?page_size=2&page=2")
        history, history_asked = read("/api/v1/history?page_size=2")
        overview, overview_asked = read("/api/v1/overview")
        live = runtime.acquisitions.live()

    # Newest first: the second page of two is the third and fourth newest.
    assert [item["id"] for item in queue["items"]] == [ids[3], ids[2]]
    assert [item["rejections"][0]["title"] for item in queue["items"]] == [
        "Rejected 3",
        "Rejected 2",
    ]
    assert queue["total"] == len(ids)
    assert queue_asked == {int(ids[3]), int(ids[2])}
    assert history["total"] >= len(ids)
    assert [row["title"] for row in history["items"]] == ["Blade Runner", "Blade Runner"]
    assert history_asked == {int(row["acquisition"]) for row in history["items"]}
    # Only the newest attempt at the one item is current attention.
    assert [item["id"] for item in overview["failures"]] == [ids[5]]
    assert overview["failed"] == 1
    assert overview_asked == {int(ids[5])}
    assert live == ()


def test_a_title_detail_costs_the_same_whatever_the_library_and_history_hold(
    tmp_path: Path,
) -> None:
    """A title's page reads only that title, however large the host has grown.

    Each detail read built every owner's whole library twice (its presentation
    and its cutoff answer) and decoded every acquisition ever recorded, four
    statements apiece, to keep the few on this title: about five seconds per
    page on the deployed host. More titles and more history, on this title and
    others, must cost the same statements, and the page still shows each
    item's latest acquisition.
    """

    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    statements: list[str] = []

    def record(*args: Any) -> None:
        if args[0].engine.url.database == str(database):
            statements.append(str(args[2]))

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.search_operations.shutdown()
        runtime.acquisition_monitor.shutdown()
        _seed(client)
        store = AcquisitionStore(create_library_engine(database))
        target = LibraryTarget("movie", "blade-runner")

        def grow(start: int, stop: int) -> str:
            latest = ""
            for index in range(start, stop):
                other = f"movie-{index}"
                assert (
                    client.post(
                        "/api/v1/movies",
                        headers=HEADERS,
                        json={**MOVIE, "key": other, "title": f"Movie {index}"},
                    ).status_code
                    == 200
                )
                for owned in (LibraryTarget("movie", other), target):
                    latest = store.add(
                        AcquisitionRecord(
                            "",
                            owned,
                            ("default",),
                            AcquisitionState.FAILED,
                            f"query {index}",
                            "no release",
                            rejections=(RejectedRelease("Rejected", "indexer", "why"),),
                        ),
                        None,
                    ).id
            return latest

        def cost() -> tuple[int, dict[str, Any]]:
            event.listen(Engine, "before_cursor_execute", record)
            try:
                statements.clear()
                detail = client.get("/api/v1/library/movie/blade-runner", headers=HEADERS)
                assert detail.status_code == 200
                return len(statements), detail.json()
            finally:
                event.remove(Engine, "before_cursor_execute", record)

        grow(0, 2)
        small, before = cost()
        latest = grow(2, 30)
        large, detail = cost()

    def without_acquisitions(body: dict[str, Any]) -> dict[str, Any]:
        items = [{**item, "acquisition": None} for item in body["items"]]
        return {**body, "items": items}

    items = {item["key"]: item for item in detail["items"]}
    assert items["default"]["acquisition"]["id"] == latest
    assert items["final-cut"]["acquisition"] is None
    # Wanted reasons, monitoring and the rest answer as they did with the
    # library small: one target's record gives the same page as all of them.
    assert without_acquisitions(detail) == without_acquisitions(before)
    assert any(item["wanted_reason"] for item in detail["items"])
    assert large == small


def test_the_home_calendar_costs_the_same_whatever_the_library_holds(tmp_path: Path) -> None:
    """The home's week reads host facts once, not once per target.

    Stored metadata included: the release dates come from one read of every
    document rather than a read per target.
    """

    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    statements: list[str] = []

    def record(*args: Any) -> None:
        if args[0].engine.url.database == str(database):
            statements.append(str(args[2]))

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.search_operations.shutdown()
        runtime.acquisition_monitor.shutdown()

        def grow(start: int, stop: int) -> None:
            for index in range(start, stop):
                series = LibraryTarget("tv", f"series-{index}")
                for path, body in (
                    ("/api/v1/movies", {**MOVIE, "key": f"movie-{index}", "title": f"M {index}"}),
                    ("/api/v1/series", {**SERIES, "key": series.key, "title": f"S {index}"}),
                ):
                    assert client.post(path, headers=HEADERS, json=body).status_code == 200
                runtime.details.monitor_item(series, "s01e02", monitored=False)
                runtime.item_files.record(
                    ItemFile(None, series, "s01e01", f"/{series.key}.mkv", "hdtv-720p", Revision())
                )

        def cost() -> tuple[int, int]:
            warm_held_reads(runtime)
            event.listen(Engine, "before_cursor_execute", record)
            try:
                statements.clear()
                week = client.get(
                    "/api/v1/calendar",
                    headers=HEADERS,
                    params={"start": "1994-01-24", "end": "1994-01-31"},
                )
                home = client.get("/api/v1/overview", headers=HEADERS)
                assert home.status_code == 200
                return len(statements), len(week.json()["entries"])
            finally:
                event.remove(Engine, "before_cursor_execute", record)

        grow(0, 3)
        small, small_entries = cost()
        grow(3, 30)
        large, large_entries = cost()

    assert (small_entries, large_entries) == (6, 60)
    assert large == small


def test_default_library_path_does_not_add_cutoff_policy_reads(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    statements: list[str] = []

    def record(*args: Any) -> None:
        # The listener is process-wide: count only this host's database.
        if args[0].engine.url.database == str(database):
            statements.append(str(args[2]))

    with TestClient(app) as client:
        # Count these reads only, without unrelated watchdog expiry queries.
        app.state.runtime.search_operations.shutdown()
        _seed(client)
        # Both reads below reuse the library's modules, so neither
        # pays for building them and the costs compare the filters alone.
        client.get("/api/v1/library", headers=HEADERS)
        event.listen(Engine, "before_cursor_execute", record)
        try:
            client.get("/api/v1/library", headers=HEADERS)
            default_cost = len(statements)
            assert not any("FROM native_tags" in statement for statement in statements)
            # The row names its profile, but reads no cutoff policy.
            assert not any("FROM custom_formats" in statement for statement in statements)
            statements.clear()
            client.get("/api/v1/library", headers=HEADERS, params={"missing_only": True})
            existing_filter_cost = len(statements)
        finally:
            event.remove(Engine, "before_cursor_execute", record)

    assert default_cost == existing_filter_cost
    assert default_cost > 0


def test_missing_library_filter_precedes_paging_and_respects_monitoring(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        _seed(client)
        # This target sorts first but has no monitored missing items.
        assert (
            client.put(
                "/api/v1/library/tv/babylon-5/monitoring",
                headers=HEADERS,
                json={"items": {"s01e01": False}},
            ).status_code
            == 200
        )
        one_item_unwanted = client.get(
            "/api/v1/library", headers=HEADERS, params={"kind": "series"}
        ).json()
        assert (
            client.post(
                "/api/v1/series",
                headers=HEADERS,
                json={**SERIES, "key": "z-series", "title": "Z Series"},
            ).status_code
            == 200
        )
        app.state.runtime.item_files.record(
            ItemFile(
                None, LibraryTarget("movie", "blade-runner"), "default", "/f.mkv", "bluray-1080p"
            )
        )
        filed = client.get("/api/v1/library", headers=HEADERS, params={"kind": "movie"}).json()
        assert (
            client.put(
                "/api/v1/library/tv/babylon-5/monitoring",
                headers=HEADERS,
                json={"items": {"s01e01": False, "s01e02": False}},
            ).status_code
            == 200
        )
        first = client.get(
            "/api/v1/library", headers=HEADERS, params={"missing_only": True, "page_size": 1}
        ).json()
        second = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"missing_only": True, "page_size": 1, "page": 2},
        ).json()
        narrowed = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"missing_only": True, "kind": "series", "query": "Z"},
        ).json()
        assert (first["total"], first["pages"]) == (2, 2)
        assert first["items"][0]["key"] == "blade-runner"
        assert first["items"][0]["missing_count"] == 1
        assert second["items"][0]["key"] == "z-series"
        assert narrowed["total"] == 1
        assert narrowed["items"][0]["key"] == "z-series"

        app.state.runtime.item_files.record(
            ItemFile(
                None,
                LibraryTarget("movie", "blade-runner"),
                "final-cut",
                "/cut.mkv",
                "bluray-1080p",
            )
        )
        assert (
            client.put(
                "/api/v1/library/tv/z-series/monitoring",
                headers=HEADERS,
                json={"monitored": False},
            ).status_code
            == 200
        )
        empty = client.get("/api/v1/library", headers=HEADERS, params={"missing_only": True}).json()
        cleared = client.get(
            "/api/v1/library", headers=HEADERS, params={"missing_only": False}
        ).json()
        assert empty["total"] == 0
        assert empty["items"] == []
        assert cleared["total"] == 3
        assert (
            filed["items"][0]["item_count"],
            filed["items"][0]["file_count"],
            filed["items"][0]["missing_count"],
        ) == (2, 1, 1)
        assert one_item_unwanted["items"][0]["missing_count"] == 1
        z_series = next(row for row in cleared["items"] if row["key"] == "z-series")
        assert z_series["missing_count"] == 0


def test_cutoff_library_filter_uses_effective_policy_monitoring_and_existing_files(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        _seed(client)
        for key, title in (
            ("format-met", "Format Met"),
            ("unmonitored", "Unmonitored"),
            ("z-upgrade", "Z Upgrade"),
        ):
            assert (
                client.post(
                    "/api/v1/movies",
                    headers=HEADERS,
                    json={
                        "key": key,
                        "title": title,
                        "editions": [{"key": "default", "is_default": True}],
                    },
                ).status_code
                == 200
            )

        runtime = app.state.runtime
        runtime.formats.add(
            CustomFormat(None, "hevc", "HEVC", (ReleaseTitleSpecification("x265"),))
        )
        runtime.profiles.add(
            QualityProfile(
                None,
                "default",
                "Default cutoff",
                (
                    QualityGroup(("hdtv-720p",)),
                    QualityGroup(("webdl-1080p",)),
                    QualityGroup(("bluray-1080p",)),
                ),
                None,
                {"hevc": 100},
                0,
                "webdl-1080p",
                100,
            )
        )
        runtime.profiles.add(
            QualityProfile(
                None,
                "series",
                "Series cutoff",
                (QualityGroup(("dvd",)), QualityGroup(("hdtv-720p",))),
                cutoff="hdtv-720p",
            )
        )
        runtime.profiles.assign(LibraryTarget("tv", "babylon-5"), "series")

        def record(owner: str, key: str, item: str, quality: str, release: str) -> None:
            runtime.item_files.record(
                ItemFile(
                    None,
                    LibraryTarget(owner, key),
                    item,
                    f"/{key}/{item}.mkv",
                    quality,
                    Revision(),
                    release_title=release,
                )
            )

        # Quality is below the cutoff. The other edition is missing, which
        # composes the two filters at target level rather than item level.
        record("movie", "blade-runner", "default", "hdtv-720p", "Blade.Runner.720p.HDTV")
        # Quality reaches the cutoff but the title does not earn the cutoff
        # format score: upstream's Wanted → Cutoff Unmet is quality alone, so
        # this is not listed.
        record(
            "movie",
            "format-met",
            "default",
            "webdl-1080p",
            "Format.Met.2020.1080p.WEB-DL.x264-GRP",
        )
        record("movie", "z-upgrade", "default", "hdtv-720p", "Z.Upgrade.720p.HDTV")
        record("movie", "unmonitored", "default", "hdtv-720p", "Unmonitored.720p.HDTV")
        record("tv", "babylon-5", "s01e01", "dvd", "Babylon.5.S01E01.DVDRip")
        record("tv", "babylon-5", "s01e02", "hdtv-720p", "Babylon.5.S01E02.720p.HDTV")
        assigned_below_cutoff = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"cutoff_unmet": True, "kind": "series"},
        ).json()
        assert (
            client.put(
                "/api/v1/library/movie/unmonitored/monitoring",
                headers=HEADERS,
                json={"monitored": False},
            ).status_code
            == 200
        )
        assert (
            client.put(
                "/api/v1/library/tv/babylon-5/monitoring",
                headers=HEADERS,
                json={"items": {"s01e01": False}},
            ).status_code
            == 200
        )

        first = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"cutoff_unmet": True, "page_size": 1},
        ).json()
        second = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"cutoff_unmet": True, "page_size": 1, "page": 2},
        ).json()
        narrowed = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"cutoff_unmet": True, "kind": "movie", "query": "Z"},
        ).json()
        intersection = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"cutoff_unmet": True, "missing_only": True},
        ).json()
        cleared = client.get(
            "/api/v1/library", headers=HEADERS, params={"cutoff_unmet": False}
        ).json()
        tag = client.post("/api/v1/tags", headers=HEADERS, json={"label": "Upgrade review"}).json()
        assigned = client.put(
            "/api/v1/library/movie/blade-runner/tags",
            headers=HEADERS,
            json={"tag_ids": [tag["id"]]},
        )
        assert assigned.status_code == 200
        combined = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={
                "cutoff_unmet": True,
                "missing_only": True,
                "tag_id": tag["id"],
                "kind": "movie",
                "query": "Blade",
                "page_size": 1,
            },
        ).json()
        assert combined["total"] == combined["pages"] == 1
        assert [row["key"] for row in combined["items"]] == ["blade-runner"]
        assert combined["items"][0]["tag_ids"] == [tag["id"]]

    assert (first["total"], first["pages"]) == (2, 2)
    assert [row["key"] for row in assigned_below_cutoff["items"]] == ["babylon-5"]
    assert [row["key"] for row in first["items"]] == ["blade-runner"]
    assert [row["key"] for row in second["items"]] == ["z-upgrade"]
    assert [row["key"] for row in narrowed["items"]] == ["z-upgrade"]
    assert [row["key"] for row in intersection["items"]] == ["blade-runner"]
    assert cleared["total"] == 5


def test_library_summary_commits_with_title_and_tracks_external_edits(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")) as client:
        _seed(client)
        # Inspect before the first GET so lazy repair cannot hide a missed commit.
        with sqlite3.connect(database) as connection:
            assert connection.execute(
                "SELECT title FROM library_summaries ORDER BY title"
            ).fetchall() == [("Babylon 5",), ("Blade Runner",)]
            connection.execute("UPDATE movie_targets SET title = 'A changed title'")
        page = client.get("/api/v1/library", headers=HEADERS, params={"page_size": 1}).json()
        assert page["total"] == 2
        assert page["items"][0]["title"] == "A changed title"


def _seed_parity_library(database: Path, today: date) -> tuple[Any, LibraryTarget, LibraryTarget]:
    """Build a varied library exercising ties, null sorts, multi-item files, metadata and tags."""

    app = create_app(database, "api-secret")
    with TestClient(app):
        rt = app.state.runtime
        t_alpha_m = LibraryTarget("movie", "alpha-movie")
        t_alpha_s = LibraryTarget("tv", "alpha-tv")
        t_strasse = LibraryTarget("movie", "m_percent%1")
        t_eclair = LibraryTarget("movie", "eclair")
        t_unmon = LibraryTarget("tv", "unmon-show")
        t_no_details = LibraryTarget("movie", "no-details")
        t_empty_path = LibraryTarget("tv", "empty-path")

        rt.library.add_movie(
            MovieRecord(
                target=t_alpha_m,
                title="Alpha",
                aliases=(),
                year=2020,
                editions=(MovieEdition(MediaItem(t_alpha_m, "default"), is_default=True),),
                tmdb_id=101,
            )
        )
        rt.library.add_movie(
            MovieRecord(
                target=t_strasse,
                title="straße",
                aliases=(),
                year=None,
                editions=(
                    MovieEdition(MediaItem(t_strasse, "default"), is_default=True),
                    MovieEdition(MediaItem(t_strasse, "cut"), aliases=("Director's Cut",)),
                ),
                tmdb_id=102,
            )
        )
        rt.library.add_movie(
            MovieRecord(
                target=t_eclair,
                title="Éclair",
                aliases=(),
                year=2018,
                editions=(MovieEdition(MediaItem(t_eclair, "default"), is_default=True),),
                tmdb_id=103,
            )
        )
        rt.library.add_movie(
            MovieRecord(
                target=t_no_details,
                title="No Details",
                aliases=(),
                year=None,
                editions=(MovieEdition(MediaItem(t_no_details, "default"), is_default=True),),
                tmdb_id=104,
            )
        )
        rt.library.add_tv(
            TvRecord(
                target=t_alpha_s,
                title="Alpha",
                aliases=(),
                year=2020,
                episodes=(
                    EpisodeRecord(
                        MediaItem(t_alpha_s, "s01e01"),
                        season=1,
                        number=1,
                        air_date=today - timedelta(days=3),
                    ),
                    EpisodeRecord(
                        MediaItem(t_alpha_s, "s01e02"),
                        season=1,
                        number=2,
                        air_date=today - timedelta(days=2),
                    ),
                    EpisodeRecord(
                        MediaItem(t_alpha_s, "s01e03"),
                        season=1,
                        number=3,
                        air_date=today + timedelta(days=1),
                    ),
                ),
                tvdb_id=201,
            )
        )
        rt.library.add_tv(
            TvRecord(
                target=t_unmon,
                title="STRASSE",
                aliases=(),
                year=2015,
                episodes=(
                    EpisodeRecord(
                        MediaItem(t_unmon, "s01e01"),
                        season=1,
                        number=1,
                        air_date=today - timedelta(days=10),
                    ),
                ),
                tvdb_id=202,
            )
        )
        rt.library.add_tv(
            TvRecord(
                target=t_empty_path,
                title="Empty Path",
                aliases=(),
                year=2022,
                episodes=(
                    EpisodeRecord(
                        MediaItem(t_empty_path, "s01e01"),
                        season=1,
                        number=1,
                        air_date=today,
                    ),
                ),
                tvdb_id=203,
            )
        )

        def record_meta(
            target: LibraryTarget,
            kind: MetadataKind,
            title: str,
            *,
            status: str = "",
            studio: str = "",
            network: str = "",
            release: date | None = None,
            rating: MetadataRating | None = None,
            poster: bool = False,
        ) -> None:
            rt.target_metadata.record(
                StoredTargetMetadata(
                    target,
                    MetadataResult(
                        kind=kind,
                        title=title,
                        identifiers=(MetadataIdentifier("tmdb", title),),
                        status=status,
                        studio=studio,
                        network=network,
                        physical_release=release,
                        ratings=(rating,) if rating is not None else (),
                        images=(MetadataImage("poster", "https://img.example/p.jpg"),)
                        if poster
                        else (),
                    ),
                    "prov",
                    datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
                )
            )

        rt.details.record(
            TargetDetails(
                t_alpha_m,
                "/lib/alpha-m",
                monitored=True,
                added=datetime(2026, 5, 1, tzinfo=UTC),
            )
        )
        rt.details.record(
            TargetDetails(
                t_strasse,
                None,
                monitored=True,
                added=datetime(2026, 5, 3, tzinfo=UTC),
            )
        )
        rt.details.record(
            TargetDetails(
                t_eclair,
                "/lib/eclair",
                monitored=True,
                added=datetime(2026, 5, 2, tzinfo=UTC),
            )
        )
        rt.details.record(
            TargetDetails(
                t_alpha_s,
                "/lib/alpha-s",
                monitored=True,
                added=datetime(2026, 5, 1, tzinfo=UTC),
            )
        )
        rt.details.record(
            TargetDetails(
                t_unmon,
                "/lib/unmon",
                monitored=False,
                added=datetime(2026, 4, 1, tzinfo=UTC),
            )
        )
        rt.details.record(TargetDetails(t_empty_path, "", monitored=True, added=None))

        # Shared multi-episode file (must count size once) + individual file.
        rt.item_files.record(
            ItemFile(
                None, t_alpha_s, "s01e01", "/lib/alpha-s/s01e01e02.mkv", "bluray-1080p", size=900
            )
        )
        rt.item_files.record(
            ItemFile(
                None, t_alpha_s, "s01e02", "/lib/alpha-s/s01e01e02.mkv", "bluray-1080p", size=900
            )
        )
        rt.item_files.record(
            ItemFile(None, t_eclair, "default", "/lib/eclair/main.mkv", "bluray-1080p", size=400)
        )
        rt.details.monitor_item(t_strasse, "cut", monitored=False)
        rt.details.monitor_item(t_alpha_s, "s01e03", monitored=False)

        record_meta(
            t_alpha_m,
            MetadataKind.MOVIE,
            "Alpha",
            status="Released",
            studio="Warner",
            release=today + timedelta(days=2),
            rating=MetadataRating("tmdb", 8.1, 100),
            poster=True,
        )
        record_meta(
            t_strasse,
            MetadataKind.MOVIE,
            "straße",
            status="In Cinemas",
            studio="  Studio  A ",
            release=today - timedelta(days=4),
            rating=MetadataRating("tmdb", 0.0, 0),  # 0 from 0 votes = unrated
        )
        record_meta(
            t_alpha_s,
            MetadataKind.SERIES,
            "Alpha",
            status="Continuing",
            network="PTEN",
            rating=MetadataRating("tvdb", 7.4, 50),
            poster=True,
        )
        record_meta(
            t_empty_path,
            MetadataKind.SERIES,
            "Empty Path",
            status="Ended",
            network="   ",
        )

        custom_profile = QualityProfile(
            id=None,
            key="ultra",
            name="  Ultra   HD ",
            groups=(QualityGroup(("bluray-1080p",)),),
            cutoff="bluray-1080p",
        )
        rt.profiles.add(custom_profile)
        rt.profiles.assign(t_eclair, "ultra")
        rt.profiles.assign(t_alpha_s, "ultra")

        tag_a = rt.tags.add("Anime")
        tag_b = rt.tags.add("Favorites")
        rt.tags.replace(t_eclair, (tag_a.id, tag_b.id))
        rt.tags.replace(t_alpha_s, (tag_b.id,))

        return app, t_alpha_m, t_alpha_s


def test_sql_summary_paging_matches_python_across_all_sorts_filters_and_rollover(
    tmp_path: Path,
) -> None:
    """SQL summary reads match full Python evaluation across every facet and date change."""

    base_today = date(2026, 6, 1)
    current_day = [base_today]
    database = tmp_path / "parity.db"
    _, t_alpha_m, t_alpha_s = _seed_parity_library(database, base_today)

    with TestClient(create_app(database, "api-secret")) as client:
        engine = create_library_engine(database)
        try:
            from solarr.host import WriteCoordinator
            from solarr.storage.formats import CustomFormatStore

            writes = WriteCoordinator()
            library = LibraryStore(engine=engine)
            detail_store = TargetDetailStore(engine)
            monitoring_store = ItemMonitoringStore(engine)
            details = LibraryDetailService(detail_store, monitoring_store, writes)
            files_store = ItemFileStore(engine)
            files = ItemFileService(files_store, writes)
            formats = CustomFormatService(CustomFormatStore(engine), writes)
            registry = QualityRegistry()
            profiles = QualityProfileService(registry, QualityProfileStore(engine), writes, formats)
            metadata = TargetMetadataStore(engine)
            tags = TagStore(engine)
            acquisitions = cast(Any, client.app).state.runtime.acquisitions
            posters = LocalPosterIndex()

            def modules() -> tuple[MovieModule | TvModule, ...]:
                return (library.movie_module("movie"), library.tv_module("tv"))

            def target_modules(target: LibraryTarget) -> tuple[MovieModule | TvModule, ...]:
                if target.owner == "movie":
                    return (library.movie_module("movie", key=target.key),)
                return (library.tv_module("tv", key=target.key),)

            upgrades = UpgradeService(
                modules, files, profiles, acquisitions, details, target_modules=target_modules
            )
            summaries = LibrarySummaryStore(
                engine,
                writes.run,
                modules,
                target_modules,
                detail_store,
                monitoring_store,
                files_store,
                metadata,
                today=lambda: current_day[0],
            )
            writes.on_before_commit(summaries.sync_in_transaction)
            sql_reads = LibraryReadModel(
                modules,
                details,
                files,
                profiles,
                upgrades,
                acquisitions,
                metadata,
                posters,
                tags,
                target_modules,
                today=lambda: current_day[0],
                summaries=summaries,
            )
            py_reads = LibraryReadModel(
                modules,
                details,
                files,
                profiles,
                upgrades,
                acquisitions,
                metadata,
                posters,
                tags,
                target_modules,
                today=lambda: current_day[0],
            )

            # Force initial sync against our controlled day.
            summaries.sync_in_transaction(current_day[0])

            tag_ids = tuple(tag.id for tag in tags.list())

            def assert_full_parity() -> None:
                for field in LIBRARY_FIELDS:
                    for descending in (None, False, True):
                        for page_num in (1, 2, 99):
                            expected = py_reads.library(
                                sort=field.id, descending=descending, page=page_num, page_size=3
                            )
                            actual = sql_reads.library(
                                sort=field.id, descending=descending, page=page_num, page_size=3
                            )
                            assert (actual.page, actual.page_size, actual.total) == (
                                expected.page,
                                expected.page_size,
                                expected.total,
                            ), (field.id, descending, page_num)
                            assert [library_entry_payload(e) for e in actual.items] == [
                                library_entry_payload(e) for e in expected.items
                            ], (field.id, descending, page_num)

                filter_cases: list[dict[str, Any]] = [
                    {"kind": "movie"},
                    {"kind": "tv"},
                    {"kind": "series"},
                    {"monitored": True},
                    {"monitored": False},
                    {"missing_only": True},
                    {"tag_ids": [tag_ids[0]]},
                    {"tag_ids": list(tag_ids)},
                    {"query": "  ÉCLAIR  "},
                    {"query": "percent%1"},
                    {"query": "m_percent"},
                    {"query": "straße"},
                    {"query": "strasse"},
                    {"query": "   "},
                    {"kind": "movie", "monitored": True, "missing_only": True, "query": "alpha"},
                ]
                for kwargs in filter_cases:
                    expected = py_reads.library(**kwargs, page_size=3)
                    actual = sql_reads.library(**kwargs, page_size=3)
                    assert (actual.page, actual.page_size, actual.total) == (
                        expected.page,
                        expected.page_size,
                        expected.total,
                    ), kwargs
                    assert [library_entry_payload(e) for e in actual.items] == [
                        library_entry_payload(e) for e in expected.items
                    ], kwargs

                with pytest.raises(UnknownSortError):
                    sql_reads.library(sort="unknown-field")

            assert_full_parity()

            # Roll forward past the movie's release date (+2d) and series' upcoming episode (+1d).
            current_day[0] = base_today + timedelta(days=3)
            assert_full_parity()

            # Roll clock backward (must refresh future summary_date > today rows).
            current_day[0] = base_today - timedelta(days=1)
            assert_full_parity()

            # Rollback inside WriteCoordinator leaves library_summaries untouched.
            with pytest.raises(RuntimeError, match="boom"):

                def fail_mid_write() -> None:
                    library.add_movie(
                        MovieRecord(
                            target=LibraryTarget("movie", "rolled-back"),
                            title="Rolled Back",
                            aliases=(),
                            year=2025,
                            editions=(
                                MovieEdition(
                                    MediaItem(LibraryTarget("movie", "rolled-back"), "default"),
                                    is_default=True,
                                ),
                            ),
                        )
                    )
                    raise RuntimeError("boom")

                writes.run(fail_mid_write)
            assert sql_reads.library(query="Rolled Back").total == 0
            assert_full_parity()

            # Delete every target -> library_summaries emptied and max_summary_date reset to NULL.
            def delete_all() -> None:
                for mod in modules():
                    for pres in mod.presentations():
                        (
                            library.remove_movie(pres.target)
                            if pres.target.owner == "movie"
                            else library.remove_tv(pres.target)
                        )

            writes.run(delete_all)
            assert sql_reads.library().total == 0
            with sqlite3.connect(database) as conn:
                row_count = conn.execute("SELECT COUNT(*) FROM library_summaries").fetchone()
                assert row_count is not None and row_count[0] == 0
                state_row = conn.execute(
                    "SELECT max_summary_date FROM library_summary_state WHERE id = 1"
                ).fetchone()
                assert state_row is not None and state_row[0] is None
            assert t_alpha_m != t_alpha_s
        finally:
            engine.dispose()


def test_cold_library_read_does_not_build_modules_or_decode_metadata(tmp_path: Path) -> None:
    """After restart with populated summaries, Library reads touch neither modules nor metadata."""

    class _FailingSummariesMetadataStore(TargetMetadataStore):
        @override
        def summaries(self) -> dict[LibraryTarget, MetadataResult]:
            raise AssertionError("cold library read must not decode stored metadata documents")

    database = tmp_path / "cold.db"
    with TestClient(create_app(database, "api-secret")) as client:
        _seed(client)
        _record_metadata(
            app_runtime := cast(Any, client.app).state.runtime,
            LibraryTarget("movie", "blade-runner"),
        )
        assert client.get("/api/v1/library", headers=HEADERS).status_code == 200
        del app_runtime

    with TestClient(create_app(database, "api-secret")) as client:
        engine = create_library_engine(database)
        try:
            from solarr.host import WriteCoordinator
            from solarr.policy.profiles import CustomFormatService, QualityProfileService
            from solarr.quality.definitions import QualityRegistry
            from solarr.storage.formats import CustomFormatStore

            writes = WriteCoordinator()
            detail_store = TargetDetailStore(engine)
            monitoring_store = ItemMonitoringStore(engine)
            files_store = ItemFileStore(engine)
            metadata = _FailingSummariesMetadataStore(engine)
            tags = TagStore(engine)

            def fail_modules() -> tuple[MovieModule | TvModule, ...]:
                raise AssertionError("cold library read must not build whole media modules")

            summary_store = LibrarySummaryStore(
                engine,
                writes.run,
                fail_modules,
                lambda _target: (),
                detail_store,
                monitoring_store,
                files_store,
                metadata,
            )
            detail_service = LibraryDetailService(detail_store, monitoring_store, writes)
            file_service = ItemFileService(files_store, writes)
            profile_service = QualityProfileService(
                QualityRegistry(),
                QualityProfileStore(engine),
                writes,
                CustomFormatService(CustomFormatStore(engine), writes),
            )
            acquisition_service = cast(Any, client.app).state.runtime.acquisitions
            reads = LibraryReadModel(
                fail_modules,
                detail_service,
                file_service,
                profile_service,
                UpgradeService(
                    fail_modules,
                    file_service,
                    profile_service,
                    acquisition_service,
                    detail_service,
                ),
                acquisition_service,
                metadata,
                LocalPosterIndex(),
                tags,
                summaries=summary_store,
            )
            page = reads.library(sort="rating", descending=True)
            assert page.total == 2
            assert [row.presentation.target.key for row in page.items] == [
                "blade-runner",
                "babylon-5",
            ]
        finally:
            engine.dispose()


def test_migration_0054_backfills_summaries_on_first_read_and_downgrades_cleanly(
    tmp_path: Path,
) -> None:
    """Upgrading from 0053 installs triggers and backfills summaries on first use; downgrade stays clean."""

    from alembic import command
    from alembic.config import Config

    import solarr.storage.database as db_module

    database = tmp_path / "upgrade.db"
    config = Config()
    config.set_main_option("script_location", str(Path(db_module.__file__).with_name("migrations")))
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    command.upgrade(config, "0053_cleanup_candidate_queries")

    engine = create_library_engine(database)
    try:
        lib = LibraryStore(engine=engine)
        lib.add_movie(
            MovieRecord(
                target=LibraryTarget("movie", "legacy-film"),
                title="Legacy Film",
                aliases=(),
                year=1999,
                editions=(
                    MovieEdition(
                        MediaItem(LibraryTarget("movie", "legacy-film"), "default"), is_default=True
                    ),
                ),
                tmdb_id=999,
            )
        )
        TargetMetadataStore(engine).record(
            StoredTargetMetadata(
                LibraryTarget("movie", "legacy-film"),
                MetadataResult(
                    kind=MetadataKind.MOVIE,
                    title="Legacy Film",
                    identifiers=(MetadataIdentifier("tmdb", "999"),),
                    status="Released",
                    studio="Legacy Studio",
                ),
                "prov",
                datetime(2026, 1, 1, tzinfo=UTC),
            )
        )
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    with sqlite3.connect(database) as conn:
        assert (
            conn.execute("SELECT revision FROM library_summary_state WHERE id = 1").fetchone()[0]
            is None
        )
        assert conn.execute("SELECT COUNT(*) FROM library_summaries").fetchone()[0] == 0

    with TestClient(create_app(database, "api-secret")) as client:
        page = client.get("/api/v1/library", headers=HEADERS).json()
        assert page["total"] == 1
        assert page["items"][0]["title"] == "Legacy Film"
        assert page["items"][0]["network"] == "Legacy Studio"
        # Updating target_metadata triggers target_revisions stamp and syncs summary.
        cast(Any, client.app).state.runtime.target_metadata.record(
            StoredTargetMetadata(
                LibraryTarget("movie", "legacy-film"),
                MetadataResult(
                    kind=MetadataKind.MOVIE,
                    title="Legacy Film",
                    identifiers=(MetadataIdentifier("tmdb", "999"),),
                    status="Released",
                    studio="Updated Studio",
                ),
                "prov",
                datetime(2026, 1, 2, tzinfo=UTC),
            )
        )
        refreshed = client.get("/api/v1/library", headers=HEADERS).json()
        assert refreshed["items"][0]["network"] == "Updated Studio"

    command.downgrade(config, "0053_cleanup_candidate_queries")
    with sqlite3.connect(database) as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "library_summaries" not in tables
        assert "library_summary_state" not in tables
    command.upgrade(config, "head")


def test_sql_summary_mid_transaction_and_revision_rollback_rebuild(tmp_path: Path) -> None:
    """Mid-write reads see uncommitted changes and rollback leaves summaries clean; lower revision rebuilds."""

    database = tmp_path / "midwrite.db"
    with TestClient(create_app(database, "api-secret")) as client:
        _seed(client)
        rt = cast(Any, client.app).state.runtime
        assert rt.reads.library().total == 2

        with pytest.raises(RuntimeError, match="abort"):

            def add_then_read_then_abort() -> None:
                mid_target = LibraryTarget("movie", "in-flight")
                rt.library.add_movie(
                    MovieRecord(
                        target=mid_target,
                        title="In Flight",
                        aliases=(),
                        year=2026,
                        editions=(MovieEdition(MediaItem(mid_target, "default"), is_default=True),),
                    )
                )
                page = rt.reads.library(query="In Flight")
                assert page.total == 1
                raise RuntimeError("abort")

            rt.writes.run(add_then_read_then_abort)

        assert rt.reads.library(query="In Flight").total == 0
        assert rt.reads.library().total == 2

        # Simulate a restored backup whose summary state revision is ahead of target_revisions.
        with sqlite3.connect(database) as conn:
            conn.execute("UPDATE library_summary_state SET revision = 999999 WHERE id = 1")
            conn.execute("DELETE FROM library_summaries")

        rebuilt = rt.reads.library()
        assert rebuilt.total == 2


def test_a_multi_part_item_reads_with_its_parts_and_its_bytes_count_once(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    folder = tmp_path / "show"
    folder.mkdir()
    first, shared = folder / "1.mkv", folder / "2.mkv"
    first.write_bytes(b"x" * 10)
    shared.write_bytes(b"x" * 20)
    one = ItemFilePart(str(first), size=10)
    two = ItemFilePart(str(shared), size=20, position=1, missing=True)
    target = LibraryTarget("tv", "babylon-5")

    with TestClient(app) as client:
        _seed(client)
        runtime = app.state.runtime
        runtime.item_files.record(
            ItemFile(None, target, "s01e01", str(first), "hdtv-720p", size=30, parts=(one, two))
        )
        runtime.item_files.record(
            ItemFile(None, target, "s01e02", str(shared), "hdtv-720p", size=20)
        )
        library = client.get("/api/v1/library", headers=HEADERS, params={"kind": "series"})
        shown = client.get("/api/v1/item-files/tv/babylon-5/s01e01", headers=HEADERS)
        single = client.get("/api/v1/item-files/tv/babylon-5/s01e02", headers=HEADERS)
        media = client.get("/api/v1/library/tv/babylon-5/media", headers=HEADERS)

    assert library.json()["items"][0]["size_on_disk"] == 30
    assert shown.json()["incomplete"] is True
    assert shown.json()["parts"] == [
        {"path": str(first), "role": "primary", "size": 10, "position": 0, "missing": False},
        {"path": str(shared), "role": "primary", "size": 20, "position": 1, "missing": True},
    ]
    assert single.json()["incomplete"] is False
    assert [part["path"] for part in single.json()["parts"]] == [str(shared)]
    readings = {row["item"]: row for row in media.json()}
    # One row per item, its first part standing for it, and every part beneath.
    assert readings["s01e01"]["path"] == str(first)
    assert [part["path"] for part in readings["s01e01"]["parts"]] == [str(first), str(shared)]
    assert readings["s01e01"]["state"] == readings["s01e01"]["parts"][0]["state"]
    assert [part["path"] for part in readings["s01e02"]["parts"]] == [str(shared)]


def test_a_missing_part_adds_nothing_to_a_titles_size_on_disk(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    parts = (
        ItemFilePart(str(tmp_path / "1.mkv"), size=10),
        ItemFilePart(str(tmp_path / "2.mkv"), size=20, position=1, missing=True),
    )
    target = LibraryTarget("tv", "babylon-5")

    with TestClient(app) as client:
        _seed(client)
        app.state.runtime.item_files.record(
            ItemFile(None, target, "s01e01", parts[0].path, "hdtv-720p", size=30, parts=parts)
        )
        library = client.get("/api/v1/library", headers=HEADERS, params={"kind": "series"})

    assert library.json()["items"][0]["size_on_disk"] == 10
