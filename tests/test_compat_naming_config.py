"""The ``config/naming`` resource on both compatibility surfaces (ADR-0050).

No recorded client traffic reads or writes naming (ADR-0028 Decision 11), so
these pin the shapes to upstream's pinned OpenAPI documents and controller
source: the property set and order, ``id`` 1, the ``202`` write answering the
stored resource, the examples resource, and upstream's validation-failure
shape for everything Solarr refuses.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from solarr.api.app import create_app

API_KEY = "0123456789abcdef0123456789abcdef"
AUTH = {"X-Api-Key": API_KEY}
OPENAPI = Path("tests/fixtures/compat_scope/openapi")


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "library.db", API_KEY)) as started:
        yield started


def _schema(surface: str, name: str) -> set[str]:
    document = json.loads((OPENAPI / f"{surface}-v3.json").read_text())
    return set(document["components"]["schemas"][name]["properties"])


def _get(client: TestClient, path: str) -> Any:
    answered = client.get(path, headers=AUTH)
    assert answered.status_code == 200, answered.text
    return answered.json()


def test_sonarr_naming_is_upstreams_resource_over_the_tv_settings(client: TestClient) -> None:
    resource = _get(client, "/sonarr/api/v3/config/naming")

    assert set(resource) == _schema("sonarr", "NamingConfigResource")
    assert list(resource) == [
        "renameEpisodes",
        "replaceIllegalCharacters",
        "colonReplacementFormat",
        "customColonReplacementFormat",
        "multiEpisodeStyle",
        "standardEpisodeFormat",
        "dailyEpisodeFormat",
        "animeEpisodeFormat",
        "seriesFolderFormat",
        "seasonFolderFormat",
        "specialsFolderFormat",
        "id",
    ]
    assert resource["id"] == 1
    assert resource["renameEpisodes"] is True
    assert resource["replaceIllegalCharacters"] is False
    assert resource["colonReplacementFormat"] == 0
    assert resource["multiEpisodeStyle"] == 2
    assert resource["standardEpisodeFormat"] == "{Series Title} - S{season:00}E{episode:00}"
    assert _get(client, "/sonarr/api/v3/config/naming/1") == resource


def test_radarr_naming_is_upstreams_resource_over_the_movie_settings(client: TestClient) -> None:
    resource = _get(client, "/radarr/api/v3/config/naming")

    assert set(resource) == _schema("radarr", "NamingConfigResource")
    assert resource == {
        "renameMovies": True,
        "replaceIllegalCharacters": False,
        "colonReplacementFormat": "delete",
        "standardMovieFormat": "{Movie Title}{ (Release Year)}{ - Edition Key}",
        "movieFolderFormat": "{Movie Title}{ (Release Year)}",
        "id": 1,
    }


def test_a_compat_write_is_the_native_setting_and_answers_202(client: TestClient) -> None:
    resource = _get(client, "/sonarr/api/v3/config/naming")
    resource["standardEpisodeFormat"] = "{Series.Title}.S{season:00}E{episode:00}"
    resource["multiEpisodeStyle"] = 5

    written = client.put("/sonarr/api/v3/config/naming/1", headers=AUTH, json=resource)

    assert written.status_code == 202, written.text
    assert written.json() == resource
    native = client.get("/api/v1/naming", headers=AUTH).json()
    tv = next(scheme for scheme in native["schemes"] if scheme["owner"] == "tv")
    values = {field["key"]: field["value"] for field in tv["fields"]}
    assert values["standard_episode"] == "{Series.Title}.S{season:00}E{episode:00}"
    assert values["multi_episode_style"] == "prefixed_range"
    # An omitted property keeps its stored value.
    partial = client.put(
        "/sonarr/api/v3/config/naming/1",
        headers=AUTH,
        json={"seasonFolderFormat": "S{season}"},
    )
    assert partial.status_code == 202, partial.text
    assert partial.json()["standardEpisodeFormat"] == resource["standardEpisodeFormat"]
    assert partial.json()["seasonFolderFormat"] == "S{season}"


@pytest.mark.parametrize(
    ("surface", "change", "property_name"),
    [
        (
            "sonarr",
            {"standardEpisodeFormat": "{Series Title} {MediaInfo VideoCodec}"},
            "standardEpisodeFormat",
        ),
        ("sonarr", {"seasonFolderFormat": "Season"}, "seasonFolderFormat"),
        ("sonarr", {"renameEpisodes": False}, "renameEpisodes"),
        ("sonarr", {"replaceIllegalCharacters": "yes"}, "replaceIllegalCharacters"),
        # Custom (5) is the one colon format Solarr has no counterpart for.
        ("sonarr", {"colonReplacementFormat": 5}, "colonReplacementFormat"),
        ("sonarr", {"customColonReplacementFormat": "x"}, "customColonReplacementFormat"),
        ("sonarr", {"multiEpisodeStyle": 6}, "multiEpisodeStyle"),
        ("radarr", {"standardMovieFormat": "{Movie Title}"}, "standardMovieFormat"),
        ("radarr", {"movieFolderFormat": "{Movie Title}/{Release Year}"}, "movieFolderFormat"),
        ("radarr", {"colonReplacementFormat": "custom"}, "colonReplacementFormat"),
        ("radarr", {"renameMovies": False}, "renameMovies"),
    ],
)
def test_refusals_are_upstreams_validation_failure_and_store_nothing(
    client: TestClient, surface: str, change: dict[str, Any], property_name: str
) -> None:
    before = _get(client, f"/{surface}/api/v3/config/naming")

    refused = client.put(
        f"/{surface}/api/v3/config/naming/1", headers=AUTH, json={**before, **change}
    )

    assert refused.status_code == 400, refused.text
    [failure] = refused.json()
    assert failure["propertyName"] == property_name
    assert failure["severity"] == "error"
    assert _get(client, f"/{surface}/api/v3/config/naming") == before


@pytest.mark.parametrize(
    ("surface", "colon", "example", "sample"),
    [
        ("sonarr", 4, "singleEpisodeExample", "The Séries - Part 2! - S01E01"),
        ("radarr", "spaceDash", "movieExample", "The Amélie Heist - Part 2! (2010)"),
    ],
)
def test_character_settings_are_stored_and_name_the_examples(
    client: TestClient, surface: str, colon: object, example: str, sample: str
) -> None:
    """Upstream's switch and colon format are the owner's settings."""

    before = _get(client, f"/{surface}/api/v3/config/naming")
    change = {"replaceIllegalCharacters": True, "colonReplacementFormat": colon}
    stored = client.put(
        f"/{surface}/api/v3/config/naming/1", headers=AUTH, json={**before, **change}
    )

    assert stored.status_code == 202, stored.text
    assert {name: stored.json()[name] for name in change} == change
    assert _get(client, f"/{surface}/api/v3/config/naming") == {**before, **change}
    examples = _get(client, f"/{surface}/api/v3/config/naming/examples")
    assert examples[example].startswith(sample)


def test_examples_answer_the_stored_settings_or_the_draft_with_an_id(client: TestClient) -> None:
    stored = _get(client, "/sonarr/api/v3/config/naming/examples")
    assert stored == {
        "singleEpisodeExample": "The Séries Part 2 - S01E01",
        "multiEpisodeExample": "The Séries Part 2 - S01E01E02E03",
        "dailyEpisodeExample": "The Séries Part 2 - S2013E01",
        "animeEpisodeExample": "The Séries Part 2 - S01E01",
        "animeMultiEpisodeExample": "The Séries Part 2 - S01E01E02",
        "seriesFolderExample": "The Séries Part 2 (2010)",
        "seasonFolderExample": "Season 01",
        "specialsFolderExample": "Season 00",
    }
    # Without an id, upstream ignores the query and answers what is stored.
    ignored = client.get(
        "/sonarr/api/v3/config/naming/examples",
        headers=AUTH,
        params={"multiEpisodeStyle": 4},
    )
    assert ignored.json() == stored
    draft = client.get(
        "/sonarr/api/v3/config/naming/examples",
        headers=AUTH,
        params={"id": 1, "multiEpisodeStyle": 4, "renameEpisodes": "true"},
    )
    assert draft.json()["multiEpisodeExample"] == "The Séries Part 2 - S01E01-03"
    broken = client.get(
        "/radarr/api/v3/config/naming/examples",
        headers=AUTH,
        params={"id": 1, "standardMovieFormat": "{Movie Title}"},
    )
    assert broken.json() == {"movieExample": None, "movieFolderExample": None}
    assert _get(client, "/radarr/api/v3/config/naming/examples") == {
        "movieExample": "The Amélie Heist Part 2 (2010)",
        "movieFolderExample": "The Amélie Heist Part 2 (2010)",
    }


def test_radarr_tag_wrapped_formats_round_trip(client: TestClient) -> None:
    """Radarr's ``{imdb-…}``/``{edition-…}`` tags are stored and rendered."""

    file_format = "{Movie CleanTitle} {(Release Year)} {imdb-{ImdbId}} {edition-{Edition Tags}}"
    written = client.put(
        "/radarr/api/v3/config/naming/1",
        headers=AUTH,
        json={"standardMovieFormat": file_format},
    )

    assert written.status_code == 202, written.text
    assert _get(client, "/radarr/api/v3/config/naming")["standardMovieFormat"] == file_format
    native = client.get("/api/v1/naming", headers=AUTH).json()
    movie = next(scheme for scheme in native["schemes"] if scheme["owner"] == "movie")
    values = {field["key"]: field["value"] for field in movie["fields"]}
    assert values["movie_file"] == file_format
    # The sample's default edition has no tags, so its wrapper is omitted.
    assert _get(client, "/radarr/api/v3/config/naming/examples")["movieExample"] == (
        "The Amélie Heist Part 2 (2010) {imdb-tt0123456}"
    )


def test_naming_requires_the_api_key(client: TestClient) -> None:
    assert client.get("/sonarr/api/v3/config/naming").status_code == 401
    assert client.put("/radarr/api/v3/config/naming/1", json={}).status_code == 401
