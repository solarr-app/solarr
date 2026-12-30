"""A release that names no language is in its title's original language (ADR-0084)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from solarr.api.app import create_app
from solarr.compat.metadata import apply_series_metadata
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.library.writes import LibraryWriteService
from solarr.media import LibraryTarget
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import CustomFormat, ReleaseContext, SpecificationKind, specification
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import (
    DEFAULT_PROFILE,
    QualityGroup,
    QualityProfile,
    QualityRegistry,
)
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.storage.quality import QualityProfileStore
from solarr_parser import Language, Revision, parse
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)

HEADERS = {"X-Api-Key": "api-secret"}
UNNAMED = "[Group] Example Show - S01 [BD 1080p][Dual Audio]"
MATCHING = "[Group] Example Show - S01 [BD 1080p][Japanese][Dual Audio]"
DIFFERENT = "[Group] Example Show - S01 [BD 1080p][French][Dual Audio]"
FILM = "Example.Film.2020.1080p.BluRay.Dual.Audio.x264-GRP"
REFRESHED = datetime(2026, 12, 26, tzinfo=UTC)

DUAL_AUDIO = CustomFormat(
    None,
    "dual-audio",
    "Anime Dual Audio",
    (
        specification(
            SpecificationKind.RELEASE_TITLE, {"pattern": r"dual[ ._-]?audio"}, required=True
        ),
        *(
            specification(SpecificationKind.LANGUAGE, {"language": language})
            for language in ("japanese", "chinese", "korean")
        ),
    ),
    include_when_renaming=True,
)
PROFILE = QualityProfile(
    None,
    DEFAULT_PROFILE.key,
    "Default",
    (QualityGroup(("bluray-1080p",)),),
    format_scores={"dual-audio": 100},
    min_format_score=100,
    cutoff_format_score=100,
)


def _engine(tmp_path: Path) -> Engine:
    migrate(tmp_path / "library.db")
    engine = create_library_engine(tmp_path / "library.db")
    RootFolderStore(engine).add(RootFolder(None, "/media"))
    CustomFormatStore(engine).add(DUAL_AUDIO)
    QualityProfileStore(engine).add(PROFILE)
    return engine


def _series(language: str) -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "Example Show",
        (MetadataIdentifier("tvdb", "123"),),
        original_language=language,
        episodes=(EpisodeMetadata(MetadataIdentifier("tvdb", "1"), 1, 1, "Pilot"),),
    )


def _film(language: str) -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        "Example Film",
        (MetadataIdentifier("tmdb", "78"),),
        original_language=language,
        year=2020,
    )


def _add(engine: Engine, result: MetadataResult) -> LibraryTarget:
    writes = LibraryWriteService(engine, WriteCoordinator())
    if result.kind is MetadataKind.MOVIE:
        return writes.add_movie(
            result,
            owner="movie",
            provider_instance_key="tmdb",
            refreshed=REFRESHED,
            root_folder_key="/media",
            profile_key=PROFILE.key,
            path="/media/Example Film (2020)",
        ).target
    return writes.add_series(
        result,
        owner="tv",
        provider_instance_key="tvdb",
        refreshed=REFRESHED,
        root_folder_key="/media",
        profile_key=PROFILE.key,
        path="/media/Example Show",
    ).target


def _policies(engine: Engine, target: LibraryTarget) -> tuple[DecisionPolicy, DecisionPolicy]:
    """The target's policy as a judgement and as a library sweep build it."""

    writes = WriteCoordinator()
    profiles = QualityProfileService(
        QualityRegistry(),
        QualityProfileStore(engine),
        writes,
        CustomFormatService(CustomFormatStore(engine), writes),
        TargetMetadataStore(engine),
    )
    return profiles.policy(target), profiles.policies((target,))[target]


def _context(title: str) -> ReleaseContext:
    interpretation = parse(title)
    assert interpretation is not None
    return ReleaseContext(interpretation)


def _agreed_score(policy: DecisionPolicy, target: LibraryTarget, title: str) -> int:
    """The title's score, the same as a release and as the file it becomes."""

    present = ItemFile(None, target, "item", "/media/file.mkv", "bluray-1080p", release_title=title)
    score = policy.title_score(title, None)[0]
    grade = policy.grade_present(present)
    assert grade is not None
    assert grade.format_score == score
    facts = policy.naming_facts("bluray-1080p", Revision(), title)
    assert facts is not None
    assert facts.custom_formats == (("Anime Dual Audio",) if score else ())
    # The minimum score gates the release; the cutoff score, the file.
    assert policy.assess(_context(title)).accepted is (score == 100)
    assert (policy.cutoff_shortfall(present, formats=True) is None) is (score == 100)
    return score


@pytest.mark.parametrize("stated", ["ja", "jpn", "Japanese"])
def test_an_unnamed_release_is_in_the_series_original_language(tmp_path: Path, stated: str) -> None:
    engine = _engine(tmp_path)
    target = _add(engine, _series(stated))

    for policy in _policies(engine, target):
        assert _agreed_score(policy, target, UNNAMED) == 100
        assert _agreed_score(policy, target, MATCHING) == 100
        assert _agreed_score(policy, target, DIFFERENT) == 0


def test_a_film_follows_the_same_rule(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    target = _add(engine, _film("ja"))

    for policy in _policies(engine, target):
        assert _agreed_score(policy, target, FILM) == 100
        assert _agreed_score(policy, target, FILM.replace("1080p", "FRENCH.1080p")) == 0


@pytest.mark.parametrize("stated", ["", "xx", "Klingon", "unknown", "original"])
def test_a_title_without_a_known_language_is_judged_by_the_name(
    tmp_path: Path, stated: str
) -> None:
    engine = _engine(tmp_path)
    target = _add(engine, _series(stated))

    for policy in _policies(engine, target):
        assert _agreed_score(policy, target, UNNAMED) == 0
        assert _agreed_score(policy, target, MATCHING) == 100


def test_a_refresh_that_states_the_language_changes_the_next_judgement(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    target = _add(engine, _series(""))
    before, _ = _policies(engine, target)
    assert _agreed_score(before, target, UNNAMED) == 0

    TargetMetadataStore(engine).record(
        StoredTargetMetadata(target, _series("Japanese"), "tvdb", REFRESHED)
    )

    for policy in _policies(engine, target):
        assert _agreed_score(policy, target, UNNAMED) == 100


def test_an_unreadable_or_absent_document_states_no_language(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    target = _add(engine, _series("ja"))
    with engine.begin() as connection:
        connection.execute(text("UPDATE target_metadata SET result_json = 'not json'"))
    for policy in _policies(engine, target):
        assert _agreed_score(policy, target, UNNAMED) == 0

    TargetMetadataStore(engine).forget(target)
    for policy in _policies(engine, target):
        assert _agreed_score(policy, target, UNNAMED) == 0


def test_a_required_profile_language_follows_the_same_rule(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    target = _add(engine, _series("ja"))
    profiles = QualityProfileStore(engine)

    profiles.replace(replace(PROFILE, language=Language.JAPANESE))
    policy, _ = _policies(engine, target)
    assert policy.assess(_context(UNNAMED)).accepted
    assert not policy.assess(_context(DIFFERENT)).accepted

    profiles.replace(replace(PROFILE, language=Language.ENGLISH))
    policy, _ = _policies(engine, target)
    assert policy.assess(_context(UNNAMED)).reason == (
        "profile 'Default' requires language english, release offers japanese"
    )


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    engine = _engine(tmp_path)
    _add(engine, _series("Japanese"))
    _add(engine, _film("ja"))
    engine.dispose()
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as started:
        yield started


def test_the_tester_judges_in_the_language_of_the_title_it_finds(client: TestClient) -> None:
    def tested(title: str, **extra: Any) -> tuple[int, dict[str, str] | None, list[str]]:
        answer = client.post(
            "/api/v1/custom-formats/test",
            json={"title": title, "profile": PROFILE.key, **extra},
            headers=HEADERS,
        )
        assert answer.status_code == 200, answer.text
        body = answer.json()
        return body["score"], body["assumed_language"], body["release"]["languages"]

    score, assumed, languages = tested(UNNAMED)
    assert score == 100
    assert assumed is not None
    assert (assumed["language"], assumed["title"]) == ("japanese", "Example Show")
    assert assumed["target"].startswith("tv/")
    # The parser's own reading stays visible.
    assert languages == ["unknown"]

    score, assumed, _ = tested(FILM)
    assert score == 100
    assert assumed is not None
    assert assumed["title"] == "Example Film"

    assert tested(MATCHING) == (100, None, ["japanese"])
    assert tested(DIFFERENT) == (0, None, ["french"])
    assert tested("[Group] Other Show - S01 [BD 1080p][Dual Audio]") == (0, None, ["unknown"])
    # Tested as another kind's release, the name is not this series'.
    assert tested(UNNAMED, media_kind="movie") == (0, None, ["unknown"])


@pytest.mark.parametrize(
    ("stated", "answered"),
    [
        ("jpn", {"id": 8, "name": "Japanese"}),
        ("Japanese", {"id": 8, "name": "Japanese"}),
        ("en", {"id": 1, "name": "English"}),
        # Known here, but outside the pinned table of upstream ids.
        ("tha", {"id": 0, "name": "Thai"}),
        ("Klingon", {"id": 0, "name": "Klingon"}),
        ("", {"id": 0, "name": ""}),
    ],
)
def test_the_compatibility_surface_names_the_language_as_upstream_does(
    stated: str, answered: dict[str, object]
) -> None:
    assert apply_series_metadata({}, _series(stated))["originalLanguage"] == answered
