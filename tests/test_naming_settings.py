"""Configured naming names future folders and imports, and only those.

Driven over the native API the settings page uses, against a host with a
metadata provider, an indexer and a download client, so every claim is about
a real add and a real import rather than about the renderer in isolation: the
saved templates are validated before storage, survive a restart, name the
next target folder and the next imported file exactly as the preview said,
and never move a file or folder that already exists.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.media import LibraryTarget

from .conftest import pipeline_plugins
from .test_acquisition import _build_pipeline

HEADERS = {"X-Api-Key": "api-secret"}
PROFILE: dict[str, Any] = {"key": "hd", "name": "HD", "groups": [["bluray-1080p"]]}


def _configure(client: TestClient, library: Path, downloads: Path) -> None:
    writes: tuple[tuple[str, dict[str, Any]], ...] = (
        ("/api/v1/quality-profiles", PROFILE),
        ("/api/v1/root-folders", {"path": str(library)}),
        (
            "/api/v1/metadata-providers",
            {
                "key": "controlled",
                "name": "Controlled",
                "plugin_id": "test.controlled-metadata",
                "configuration": {},
            },
        ),
        (
            "/api/v1/indexers",
            {
                "key": "indexer",
                "name": "Controlled indexer",
                "plugin_id": "example.pipeline.indexer",
                "configuration": {"endpoint": "http://controlled.invalid", "protocol": "torrent"},
            },
        ),
        (
            "/api/v1/download-clients",
            {
                "key": "client",
                "name": "Client",
                "plugin_id": "example.pipeline.client",
                "configuration": {"directory": str(downloads)},
            },
        ),
    )
    for path, body in writes:
        answered = client.post(path, headers=HEADERS, json=body)
        assert answered.status_code in (200, 201), answered.text


@pytest.fixture
def host(tmp_path: Path) -> Iterator[tuple[TestClient, Path]]:
    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    app = create_app(
        tmp_path / "library.db", "api-secret", library_root=library, plugins=pipeline_plugins()
    )
    with TestClient(app) as started:
        _configure(started, library, tmp_path / "downloads")
        yield started, library


def _scheme(client: TestClient, owner: str) -> dict[str, Any]:
    read = client.get("/api/v1/naming", headers=HEADERS)
    assert read.status_code == 200, read.text
    return next(scheme for scheme in read.json()["schemes"] if scheme["owner"] == owner)


def _values(scheme: dict[str, Any]) -> dict[str, str]:
    return {field["key"]: field["value"] for field in scheme["fields"]}


def _examples(scheme: dict[str, Any]) -> dict[str, str]:
    return {example["key"]: example["path"] for example in scheme["examples"]}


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
    detail = client.get(f"/api/v1/library/{added.json()['target']}", headers=HEADERS)
    assert detail.status_code == 200, detail.text
    return detail.json()


def _grab(client: TestClient, target: str, item: str) -> str:
    started = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": [item]}
    )
    assert started.status_code == 201, started.text
    assert started.json()["state"] == "grabbed", started.text
    return started.json()["id"]


def _import(client: TestClient, acquisition: str) -> Path:
    imported = client.post(f"/api/v1/acquisitions/{acquisition}/import", headers=HEADERS)
    assert imported.status_code == 200, imported.text
    assert imported.json()["state"] == "imported", imported.text
    return Path(imported.json()["files"][0])


def test_an_untouched_host_offers_the_pre_configuration_names(
    host: tuple[TestClient, Path],
) -> None:
    client, _library = host
    movie = _scheme(client, "movie")
    tv = _scheme(client, "tv")

    assert _values(movie) == {
        "movie_folder": "{Movie Title}{ (Release Year)}",
        "movie_file": "{Movie Title}{ (Release Year)}{ - Edition Key}",
        "replace_illegal_characters": "no",
        "colon_replacement": "delete",
    }
    assert _values(tv)["standard_episode"] == "{Series Title} - S{season:00}E{episode:00}"
    assert _values(tv)["multi_episode_style"] == "repeat"
    # Examples are exact, sanitized destinations below the root folder: the
    # colon and question mark of the sample title are gone, the accent kept.
    assert _examples(movie)["movie"] == (
        "The Amélie Heist Part 2 (2010)/The Amélie Heist Part 2 (2010).mkv"
    )
    assert _examples(tv)["multi_episode"] == (
        "The Séries Part 2 (2010)/Season 01/The Séries Part 2 - S01E01E02E03.mkv"
    )
    tokens = {
        field["key"]: [token["name"] for token in field["tokens"]] for field in movie["fields"]
    }
    assert "Edition Tags" in tokens["movie_file"]
    assert "Edition Tags" not in tokens["movie_folder"]


def test_an_import_is_named_by_the_file_it_imports(host: tuple[TestClient, Path]) -> None:
    """Quality, release group and character settings name the import.

    The preview names its sample file; the real import names the release it
    grabbed (``Blade.Runner.1982.1080p.BluRay.x264-GRP``), as upstream does.
    """

    client, _library = host
    changes = {
        "movie_file": "{Movie Title} ({Release Year}) [{Quality Full}]{-Release Group}",
        "replace_illegal_characters": "yes",
        "colon_replacement": "smart",
    }
    preview = client.post("/api/v1/naming/movie/preview", headers=HEADERS, json={"values": changes})
    assert preview.status_code == 200, preview.text
    assert preview.json()["problems"] == {}
    assert _examples(preview.json())["movie"] == (
        "The Amélie Heist - Part 2! (2010)/"
        "The Amélie Heist - Part 2! (2010) [Bluray-1080p Proper]-EVOLVE.mkv"
    )
    saved = client.put("/api/v1/naming/movie", headers=HEADERS, json={"values": changes})
    assert saved.status_code == 200, saved.text

    detail = _add(client, "movie", "tmdb", "78")
    imported = _import(client, _grab(client, detail["target"], detail["items"][0]["key"]))
    assert imported.name == "Blade Runner (1982) [Bluray-1080p]-GRP.mkv"


def test_saved_naming_names_the_next_movie_folder_and_import_exactly_as_previewed(
    host: tuple[TestClient, Path],
) -> None:
    client, library = host
    changes = {
        "movie_folder": "{Movie.Title}.{Release Year}",
        "movie_file": "{Movie Title} ({Release Year}) [tmdb-{TmdbId}]",
    }
    preview = client.post("/api/v1/naming/movie/preview", headers=HEADERS, json={"values": changes})
    assert preview.status_code == 200, preview.text
    assert preview.json()["problems"] == {}
    assert _examples(preview.json())["movie"] == (
        "The.Amélie.Heist.Part.2.2010/The Amélie Heist Part 2 (2010) [tmdb-12345].mkv"
    )
    # A preview stores nothing.
    assert _values(_scheme(client, "movie"))["movie_folder"] == "{Movie Title}{ (Release Year)}"

    saved = client.put("/api/v1/naming/movie", headers=HEADERS, json={"values": changes})
    assert saved.status_code == 200, saved.text
    assert _values(saved.json()) == {
        **changes,
        "replace_illegal_characters": "no",
        "colon_replacement": "delete",
    }

    detail = _add(client, "movie", "tmdb", "78")
    assert detail["details"]["path"] == str(library / "Blade.Runner.1982")
    imported = _import(client, _grab(client, detail["target"], detail["items"][0]["key"]))
    assert imported == library / "Blade.Runner.1982" / "Blade Runner (1982) [tmdb-78].mkv"
    assert imported.is_file()


def test_saving_naming_moves_nothing_that_already_exists(
    host: tuple[TestClient, Path],
) -> None:
    client, library = host
    detail = _add(client, "movie", "tmdb", "78")
    before = _import(client, _grab(client, detail["target"], detail["items"][0]["key"]))
    assert before == library / "Blade Runner (1982)" / "Blade Runner (1982).mkv"

    saved = client.put(
        "/api/v1/naming/movie",
        headers=HEADERS,
        json={
            "values": {
                "movie_folder": "{Movie CleanTitle}",
                "movie_file": "{Movie TitleThe} {Release Year}",
            }
        },
    )
    assert saved.status_code == 200, saved.text

    assert before.is_file()
    after = client.get(f"/api/v1/library/{detail['target']}", headers=HEADERS).json()
    assert after["details"]["path"] == detail["details"]["path"]
    assert after["items"][0]["file"]["path"] == str(before)
    assert sorted(path.relative_to(library) for path in library.rglob("*")) == [
        Path("Blade Runner (1982)"),
        Path("Blade Runner (1982)/Blade Runner (1982).mkv"),
    ]


def test_a_transfer_grabbed_before_a_save_imports_under_the_saved_naming(
    host: tuple[TestClient, Path],
) -> None:
    client, library = host
    detail = _add(client, "series", "tvdb", "81189")
    acquisition = _grab(client, detail["target"], detail["items"][1]["key"])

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

    imported = _import(client, acquisition)
    assert imported == library / "Breaking Bad (2008)" / "S1" / "Breaking.Bad.S01E02.mkv"


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"movie_file": "{Movie Title} {Original Title}"}, "movie_file", "unsupported token"),
        ({"movie_file": "{Movie Title}: {Release Year}"}, "movie_file", "unsafe in a path"),
        ({"movie_folder": "../{Movie Title}"}, "movie_folder", "unsafe in a path"),
        ({"movie_folder": "{Movie Title"}, "movie_folder", "unmatched brace"),
        ({"movie_folder": "   "}, "movie_folder", "must not be empty"),
        ({"movie_file": "{Movie Title}"}, "movie_file", "release year"),
        ({"movie_folder": "{Release Year}"}, "movie_folder", "movie title"),
    ],
)
def test_unsafe_or_unknown_templates_are_refused_before_anything_is_stored(
    host: tuple[TestClient, Path], changes: dict[str, str], field: str, message: str
) -> None:
    client, _library = host
    preview = client.post("/api/v1/naming/movie/preview", headers=HEADERS, json={"values": changes})
    assert preview.status_code == 200, preview.text
    assert message in preview.json()["problems"][field]
    assert preview.json()["examples"] == []

    refused = client.put("/api/v1/naming/movie", headers=HEADERS, json={"values": changes})
    assert refused.status_code == 422, refused.text
    assert message in refused.json()["detail"]
    assert _values(_scheme(client, "movie"))["movie_file"] == (
        "{Movie Title}{ (Release Year)}{ - Edition Key}"
    )


def test_unknown_settings_and_owners_are_refused(host: tuple[TestClient, Path]) -> None:
    client, _library = host
    assert (
        client.put(
            "/api/v1/naming/movie", headers=HEADERS, json={"values": {"episode_file": "x"}}
        ).status_code
        == 422
    )
    assert (
        client.put("/api/v1/naming/music", headers=HEADERS, json={"values": {}}).status_code == 404
    )
    assert client.get("/api/v1/naming").status_code == 401


def test_saved_naming_survives_a_restart(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    changes = {"multi_episode_style": "prefixed_range", "season_folder": "Season {season}"}
    with TestClient(create_app(database, "api-secret", plugins=pipeline_plugins())) as first:
        saved = first.put("/api/v1/naming/tv", headers=HEADERS, json={"values": changes})
        assert saved.status_code == 200, saved.text
    with TestClient(create_app(database, "api-secret", plugins=pipeline_plugins())) as second:
        values = _values(_scheme(second, "tv"))
        examples = _examples(_scheme(second, "tv"))
    assert {key: values[key] for key in changes} == changes
    assert examples["multi_episode"] == (
        "The Séries Part 2 (2010)/Season 1/The Séries Part 2 - S01E01-E03.mkv"
    )


def test_an_import_refuses_a_destination_recorded_for_a_sibling_item(tmp_path: Path) -> None:
    """A template that names two items alike fails the second import, not a file.

    A movie file template without an edition token names every edition the
    same file. Replacing it would leave the first item's record claiming the
    second item's content, so the import fails naming the item instead.
    """

    movie = LibraryTarget("movie", "blade-runner")
    pipeline = _build_pipeline(tmp_path)
    destination = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"the final cut")
    pipeline.files.record(ItemFile(None, movie, "final-cut", str(destination), "bluray-1080p"))

    failed = pipeline.imports.import_completed(pipeline.service.start(movie, ("default",)).id)

    assert failed.state == "failed"
    assert "already the recorded file of another item of Blade Runner" in failed.message
    assert "final-cut" not in failed.message
    assert destination.read_bytes() == b"the final cut"
    assert pipeline.files.get(movie, "default") is None
