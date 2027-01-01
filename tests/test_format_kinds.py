"""A custom format judges the media kinds it names, or every kind.

Sonarr and Radarr each held their own formats, and TRaSH ships same-named
formats that differ per application. A format scoped to some kinds is only
ever judged against titles of those kinds, and its name only has to be
distinct among the formats sharing a kind with it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import solarr.storage.database
from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.media.reader import ReleaseReading
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import (
    CustomFormat,
    ReleaseContext,
    SourceSpecification,
    SpecificationKind,
    evaluate,
    specification,
)
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import QualityGroup, QualityProfile, QualityRegistry
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.formats import CustomFormatStore
from solarr.storage.projection import CompatResourceStore
from solarr.storage.quality import QualityProfileStore
from solarr_parser import Language, Revision, Source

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
    assert answer.json() == [
        {
            "id": "movie",
            "presentation_kind": "movie",
            "quality_domain": "video",
            "acquisition_enabled": True,
            "enabled": True,
            "optional": False,
            "cover_aspect": "poster",
            "default_library_views": {
                "table_columns": ["year", "items", "files", "missing", "monitored"],
                "list_facts": ["files", "missing"],
                "poster_facts": [],
            },
        },
        {
            "id": "tv",
            "presentation_kind": "series",
            "quality_domain": "video",
            "acquisition_enabled": True,
            "enabled": True,
            "optional": False,
            "cover_aspect": "poster",
            "default_library_views": {
                "table_columns": ["year", "items", "files", "missing", "monitored"],
                "list_facts": ["files", "missing"],
                "poster_facts": [],
            },
        },
        {
            "id": "audiobook",
            "presentation_kind": "audiobook",
            "quality_domain": "audiobook",
            "acquisition_enabled": False,
            "enabled": False,
            "optional": True,
            "cover_aspect": "square",
            "default_library_views": {
                "table_columns": ["author", "narrator", "runtime", "year", "files", "monitored"],
                "list_facts": ["author", "narrator", "runtime", "files", "missing"],
                "poster_facts": ["author", "narrator", "runtime"],
            },
        },
    ]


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


def _migrate_to(database: Path, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    config = Config()
    config.set_main_option(
        "script_location", str(Path(solarr.storage.database.__file__).with_name("migrations"))
    )
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    command.upgrade(config, revision)


def test_migration_0060_converts_empty_format_media_kinds_to_movie_and_tv(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    database = tmp_path / "library.db"
    _migrate_to(database, "0059_plugin_configuration_history")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO custom_formats (id, format_key, name, enabled, include_when_renaming,"
            " media_kinds) VALUES (1, 'legacy-x265', 'Legacy x265', 1, 0, '')"
        )
        connection.execute(
            "INSERT INTO custom_format_specifications (format_id, kind, parameters_json, negate,"
            " required, label, position) VALUES (1, 'release-title', '{\"pattern\": \"x265\"}',"
            " 0, 0, '', 0)"
        )

    migrate(database)

    engine = create_library_engine(database)
    try:
        stored = CustomFormatStore(engine).get("legacy-x265")
    finally:
        engine.dispose()
    assert stored.media_kinds == frozenset({"movie", "tv"})
    assert stored.applies_to("movie") is True
    assert stored.applies_to("tv") is True
    assert stored.applies_to("audiobook") is False


def test_custom_format_rejects_empty_media_kinds() -> None:
    spec = specification(SpecificationKind.RELEASE_TITLE, {"pattern": "x265"})
    with pytest.raises(ValueError, match="media kind"):
        CustomFormat(None, "k", "Name", (spec,), media_kinds=frozenset())


def test_audiobook_only_custom_format_does_not_project_to_compat_surfaces(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")) as started:
        engine = create_library_engine(database)
        try:
            spec = specification(SpecificationKind.RELEASE_TITLE, {"pattern": "Unabridged"})
            CustomFormatStore(engine).add(
                CustomFormat(
                    None,
                    "unabridged",
                    "Unabridged",
                    (spec,),
                    media_kinds=frozenset({"audiobook"}),
                )
            )
            compat_ids = CompatResourceStore(engine)
            assert compat_ids.remote_id("sonarr", "customformat", "unabridged") is None
            assert compat_ids.remote_id("radarr", "customformat", "unabridged") is None
        finally:
            engine.dispose()

        assert started.get("/sonarr/api/v3/customformat", headers=HEADERS).json() == []
        assert started.get("/radarr/api/v3/customformat", headers=HEADERS).json() == []


def test_compat_delete_on_radarr_preserves_audiobook_scope_if_shared(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")) as started:
        engine = create_library_engine(database)
        try:
            spec = specification(SpecificationKind.RELEASE_TITLE, {"pattern": "Atmos"})
            CustomFormatStore(engine).add(
                CustomFormat(
                    None,
                    "shared-audio",
                    "Shared Audio",
                    (spec,),
                    media_kinds=frozenset({"movie", "audiobook"}),
                )
            )
            compat_ids = CompatResourceStore(engine)
            radarr_id = compat_ids.remote_id("radarr", "customformat", "shared-audio")
            assert radarr_id is not None
            assert compat_ids.remote_id("sonarr", "customformat", "shared-audio") is None

            deleted = started.delete(f"/radarr/api/v3/customformat/{radarr_id}", headers=HEADERS)
            assert deleted.status_code == 200, deleted.text

            remaining = CustomFormatStore(engine).get("shared-audio")
            assert remaining.media_kinds == frozenset({"audiobook"})
            assert compat_ids.remote_id("radarr", "customformat", "shared-audio") is None
        finally:
            engine.dispose()


def test_video_negated_specification_returns_false_for_non_video_reading() -> None:
    non_video_reading = ReleaseReading(
        release_title="Dune - Frank Herbert [M4B 128kbps]",
        quality_definition_id="m4b-128",
        revision=Revision(),
        languages=(Language.ENGLISH,),
        release_group=None,
        edition=None,
        detail=object(),
    )
    context = ReleaseContext(non_video_reading)
    spec = SourceSpecification(Source.BLURAY, negate=True)
    fmt = CustomFormat(
        None,
        "not-bluray",
        "Not BluRay",
        (spec,),
        media_kinds=frozenset({"audiobook"}),
    )

    assert fmt.matches(context) is False
    (verdict,) = evaluate((fmt,), context)
    assert verdict.matched is False
    assert verdict.specifications[0].matched is False
