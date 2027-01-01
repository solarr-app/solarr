from __future__ import annotations

import argparse
import getpass
import io
import json
import sqlite3
import subprocess
import sys
from dataclasses import replace
from email.message import Message
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Any, cast
from urllib.error import HTTPError
from urllib.request import Request

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.media import ClaimCoordinator
from solarr.storage.database import LibraryStore
from solarr_cli import CliUsageError, server
from solarr_cli.server import http_json

from .conftest import QuietHandler, enable_requests, run_cli, serve


def _run(database: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return run_cli("--database", str(database), *arguments)


def _success(database: Path, *arguments: str) -> object:
    result = _run(database, *arguments)
    assert result.returncode == 0, result.stderr
    return cast(object, json.loads(result.stdout))


def _mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


def _sequence(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast(list[object], value)


def test_neutral_parse_needs_no_database_and_shows_release_evidence() -> None:
    result = subprocess.run(
        (
            sys.executable,
            "-m",
            "solarr.cli",
            "parse",
            "Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP.torrent",
        ),
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    payload = _mapping(cast(object, json.loads(result.stdout)))
    interpretations = _sequence(payload["interpretations"])
    first = _mapping(interpretations[0])

    assert payload["input"] == "Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP.torrent"
    assert first["title"] == "Blade Runner"
    assert first["year"] == 1982
    assert first["edition"] == "Final Cut"
    assert "release_group" in first
    assert _mapping(first["quality"])["resolution"] == 1080


def test_resolve_uses_stored_context_and_returns_claimed_items(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _success(
        database,
        "movie",
        "add",
        "blade-runner",
        "--title",
        "Blade Runner",
        "--year",
        "1982",
        "--edition",
        "final-cut=Final Cut",
    )
    _success(
        database,
        "series",
        "add",
        "show-name",
        "--title",
        "Show Name",
        "--episode",
        "S01E02",
    )

    movie = _mapping(
        _success(
            database,
            "resolve",
            "Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP.torrent",
        )
    )
    series = _mapping(_success(database, "resolve", "Show.Name.S01E02.1080p.WEB-DL-GROUP"))
    movie_claim = _mapping(_sequence(movie["claims"])[0])
    series_claim = _mapping(_sequence(series["claims"])[0])

    assert movie["mode"] == "name"
    assert movie_claim["target"] == "movie/blade-runner"
    assert movie_claim["items"] == ["final-cut"]
    assert _mapping(movie_claim["interpretation"])["edition"] == "Final Cut"
    assert series_claim["target"] == "tv/show-name"
    assert series_claim["items"] == ["s01e02"]
    neutral = _mapping(_success(database, "resolve", "Blade.Runner.1982.1080p.BluRay-GROUP"))
    assert [_mapping(claim)["items"] for claim in _sequence(neutral["claims"])] == [["default"]]


def test_resolve_scope_and_path_are_exact(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _success(
        database,
        "movie",
        "add",
        "series",
        "--title",
        "Series",
        "--year",
        "2009",
    )
    _success(
        database,
        "series",
        "add",
        "series-2009",
        "--title",
        "Series 2009",
        "--episode",
        "S04E16",
    )
    _success(
        database,
        "series",
        "add",
        "total-series",
        "--title",
        "Total Series",
        "--episode",
        "S02E05",
        "--episode",
        "S02E06",
    )

    ambiguous = _mapping(_success(database, "resolve", "Series.2009.416.HDTV-LOL"))
    scoped = _mapping(
        _success(
            database,
            "resolve",
            "Series.2009.416.HDTV-LOL",
            "--target",
            "movie/series",
        )
    )
    path = _mapping(
        _success(
            database,
            "resolve-path",
            "Season 2/E05-06 - Episode Title HDTV-720p Proper",
            "--target",
            "tv/total-series",
        )
    )

    assert {_mapping(claim)["target"] for claim in _sequence(ambiguous["claims"])} == {
        "movie/series",
        "tv/series-2009",
    }
    assert [_mapping(claim)["target"] for claim in _sequence(scoped["claims"])] == ["movie/series"]
    assert path["mode"] == "path"
    path_item_sets = [_mapping(claim)["items"] for claim in _sequence(path["claims"])]
    assert path_item_sets
    assert all(items == ["s02e05", "s02e06"] for items in path_item_sets)
    assert {
        (_mapping(claim)["target"], tuple(_sequence(_mapping(claim)["items"])))
        for claim in _sequence(ambiguous["claims"])
    } == {("movie/series", ("default",)), ("tv/series-2009", ("s04e16",))}
    remastered = _mapping(
        _success(database, "resolve", "Series.2009.REMASTERED.1080p.BluRay-GROUP")
    )
    assert [
        (_mapping(claim)["target"], _mapping(claim)["items"])
        for claim in _sequence(remastered["claims"])
    ] == [("movie/series", ["default"])]


@pytest.mark.usefixtures("any_root_folder")
def test_separate_cli_invocations_manage_movie_and_series_aggregates(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    _success(database, "root-folder", "add", "/media/tv")
    movie = _success(
        database,
        "movie",
        "add",
        "blade-runner",
        "--title",
        "Blade Runner",
        "--year",
        "1982",
        "--alias",
        "Do Androids Dream of Electric Sheep",
        "--edition",
        "directors-cut=Director's Cut",
    )
    series = _success(
        database,
        "series",
        "add",
        "show-name",
        "--title",
        "Show Name",
        "--episode",
        "S01E01",
        "--episode",
        "S01E02",
        "--alias",
        "1=Show Name Season One",
        "--preferred-shape",
        "season-episode",
        "--tvdb-id",
        "280619",
        "--tmdb-id",
        "63639",
        "--imdb-id",
        "tt3230854",
        "--path",
        "/media/tv/show",
        "--root-folder",
        "/media/tv",
        "--added",
        "2026-08-22T13:13:10Z",
        "--unmonitored-episode",
        "S01E02",
    )

    assert isinstance(movie, dict) and movie["title"] == "Blade Runner"
    assert isinstance(series, dict) and series["title"] == "Show Name"
    series = cast("dict[str, object]", series)
    assert (series["tvdb_id"], series["tmdb_id"], series["imdb_id"]) == (280619, 63639, "tt3230854")
    assert series["details"] == {
        "path": "/media/tv/show",
        "monitored": True,
        "added": "2026-08-22T13:13:10Z",
        "root_folder": "/media/tv",
    }
    assert [_mapping(episode)["monitored"] for episode in _sequence(series["episodes"])] == [
        True,
        False,
    ]
    assert _success(database, "movie", "show", "blade-runner") == movie
    assert _success(database, "series", "show", "show-name") == series
    assert _success(database, "movie", "list") == [movie]
    assert _success(database, "series", "list") == [series]

    with sqlite3.connect(database) as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()
    assert journal_mode == ("wal",)


def test_cli_stores_the_locators_an_episode_is_matched_by(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    created = _mapping(
        _success(
            database,
            "series",
            "add",
            "daily-show",
            "--title",
            "Daily Show",
            "--episode",
            "S01E01",
            "--episode",
            "S01E02",
            "--episode",
            "S01E03",
            "--episode-air-date",
            "S01E03=2024-03-01",
            "--episode-air-date",
            "S01E01=2024-03-01",
            "--episode-daily-part",
            "S01E01=2",
            "--episode-absolute",
            "S01E02=15",
            "--episode-absolute",
            "S01E02=16",
            "--episode-special-absolute",
            "S01E02=15.5",
        )
    )
    episodes = [_mapping(episode) for episode in _sequence(created["episodes"])]

    assert created == _success(database, "series", "show", "daily-show")
    assert episodes[0]["air_date"] == "2024-03-01"
    assert episodes[0]["daily_part"] == 2
    assert episodes[0]["absolute_numbers"] == []
    assert episodes[1]["absolute_numbers"] == [15, 16]
    assert episodes[1]["special_absolute_numbers"] == [15.5]
    assert episodes[1]["air_date"] is None
    # An air date is what a dated release resolves by, so storing it is what
    # makes that release claimable at all.
    dated = _mapping(_success(database, "resolve", "Daily.Show.2024.03.01.Part.2.1080p.WEB-DL"))
    assert _mapping(_sequence(dated["claims"])[0])["items"] == ["s01e01"]
    assert episodes[2]["air_date"] == "2024-03-01" and episodes[2]["daily_part"] == 0
    assert [_mapping(claim)["items"] for claim in _sequence(dated["claims"])] == [["s01e01"]]
    unnumbered = _mapping(_success(database, "resolve", "Daily.Show.2024.03.01.1080p.WEB-DL"))
    assert [_mapping(claim)["items"] for claim in _sequence(unnumbered["claims"])] == [["s01e03"]]


def test_cli_absolute_locators_are_what_an_absolute_release_claims(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _success(
        database,
        "series",
        "add",
        "anime-show",
        "--title",
        "Anime Show",
        "--episode",
        "S01E02",
        "--episode-absolute",
        "S01E02=16",
        # An absolute reading wins only by declared preference (ADR-0011).
        "--preferred-shape",
        "absolute-episode",
    )

    resolved = _mapping(_success(database, "resolve", "[Group] Anime Show - 16 [1080p].mkv"))

    assert _mapping(_sequence(resolved["claims"])[0])["items"] == ["s01e02"]


def test_a_series_update_that_names_no_shape_keeps_the_stored_one(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    series = ("anime-show", "--title", "Anime Show", "--episode", "S01E01")
    _success(database, "series", "add", *series, "--preferred-shape", "absolute-episode")

    updated = _mapping(_success(database, "series", "update", *series))

    assert updated["preferred_shape"] == "absolute-episode"
    shown = _mapping(_success(database, "series", "show", "anime-show"))
    assert shown["preferred_shape"] == "absolute-episode"


def test_cli_episode_locators_are_optional_and_refuse_what_they_cannot_read(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"

    plain = _mapping(
        _success(
            database, "series", "add", "show-name", "--title", "Show Name", "--episode", "S01E01"
        )
    )
    bad_date = _run(
        database,
        "series",
        "add",
        "other-show",
        "--title",
        "Other Show",
        "--episode",
        "S01E01",
        "--episode-air-date",
        "S01E01=last tuesday",
    )
    twice = _run(
        database,
        "series",
        "add",
        "third-show",
        "--title",
        "Third Show",
        "--episode",
        "S01E01",
        "--episode-air-date",
        "S01E01=2024-03-01",
        "--episode-air-date",
        "S01E01=2024-03-02",
    )

    episode = _mapping(_sequence(plain["episodes"])[0])
    # An omitted locator behaves exactly as before it could be stated.
    assert episode["air_date"] is None
    assert (episode["absolute_numbers"], episode["special_absolute_numbers"]) == ([], [])
    assert episode["daily_part"] == 0
    assert bad_date.returncode == 1
    assert "expected YYYY-MM-DD" in bad_date.stderr
    assert twice.returncode == 1
    assert "air date is stated more than once" in twice.stderr


def test_cli_updates_complete_aggregates_and_changes_claim_resolution(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _success(
        database,
        "movie",
        "add",
        "movie",
        "--title",
        "Old Movie",
        "--year",
        "2020",
    )
    _success(
        database,
        "series",
        "add",
        "show",
        "--title",
        "Old Show",
        "--episode",
        "S01E01",
    )

    _success(
        database,
        "movie",
        "update",
        "movie",
        "--title",
        "New Movie",
        "--year",
        "2024",
        "--edition",
        "final-cut=Final Cut",
    )
    _success(
        database,
        "series",
        "update",
        "show",
        "--title",
        "New Show",
        "--episode",
        "S02E03",
    )

    store = LibraryStore(database)
    coordinator = ClaimCoordinator((store.movie_module("movie"), store.tv_module("tv")))
    movie_claims = coordinator.resolve("New.Movie.2024.Final.Cut.1080p.BluRay-GROUP")
    series_claims = coordinator.resolve("New.Show.S02E03.1080p.WEB-DL-GROUP")

    assert {item.key for claim in movie_claims for item in claim.items} == {"final-cut"}
    assert {item.key for claim in series_claims for item in claim.items} == {"s02e03"}
    assert not coordinator.resolve("Old.Movie.2020.1080p.BluRay-GROUP")
    assert not coordinator.resolve("Old.Show.S01E01.1080p.WEB-DL-GROUP")


def test_cli_series_update_keeps_the_origin_country(tmp_path: Path) -> None:
    """The CLI states no country; a replacement keeps the stored one."""

    database = tmp_path / "library.db"
    _success(database, "series", "add", "office", "--title", "The Office", "--episode", "S05E01")
    store = LibraryStore(database)
    (record,) = store.tv_records("tv")
    store.replace_tv(replace(record, original_country="US"))

    _success(database, "series", "update", "office", "--title", "The Office", "--episode", "S05E01")

    assert LibraryStore(database).tv_record(record.target).original_country == "US"


def test_cli_failures_leave_existing_records_intact_and_remove_cascades(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    original = _success(
        database,
        "movie",
        "add",
        "movie",
        "--title",
        "Movie",
        "--edition",
        "cut=First Cut",
    )
    _success(
        database,
        "series",
        "add",
        "same-key",
        "--title",
        "Series",
        "--episode",
        "S01E01",
    )

    duplicate = _run(database, "movie", "add", "movie", "--title", "Duplicate")
    invalid_update = _run(
        database,
        "movie",
        "update",
        "movie",
        "--title",
        "Broken",
        "--edition",
        "one=Same Cut",
        "--edition",
        "two=Same.Cut",
    )
    cross_kind = _run(
        database,
        "movie",
        "update",
        "same-key",
        "--title",
        "Not A Movie",
    )
    malformed = _run(
        database,
        "series",
        "update",
        "same-key",
        "--title",
        "Broken",
        "--episode",
        "episode-one",
    )
    missing = _run(database, "series", "remove", "missing")

    assert all(
        result.returncode == 1
        for result in (duplicate, invalid_update, cross_kind, malformed, missing)
    )
    assert _success(database, "movie", "show", "movie") == original
    assert isinstance(_success(database, "series", "show", "same-key"), dict)

    assert _success(database, "movie", "remove", "movie") == {
        "kind": "movie",
        "key": "movie",
        "removed": True,
    }
    assert _success(database, "series", "remove", "same-key") == {
        "kind": "series",
        "key": "same-key",
        "removed": True,
    }

    with sqlite3.connect(database) as connection:
        remaining = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "library_targets",
                "media_items",
                "movie_targets",
                "movie_title_aliases",
                "movie_editions",
                "movie_edition_aliases",
                "tv_targets",
                "tv_title_aliases",
                "tv_removed_aliases",
                "tv_episodes",
                "tv_absolute_locators",
            )
        }
    assert set(remaining.values()) == {0}


def test_cli_manages_quality_profiles_and_assignments_offline(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _success(database, "movie", "add", "blade-runner", "--title", "Blade Runner")

    definitions = _sequence(_success(database, "quality-profile", "definitions"))
    created = _mapping(
        _success(
            database,
            "quality-profile",
            "add",
            "web",
            "--name",
            "Web",
            "--group",
            "webdl-720p,webrip-720p",
            "--group",
            "webdl-1080p",
            "--cutoff",
            "webdl-720p",
            "--cutoff-score",
            "25",
            "--no-upgrades",
        )
    )
    inherited = _mapping(_success(database, "quality-profile", "assignment", "movie/blade-runner"))
    assigned = _mapping(
        _success(database, "quality-profile", "assign", "web", "--target", "movie/blade-runner")
    )
    listed = _sequence(_success(database, "quality-profile", "list"))
    in_use = _run(database, "quality-profile", "remove", "web")

    assert _mapping(definitions[0])["id"] == "unknown"
    assert created["groups"] == [["webdl-720p", "webrip-720p"], ["webdl-1080p"]]
    assert _mapping(inherited["effective"])["key"] == "default"
    assert inherited["assigned"] is None
    assert assigned["assigned"] == "web"
    assert len(listed) == 1
    assert in_use.returncode == 1
    assert "still assigned" in in_use.stderr
    assert created["cutoff"] == "webdl-720p"
    assert created["cutoff_format_score"] == 25
    assert created["upgrade_allowed"] is False
    assert _success(database, "quality-profile", "show", "web") == created
    unranked = _run(
        database,
        "quality-profile",
        "add",
        "bad",
        "--name",
        "Bad",
        "--group",
        "webdl-720p",
        "--cutoff",
        "webdl-1080p",
    )
    assert unranked.returncode == 1
    assert "which it does not rank" in unranked.stderr
    _success(database, "movie", "remove", "blade-runner")
    assert _success(database, "quality-profile", "remove", "web") == {
        "key": "web",
        "removed": True,
    }
    assert _success(database, "quality-profile", "list") == []


def test_cli_refuses_a_profile_naming_an_unknown_quality(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    failed = _run(
        database, "quality-profile", "add", "bad", "--name", "Bad", "--group", "bluray-4320p"
    )
    listed = _sequence(_success(database, "quality-profile", "list"))

    assert failed.returncode == 1
    assert "unknown quality definitions: bluray-4320p" in failed.stderr
    assert listed == []


def test_cli_manages_custom_formats_and_profile_scores_offline(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    created = _mapping(
        _success(
            database,
            "custom-format",
            "add",
            "hevc",
            "--name",
            "HEVC",
            "--specification",
            "release-title,pattern=x265,required",
            "--specification",
            "size,minimum=1,maximum=999",
        )
    )
    profile = _mapping(
        _success(
            database,
            "quality-profile",
            "add",
            "web",
            "--name",
            "Web",
            "--group",
            "webdl-1080p",
            "--score",
            "hevc=120",
            "--min-score",
            "50",
        )
    )
    listed = _sequence(_success(database, "custom-format", "list"))
    disabled = _mapping(
        _success(
            database,
            "custom-format",
            "update",
            "hevc",
            "--name",
            "HEVC",
            "--specification",
            "release-title,pattern=x265",
            "--disabled",
        )
    )
    unknown_kind = _run(
        database, "custom-format", "add", "bad", "--name", "Bad", "--specification", "vibe,x=1"
    )
    removed = _mapping(_success(database, "custom-format", "remove", "hevc"))

    specifications = _sequence(created["specifications"])
    assert _mapping(specifications[0])["required"] is True
    assert _mapping(specifications[1])["parameters"] == {"minimum": "1", "maximum": "999"}
    assert created["enabled"] is True
    assert profile["format_scores"] == {"hevc": 120}
    assert profile["min_format_score"] == 50
    assert len(listed) == 1
    assert disabled["enabled"] is False
    assert unknown_kind.returncode == 1
    assert "unknown specification kind: 'vibe'" in unknown_kind.stderr
    assert removed == {"key": "hevc", "removed": True}


def test_cli_imports_an_upstream_database_offline(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    source = _radarr_fixture(tmp_path)

    report = _mapping(_success(database, "import", "radarr", str(source)))
    again = _mapping(_success(database, "import", "radarr", str(source)))
    listed = _sequence(_success(database, "movie", "list"))

    assert report["created"] == {"movie": 1}
    # The fixture declares no root folders, and the report says so rather than
    # the import inventing one.
    assert report["notes"] == [
        {"kind": "root-folder", "detail": "the source declares no root folders", "source_id": None}
    ]
    # The second run reconciles the row the first one created.
    assert again["updated"] == {"movie": 1}
    assert len(listed) == 1


def test_cli_recovers_unmapped_records_only_when_asked(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    source = _radarr_fixture(tmp_path)
    items = json.dumps([{"id": 1, "quality": {"id": 3, "name": "WEBDL-1080p"}, "allowed": True}])
    with sqlite3.connect(source) as connection:
        connection.execute(
            "INSERT INTO QualityProfiles VALUES (1, 'Any', 3, ?, 0, 0, 1, '[]')", (items,)
        )
    _success(database, "import", "radarr", str(source))

    def lose_mappings() -> None:
        with sqlite3.connect(database) as connection:
            connection.execute("DELETE FROM import_mappings")

    lose_mappings()
    recovered = _mapping(_success(database, "import", "radarr", str(source), "--recover-unmapped"))
    lose_mappings()
    copied = _mapping(_success(database, "import", "radarr", str(source)))

    assert _mapping(recovered["updated"])["quality-profile"] == 1
    assert {
        "kind": "recovered",
        "detail": "recovered existing quality profile any for 'Any'",
        "source_id": 1,
    } in _sequence(recovered["notes"])
    # Off by default: the earlier behaviour, a further copy.
    assert _mapping(copied["created"])["quality-profile"] == 1
    assert "recovered" not in {_mapping(note)["kind"] for note in _sequence(copied["notes"])}


def test_cli_reports_an_unreadable_upstream_database(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    failed = _run(database, "import", "sonarr", str(tmp_path / "absent.db"))

    assert failed.returncode == 1
    assert "no such database" in failed.stderr


def _radarr_fixture(path: Path) -> Path:
    """The smallest Radarr database the importer will read."""

    source = path / "radarr.db"
    with sqlite3.connect(source) as connection:
        connection.executescript(
            """
            CREATE TABLE Movies (Id INTEGER PRIMARY KEY, Title TEXT, Year INTEGER,
                TmdbId INTEGER, ImdbId TEXT, Path TEXT);
            CREATE TABLE MovieFiles (Id INTEGER PRIMARY KEY, MovieId INTEGER, RelativePath TEXT,
                Size INTEGER, Quality TEXT, SceneName TEXT);
            CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT);
            CREATE TABLE QualityProfiles (Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER,
                Items TEXT, MinFormatScore INTEGER, CutoffFormatScore INTEGER,
                UpgradeAllowed INTEGER, FormatItems TEXT);
            INSERT INTO Movies VALUES (1, 'Blade Runner', 1982, 78, 'tt0083658', '/movies');
            """
        )
    return source


def test_user_passwords_are_never_command_line_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A password typed as an argument would sit in the process list and history."""

    from solarr import cli

    with pytest.raises(SystemExit):
        cli.main(["user", "add", "bob", "--role", "viewer", "--password", "hunter22"])
    assert "unrecognized arguments" in capsys.readouterr().err

    sent: list[tuple[str, str, object]] = []

    def fake_http(server: str, api_key: str, method: str, path: str, body: object = None) -> object:
        sent.append((method, path, body))
        return {"id": 1}

    prompts = iter(["typed password", "typed password", "one", "two"])
    monkeypatch.setattr(server, "http_json", fake_http)

    def prompt(_message: str) -> str:
        return next(prompts)

    monkeypatch.setattr(getpass, "getpass", prompt)
    monkeypatch.setenv("SOLARR_URL", "http://solarr.invalid")
    monkeypatch.setenv("SOLARR_API_KEY", "key")

    assert cli.main(["user", "add", "bob", "--role", "viewer"]) == 0
    assert sent == [
        (
            "POST",
            "/api/v1/users",
            {"username": "bob", "password": "typed password", "role": "viewer"},
        )
    ]
    capsys.readouterr()
    assert cli.main(["user", "add", "eve", "--role", "viewer"]) == 1
    assert "passwords do not match" in capsys.readouterr().err
    assert len(sent) == 1


def test_a_coded_server_refusal_is_said_in_the_hosts_sentence(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refusal with a coded ``detail`` prints its sentence, not a status."""

    from solarr import cli

    sent: list[str] = []

    def refuse(request: Request, timeout: float) -> object:
        sent.append(f"{request.get_method()} {request.full_url}")
        body = {
            "detail": {
                "code": "name_taken",
                "name": "Newznab",
                "message": "another indexer is already called 'Newznab'",
            }
        }
        raise HTTPError(
            request.full_url, 422, "Unprocessable", Message(), io.BytesIO(json.dumps(body).encode())
        )

    monkeypatch.setattr(server, "urlopen", refuse)
    monkeypatch.setenv("SOLARR_URL", "http://solarr.invalid")
    monkeypatch.setenv("SOLARR_API_KEY", "key")

    arguments = ["indexer", "add", "newznab", "--plugin", "org.solarr.torznab", "--name", "Newznab"]
    assert cli.main(arguments) == 1
    assert sent == ["POST http://solarr.invalid/api/v1/indexers"]
    error = capsys.readouterr().err
    assert "another indexer is already called 'Newznab'" in error
    assert "HTTP 422" not in error


@pytest.mark.parametrize(
    ("arguments", "outlasts"),
    [
        # One indexer's budget: a manual search must not give up on a slow one.
        (["release", "search", "--target", "movie/a", "--item", "default"], 30),
        # A dispatch's budget, on top of judging the release.
        (["release", "grab", "candidate-1"], 30),
        # These search and dispatch inside the request too.
        (["acquisition", "start", "--target", "movie/a", "--item", "default"], 30),
        (["acquisition", "retry", "1"], 30),
        (["upgrade"], 30),
        # A live read from the download client, under its own 30 seconds.
        (["acquisition", "download", "1"], 30),
        # --remove and --search reach the download client and indexers.
        (["blocklist", "add", "1"], 30),
        # An import reads the transfer's status; a test contacts the service.
        (["acquisition", "import", "1"], 30),
        (["indexer", "test", "key", "--plugin", "plugin"], 30),
        # A provider lookup, under its own budget.
        (["metadata", "search", "term"], 30),
        (
            [
                "library",
                "add",
                "--media-kind",
                "movie",
                "--namespace",
                "tmdb",
                "--id",
                "1",
                "--root-folder",
                "/r",
                "--profile",
                "p",
            ],
            30,
        ),
        (["library", "refresh", "movie/a"], 30),
        # Removals tell the download client, or delete many files.
        (["acquisition", "remove", "1"], 30),
        (["library", "remove", "movie/a"], 30),
        (["library", "bulk-remove", "movie/a"], 30),
        # One stat per file on a possibly slow mount.
        (["library", "media", "movie/a"], 30),
        # Every title under one write lock, possibly behind a long removal.
        (["library", "bulk-edit", "--target", "movie/a", "--monitored"], 30),
        # A save activates the plugin, which may contact its service.
        (["indexer", "add", "key", "--plugin", "plugin"], 30),
        (["notifier", "update", "key", "--plugin", "plugin"], 30),
        # Each file is read and may be analysed; many are moved or reread.
        (["manual-import", "scan", "/x"], 30),
        (["file-organization", "preview", "movie/a"], 30),
        (["file-organization", "apply", "1", "--entry", "e"], 30),
        (["file-organization", "retry", "1"], 30),
        # Joined reads, which a slow host has been seen to take seconds over.
        (["upgrade", "--wait", "900"], 899),
        (["overview"], 30),
        (["wanted"], 30),
        (["history"], 30),
        (["calendar", "--start", "2026-01-01", "--end", "2026-01-02"], 30),
        # Every title's verdict is read for a page of them.
        (["cleanup", "candidates", "1"], 30),
        # Writes, which can sit behind a long removal as bulk-edit's can.
        (["cleanup", "exclude", "movie/a"], 30),
        (["naming", "set", "movie", "--value", "a=b"], 30),
        (["settings", "set-media-analysis", "--enabled"], 30),
    ],
)
def test_a_manual_search_or_grab_waits_past_what_the_host_allows_its_plugins(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    arguments: list[str],
    outlasts: int,
) -> None:
    from solarr import cli

    waited: list[float] = []

    def answer(request: Request, timeout: float) -> io.BytesIO:
        waited.append(timeout)
        return io.BytesIO(b"[]")

    monkeypatch.setattr(server, "urlopen", answer)
    monkeypatch.setenv("SOLARR_URL", "http://solarr.invalid")
    monkeypatch.setenv("SOLARR_API_KEY", "key")
    del tmp_path

    assert cli.main(arguments) == 0, capsys.readouterr().err
    # An update reads what it keeps before saving, and neither may be cut short.
    assert len(waited) == (2 if "update" in arguments else 1)
    assert all(wait > outlasts for wait in waited)


def _answering(body: bytes) -> type[QuietHandler]:
    """A host giving every request the same bytes."""

    class Answering(QuietHandler):
        def _answer(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self._answer()

        def do_POST(self) -> None:
            self._answer()

    return Answering


def test_an_upgrade_sweep_names_what_did_not_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from solarr import cli

    # A scripted answer: tests/test_cli_operations.py owns a failed entry's real shape,
    # which this route answers with too, and a sweep needs a file below its cutoff.
    answer = [
        {"id": "7", "state": "grabbed", "message": ""},
        {"id": "8", "state": "failed", "message": "no client"},
    ]
    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(_answering(json.dumps(answer).encode())) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        assert cli.main(["upgrade"]) == 1
    printed = capsys.readouterr()
    assert json.loads(printed.out) == answer
    assert printed.err == "error: 8: no client\n"


def test_a_log_file_is_printed_byte_for_byte(
    monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    from solarr import cli

    # A log holds what it was given, and it is not this command's to repair.
    raw = b"caf\xe9 caf\xc3\xa9\n"
    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(_answering(raw)) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        assert cli.main(["diagnostics", "log-file", "solarr.txt"]) == 0
    assert capsysbinary.readouterr().out == raw


@pytest.mark.parametrize(
    "arguments", [("parse", "X"), ("diagnostics", "log-file", "solarr.txt")], ids=lambda a: a[0]
)
def test_a_closed_stdout_does_not_fail_a_command(
    monkeypatch: pytest.MonkeyPatch, arguments: tuple[str, ...]
) -> None:
    """Python leaves no stream at all for this, and a command that worked still worked."""

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(_answering(b"logged")) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        closed = subprocess.run(
            ("sh", "-c", 'exec "$0" "$@" >&-', sys.executable, "-m", "solarr.cli", *arguments),
            check=False,
            capture_output=True,
            text=True,
        )
    assert closed.returncode == 0, closed.stderr
    assert closed.stderr == ""


def _scripted_watch(answers: list[str | None]) -> type[QuietHandler]:
    """A host answering each read with one entry state, or None to drop the connection.

    "gateway" and "page" are what a reverse proxy answers while the host behind it restarts;
    "refused" is the host itself declining, with its sentence, under a gateway's status;
    "broken" is a failure that is no gateway's, with no sentence.
    """

    class Scripted(QuietHandler):
        def do_GET(self) -> None:
            state = answers.pop(0) if len(answers) > 1 else answers[0]
            if state is None:
                self.close_connection = True
                return
            status, body = {
                "gateway": (502, b"<html>Bad Gateway</html>"),
                "page": (200, b"<html>Back soon</html>"),
                "refused": (503, b'{"detail": "not now"}'),
                "broken": (500, b"<html>Oops</html>"),
                "list": (200, b"[]"),
            }.get(state, (200, json.dumps({"id": "1", "state": state, "message": ""}).encode()))
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Scripted


def test_a_watch_outlasts_a_host_that_goes_quiet_after_answering(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from solarr import cli

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    answers = ["grabbed", None, "gateway", "page", "grabbed", None, "imported"]
    with serve(_scripted_watch(answers)) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        watching = ["acquisition", "watch", "1", "--timeout", "60", "--interval", "0.01"]
        assert cli.main(watching) == 0

    printed = capsys.readouterr()
    assert [json.loads(line)["state"] for line in printed.out.splitlines()] == [
        "grabbed",
        "imported",
    ]
    # Once for each time it went quiet, however long that lasted.
    assert printed.err == "no answer from the host; still watching\n" * 2


def test_a_watch_shown_as_text_is_a_line_for_each_state_then_the_entry(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from solarr import cli

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(_scripted_watch(["grabbed", "grabbed", "imported"])) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        watching = ["acquisition", "watch", "1", "--timeout", "60", "--interval", "0.01"]
        assert cli.main([*watching, "--output", "text"]) == 0
    assert capsys.readouterr().out == "grabbed: -\nid: 1\nstate: imported\nmessage: -\n"


@pytest.mark.parametrize(
    ("first", "said"),
    [(None, "closed the connection"), ("gateway", "HTTP 502"), ("page", "Expecting value")],
)
def test_a_watch_that_never_reached_the_host_ends_at_once(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    first: str | None,
    said: str,
) -> None:
    from solarr import cli

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(_scripted_watch([first])) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        assert cli.main(["acquisition", "watch", "1", "--timeout", "60"]) == 1
    error = capsys.readouterr().err
    assert said in error
    assert "may still take effect" not in error


def test_a_watch_ends_at_an_answer_that_is_not_an_entry(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from solarr import cli

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(_scripted_watch(["list"])) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        watching = ["acquisition", "watch", "1", "--timeout", "60", "--interval", "0.01"]
        assert cli.main(watching) == 1
    assert "not an acquisition" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("answer", "said"),
    [("refused", "not now"), ("broken", "server returned HTTP 500")],
)
def test_a_watch_ends_at_a_failure_that_is_not_a_quiet_host(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: str,
    said: str,
) -> None:
    """Only a gateway's own failure stands for a host that is away, and retrying hides the rest."""

    from solarr import cli

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(_scripted_watch(["grabbed", answer])) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        watching = ["acquisition", "watch", "1", "--timeout", "60", "--interval", "0.01"]
        assert cli.main(watching) == 1
    assert capsys.readouterr().err == f"error: {said}\n"


def test_a_watch_gives_up_on_time_whatever_its_interval(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from solarr import cli

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    started = monotonic()
    with serve(_scripted_watch(["grabbed", None])) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        watching = ["acquisition", "watch", "1", "--timeout", "0.05", "--interval", "300"]
        assert cli.main(watching) == 1
    assert monotonic() - started < 60
    assert "still grabbed after 0.05 seconds" in capsys.readouterr().err


def test_a_block_whose_removal_was_refused_exits_1_and_prints_the_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from solarr import cli

    # A faked answer: only a failing store write reaches removal_error, and
    # tests/test_cli_operations.py owns the steps a real host can be made to fail.
    answer = {
        "blocked": 1,
        "failed": 0,
        "outcomes": [{"acquisition": "7", "blocked": True, "removal_error": "store is busy"}],
    }

    def respond(_request: Request, timeout: float) -> io.BytesIO:
        return io.BytesIO(json.dumps(answer).encode())

    monkeypatch.setattr(server, "urlopen", respond)
    monkeypatch.setenv("SOLARR_URL", "http://solarr.invalid")
    monkeypatch.setenv("SOLARR_API_KEY", "key")

    assert cli.main(["blocklist", "add", "7", "--remove"]) == 1
    printed = capsys.readouterr()
    assert json.loads(printed.out) == answer
    assert printed.err == "error: 7: store is busy\n"


class _Dropped(QuietHandler):
    def do_GET(self) -> None:
        self.close_connection = True

    do_POST = do_GET


class _Truncated(QuietHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "100")
        self.end_headers()
        self.wfile.write(b"[")
        self.close_connection = True

    do_POST = do_GET


@pytest.mark.parametrize("handler", [_Dropped, _Truncated])
def test_a_connection_lost_after_sending_is_said_rather_than_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    handler: type[QuietHandler],
) -> None:
    """A host restarting mid-request, which may already have acted on a change."""

    from solarr import cli

    monkeypatch.setenv("SOLARR_API_KEY", "key")
    with serve(handler) as server:
        monkeypatch.setenv("SOLARR_URL", server)
        assert cli.main(["movie", "list"]) == 1
        read = capsys.readouterr().err
        assert cli.main(["acquisition", "retry", "1"]) == 1
    change = capsys.readouterr().err
    assert "closed the connection before answering" in read
    assert "may still take effect" not in read
    assert "closed the connection before answering" in change
    assert "may still take effect" in change


def test_a_host_that_stops_answering_is_said_rather_than_a_traceback() -> None:
    """Sent and then unanswered, which may still act: not the same as unavailable."""

    released = Event()

    class Stalled(QuietHandler):
        def do_POST(self) -> None:
            released.wait(5)

    try:
        with serve(Stalled) as server, pytest.raises(CliUsageError) as refusal:
            # Private for the bound: no command's wait is short enough for a test.
            http_json(server, "key", "POST", "/api/v1/movies", timeout=0.05)
    finally:
        released.set()
    assert "did not answer within 0.05 seconds" in str(refusal.value)
    assert "may still take effect" in str(refusal.value)


def test_a_stated_instant_with_a_sub_minute_offset_is_still_that_instant(tmp_path: Path) -> None:
    added = run_cli(
        "--database",
        str(tmp_path / "solarr.db"),
        "movie",
        "add",
        "work",
        "--title",
        "Work",
        "--added",
        "2024-01-01T00:00:00+05:30:15",
    )

    assert added.returncode == 0, added.stderr
    assert json.loads(added.stdout)["details"]["added"] == "2023-12-31T18:29:45Z"


def test_offline_format_commands_know_the_hosts_media_kinds(tmp_path: Path) -> None:
    """Offline, as on a running host, a misspelled kind is refused
    rather than stored as a format judging nothing, and an update that names
    no kind keeps the format's."""

    database = tmp_path / "library.db"
    spec = ("--name", "HEVC", "--specification", "release-title,pattern=x265")

    misspelled = _run(database, "custom-format", "add", "hevc", *spec, "--media-kind", "movies")
    scoped = _mapping(
        _success(database, "custom-format", "add", "hevc", *spec, "--media-kind", "tv")
    )
    updated = _mapping(_success(database, "custom-format", "update", "hevc", *spec, "--disabled"))

    assert misspelled.returncode == 1
    assert "unknown media kind: 'movies'" in misspelled.stderr
    assert scoped["media_kinds"] == ["tv"]
    assert updated["media_kinds"] == ["tv"]
    assert updated["enabled"] is False


def test_cli_percent_encodes_resource_keys_and_guards_empty_validation_loc(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Interpolate keys with quote(..., safe='') and handle empty loc=[]."""

    from solarr import cli

    sent: list[tuple[str, str]] = []

    def fake_http(
        server: str,
        api_key: str,
        method: str,
        path: str,
        body: object = None,
        *,
        timeout: float = 10.0,
    ) -> object:
        del server, api_key, body, timeout
        sent.append((method, path))
        return {"ok": True}

    monkeypatch.setattr(server, "http_json", fake_http)
    monkeypatch.setenv("SOLARR_URL", "http://solarr.invalid")
    monkeypatch.setenv("SOLARR_API_KEY", "key")

    key = "a/b?c#d e"
    encoded = "a%2Fb%3Fc%23d%20e"
    assert cli.main(["acquisition", "show", key]) == 0
    assert cli.main(["acquisition", "history", key]) == 0
    assert cli.main(["acquisition", "import", key]) == 0
    assert cli.main(["item-file", "show", "tv/show?1/s01e01#a"]) == 0
    server.execute_server(
        argparse.Namespace(kind="plugin", kind_filter="a&b=c"),
        "http://solarr.invalid",
        "key",
    )
    assert cli.main(["custom-format", "show", key]) == 0
    assert cli.main(["movie", "show", key]) == 0
    assert cli.main(["quality-profile", "show", key]) == 0
    assert cli.main(["quality-profile", "assignment", f"movie/{key}"]) == 0

    assert sent == [
        ("GET", f"/api/v1/acquisitions/{encoded}"),
        ("GET", f"/api/v1/acquisitions/{encoded}/history"),
        ("POST", f"/api/v1/acquisitions/{encoded}/import"),
        ("GET", "/api/v1/item-files/tv/show%3F1/s01e01%23a"),
        ("GET", "/api/v1/plugins?kind=a%26b%3Dc"),
        ("GET", f"/api/v1/custom-formats/{encoded}"),
        ("GET", f"/api/v1/movies/{encoded}"),
        ("GET", f"/api/v1/quality-profiles/{encoded}"),
        ("GET", f"/api/v1/quality-profile-assignments/movie/{encoded}"),
    ]

    def refuse(request: Request, timeout: float) -> object:
        del timeout
        body = {"detail": [{"loc": [], "msg": "bad body"}]}
        raise HTTPError(
            request.full_url, 422, "Unprocessable", Message(), io.BytesIO(json.dumps(body).encode())
        )

    monkeypatch.undo()
    monkeypatch.setenv("SOLARR_URL", "http://solarr.invalid")
    monkeypatch.setenv("SOLARR_API_KEY", "key")
    monkeypatch.setattr(server, "urlopen", refuse)
    capsys.readouterr()
    assert (
        cli.main(["indexer", "add", "newznab", "--plugin", "org.solarr.torznab", "--name", "N"])
        == 1
    )
    assert "request: bad body" in capsys.readouterr().err


def test_cli_quality_profile_audiobook_domain_round_trip(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    video_default = _mapping(
        _success(
            database,
            "quality-profile",
            "add",
            "video-cli",
            "--name",
            "Video CLI",
            "--group",
            "bluray-1080p",
        )
    )
    assert video_default["domain"] == "video"

    created = _mapping(
        _success(
            database,
            "quality-profile",
            "add",
            "audio-cli",
            "--name",
            "Audio CLI",
            "--domain",
            "audiobook",
            "--group",
            "m4b-standard",
            "--group",
            "m4b-high",
        )
    )
    assert created["domain"] == "audiobook"

    updated = _mapping(
        _success(
            database,
            "quality-profile",
            "update",
            "audio-cli",
            "--name",
            "Audio CLI Updated",
            "--group",
            "m4b-high",
            "--group",
            "flac",
        )
    )
    assert updated["domain"] == "audiobook"
    assert updated["name"] == "Audio CLI Updated"

    mismatched = _run(
        database,
        "quality-profile",
        "update",
        "audio-cli",
        "--name",
        "Audio CLI Bad",
        "--domain",
        "video",
        "--group",
        "bluray-1080p",
    )
    assert mismatched.returncode == 1


def test_a_domain_default_profile_key_is_refused_for_another_domain(tmp_path: Path) -> None:
    refused = _run(
        tmp_path / "library.db",
        *("quality-profile", "add", "default", "--name", "Audio"),
        *("--domain", "audiobook", "--group", "flac"),
    )

    assert refused.returncode == 1
    assert "quality profile key 'default' is reserved" in refused.stderr


def test_an_offline_requester_is_stored_as_the_host_stores_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from solarr import cli

    database = tmp_path / "library.db"
    enable_requests(database)

    def offline(*arguments: str) -> tuple[int, Any]:
        monkeypatch.setattr(sys, "stdin", io.StringIO("correct horse\n"))
        status = cli.main(["--database", str(database), "--output", "json", *arguments])
        out = capsys.readouterr().out
        return status, json.loads(out) if status == 0 else None

    def add(name: str, role: str, *more: str) -> tuple[int, Any]:
        return offline("user", "add", name, "--role", role, "--password-stdin", *more)

    assert add("ada", "admin")[0] == 0
    assert add("eve", "viewer", "--request", "movie=1")[0] == 1
    status, sam = add("sam", "requester")
    assert status == 0
    _, kim = add("kim", "viewer")
    status, kim = offline("user", "set-role", "kim", "requester")
    assert status == 0
    _, lee = add("lee", "requester", "--request", "movie=off", "--request", "series=unlimited")

    defaults = [
        {"kind": "movie", "allowed": True, "weekly_limit": 5, "inherited": True},
        {"kind": "series", "allowed": True, "weekly_limit": 3, "inherited": True},
    ]
    assert sam["requests"] == kim["requests"] == defaults
    assert sam["uses_default_requests"] is True
    assert lee["uses_default_requests"] is False
    assert lee["requests"] == [
        {"kind": "movie", "allowed": False, "weekly_limit": 5, "inherited": False},
        {"kind": "series", "allowed": True, "weekly_limit": None, "inherited": False},
    ]
    _, listed = offline("user", "list")
    assert [user["username"] for user in listed] == ["ada", "kim", "lee", "sam"]
    with TestClient(create_app(database, "key")) as client:
        served = client.get("/api/v1/users", headers={"X-Api-Key": "key"}).json()
        # Switching audiobooks on lists its inherited host default (off).
        client.put(
            "/api/v1/media-kinds/audiobook", headers={"X-Api-Key": "key"}, json={"enabled": True}
        ).raise_for_status()
    assert served == listed

    # A former requester keeps what was chosen, and both paths say so.
    _, former = offline("user", "set-role", "lee", "viewer")
    assert former["requests"][:2] == lee["requests"]
    assert cli.main(["--database", str(database), "--output", "text", "user", "list"]) == 0
    table = capsys.readouterr().out
    assert "kept, not in use: movie off, series unlimited" in table

    status, changed = offline("user", "set-requests", "sam", "movie=off", "audiobook=2")
    assert status == 0
    assert changed["uses_default_requests"] is False
    assert changed["requests"][0] == {
        "kind": "movie",
        "allowed": False,
        "weekly_limit": 5,
        "inherited": False,
    }
    assert changed["requests"][2] == {
        "kind": "audiobook",
        "allowed": True,
        "weekly_limit": 2,
        "inherited": False,
    }

    status, changed = offline("user", "set-requests", "sam", "audiobook=off")
    assert changed["requests"][2] == {
        "kind": "audiobook",
        "allowed": False,
        "weekly_limit": 2,
        "inherited": False,
    }

    # Offline per-kind reset and bulk reset.
    status, reset_movie = offline("user", "set-requests", "sam", "--reset-kind", "movie")
    assert status == 0
    assert reset_movie["requests"][0]["inherited"] is True
    assert reset_movie["requests"][2]["inherited"] is False
    status, bulk_updated = offline(
        "user", "bulk-requests", "--user", "sam", "--user", "kim", "movie=7"
    )
    assert status == 0
    assert [u["requests"][0] for u in bulk_updated] == [
        {"kind": "movie", "allowed": True, "weekly_limit": 7, "inherited": False},
        {"kind": "movie", "allowed": True, "weekly_limit": 7, "inherited": False},
    ]
    status, bulk_reset = offline(
        "user", "bulk-requests", "--user", "sam", "--user", "kim", "--use-defaults"
    )
    assert status == 0
    assert all(u["uses_default_requests"] is True for u in bulk_reset)
    for limit in ("0", str(2**31), "1" + "0" * 30):
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        refused = cli.main(
            ["--database", str(database), "user", "set-requests", "sam", f"movie={limit}"]
        )
        said = capsys.readouterr().err
        assert refused == 1, limit
        assert "Traceback" not in said
        if limit != "0":
            assert "a weekly limit is 1 to 2147483647, or null for no limit" in said
    for server_only in (("request", "list"), ("request", "defaults")):
        assert offline(*server_only)[0] == 1
