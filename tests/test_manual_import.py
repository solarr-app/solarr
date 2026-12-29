"""Reviewed import of existing files over the native API (ADR-0047).

Every scenario copies disposable files into a temporary folder and asserts the
effect on disk and on the item file records, not only the response: the
contract is that sources survive, nothing is overwritten and a repeated
request converges instead of duplicating.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import solarr.manual_import
from solarr.api import create_app
from solarr.files import ItemFile, ItemFilePart, header_of
from solarr.media import AudiobookModule, LibraryTarget
from solarr.quality import DEFAULT_AUDIOBOOK_PROFILE
from solarr.routes.kernel import Runtime
from solarr.storage import RootFolder
from solarr_plugin_api import MetadataCredit, MetadataIdentifier, MetadataKind, MetadataResult

from .conftest import run_cli
from .test_importers import ANIME_FORMAT

HEADERS = {"X-Api-Key": "api-secret"}


def _movie(key: str, title: str, year: int) -> dict[str, Any]:
    return {
        "key": key,
        "title": title,
        "year": year,
        "editions": [{"key": "default", "is_default": True}],
    }


SERIES: dict[str, Any] = {
    "key": "show",
    "title": "Show Name",
    "episodes": [
        {"key": "s01e01", "season": 1, "number": 1},
        {"key": "s01e02", "season": 1, "number": 2},
        {"key": "s02e01", "season": 2, "number": 1},
    ],
}


class Host:
    def __init__(self, tmp_path: Path) -> None:
        self.database = tmp_path / "library.db"
        self.library = tmp_path / "library"
        self.library.mkdir()
        self.source = tmp_path / "incoming"
        self.source.mkdir()

    def start(self) -> TestClient:
        return TestClient(create_app(self.database, "api-secret", library_root=self.library))

    def write(self, relative: str, content: bytes) -> Path:
        path = self.source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path


@pytest.fixture
def host(tmp_path: Path) -> Host:
    return Host(tmp_path)


@pytest.fixture
def client(host: Host) -> Iterator[TestClient]:
    with host.start() as started:
        for body in (_movie("heat", "Heat", 1995), _movie("heat-1986", "Heat", 1986)):
            assert started.post("/api/v1/movies", headers=HEADERS, json=body).status_code == 200
        alien = _movie("alien", "Alien", 1979)
        assert started.post("/api/v1/movies", headers=HEADERS, json=alien).status_code == 200
        assert started.post("/api/v1/series", headers=HEADERS, json=SERIES).status_code == 200
        yield started


def _scan(client: TestClient, folder: Path) -> dict[str, Any]:
    response = client.get("/api/v1/manual-import", headers=HEADERS, params={"folder": str(folder)})
    assert response.status_code == 200, response.text
    return response.json()


def _by_path(scan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {file["path"]: file for file in scan["files"]}


def _run(client: TestClient, folder: Path, files: list[dict[str, Any]]) -> dict[str, Any]:
    response = client.post(
        "/api/v1/manual-import", headers=HEADERS, json={"folder": str(folder), "files": files}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _preview(client: TestClient, folder: Path, files: list[dict[str, Any]]) -> list[Any]:
    response = client.post(
        "/api/v1/manual-import/preview",
        headers=HEADERS,
        json={"folder": str(folder), "files": files},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _item_files(client: TestClient) -> list[dict[str, Any]]:
    return client.get("/api/v1/item-files", headers=HEADERS).json()


def test_a_matched_movie_is_previewed_imported_and_a_retry_changes_nothing(
    host: Host, client: TestClient
) -> None:
    source = host.write("Heat.1995.1080p.BluRay.x264-GRP.mkv", b"heat bytes")
    host.write("notes.txt", b"not media")
    expected = host.library / "Heat (1995)" / "Heat (1995).mkv"

    scan = _scan(client, host.source)
    assert scan["folder"] == str(host.source)
    assert scan["truncated"] is False
    [file] = scan["files"]
    assert file["path"] == "Heat.1995.1080p.BluRay.x264-GRP.mkv"
    assert file["size"] == len(b"heat bytes")
    assert file["match"] == "matched"
    assert [candidate["target"] for candidate in file["candidates"]] == ["movie/heat"]
    assert file["proposal"] == {
        "path": "Heat.1995.1080p.BluRay.x264-GRP.mkv",
        "target": "movie/heat",
        "item_keys": ["default"],
        "status": "ready",
        "destination": str(expected),
        "quality": "bluray-1080p",
        "reason": "",
        "warning": "",
        "destinations": [],
    }
    # Scanning and previewing write nothing.
    assert not expected.exists()
    assert _item_files(client) == []

    request = [{"path": file["path"], "target": "movie/heat", "item_keys": ["default"]}]
    outcome = _run(client, host.source, request)
    assert outcome["imported"] == 1
    assert outcome["results"][0]["status"] == "imported"
    assert outcome["results"][0]["destination"] == str(expected)
    assert expected.read_bytes() == b"heat bytes"
    assert source.read_bytes() == b"heat bytes"
    [recorded] = _item_files(client)
    assert recorded["path"] == str(expected)
    assert recorded["quality"] == "bluray-1080p"
    # A reviewed import dates the file, for RSS sync's propers.
    [stored] = cast(Any, client.app).state.runtime.item_files.list()
    assert stored.added is not None

    again = _run(client, host.source, request)
    assert again["results"][0]["status"] == "already_imported"
    assert len(_item_files(client)) == 1
    assert sorted(path.name for path in expected.parent.iterdir()) == ["Heat (1995).mkv"]
    assert _by_path(_scan(client, host.source))[file["path"]]["proposal"]["status"] == (
        "already_imported"
    )


def test_episodes_in_a_season_folder_import_under_their_season(
    host: Host, client: TestClient
) -> None:
    host.write("Show.Name.S01.1080p.WEB-DL/Show.Name.S01E01.1080p.WEB-DL.mkv", b"one")
    host.write("Show.Name.S01.1080p.WEB-DL/Show.Name.S01E02.1080p.WEB-DL.mkv", b"two")

    files = _by_path(_scan(client, host.source))
    first = files["Show.Name.S01.1080p.WEB-DL/Show.Name.S01E01.1080p.WEB-DL.mkv"]
    second = files["Show.Name.S01.1080p.WEB-DL/Show.Name.S01E02.1080p.WEB-DL.mkv"]
    assert first["match"] == second["match"] == "matched"
    assert first["candidates"][0]["item_labels"] == ["S01E01"]
    assert second["proposal"]["item_keys"] == ["s01e02"]
    # A review groups files by the section they belong to.
    group = first["candidates"][0]["group"]
    assert (group["kind"], group["number"]) == ("season", 1)
    assert second["candidates"][0]["group"] == group
    assert first["reading"] is None

    outcome = _run(
        client,
        host.source,
        [
            {"path": item["path"], "target": "tv/show", "item_keys": item["proposal"]["item_keys"]}
            for item in (first, second)
        ],
    )
    assert outcome["imported"] == 2
    season = host.library / "Show Name" / "Season 01"
    assert (season / "Show Name - S01E01.mkv").read_bytes() == b"one"
    assert (season / "Show Name - S01E02.mkv").read_bytes() == b"two"
    assert {item["item"] for item in _item_files(client)} == {"s01e01", "s01e02"}


def test_parent_folders_supply_series_and_season_after_the_filename_fails(
    host: Host, client: TestClient
) -> None:
    host.write("Show Name/S01E02.mkv", b"series folder")
    host.write("Show Name/Season 01/S01E02.mkv", b"series and season folder")
    host.write("Show Name/Season 01/02.mkv", b"season folder")

    files = _by_path(_scan(client, host.source))
    direct = files["Show Name/S01E02.mkv"]
    nested_numbered = files["Show Name/Season 01/S01E02.mkv"]
    nested = files["Show Name/Season 01/02.mkv"]

    assert direct["match"] == nested_numbered["match"] == nested["match"] == "matched"
    assert (
        direct["proposal"]["target"]
        == nested_numbered["proposal"]["target"]
        == nested["proposal"]["target"]
        == "tv/show"
    )
    assert (
        direct["proposal"]["item_keys"]
        == nested_numbered["proposal"]["item_keys"]
        == nested["proposal"]["item_keys"]
        == ["s01e02"]
    )

    series_scan = _by_path(_scan(client, host.source / "Show Name"))
    assert series_scan["S01E02.mkv"]["proposal"]["target"] == "tv/show"
    assert series_scan["Season 01/S01E02.mkv"]["proposal"]["target"] == "tv/show"
    assert series_scan["Season 01/02.mkv"]["proposal"]["item_keys"] == ["s01e02"]


def test_an_anime_season_ordinal_is_proposed_as_that_seasons_episode(
    host: Host, client: TestClient
) -> None:
    """Sonarr imports `Black Clover 2nd Season - 02` as S02E02."""

    anime = {
        "key": "black-clover",
        "title": "Black Clover",
        "preferred_shape": "absolute-episode",
        "episodes": [
            {"key": "s01e02", "season": 1, "number": 2, "absolute_numbers": [2]},
            {"key": "s02e02", "season": 2, "number": 2, "absolute_numbers": [172]},
        ],
    }
    assert client.post("/api/v1/series", headers=HEADERS, json=anime).status_code == 200
    name = "[Erai-raws] Black Clover 2nd Season - 02 [1080p CR WEB-DL AVC AAC][ABCD1234].mkv"
    host.write(name, b"bare")
    host.write(f"Black Clover/{name}", b"in the series folder")

    files = _by_path(_scan(client, host.source))

    for path in (name, f"Black Clover/{name}"):
        assert files[path]["proposal"]["target"] == "tv/black-clover"
        assert files[path]["proposal"]["item_keys"] == ["s02e02"]


def test_a_filename_match_takes_precedence_over_its_parent_folder(
    host: Host, client: TestClient
) -> None:
    host.write("Show Name/Alien.1979.mkv", b"movie")

    [file] = _scan(client, host.source)["files"]

    assert file["match"] == "matched"
    assert file["proposal"]["target"] == "movie/alien"


def test_duplicate_folder_titles_remain_ambiguous(host: Host, client: TestClient) -> None:
    duplicate = {
        "key": "show-duplicate",
        "title": "Show Name",
        "episodes": [{"key": "s01e02", "season": 1, "number": 2}],
    }
    nonviable = {
        "key": "show-nonviable",
        "title": "Show Name",
        "episodes": [{"key": "s02e01", "season": 2, "number": 1}],
    }
    assert client.post("/api/v1/series", headers=HEADERS, json=duplicate).status_code == 200
    assert client.post("/api/v1/series", headers=HEADERS, json=nonviable).status_code == 200
    host.write("Show Name/S01E02.mkv", b"ambiguous")

    [file] = _scan(client, host.source)["files"]

    assert file["match"] == "ambiguous"
    assert file["proposal"] is None
    assert [candidate["target"] for candidate in file["candidates"]] == [
        "tv/show",
        "tv/show-duplicate",
    ]


def test_a_duplicate_folder_title_is_not_guessed_from_episode_numbers(
    host: Host, client: TestClient
) -> None:
    duplicate = {
        "key": "show-duplicate",
        "title": "Show Name",
        "episodes": [{"key": "s02e01", "season": 2, "number": 1}],
    }
    assert client.post("/api/v1/series", headers=HEADERS, json=duplicate).status_code == 200
    host.write("Show Name/S01E02.mkv", b"do not guess")

    [file] = _scan(client, host.source)["files"]

    assert file["match"] == "unmatched"
    assert file["proposal"] is None


def test_a_multi_episode_file_records_every_episode_it_covers(
    host: Host, client: TestClient
) -> None:
    host.write("Show.Name.S01E01E02.720p.HDTV.mkv", b"double")

    [file] = _scan(client, host.source)["files"]
    assert file["proposal"]["item_keys"] == ["s01e01", "s01e02"]
    destination = host.library / "Show Name" / "Season 01" / "Show Name - S01E01E02.mkv"
    assert file["proposal"]["destination"] == str(destination)

    _run(
        client,
        host.source,
        [{"path": file["path"], "target": "tv/show", "item_keys": ["s01e01", "s01e02"]}],
    )
    paths = {item["item"]: item["path"] for item in _item_files(client)}
    assert paths == {"s01e01": str(destination), "s01e02": str(destination)}


def test_ambiguous_and_unmatched_files_need_a_person_and_accept_a_correction(
    host: Host, client: TestClient
) -> None:
    host.write("Heat.mkv", b"which heat")
    host.write("holiday-video.mp4", b"home movie")

    files = _by_path(_scan(client, host.source))
    ambiguous = files["Heat.mkv"]
    assert ambiguous["match"] == "ambiguous"
    assert ambiguous["proposal"] is None
    assert sorted(candidate["target"] for candidate in ambiguous["candidates"]) == [
        "movie/heat",
        "movie/heat-1986",
    ]
    unmatched = files["holiday-video.mp4"]
    assert unmatched["match"] == "unmatched"
    assert unmatched["candidates"] == []
    assert unmatched["proposal"] is None

    corrected = [
        {"path": "Heat.mkv", "target": "movie/heat-1986", "item_keys": ["default"]},
        {"path": "holiday-video.mp4", "target": "movie/alien", "item_keys": ["default"]},
    ]
    previews = _preview(client, host.source, corrected)
    assert [preview["status"] for preview in previews] == ["ready", "ready"]
    assert previews[0]["destination"] == str(host.library / "Heat (1986)" / "Heat (1986).mkv")
    assert previews[1]["destination"] == str(host.library / "Alien (1979)" / "Alien (1979).mp4")
    assert previews[1]["quality"] == "unknown"

    outcome = _run(client, host.source, corrected)
    assert [result["status"] for result in outcome["results"]] == ["imported", "imported"]
    assert (host.library / "Heat (1986)" / "Heat (1986).mkv").read_bytes() == b"which heat"


def test_an_unmatched_file_says_what_title_it_states(host: Host, client: TestClient) -> None:
    """So the title can be added from the review, by name or by folder."""

    host.write("Severance.S01E01.1080p.WEB-DL.mkv", b"one")
    host.write("Dark (2017)/Season 01/02.mkv", b"two")
    host.write("holiday-video.mp4", b"home movie")
    host.write("movies/home video.mkv", b"another")
    host.write("movies/Action/clip.mkv", b"a shelf of a shelf")
    host.write("Unsorted/Some Film (1998)/film.mkv", b"a title below a shelf")
    host.write("The.Wire/Season 1/02.mkv", b"a dotted title")

    files = _by_path(_scan(client, host.source))
    assert {path: file["reading"] for path, file in files.items()} == {
        "Severance.S01E01.1080p.WEB-DL.mkv": {"title": "Severance", "year": None},
        "Dark (2017)/Season 01/02.mkv": {"title": "Dark", "year": 2017},
        "holiday-video.mp4": None,
        "movies/home video.mkv": None,
        "movies/Action/clip.mkv": None,
        "Unsorted/Some Film (1998)/film.mkv": {"title": "Some Film", "year": 1998},
        "The.Wire/Season 1/02.mkv": {"title": "The Wire", "year": None},
    }


def test_a_selection_that_does_not_fit_the_media_layout_is_blocked(
    host: Host, client: TestClient
) -> None:
    host.write("Show.Name.S01E01.mkv", b"one")

    previews = _preview(
        client,
        host.source,
        [
            {
                "path": "Show.Name.S01E01.mkv",
                "target": "tv/show",
                "item_keys": ["s01e01", "s02e01"],
            },
            {"path": "Show.Name.S01E01.mkv", "target": "tv/show", "item_keys": ["s09e09"]},
            {"path": "Show.Name.S01E01.mkv", "target": "tv/missing", "item_keys": ["s01e01"]},
            {"path": "Show.Name.S01E01.mkv", "target": "tv/show", "item_keys": []},
            {
                "path": "Show.Name.S01E01.mkv",
                "target": "tv/show",
                "item_keys": ["s09e09", "s09e10"],
            },
        ],
    )
    assert [preview["status"] for preview in previews] == ["blocked"] * 5
    assert previews[0]["reason"] == "an episode import covers exactly one season"
    assert previews[1]["reason"] == "a chosen item is not part of this title"
    assert "not in the library" in previews[2]["reason"]
    assert previews[3]["reason"] == "choose at least one item"
    assert previews[4]["reason"] == "2 chosen items are not part of this title"


def test_unsafe_folders_are_refused(host: Host, client: TestClient) -> None:
    for folder, code in (
        ("relative/path", 422),
        ("/", 422),
        (f"{host.source}/../incoming", 422),
        (str(host.source / "missing"), 404),
    ):
        response = client.get("/api/v1/manual-import", headers=HEADERS, params={"folder": folder})
        assert response.status_code == code, folder
    host.write("file.mkv", b"x")
    response = client.get(
        "/api/v1/manual-import", headers=HEADERS, params={"folder": str(host.source / "file.mkv")}
    )
    assert response.status_code == 422


def test_unsafe_paths_are_refused_per_file_and_never_followed(
    host: Host, client: TestClient, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "Heat.1995.1080p.BluRay.mkv").write_bytes(b"outside")
    os.symlink(outside / "Heat.1995.1080p.BluRay.mkv", host.source / "Heat.1995.linked.mkv")
    os.symlink(outside, host.source / "linked-folder")
    host.write("Heat.1995.1080p.BluRay.nfo", b"text")

    # A scan follows no link, file or folder.
    assert _scan(client, host.source)["files"] == []

    def request(path: str) -> dict[str, Any]:
        return {"path": path, "target": "movie/heat", "item_keys": ["default"]}

    outcome = _run(
        client,
        host.source,
        [
            request("../outside/Heat.1995.1080p.BluRay.mkv"),
            request(str(outside / "Heat.1995.1080p.BluRay.mkv")),
            request("Heat.1995.linked.mkv"),
            request("linked-folder/Heat.1995.1080p.BluRay.mkv"),
            request("Heat.1995.1080p.BluRay.nfo"),
            request("missing.mkv"),
        ],
    )
    assert outcome["failed"] == 6
    assert [result["message"] for result in outcome["results"]] == [
        "path must stay inside the scanned folder",
        "path must be relative to the scanned folder",
        "symbolic links are not imported",
        "symbolic links are not imported",
        "source is not a media file",
        "source file no longer exists",
    ]
    assert not (host.library / "Heat (1995)").exists()
    assert _item_files(client) == []


def test_collisions_never_overwrite_and_a_partial_retry_completes(
    host: Host, client: TestClient
) -> None:
    host.write("Heat.1995.1080p.BluRay.mkv", b"new heat")
    host.write("Alien.1979.1080p.BluRay.mkv", b"alien")
    occupied = host.library / "Heat (1995)" / "Heat (1995).mkv"
    occupied.parent.mkdir(parents=True)
    occupied.write_bytes(b"someone else's file")
    files = [
        {"path": "Heat.1995.1080p.BluRay.mkv", "target": "movie/heat", "item_keys": ["default"]},
        {"path": "Alien.1979.1080p.BluRay.mkv", "target": "movie/alien", "item_keys": ["default"]},
    ]

    first = _run(client, host.source, files)
    assert [result["status"] for result in first["results"]] == ["failed", "imported"]
    assert "refusing to overwrite" in first["results"][0]["message"]
    assert occupied.read_bytes() == b"someone else's file"
    assert [item["target"] for item in _item_files(client)] == ["movie/alien"]

    occupied.unlink()
    second = _run(client, host.source, files)
    assert [result["status"] for result in second["results"]] == ["imported", "already_imported"]
    assert occupied.read_bytes() == b"new heat"
    assert sorted(item["target"] for item in _item_files(client)) == ["movie/alien", "movie/heat"]


def test_an_item_with_a_different_existing_file_is_not_replaced(
    host: Host, client: TestClient
) -> None:
    host.write("Heat.1995.720p.HDTV.mkv", b"first")
    host.write("better/Heat.1995.2160p.BluRay.mp4", b"second")
    request = {"target": "movie/heat", "item_keys": ["default"]}
    _run(client, host.source, [{"path": "Heat.1995.720p.HDTV.mkv", **request}])
    existing = host.library / "Heat (1995)" / "Heat (1995).mkv"

    outcome = _run(client, host.source, [{"path": "better/Heat.1995.2160p.BluRay.mp4", **request}])
    [result] = outcome["results"]
    assert result["status"] == "failed"
    assert result["message"].startswith(f"Heat already has a file at {existing}")
    assert existing.read_bytes() == b"first"
    assert not (host.library / "Heat (1995)" / "Heat (1995).mp4").exists()
    [recorded] = _item_files(client)
    assert recorded["path"] == str(existing)


@pytest.mark.parametrize("chosen", ["elsewhere", "own part"])
def test_an_item_of_several_files_is_not_replaced_though_its_first_file_is_gone(
    host: Host, client: TestClient, chosen: str
) -> None:
    folder = host.library / "Heat (1995)"
    folder.mkdir()
    first, second, third = (folder / name for name in ("01.mkv", "Heat (1995).mkv", "03.mkv"))
    for part in (second, third):
        part.write_bytes(part.name.encode())
    parts = tuple(
        ItemFilePart(str(path), size=10, position=position)
        for position, path in enumerate((first, second, third))
    )
    path, size = header_of(parts)
    runtime = cast(Runtime, cast(FastAPI, client.app).state.runtime)
    target = LibraryTarget("movie", "heat")
    recorded = runtime.item_files.record(
        ItemFile(None, target, "default", path, "Unknown", size=size, parts=parts)
    )
    if chosen == "elsewhere":
        host.write("Heat.1995.1080p.BluRay.mp4", b"another")
        source, name = host.source, "Heat.1995.1080p.BluRay.mp4"
    else:
        # Its bytes are at the destination already, but the item is more than it.
        source, name = folder, second.name
    request = [{"path": name, "target": "movie/heat", "item_keys": ["default"]}]

    [previewed] = _preview(client, source, request)
    [result] = _run(client, source, request)["results"]

    refusal = (
        f"Heat already has a file at {second}; remove it before importing another"
        if chosen == "elsewhere"
        # Removing what the message names would delete a part of the item.
        else "Heat already has this file as one of several"
    )
    assert (previewed["status"], previewed["reason"]) == ("blocked", refusal)
    assert (result["status"], result["message"]) == ("failed", refusal)
    assert sorted(entry.name for entry in folder.iterdir()) == ["03.mkv", "Heat (1995).mkv"]
    assert runtime.item_files.get(target, "default") == recorded


def test_a_file_already_at_its_destination_is_adopted_in_place(
    host: Host, client: TestClient
) -> None:
    folder = host.library / "Alien (1979)"
    folder.mkdir()
    in_place = folder / "Alien (1979).mkv"
    in_place.write_bytes(b"adopt me")

    [file] = _scan(client, folder)["files"]
    assert file["proposal"]["status"] == "ready"
    assert file["proposal"]["destination"] == str(in_place)

    outcome = _run(
        client, folder, [{"path": file["path"], "target": "movie/alien", "item_keys": ["default"]}]
    )
    assert outcome["results"][0]["status"] == "imported"
    assert sorted(path.name for path in folder.iterdir()) == ["Alien (1979).mkv"]
    assert in_place.read_bytes() == b"adopt me"
    assert _item_files(client)[0]["path"] == str(in_place)


def test_bytes_placed_before_an_interruption_are_adopted_after_restart(host: Host) -> None:
    source = host.write("Heat.1995.1080p.BluRay.mkv", b"interrupted")
    destination = host.library / "Heat (1995)" / "Heat (1995).mkv"
    with host.start() as first:
        heat = _movie("heat", "Heat", 1995)
        assert first.post("/api/v1/movies", headers=HEADERS, json=heat).status_code == 200
    # The state an interruption between placing and recording leaves: an
    # identical copy at the destination and no record of it.
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"interrupted")

    with host.start() as restarted:
        outcome = _run(
            restarted,
            host.source,
            [{"path": source.name, "target": "movie/heat", "item_keys": ["default"]}],
        )
        assert outcome["results"][0]["status"] == "imported"
        [recorded] = _item_files(restarted)
        assert recorded["path"] == str(destination)
    assert sorted(path.name for path in destination.parent.iterdir()) == ["Heat (1995).mkv"]
    assert source.read_bytes() == b"interrupted"


def test_a_destination_outside_every_root_is_blocked(host: Host, client: TestClient) -> None:
    host.write("Alien.1979.1080p.BluRay.mkv", b"alien")
    outside = host.library.parent / "elsewhere"
    assert (
        client.put(
            "/api/v1/movies/alien",
            headers=HEADERS,
            json={**_movie("alien", "Alien", 1979), "details": {"path": str(outside)}},
        ).status_code
        == 200
    )

    [preview] = _preview(
        client,
        host.source,
        [
            {
                "path": "Alien.1979.1080p.BluRay.mkv",
                "target": "movie/alien",
                "item_keys": ["default"],
            }
        ],
    )
    assert preview["status"] == "blocked"
    assert preview["reason"].endswith("is outside every root folder")
    assert not outside.exists()


def test_a_request_naming_one_file_twice_is_refused(host: Host, client: TestClient) -> None:
    host.write("Heat.1995.mkv", b"x")
    file = {"path": "Heat.1995.mkv", "target": "movie/heat", "item_keys": ["default"]}
    response = client.post(
        "/api/v1/manual-import",
        headers=HEADERS,
        json={"folder": str(host.source), "files": [file, {**file, "path": "./Heat.1995.mkv"}]},
    )
    assert response.status_code == 422
    assert _item_files(client) == []


def test_a_release_folder_names_a_file_whose_own_name_claims_nothing(
    host: Host, client: TestClient
) -> None:
    host.write("Heat.1995.1080p.BluRay-GRP/grp-h95.mkv", b"obfuscated")

    [file] = _scan(client, host.source)["files"]
    assert file["match"] == "matched"
    assert file["proposal"]["target"] == "movie/heat"
    assert file["proposal"]["quality"] == "bluray-1080p"
    assert file["proposal"]["destination"] == str(host.library / "Heat (1995)" / "Heat (1995).mkv")


def test_a_scan_reports_when_it_stops_at_its_bound(
    host: Host, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(solarr.manual_import, "MAX_FILES", 1)
    host.write("a/Heat.1995.mkv", b"a")
    host.write("b/Alien.1979.mkv", b"b")

    scan = _scan(client, host.source)
    assert scan["truncated"] is True
    assert [file["path"] for file in scan["files"]] == ["a/Heat.1995.mkv"]


def test_a_filesystem_that_cannot_link_is_copied_without_leaving_staged_files(
    host: Host, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = host.write("Heat.1995.1080p.BluRay.mkv", b"copied")

    def refuse(*_arguments: object, **_options: object) -> None:
        raise OSError(1, "Operation not permitted")

    monkeypatch.setattr(solarr.manual_import.os, "link", refuse)
    outcome = _run(
        client,
        host.source,
        [{"path": source.name, "target": "movie/heat", "item_keys": ["default"]}],
    )
    assert outcome["results"][0]["status"] == "imported"
    folder = host.library / "Heat (1995)"
    assert sorted(path.name for path in folder.iterdir()) == ["Heat (1995).mkv"]
    assert (folder / "Heat (1995).mkv").read_bytes() == b"copied"
    assert not os.path.samefile(source, folder / "Heat (1995).mkv")
    assert source.read_bytes() == b"copied"


def test_a_scan_reads_no_contents_and_an_import_still_refuses_different_bytes(
    host: Host, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    host.write("Heat.1995.1080p.BluRay.mkv", b"new heat")
    occupied = host.library / "Heat (1995)" / "Heat (1995).mkv"
    occupied.parent.mkdir(parents=True)
    occupied.write_bytes(b"old heat")

    def unread(*_arguments: object, **_options: object) -> bool:
        raise AssertionError("a scan compared file contents")

    with monkeypatch.context() as patched:
        patched.setattr(solarr.manual_import.filecmp, "cmp", unread)
        [file] = _scan(client, host.source)["files"]
    assert file["proposal"]["status"] == "ready"
    assert file["proposal"]["reason"] == (
        "a file already exists at the destination; it is adopted only if identical"
    )

    outcome = _run(
        client,
        host.source,
        [{"path": file["path"], "target": "movie/heat", "item_keys": ["default"]}],
    )
    assert outcome["results"][0]["status"] == "failed"
    assert occupied.read_bytes() == b"old heat"


def test_a_failed_import_leaves_no_folders_or_staged_files_behind(
    host: Host, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = host.write("Show.Name.S02E01.mkv", b"episode")
    series = host.library / "Show Name"

    def full(*_arguments: object, **_options: object) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(solarr.manual_import.os, "link", full)
        patched.setattr(solarr.manual_import, "copy_regular", full)
        failed = _run(
            client,
            host.source,
            [{"path": source.name, "target": "tv/show", "item_keys": ["s02e01"]}],
        )
    assert failed["results"][0]["message"] == "import failed: No space left on device"
    assert not series.exists()

    # A stage from another attempt is not ours to remove.
    season = series / "Season 02"
    season.mkdir(parents=True)
    stale = season / "Show Name - S02E01.mkv.0123abcd.solarr-import"
    stale.write_bytes(b"trunc")
    retried = _run(
        client, host.source, [{"path": source.name, "target": "tv/show", "item_keys": ["s02e01"]}]
    )
    assert retried["results"][0]["status"] == "imported"
    assert sorted(path.name for path in season.iterdir()) == [
        "Show Name - S02E01.mkv",
        "Show Name - S02E01.mkv.0123abcd.solarr-import",
    ]


def test_source_change_after_staging_refuses_before_publication_and_cleans_folders(
    host: Host, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = host.write("Show.Name.S02E01.mkv", b"episode")
    original_stage = solarr.manual_import._stage

    def stage_then_replace(current: Path, destination: Path) -> Path:
        staged = original_stage(current, destination)
        current.unlink()
        current.write_bytes(b"replacement")
        return staged

    monkeypatch.setattr(solarr.manual_import, "_stage", stage_then_replace)
    failed = _run(
        client,
        host.source,
        [{"path": source.name, "target": "tv/show", "item_keys": ["s02e01"]}],
    )

    assert failed["results"][0]["status"] == "failed"
    assert "source changed" in failed["results"][0]["message"]
    assert source.read_bytes() == b"replacement"
    assert not (host.library / "Show Name").exists()


def test_preview_and_import_use_the_saved_naming(host: Host, client: TestClient) -> None:
    """A reviewed import names its destination by the naming in force (ADR-0050).

    The preview a person approves and the file the import writes are the same
    path, and both follow the templates saved in Settings rather than the
    defaults.
    """

    saved = client.put(
        "/api/v1/naming/tv",
        headers=HEADERS,
        json={
            "values": {
                "season_folder": "S{season}",
                "standard_episode": "{Series.CleanTitle}.S{season:00}E{episode:00}",
            }
        },
    )
    assert saved.status_code == 200, saved.text
    path = "Show.Name.S01E01.1080p.WEB-DL.mkv"
    host.write(path, b"one")
    expected = host.library / "Show Name" / "S1" / "Show.Name.S01E01.mkv"
    request = [{"path": path, "target": "tv/show", "item_keys": ["s01e01"]}]

    [scanned] = _scan(client, host.source)["files"]
    assert scanned["proposal"]["destination"] == str(expected)
    [previewed] = _preview(client, host.source, request)
    assert previewed["status"] == "ready"
    assert previewed["destination"] == str(expected)

    outcome = _run(client, host.source, request)
    assert outcome["results"][0]["destination"] == str(expected)
    assert expected.read_bytes() == b"one"


def test_a_destination_recorded_for_a_sibling_item_is_blocked(
    host: Host, client: TestClient
) -> None:
    """Two editions a saved naming files alike cannot share one file (ADR-0050).

    A movie file template without an edition token names every edition the
    same file, so importing the same bytes as a second edition would point
    both records at one file; the preview blocks it the way a
    completed-download import refuses it.
    """

    body = _movie("blade-runner", "Blade Runner", 1982)
    body["editions"].append({"key": "final-cut", "aliases": ["Final Cut"]})
    added = client.post("/api/v1/movies", headers=HEADERS, json=body)
    assert added.status_code == 200, added.text
    saved = client.put(
        "/api/v1/naming/movie",
        headers=HEADERS,
        json={"values": {"movie_file": "{Movie Title} ({Release Year})"}},
    )
    assert saved.status_code == 200, saved.text
    path = "Blade.Runner.1982.1080p.BluRay.mkv"
    host.write(path, b"final cut")
    first = _run(
        client,
        host.source,
        [{"path": path, "target": "movie/blade-runner", "item_keys": ["final-cut"]}],
    )
    assert first["results"][0]["status"] == "imported"

    [preview] = _preview(
        client,
        host.source,
        [{"path": path, "target": "movie/blade-runner", "item_keys": ["default"]}],
    )
    assert preview["status"] == "blocked"
    assert "already the recorded file of another item of Blade Runner" in preview["reason"]
    assert "final-cut" not in preview["reason"]
    assert {item["item"] for item in _item_files(client)} == {"final-cut"}


def test_a_manual_import_after_a_sonarr_import_names_files_by_sonarrs_naming(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The imported library's next file is named by Sonarr's formats.

    Sonarr named S02E01 with TRaSH's anime format, and the next file's name
    follows it — the series year, episode title, quality, release group
    and what ffprobe reads from the file — not Solarr's
    default ``Black Clover - S02E02``. The preview reads the file as the import
    does, so the two agree.
    """

    probe = host.source.parent / "fake-ffprobe"
    probe.write_text(
        "#!/bin/sh\ncat <<'JSON'\n"
        + json.dumps(
            {
                "format": {"format_name": "matroska"},
                "streams": [
                    {"index": 0, "codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p"},
                    {
                        "index": 1,
                        "codec_type": "audio",
                        "codec_name": "aac",
                        "channels": 2,
                        "channel_layout": "stereo",
                        "tags": {"language": "jpn"},
                    },
                ],
            }
        )
        + "\nJSON\n"
    )
    probe.chmod(0o755)
    monkeypatch.setenv("SOLARR_FFPROBE", str(probe))

    show = host.library / "Black Clover (2017)"
    existing = (
        "Season 02/Black Clover (2017) - S02E01 - 171 - The Battle Begins "
        "[CR WEBDL-1080p][8bit][AVC][AAC 2.0][JA]-Erai-raws.mkv"
    )
    (show / existing).parent.mkdir(parents=True)
    (show / existing).write_bytes(b"sonarr")
    sonarr = host.source.parent / "sonarr.db"
    with sqlite3.connect(sonarr) as connection:
        connection.executescript(
            """
            CREATE TABLE Series (Id INTEGER PRIMARY KEY, Title TEXT, TitleSlug TEXT,
                Path TEXT, SeriesType INTEGER, Year INTEGER, TvdbId INTEGER);
            CREATE TABLE RootFolders (Id INTEGER PRIMARY KEY, Path TEXT);
            CREATE TABLE Episodes (Id INTEGER PRIMARY KEY, SeriesId INTEGER,
                SeasonNumber INTEGER, EpisodeNumber INTEGER, AbsoluteEpisodeNumber INTEGER,
                EpisodeFileId INTEGER, Title TEXT);
            CREATE TABLE EpisodeFiles (Id INTEGER PRIMARY KEY, SeriesId INTEGER,
                RelativePath TEXT, Size INTEGER, Quality TEXT, SceneName TEXT);
            CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT);
            CREATE TABLE QualityProfiles (Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER,
                Items TEXT, MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT);
            CREATE TABLE NamingConfig (Id INTEGER PRIMARY KEY, MultiEpisodeStyle INTEGER,
                RenameEpisodes INTEGER, StandardEpisodeFormat TEXT, DailyEpisodeFormat TEXT,
                SeasonFolderFormat TEXT, SeriesFolderFormat TEXT, AnimeEpisodeFormat TEXT,
                ReplaceIllegalCharacters INTEGER, SpecialsFolderFormat TEXT,
                ColonReplacementFormat INTEGER, CustomColonReplacementFormat TEXT);
            INSERT INTO Episodes VALUES (1, 1, 2, 1, 171, 1, 'The Battle Begins'),
                (2, 1, 2, 2, 172, NULL, 'The Knight: Part 2?');
            """
        )
        connection.execute(
            "INSERT INTO Series VALUES (1, 'Black Clover', 'black-clover', ?, 2, 2017, 331753)",
            (str(show),),
        )
        connection.execute("INSERT INTO RootFolders VALUES (1, ?)", (str(host.library),))
        connection.execute(
            "INSERT INTO EpisodeFiles VALUES (1, 1, ?, 6, ?, '')",
            (
                existing,
                (
                    '{"quality": {"id": 3, "name": "WEBDL-1080p"}, '
                    '"revision": {"version": 1, "real": 0}}'
                ),
            ),
        )
        connection.execute(
            "INSERT INTO NamingConfig VALUES (1, 5, 1, ?, ?, 'Season {season:00}', "
            "'{Series TitleYear}', ?, 1, 'Specials', 4, '')",
            (
                "{Series TitleYear} - S{season:00}E{episode:00} - {Episode CleanTitle}",
                "{Series TitleYear} - {Air-Date} - {Episode CleanTitle}",
                ANIME_FORMAT,
            ),
        )
    imported = run_cli("--database", str(host.database), "import", "sonarr", str(sonarr))
    assert imported.returncode == 0, imported.stderr
    notes = [note["detail"] for note in json.loads(imported.stdout)["notes"]]
    assert not any(note.startswith("animeEpisodeFormat:") for note in notes)

    path = "Black.Clover.S02E02.1080p.WEB.AVC-Erai-raws.mkv"
    host.write(path, b"next")
    expected = (
        show
        / "Season 02"
        / (
            "Black Clover (2017) - S02E02 - 172 - The Knight Part 2 "
            "[WEBDL-1080p][8bit][AVC][AAC 2.0][JA]-Erai-raws.mkv"
        )
    )
    request = [{"path": path, "target": "tv/black-clover", "item_keys": ["s02e02"]}]
    with host.start() as client:
        [previewed] = _preview(client, host.source, request)
        assert previewed["destination"] == str(expected), previewed
        outcome = _run(client, host.source, request)

    assert outcome["results"][0]["destination"] == str(expected)
    assert expected.read_bytes() == b"next"
    assert sorted(path.name for path in (show / "Season 02").iterdir()) == [
        (
            "Black Clover (2017) - S02E01 - 171 - The Battle Begins "
            "[CR WEBDL-1080p][8bit][AVC][AAC 2.0][JA]-Erai-raws.mkv"
        ),
        expected.name,
    ]


def test_a_reviewed_import_reads_a_file_once_and_never_under_the_write(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed read must not be tried again by the check under the host write.

    Even a file ffprobe finds no video in is imported: a person chose it (ADR-0070).
    """

    calls = host.source.parent / "ffprobe-calls"
    probe = host.source.parent / "failing-ffprobe"
    probe.write_text(
        f"#!/bin/sh\necho read >> '{calls}'\n"
        "echo 'file.mkv: Invalid data found when processing input' >&2\nexit 1\n"
    )
    probe.chmod(0o755)
    monkeypatch.setenv("SOLARR_FFPROBE", str(probe))
    host.write("Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv", b"movie")
    with host.start() as client:
        added = client.post(
            "/api/v1/movies", headers=HEADERS, json=_movie("blade-runner", "Blade Runner", 1982)
        )
        assert added.status_code == 200, added.text
        saved = client.put(
            "/api/v1/naming/movie",
            headers=HEADERS,
            json={
                "values": {"movie_file": "{Movie Title} ({Release Year}) {MediaInfo VideoCodec}"}
            },
        )
        assert saved.status_code == 200, saved.text
        outcome = _run(
            client,
            host.source,
            [
                {
                    "path": "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv",
                    "target": "movie/blade-runner",
                    "item_keys": ["default"],
                }
            ],
        )

    assert outcome["results"][0]["status"] == "imported", outcome
    assert outcome["results"][0]["destination"].endswith("Blade Runner (1982).mkv")
    assert calls.read_text().splitlines() == ["read"]


def test_manual_import_candidates_only_query_modules_whose_reader_reads_the_path(
    tmp_path: Path,
) -> None:
    """A foreign-domain module whose reader ignores video paths is never asked to claim them."""

    from solarr.manual_import import ImportableModule, ManualImportService
    from solarr.media import (
        ClaimCoordinator,
        ItemPresentation,
        LibraryTarget,
        MediaClaim,
        MediaItem,
        MovieEdition,
        MovieModule,
        MovieRecord,
        ReleaseReader,
        ReleaseReading,
        TargetEvaluation,
        TargetPresentation,
    )
    from solarr_parser import Revision

    dune_movie = LibraryTarget("movie", "dune-2021")
    dune_book = LibraryTarget("audiobook", "dune")
    movie_module = MovieModule(
        "movie",
        (
            MovieRecord(
                dune_movie,
                "Dune",
                (),
                2021,
                (MovieEdition(MediaItem(dune_movie, "default"), is_default=True),),
            ),
        ),
    )

    class _CountingAudiobookReader:
        def __init__(self) -> None:
            self.path_calls: list[str] = []

        @property
        def domain(self) -> str:
            return "audiobook"

        def parse_title(self, title: str) -> ReleaseReading | None:
            del title
            return None

        def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
            del release_value
            return ()

        def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]:
            self.path_calls.append(path)
            if path.casefold().endswith(".m4b"):
                return (ReleaseReading(path, "unknown", Revision(), (), None, None, path),)
            return ()

        def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
            del release_value
            return ()

        def parse_with_context(
            self, release_value: str, context: object
        ) -> tuple[ReleaseReading, ...]:
            del release_value, context
            return ()

        def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]:
            del context
            return self.parse_path_candidates(path)

        def release_group(self, title: str) -> str | None:
            del title
            return None

    class _AudiobookStub:
        def __init__(self) -> None:
            self._reader = _CountingAudiobookReader()
            self.claims_calls: list[TargetEvaluation] = []

        @property
        def owner(self) -> str:
            return "audiobook"

        @property
        def reader(self) -> ReleaseReader:
            return self._reader

        @property
        def feed_categories(self) -> tuple[int, ...]:
            return (3030,)

        def targets(self) -> tuple[LibraryTarget, ...]:
            return (dune_book,)

        def possible_targets(
            self, release_value: str, neutral: tuple[ReleaseReading, ...]
        ) -> tuple[LibraryTarget, ...]:
            if not neutral:
                return ()
            return (dune_book,) if "dune" in release_value.casefold() else ()

        def parser_context(self, target: LibraryTarget) -> object:
            del target
            return "Dune"

        def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
            del target
            return (MediaItem(dune_book, "default"),)

        def claims(
            self, evaluation: TargetEvaluation, interpretations: tuple[ReleaseReading, ...]
        ) -> frozenset[MediaClaim]:
            self.claims_calls.append(evaluation)
            return frozenset(
                MediaClaim(evaluation.target, reading, (MediaItem(dune_book, "default"),))
                for reading in interpretations
            )

        def select(
            self, target: LibraryTarget, claims: frozenset[MediaClaim]
        ) -> tuple[MediaClaim, ...]:
            del target
            return tuple(claims)

        def presentation(self, target: LibraryTarget) -> TargetPresentation:
            del target
            item = MediaItem(dune_book, "default")
            return TargetPresentation(
                dune_book,
                "audiobook",
                "Dune",
                "dune",
                None,
                (ItemPresentation(item, "Dune", (0,)),),
            )

        def presentations(self) -> tuple[TargetPresentation, ...]:
            return (self.presentation(dune_book),)

    audiobook_module = _AudiobookStub()
    modules: dict[str, ImportableModule] = {
        "movie": cast(ImportableModule, movie_module),
        "audiobook": cast(ImportableModule, audiobook_module),
    }
    coordinator = ClaimCoordinator(tuple(modules.values()))

    candidates = ManualImportService._candidates(
        coordinator, modules, tmp_path, "Dune.2021.1080p.BluRay.x264-GRP.mkv"
    )

    assert [candidate.target for candidate in candidates] == [dune_movie]
    assert audiobook_module.claims_calls == []
    # Each view is parsed once per domain (no redundant pre-parse pass).
    assert audiobook_module._reader.path_calls == ["Dune.2021.1080p.BluRay.x264-GRP.mkv"]


def test_manual_import_handles_non_video_candidates_and_readings(tmp_path: Path) -> None:
    """Non-video manual-import candidates and readings flow as ReleaseReading without TypeError."""

    from solarr.manual_import import ImportableModule, ImportRequest, ManualImportService
    from solarr.media import (
        ClaimCoordinator,
        ItemPresentation,
        LibraryTarget,
        MediaClaim,
        MediaItem,
        ReleaseReader,
        ReleaseReading,
        TargetEvaluation,
        TargetPresentation,
    )
    from solarr_parser import Revision

    dune_book = LibraryTarget("audiobook", "frank-herbert-dune")
    book_item = MediaItem(dune_book, "book")

    class _AudiobookReader:
        @property
        def domain(self) -> str:
            return "audiobook"

        def parse_title(self, title: str) -> ReleaseReading | None:
            if not title.casefold().endswith(".m4b"):
                return None
            return ReleaseReading(
                title,
                "m4b-128",
                Revision(),
                (),
                "AUDIOGRP",
                "Unabridged",
                detail=("book", title),
            )

        def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
            reading = self.parse_title(release_value)
            return () if reading is None else (reading,)

        def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]:
            return self.parse_candidates(Path(path).name)

        def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
            del release_value
            return ()

        def parse_with_context(
            self, release_value: str, context: object
        ) -> tuple[ReleaseReading, ...]:
            del context
            return self.parse_candidates(release_value)

        def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]:
            del context
            return self.parse_path_candidates(path)

        def release_group(self, title: str) -> str | None:
            del title
            return None

    class _AudiobookModule:
        def __init__(self) -> None:
            self._reader = _AudiobookReader()

        @property
        def owner(self) -> str:
            return "audiobook"

        @property
        def reader(self) -> ReleaseReader:
            return self._reader

        def targets(self) -> tuple[LibraryTarget, ...]:
            return (dune_book,)

        def possible_targets(
            self, release_value: str, neutral: tuple[ReleaseReading, ...]
        ) -> tuple[LibraryTarget, ...]:
            del release_value
            return (dune_book,) if neutral else ()

        def parser_context(self, target: LibraryTarget) -> object:
            del target
            return None

        def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
            del target
            return (book_item,)

        def claims(
            self, evaluation: TargetEvaluation, interpretations: tuple[ReleaseReading, ...]
        ) -> frozenset[MediaClaim]:
            return frozenset(
                MediaClaim(evaluation.target, reading, (book_item,)) for reading in interpretations
            )

        def select(
            self, target: LibraryTarget, claims: frozenset[MediaClaim]
        ) -> tuple[MediaClaim, ...]:
            del target
            return tuple(claims)

        def presentation(self, target: LibraryTarget) -> TargetPresentation:
            del target
            return TargetPresentation(
                dune_book,
                "audiobook",
                "Dune",
                "dune",
                None,
                (ItemPresentation(book_item, "Dune", (0,)),),
            )

        def presentations(self) -> tuple[TargetPresentation, ...]:
            return (self.presentation(dune_book),)

    module = cast(ImportableModule, _AudiobookModule())
    modules = {"audiobook": module}
    coordinator = ClaimCoordinator((module,))
    relative = "Frank Herbert - Dune.m4b"

    candidates = ManualImportService._candidates(coordinator, modules, tmp_path, relative)
    assert [candidate.target for candidate in candidates] == [dune_book]
    assert candidates[0].item_keys == ("book",)

    reading = ManualImportService._reading(
        module, tmp_path, ImportRequest(relative, dune_book, ("book",))
    )
    assert reading is not None
    assert reading.quality_definition_id == "m4b-128"
    assert reading.detail == ("book", relative)


def test_folder_claims_parses_each_folder_once_per_domain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Movie and TV share the 'video' reader domain, so a folder is parsed once, not twice."""

    from solarr.manual_import import ImportableModule, _folder_claims
    from solarr.media import (
        DEFAULT_VIDEO_READER,
        ClaimCoordinator,
        EpisodeRecord,
        LibraryTarget,
        MediaItem,
        MovieEdition,
        MovieModule,
        MovieRecord,
        TvModule,
        TvRecord,
    )

    show = LibraryTarget("tv", "show-name")
    film = LibraryTarget("movie", "other-film")
    tv_module = TvModule(
        "tv",
        (TvRecord(show, "Show Name", (), (EpisodeRecord(MediaItem(show, "s01e02"), 1, 2),)),),
    )
    movie_module = MovieModule(
        "movie",
        (
            MovieRecord(
                film,
                "Other Film",
                (),
                2020,
                (MovieEdition(MediaItem(film, "default"), is_default=True),),
            ),
        ),
    )
    modules: dict[str, ImportableModule] = {
        "movie": cast(ImportableModule, movie_module),
        "tv": cast(ImportableModule, tv_module),
    }
    coordinator = ClaimCoordinator(tuple(modules.values()))

    parsed_folders: list[str] = []
    original = DEFAULT_VIDEO_READER.parse_candidates

    def counting(release_value: str) -> tuple[Any, ...]:
        parsed_folders.append(release_value)
        return original(release_value)

    monkeypatch.setattr(DEFAULT_VIDEO_READER, "parse_candidates", counting)

    claims = _folder_claims(coordinator, modules, tmp_path, "Show Name/Season 01/02.mkv")

    assert {claim.target for claim in claims} == {show}
    assert parsed_folders.count("Show Name") == 1


def test_an_audiobook_takes_no_video_and_files_under_its_whole_folder(
    host: Host, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    switched = client.put("/api/v1/media-kinds/audiobook", headers=HEADERS, json={"enabled": True})
    assert switched.status_code == 200, switched.text
    runtime = cast(Runtime, cast(FastAPI, client.app).state.runtime)
    runtime.profiles.add(DEFAULT_AUDIOBOOK_PROFILE)
    runtime.root_folders.add(RootFolder(None, str(host.library)))
    folder = host.library / "Frank Herbert" / "Dune"
    added = runtime.library_writes.add_audiobook(
        MetadataResult(
            MetadataKind.AUDIOBOOK,
            "Dune",
            (MetadataIdentifier("audible", "com:B002V1OF70"),),
            credits=(MetadataCredit("author", "Frank Herbert"),),
        ),
        owner="audiobook",
        provider_instance_key="audible",
        refreshed=datetime(2026, 1, 1, tzinfo=UTC),
        root_folder_key=str(host.library),
        profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
        path=str(folder),
    )
    host.write("Dune.mkv", b"a film")
    chosen = [
        {
            "path": "Dune.mkv",
            "target": f"audiobook/{added.target.key}",
            "item_keys": ["default"],
        }
    ]

    [refused] = _preview(client, host.source, chosen)
    assert refused["status"] == "blocked"
    assert refused["reason"] == "this title does not take .mkv files"

    # No suffix is both a video's and a book's, so the folder a book is filed
    # under is only reached by letting it take this one.
    monkeypatch.setattr(AudiobookModule, "content_suffixes", frozenset({".mkv"}))
    [preview] = _preview(client, host.source, chosen)
    assert preview["destination"] == str(folder / "Dune.mkv")
