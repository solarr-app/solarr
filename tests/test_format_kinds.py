"""A custom format judges the media kinds it names, or every kind.

Sonarr and Radarr each held their own formats, and TRaSH ships same-named
formats that differ per application. A format scoped to some kinds is only
ever judged against titles of those kinds, and its name only has to be
distinct among the formats sharing a kind with it.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.api import create_app
from solarr.decision import DecisionPolicy
from solarr.formats import CustomFormat, SpecificationKind, specification
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.profiles import CustomFormatService, QualityProfileService
from solarr.quality import QualityGroup, QualityProfile, QualityRegistry
from solarr.storage import (
    CustomFormatStore,
    QualityProfileStore,
    create_library_engine,
    migrate,
)
from solarr_parser import Revision

HEADERS = {"X-Api-Key": "api-secret"}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as started:
        yield started


def _body(name: str, media_kinds: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": name,
        "specifications": [{"kind": "release-title", "parameters": {"pattern": "LQ-GROUP"}}],
        **extra,
    }
    if media_kinds is not None:
        body["media_kinds"] = media_kinds
    return body


def _guide(name: str, group: str) -> dict[str, Any]:
    return {
        "name": name,
        "specifications": [
            {
                "name": group,
                "implementation": "ReleaseGroupSpecification",
                "fields": [{"name": "value", "value": group}],
            }
        ],
    }


def test_the_host_lists_the_media_kinds_a_format_can_judge(client: TestClient) -> None:
    answer = client.get("/api/v1/media-kinds", headers=HEADERS)

    assert answer.status_code == 200, answer.text
    assert answer.json() == [{"id": "movie"}, {"id": "tv"}]


def test_a_name_needs_to_be_distinct_only_among_formats_sharing_a_kind(
    client: TestClient,
) -> None:
    series = client.post(
        "/api/v1/custom-formats", json=_body("LQ", ["tv"], key="lq-tv"), headers=HEADERS
    )
    movies = client.post(
        "/api/v1/custom-formats", json=_body("LQ", ["movie"], key="lq-movie"), headers=HEADERS
    )
    everywhere = client.post("/api/v1/custom-formats", json=_body("LQ"), headers=HEADERS)
    unknown = client.post("/api/v1/custom-formats", json=_body("Anime", ["anime"]), headers=HEADERS)

    assert series.status_code == movies.status_code == 201, (series.text, movies.text)
    assert series.json()["media_kinds"] == ["tv"]
    assert movies.json()["media_kinds"] == ["movie"]
    # Every kind meets both of them.
    assert everywhere.status_code == 422, everywhere.text
    assert unknown.status_code == 422, unknown.text
    assert "unknown media kind: 'anime'" in unknown.text


def test_widening_a_format_onto_a_kind_with_its_name_is_refused(client: TestClient) -> None:
    client.post("/api/v1/custom-formats", json=_body("LQ", ["tv"], key="lq-tv"), headers=HEADERS)
    client.post(
        "/api/v1/custom-formats", json=_body("LQ", ["movie"], key="lq-movie"), headers=HEADERS
    )

    widened = client.put("/api/v1/custom-formats/lq-tv", json=_body("LQ", []), headers=HEADERS)
    edited = client.put(
        "/api/v1/custom-formats/lq-tv", json=_body("LQ", ["tv"], enabled=False), headers=HEADERS
    )

    assert widened.status_code == 422, widened.text
    assert edited.status_code == 200, edited.text
    assert edited.json()["media_kinds"] == ["tv"]
    assert edited.json()["enabled"] is False

    # A client that predates kinds sends none, which keeps the scope it had.
    unstated = {key: value for key, value in _body("LQ", None).items() if key != "media_kinds"}
    kept = client.put("/api/v1/custom-formats/lq-tv", json=unstated, headers=HEADERS)
    assert kept.status_code == 200, kept.text
    assert kept.json()["media_kinds"] == ["tv"]


def test_the_tester_explains_only_the_formats_judging_the_kind_asked_for(
    client: TestClient,
) -> None:
    client.post("/api/v1/custom-formats", json=_body("LQ", ["tv"], key="lq-tv"), headers=HEADERS)
    title = "Show.S01E01.1080p.WEB-DL-LQ-GROUP"

    def explained(**extra: Any) -> list[str]:
        answer = client.post(
            "/api/v1/custom-formats/test", json={"title": title, **extra}, headers=HEADERS
        )
        assert answer.status_code == 200, answer.text
        return [row["key"] for row in answer.json()["formats"]]

    assert explained() == ["lq-tv"]
    assert explained(media_kind="tv") == ["lq-tv"]
    assert explained(media_kind="movie") == []
    unknown = client.post(
        "/api/v1/custom-formats/test", json={"title": title, "media_kind": "anime"}, headers=HEADERS
    )
    assert unknown.status_code == 422, unknown.text


def test_one_applications_guide_imports_for_its_kind_beside_the_others(
    client: TestClient,
) -> None:
    """The same guide name, imported once per kind, is two formats, not a
    conflict; re-importing either one is still the conflict it was."""

    def imported(group: str, media_kinds: list[str], surface: str) -> dict[str, Any]:
        answer = client.post(
            "/api/v1/custom-formats/import",
            json={
                "surface": surface,
                "documents": [_guide("LQ", group)],
                "media_kinds": media_kinds,
            },
            headers=HEADERS,
        )
        assert answer.status_code == 200, answer.text
        result: dict[str, Any] = answer.json()["formats"][0]
        return result

    movies = imported("MOVIE-GROUP", ["movie"], "radarr")
    preview = client.post(
        "/api/v1/custom-formats/translate",
        json={"surface": "sonarr", "documents": [_guide("LQ", "TV-GROUP")], "media_kinds": ["tv"]},
        headers=HEADERS,
    )
    series = imported("TV-GROUP", ["tv"], "sonarr")
    again = imported("TV-GROUP", ["tv"], "sonarr")
    refused = client.post(
        "/api/v1/custom-formats/import",
        json={"surface": "sonarr", "documents": [_guide("LQ", "X")], "media_kinds": ["anime"]},
        headers=HEADERS,
    )

    assert movies["stored"] is True
    assert preview.json()["formats"][0]["conflict"] is False
    assert preview.json()["formats"][0]["key"] == series["key"]
    assert series["stored"] is True
    assert series["key"] != movies["key"]
    assert again["refusal"] == "already-stored"
    assert again["key"] == series["key"]
    assert refused.status_code == 422, refused.text
    stored = {
        row["key"]: (row["media_kinds"], row["specifications"][0]["parameters"]["pattern"])
        for row in client.get("/api/v1/custom-formats", headers=HEADERS).json()
    }
    assert stored == {
        movies["key"]: (["movie"], "MOVIE-GROUP"),
        series["key"]: (["tv"], "TV-GROUP"),
    }


def test_a_title_is_judged_by_the_formats_of_its_own_kind_alone(tmp_path: Path) -> None:
    migrate(tmp_path / "library.db")
    engine = create_library_engine(tmp_path / "library.db")
    writes = WriteCoordinator()
    formats = CustomFormatService(CustomFormatStore(engine), writes, lambda: ("movie", "tv"))
    profiles = QualityProfileService(
        QualityRegistry(), QualityProfileStore(engine), writes, formats
    )
    profiles.add(QualityProfile(None, "default", "Default", (QualityGroup(("hdtv-1080p",)),)))
    marker = specification(SpecificationKind.RELEASE_TITLE, {"pattern": "LQ-GROUP"})
    formats.add(
        CustomFormat(
            None,
            "lq-tv",
            "LQ",
            (marker,),
            include_when_renaming=True,
            media_kinds=frozenset({"tv"}),
        )
    )
    formats.add(
        CustomFormat(None, "everywhere", "Everywhere", (marker,), include_when_renaming=True)
    )

    def judged(policy: DecisionPolicy) -> tuple[str, ...]:
        facts = policy.naming_facts("hdtv-1080p", Revision(), "Title.2020.1080p.HDTV-LQ-GROUP")
        assert facts is not None
        return facts.custom_formats

    series, movie = LibraryTarget("tv", "a"), LibraryTarget("movie", "b")
    assert judged(profiles.policy(series)) == ("LQ", "Everywhere")
    assert judged(profiles.policy(movie)) == ("Everywhere",)
    # The collection form, which caches formats per kind, agrees.
    collection = profiles.policies([series, movie])
    assert judged(collection[series]) == ("LQ", "Everywhere")
    assert judged(collection[movie]) == ("Everywhere",)


def test_a_scoped_replace_of_a_format_every_kind_shares_forks_it(client: TestClient) -> None:
    """Every format stored before kinds judges every kind. Re-importing one
    application's guide over it gives that kind its own copy, scores and all,
    and leaves the other kinds' format as it was."""

    created = client.post(
        "/api/v1/custom-formats/import",
        json={"surface": "sonarr", "documents": [_guide("LQ", "TV-GROUP")]},
        headers=HEADERS,
    )
    shared = created.json()["formats"][0]["key"]
    profile = client.post(
        "/api/v1/quality-profiles",
        json={
            "key": "web",
            "name": "Web",
            "groups": [["webdl-1080p"]],
            "format_scores": {shared: -50},
        },
        headers=HEADERS,
    )
    assert profile.status_code == 201, profile.text

    answer = client.post(
        "/api/v1/custom-formats/import",
        json={
            "surface": "radarr",
            "documents": [_guide("LQ", "MOVIE-GROUP")],
            "media_kinds": ["movie"],
            "replace": True,
        },
        headers=HEADERS,
    )

    assert answer.status_code == 200, answer.text
    (outcome,) = answer.json()["formats"]
    assert outcome["stored"] is True
    assert outcome["replaced"] is True
    assert outcome["key"] != shared
    stored = {
        row["key"]: (row["media_kinds"], row["specifications"][0]["parameters"]["pattern"])
        for row in client.get("/api/v1/custom-formats", headers=HEADERS).json()
    }
    assert stored == {
        shared: (["tv"], "TV-GROUP"),
        outcome["key"]: (["movie"], "MOVIE-GROUP"),
    }
    scores = client.get("/api/v1/quality-profiles/web", headers=HEADERS).json()["format_scores"]
    assert scores == {shared: -50, outcome["key"]: -50}
