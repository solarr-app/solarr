"""Identification and location as native concepts (ADR-0026 Decision 1)."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.media import EpisodeRecord, LibraryTarget, MediaItem, TvRecord
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetails, TargetDetailStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.projection import CompatResourceStore

from .conftest import downgrade_to, run_cli

_HEADERS = {"X-Api-Key": "api-secret"}


def _engine(tmp_path: Path) -> Engine:
    database = tmp_path / "library.db"
    migrate(database)
    return create_library_engine(database)


def _details(engine: Engine) -> LibraryDetailService:
    return LibraryDetailService(
        TargetDetailStore(engine), ItemMonitoringStore(engine), WriteCoordinator()
    )


def _folders(engine: Engine) -> RootFolderService:
    return RootFolderService(RootFolderStore(engine), WriteCoordinator())


def _series(key: str, *episodes: str) -> TvRecord:
    target = LibraryTarget("tv", key)
    return TvRecord(
        target,
        key.replace("-", " ").title(),
        (),
        tuple(
            EpisodeRecord(MediaItem(target, episode), 1, position)
            for position, episode in enumerate(episodes, start=1)
        ),
    )


def _mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


def _sequence(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast(list[object], value)


def _cli(database: Path, *arguments: str) -> object:
    result = run_cli("--database", str(database), *arguments)
    assert result.returncode == 0, result.stderr
    return cast(object, json.loads(result.stdout))


# ----------------------------------------------------------------------- schema


def test_a_0010_database_upgrades_and_keeps_every_row(tmp_path: Path) -> None:
    """The migration is additive: an existing library survives it intact."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    library = LibraryStore(engine=engine)
    library.add_tv(_series("show-name", "s01e01", "s01e02"))
    engine.dispose()
    downgrade_to(database, "0010_compat_resource_ids")
    with sqlite3.connect(database) as connection:
        before = connection.execute(
            "SELECT owner, target_key FROM library_targets ORDER BY id"
        ).fetchall()

    migrate(database)

    engine = create_library_engine(database)
    record = LibraryStore(engine=engine).tv_record(LibraryTarget("tv", "show-name"))
    with sqlite3.connect(database) as connection:
        after = connection.execute(
            "SELECT owner, target_key FROM library_targets ORDER BY id"
        ).fetchall()
        tables = {
            name
            for (name,) in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    assert after == before == [("tv", "show-name")]
    assert [episode.item.key for episode in record.episodes] == ["s01e01", "s01e02"]
    # A library that predates the fields answers None for them rather than
    # failing to load at all.
    assert record.tvdb_id is None
    assert {"root_folders", "target_details", "item_monitoring"} <= tables


# ------------------------------------------------------------------------ stores


def test_an_added_instant_comes_back_as_the_utc_it_was_stored_at(tmp_path: Path) -> None:
    details = _details(_engine(tmp_path))
    target = LibraryTarget("tv", "show-name")
    # Stated in another zone; the same instant is what must come back.
    stated = datetime(2026, 8, 22, 15, 13, 10, tzinfo=timezone(timedelta(hours=2)))

    details.record(TargetDetails(target, None, True, stated))

    stored = details.get(target)
    assert stored is not None
    assert stored.added == datetime(2026, 8, 22, 13, 13, 10, tzinfo=UTC)


def test_a_naive_added_instant_is_read_as_utc(tmp_path: Path) -> None:
    details = _details(_engine(tmp_path))
    target = LibraryTarget("tv", "show-name")

    details.record(TargetDetails(target, None, True, datetime(2026, 8, 22, 13, 13, 10)))  # noqa: DTZ001

    stored = details.get(target)
    assert stored is not None
    assert stored.added == datetime(2026, 8, 22, 13, 13, 10, tzinfo=UTC)


@pytest.mark.usefixtures("any_root_folder")
def test_the_most_specific_root_folder_covers_a_path(tmp_path: Path) -> None:
    folders = _folders(_engine(tmp_path))
    folders.add(RootFolder(None, "/media"))
    folders.add(RootFolder(None, "/media/tv/anime"))
    folders.add(RootFolder(None, "/media/tv"))

    assert folders.covering("/media/tv/anime/show") == "/media/tv/anime"
    assert folders.covering("/media/tv/show") == "/media/tv"
    assert folders.covering("/media/tv") == "/media/tv"
    # A neighbour whose name merely starts the same way is not underneath it.
    assert folders.covering("/media/tv-extra/show") == "/media"
    assert folders.covering("/elsewhere/show") is None


@pytest.mark.usefixtures("any_root_folder")
def test_a_directory_stays_one_folder_whatever_spelling_is_stored(tmp_path: Path) -> None:
    """A path migration 0042 could not normalize still claims its directory."""

    engine = _engine(tmp_path)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO root_folders (folder_key, path) VALUES ('/media/tv/', '/media/tv/')"
        )
    folders = _folders(engine)

    with pytest.raises(FileExistsError):
        folders.add(RootFolder(None, "/media/tv"))
    assert [folder.path for folder in folders.list()] == ["/media/tv/"]


@pytest.mark.usefixtures("any_root_folder")
def test_a_root_folder_is_projected_by_what_is_stored_under_it(tmp_path: Path) -> None:
    """A folder reaches a surface through its content, and is retired with the folder.

    Solarr's root folders are one set; the two upstream applications the
    surfaces mirror keep separate ones, and the slice 2.0 capture recorded a
    `/tv` and a `/movies` that were each id 1 on their own surface. Creating a
    folder therefore allocates nothing — recording a target under it does.
    """

    engine = _engine(tmp_path)
    folders = _folders(engine)
    details = _details(engine)
    projection = CompatResourceStore(engine)

    folders.add(RootFolder(None, "/media/tv"))
    folders.add(RootFolder(None, "/media/movies"))

    assert projection.remote_id("sonarr", "rootfolder", "/media/tv") is None

    # The targets as their own write paths leave them: one addressed by each
    # surface. Nothing here has to say which media kind either of them is.
    series = LibraryTarget("tv", "show-name")
    movie = LibraryTarget("movie", "film-name")
    projection.allocate("sonarr", "series", "tv/show-name")
    projection.allocate("radarr", "movie", "movie/film-name")

    details.record(TargetDetails(series, "/media/tv/Show", True, None, "/media/tv"))
    details.record(TargetDetails(movie, "/media/movies/Film", True, None, "/media/movies"))

    # Each surface numbers its own, so both folders come out as 1.
    assert projection.remote_id("sonarr", "rootfolder", "/media/tv") == 1
    assert projection.remote_id("radarr", "rootfolder", "/media/movies") == 1
    # And neither folder reaches the surface with nothing of its own in it.
    assert projection.remote_id("radarr", "rootfolder", "/media/tv") is None
    assert projection.remote_id("sonarr", "rootfolder", "/media/movies") is None

    folders.remove("/media/tv")

    assert projection.native_key("sonarr", "rootfolder", 1) is None
    # The retired integer stays reserved: a re-created folder gets a fresh one.
    folders.add(RootFolder(None, "/media/tv"))
    details.record(TargetDetails(series, "/media/tv/Show", True, None, "/media/tv"))
    assert projection.remote_id("sonarr", "rootfolder", "/media/tv") == 2


# --------------------------------------------------------------------------- API


def _series_body(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "key": "show-name",
        "title": "Show Name",
        "episodes": [
            {"key": "s01e01", "season": 1, "number": 1},
            {"key": "s01e02", "season": 1, "number": 2},
        ],
    }
    body.update(overrides)
    return body


def _details_of(payload: Mapping[str, object]) -> dict[str, object]:
    value = payload["details"]
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


@pytest.mark.usefixtures("any_root_folder")
def test_the_api_creates_a_series_with_its_ids_and_its_location(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    before = datetime.now(UTC).replace(microsecond=0)

    with TestClient(app) as client:
        client.post("/api/v1/root-folders", headers=_HEADERS, json={"path": "/media/tv"})
        created = client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(
                tvdb_id=280619,
                tmdb_id=63639,
                imdb_id="tt3230854",
                details={
                    "path": "/media/tv/show",
                    "monitored": True,
                    "added": "2026-08-22T13:13:10Z",
                    "root_folder": "/media/tv",
                },
                episodes=[
                    {"key": "s01e01", "season": 1, "number": 1},
                    {"key": "s01e02", "season": 1, "number": 2, "monitored": False},
                ],
            ),
        ).json()
        fetched = client.get("/api/v1/series/show-name", headers=_HEADERS).json()
        defaults = client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(key="without-ids", title="Without IDs"),
        ).json()

    assert created == fetched
    assert (created["tvdb_id"], created["tmdb_id"], created["imdb_id"]) == (
        280619,
        63639,
        "tt3230854",
    )
    assert _details_of(created) == {
        "path": "/media/tv/show",
        "monitored": True,
        "added": "2026-08-22T13:13:10Z",
        "root_folder": "/media/tv",
    }
    assert [episode["monitored"] for episode in created["episodes"]] == [True, False]
    assert (defaults["tvdb_id"], defaults["tmdb_id"], defaults["imdb_id"]) == (
        None,
        None,
        None,
    )
    default_details = _details_of(defaults)
    assert isinstance(default_details["added"], str)
    assert datetime.fromisoformat(default_details["added"]) >= before
    assert default_details["path"] is None
    assert default_details["monitored"] is True


def test_the_api_round_trips_the_locators_an_episode_is_matched_by(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(
                episodes=[
                    {
                        "key": "s01e01",
                        "season": 1,
                        "number": 1,
                        "air_date": "2024-03-01",
                        "daily_part": 2,
                    },
                    {
                        "key": "s01e02",
                        "season": 1,
                        "number": 2,
                        "absolute_numbers": [15, 16],
                        "special_absolute_numbers": [15.5],
                    },
                    {"key": "s01e03", "season": 1, "number": 3},
                ]
            ),
        ).json()
        fetched = client.get("/api/v1/series/show-name", headers=_HEADERS).json()

    episodes = [_mapping(episode) for episode in _sequence(created["episodes"])]
    assert created == fetched
    assert (episodes[0]["air_date"], episodes[0]["daily_part"]) == ("2024-03-01", 2)
    assert episodes[1]["absolute_numbers"] == [15, 16]
    assert episodes[1]["special_absolute_numbers"] == [15.5]
    assert episodes[2]["air_date"] is None
    assert (episodes[2]["absolute_numbers"], episodes[2]["special_absolute_numbers"]) == ([], [])
    assert episodes[2]["daily_part"] == 0


def test_the_api_refuses_two_episodes_claiming_one_absolute_locator(tmp_path: Path) -> None:
    """An absolute number is a locator, so a repeat is an ambiguity, not a duplicate."""

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(
                episodes=[
                    {"key": "s01e01", "season": 1, "number": 1, "absolute_numbers": [15]},
                    {"key": "s01e02", "season": 1, "number": 2, "absolute_numbers": [15]},
                ]
            ),
        )

    assert response.status_code == 422


def test_an_update_that_states_no_details_keeps_the_ones_stored(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(
                details={
                    "path": "/media/tv/show",
                    "monitored": False,
                    "added": "2020-01-01T00:00:00Z",
                },
                episodes=[
                    {"key": "s01e01", "season": 1, "number": 1, "monitored": False},
                    {"key": "s01e02", "season": 1, "number": 2},
                ],
            ),
        )
        updated = client.put(
            "/api/v1/series/show-name", headers=_HEADERS, json=_series_body(title="Renamed")
        ).json()

    details = _details_of(updated)
    assert (details["path"], details["monitored"]) == ("/media/tv/show", False)
    assert details["added"] == "2020-01-01T00:00:00Z"
    assert [episode["monitored"] for episode in updated["episodes"]] == [False, True]


def test_an_update_keeps_the_origin_country_the_provider_stated(tmp_path: Path) -> None:
    """The country is provider metadata, not part of the series body."""

    app = create_app(tmp_path / "library.db", "api-secret")
    target = LibraryTarget("tv", "show-name")

    with TestClient(app) as client:
        client.post("/api/v1/series", headers=_HEADERS, json=_series_body())
        library = app.state.runtime.library
        library.replace_tv(replace(library.tv_record(target), original_country="US"))
        response = client.put(
            "/api/v1/series/show-name", headers=_HEADERS, json=_series_body(title="Renamed")
        )

    assert response.status_code == 200
    stored = app.state.runtime.library.tv_record(target)
    assert (stored.title, stored.original_country) == ("Renamed", "US")


def test_a_removed_target_leaves_no_location_behind_for_the_next_one(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(
                details={"path": "/media/tv/show", "monitored": False},
                episodes=[
                    {"key": "s01e01", "season": 1, "number": 1, "monitored": False},
                    {"key": "s01e02", "season": 1, "number": 2},
                ],
            ),
        )
        client.delete("/api/v1/series/show-name", headers=_HEADERS)
        target = LibraryTarget("tv", "show-name")
        assert app.state.runtime.details.get(target) is None
        assert app.state.runtime.details.monitored_items(target) == {}
        recreated = client.post("/api/v1/series", headers=_HEADERS, json=_series_body()).json()

    assert _details_of(recreated)["path"] is None
    assert [episode["monitored"] for episode in recreated["episodes"]] == [True, True]


@pytest.mark.usefixtures("any_root_folder")
def test_the_api_manages_root_folders(tmp_path: Path) -> None:
    """A root folder is addressed by its path; its name is a label beside it."""

    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")

    def projected() -> list[tuple[object, ...]]:
        with sqlite3.connect(database) as connection:
            return connection.execute(
                "SELECT surface, resource, remote_id, native_key FROM compat_resource_ids"
                " ORDER BY surface, resource, remote_id"
            ).fetchall()

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/root-folders", headers=_HEADERS, json={"path": " /media/tv/ ", "name": "TV"}
        )
        unnamed = client.post(
            "/api/v1/root-folders", headers=_HEADERS, json={"path": "/media/movies", "name": "  "}
        )
        duplicate = client.post(
            "/api/v1/root-folders", headers=_HEADERS, json={"path": "/media/tv//", "name": "Again"}
        )
        blank = client.post("/api/v1/root-folders", headers=_HEADERS, json={"path": "   "})
        before_reads = projected()
        listed = client.get("/api/v1/root-folders", headers=_HEADERS).json()
        # The path's own separators address it raw and percent-encoded alike,
        # the latter being what a generated client sends.
        fetched_raw = client.get("/api/v1/root-folders//media/tv", headers=_HEADERS).json()
        fetched_encoded = client.get("/api/v1/root-folders/%2Fmedia%2Ftv", headers=_HEADERS).json()
        # A proxy that merges ``//`` strips the path's own leading separator.
        fetched_merged = client.get("/api/v1/root-folders/media/tv", headers=_HEADERS).json()
        stale_key = client.post(
            "/api/v1/root-folders", headers=_HEADERS, json={"key": "tv", "path": "/media/other"}
        )
        stale_rename = client.put(
            "/api/v1/root-folders/%2Fmedia%2Ftv", headers=_HEADERS, json={"path": "/elsewhere"}
        )
        after_reads = projected()
        renamed = client.put(
            "/api/v1/root-folders/%2Fmedia%2Ftv", headers=_HEADERS, json={"name": " Shows "}
        )
        cleared = client.put("/api/v1/root-folders//media/movies", headers=_HEADERS, json={})
        unknown_rename = client.put(
            "/api/v1/root-folders/%2Fnowhere", headers=_HEADERS, json={"name": "x"}
        )
        refused_target = client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(details={"path": "/media/tv/show", "root_folder": "/nowhere"}),
        )
        refused_read = client.get("/api/v1/series/show-name", headers=_HEADERS)
        # Typed with a trailing separator, the folder still resolves to its key.
        client.post(
            "/api/v1/series",
            headers=_HEADERS,
            json=_series_body(details={"path": "/media/tv/show", "root_folder": "/media/tv/"}),
        )
        named_target = client.get("/api/v1/series/show-name", headers=_HEADERS).json()
        # Removed through another spelling, the stored key is what is echoed.
        removed = client.delete("/api/v1/root-folders/%2Fmedia%2Ftv%2F", headers=_HEADERS)
        absent = client.get("/api/v1/root-folders/%2Fmedia%2Ftv", headers=_HEADERS)
        target = client.get("/api/v1/series/show-name", headers=_HEADERS).json()

    assert created.status_code == 201
    assert created.json() == {"id": 1, "path": "/media/tv", "name": "TV"}
    assert unnamed.json() == {"id": 2, "path": "/media/movies", "name": None}
    assert duplicate.status_code == 409
    assert "already exists" in duplicate.json()["detail"]
    assert blank.status_code == 422
    assert before_reads == after_reads == []
    assert listed == [
        {"id": 1, "path": "/media/tv", "name": "TV"},
        {"id": 2, "path": "/media/movies", "name": None},
    ]
    assert fetched_raw == fetched_encoded == fetched_merged
    assert fetched_raw == {"id": 1, "path": "/media/tv", "name": "TV"}
    # A body with the former key is refused, not read as a path with its key dropped.
    assert stale_key.status_code == stale_rename.status_code == 422
    assert renamed.json() == {"id": 1, "path": "/media/tv", "name": "Shows"}
    assert cleared.json() == {"id": 2, "path": "/media/movies", "name": None}
    assert unknown_rename.status_code == 404
    # An unknown folder is refused cleanly, before the series is written.
    assert refused_target.status_code == 404
    assert "unknown root folder" in refused_target.json()["detail"]
    assert refused_read.status_code == 404
    assert _details_of(named_target)["root_folder"] == "/media/tv"
    assert removed.json() == {"key": "/media/tv", "removed": True}
    assert absent.status_code == 404
    assert _details_of(target)["path"] == "/media/tv/show"
    assert _details_of(target)["root_folder"] is None


# --------------------------------------------------------------------------- CLI


def test_a_root_folder_the_host_cannot_file_in_is_refused_with_the_reason(
    tmp_path: Path,
) -> None:
    """Where the mistake can still be corrected, as upstream refuses it."""

    a_file = tmp_path / "file"
    a_file.touch()
    read_only = tmp_path / "read-only"
    read_only.mkdir(mode=0o500)
    media = tmp_path / "media"
    media.mkdir()
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:

        def add(path: object) -> tuple[int, object]:
            answer = client.post("/api/v1/root-folders", headers=_HEADERS, json={"path": str(path)})
            return answer.status_code, answer.json().get("detail")

        refusals = {
            "media/tv": "media/tv is not a full path; start it with /",
            f"{tmp_path}/typo": f"{tmp_path}/typo does not exist on this host",
            str(a_file): f"{a_file} is not a folder",
        }
        if os.geteuid() != 0:
            refusals[str(read_only)] = f"Solarr cannot write in {read_only}: Permission denied"
        for path, reason in refusals.items():
            assert add(path) == (422, reason)
        assert client.get("/api/v1/root-folders", headers=_HEADERS).json() == []

        assert add(media) == (201, None)
        media.rename(tmp_path / "unmounted")
        assert add(media)[0] == 409
        (tmp_path / "unmounted").rename(media)
        # Nothing is left behind, and a disk gone since is health's to report.
        assert list(media.iterdir()) == []


@pytest.mark.usefixtures("any_root_folder")
def test_the_cli_manages_root_folders_offline(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    created = _mapping(_cli(database, "root-folder", "add", "/media/tv/", "--name", "TV"))
    renamed = _mapping(_cli(database, "root-folder", "rename", "/media/tv", "--name", "Shows"))
    cleared = _mapping(_cli(database, "root-folder", "rename", "/media/tv"))
    shown = _mapping(_cli(database, "root-folder", "show", "/media/tv"))
    listed = _sequence(_cli(database, "root-folder", "list"))
    removed = _mapping(_cli(database, "root-folder", "remove", "/media/tv"))

    assert created == {"id": 1, "path": "/media/tv", "name": "TV"}
    assert renamed == {"id": 1, "path": "/media/tv", "name": "Shows"}
    assert cleared == shown == {"id": 1, "path": "/media/tv", "name": None}
    assert listed == [{"id": 1, "path": "/media/tv", "name": None}]
    assert removed == {"key": "/media/tv", "removed": True}
    assert _sequence(_cli(database, "root-folder", "list")) == []


def test_the_cli_refuses_a_timestamp_it_cannot_read(tmp_path: Path) -> None:
    result = run_cli(
        "--database",
        str(tmp_path / "library.db"),
        "movie",
        "add",
        "blade-runner",
        "--title",
        "Blade Runner",
        "--added",
        "last tuesday",
    )

    assert result.returncode == 1
    assert "expected ISO 8601" in result.stderr


def test_monitoring_is_recordable_for_a_target_the_host_knows_nothing_else_about(
    tmp_path: Path,
) -> None:
    details = _details(_engine(tmp_path))
    target = LibraryTarget("movie", "blade-runner")

    details.set_monitoring(target, monitored=False)

    assert details.get(target) == TargetDetails(target, None, False, None, None)
