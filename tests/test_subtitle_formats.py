"""Subtitle language in release selection (ADR-0074).

The dogfood case: the anime profile grabbed a ``[Sub. Español]`` fansub
because nothing in a profile could say which subtitles were wanted. A
``subtitle-language`` condition on a custom format, scored by the profile, is
how it says so now.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from solarr.api.app import create_app
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import (
    CustomFormat,
    ReleaseContext,
    SpecificationKind,
    SubtitleLanguageSpecification,
    specification,
)
from solarr.quality.definitions import DEFAULT_PROFILE, QualityProfile, QualityRegistry
from solarr.queue import RejectionCategory
from solarr_parser import Language, parse

SPANISH_FANSUB = "[Group] Jigokuraku - 05 [BDRip 1080p][Sub. Español]"
ENGLISH_FANSUB = "[Group] Jigokuraku - 05 [BDRip 1080p][Eng Subs]"
MULTI_FANSUB = "[Group] Jigokuraku - 05 [BDRip 1080p][MultiSub]"
UNLABELLED = "[Group] Jigokuraku - 05 [BDRip 1080p]"

API_KEY = "0123456789abcdef0123456789abcdef"
AUTH = {"X-Api-Key": API_KEY}


def _context(title: str) -> ReleaseContext:
    parsed = parse(title)
    assert parsed is not None
    return ReleaseContext(parsed)


def test_the_condition_reads_the_parsed_subtitle_languages() -> None:
    english = SubtitleLanguageSpecification(Language.ENGLISH)
    others = SubtitleLanguageSpecification(Language.ENGLISH, others_only=True)

    assert english.satisfied_by(_context(ENGLISH_FANSUB))
    assert not english.satisfied_by(_context(SPANISH_FANSUB))
    assert others.satisfied_by(_context(SPANISH_FANSUB))
    assert not others.satisfied_by(_context(ENGLISH_FANSUB))
    # Subtitles named without a language may include English; a release that
    # names no subtitles says nothing either way.
    assert not others.satisfied_by(_context(MULTI_FANSUB))
    assert not others.satisfied_by(_context(UNLABELLED))
    assert not english.satisfied_by(_context(UNLABELLED))


def test_the_condition_round_trips_its_stored_parameters() -> None:
    original = SubtitleLanguageSpecification(Language.ENGLISH, others_only=True, negate=True)
    rebuilt = specification(SpecificationKind.SUBTITLE_LANGUAGE, original.parameters(), negate=True)

    assert rebuilt == original
    # A stored condition from before the flag existed reads as "names English".
    assert specification(
        SpecificationKind.SUBTITLE_LANGUAGE, {"language": "english"}
    ) == SubtitleLanguageSpecification(Language.ENGLISH)
    with pytest.raises(ValueError, match="true or false"):
        specification(
            SpecificationKind.SUBTITLE_LANGUAGE, {"language": "english", "others_only": "yes"}
        )


def _anime_policy(min_format_score: int) -> DecisionPolicy:
    profile = QualityProfile(
        None,
        DEFAULT_PROFILE.key,
        "Anime",
        DEFAULT_PROFILE.groups,
        None,
        {"english-subs": 100, "other-subs": -10000},
        min_format_score,
    )
    formats = (
        CustomFormat(
            None,
            "english-subs",
            "English subtitles",
            (SubtitleLanguageSpecification(Language.ENGLISH),),
        ),
        CustomFormat(
            None,
            "other-subs",
            "Other subtitles only",
            (SubtitleLanguageSpecification(Language.ENGLISH, others_only=True),),
        ),
    )
    return DecisionPolicy(QualityRegistry(), profile, formats)


def test_a_spanish_fansub_is_refused_against_an_english_subtitle_requirement() -> None:
    policy = _anime_policy(min_format_score=0)

    spanish = policy.assess(_context(SPANISH_FANSUB))
    english = policy.assess(_context(ENGLISH_FANSUB))
    multi = policy.assess(_context(MULTI_FANSUB))

    assert not spanish.accepted
    assert spanish.category is RejectionCategory.FORMAT_SCORE
    # The manual search shows this reason verbatim: it names the format.
    assert spanish.reason == (
        "custom-format score -10000 (formats other-subs) is below the 0 profile 'Anime' requires"
    )
    assert english.accepted
    assert english.reason.endswith("scoring 100 with formats english-subs")
    assert multi.accepted


def test_a_spanish_fansub_loses_to_an_english_one_under_a_preference() -> None:
    policy = _anime_policy(min_format_score=-100000)

    spanish = policy.assess(_context(SPANISH_FANSUB))
    english = policy.assess(_context(ENGLISH_FANSUB))

    assert spanish.grade is not None
    assert english.grade is not None
    assert english.grade.ordering > spanish.grade.ordering


def _format_body(key: str, others_only: str) -> dict[str, Any]:
    return {
        "key": key,
        "name": key.title(),
        "specifications": [
            {
                "kind": "subtitle-language",
                "parameters": {"language": "english", "others_only": others_only},
            }
        ],
    }


def test_the_native_api_stores_tests_and_hides_the_condition_from_upstream(
    tmp_path: Path,
) -> None:
    with TestClient(create_app(tmp_path / "library.db", API_KEY)) as client:
        created = client.post(
            "/api/v1/custom-formats", headers=AUTH, json=_format_body("other-subs", "true")
        )
        title = client.post(
            "/sonarr/api/v3/customformat",
            headers=AUTH,
            json={
                "name": "x265",
                "specifications": [
                    {
                        "name": "x265",
                        "implementation": "ReleaseTitleSpecification",
                        "fields": [{"name": "value", "value": "x265"}],
                    }
                ],
            },
        )
        client.post(
            "/api/v1/quality-profiles",
            headers=AUTH,
            json={
                "key": "anime",
                "name": "Anime",
                "groups": [["bluray-1080p"]],
                "format_scores": {"other-subs": -10000, "x265": 5},
            },
        )
        tested = client.post(
            "/api/v1/custom-formats/test",
            headers=AUTH,
            json={"title": SPANISH_FANSUB, "profile": "anime"},
        )
        upstream_formats = client.get("/sonarr/api/v3/customformat", headers=AUTH)
        upstream_profile = client.get("/sonarr/api/v3/qualityprofile", headers=AUTH).json()
        anime = next(row for row in upstream_profile if row["name"] == "Anime")
        # A client writing the profile back can only send what it was shown.
        written = client.put(
            f"/sonarr/api/v3/qualityprofile/{anime['id']}",
            headers=AUTH,
            json={**anime, "formatItems": [{**item, "score": 7} for item in anime["formatItems"]]},
        )
        stored = client.get("/api/v1/quality-profiles/anime", headers=AUTH)
        export = client.post(
            "/api/v1/custom-formats/export",
            headers=AUTH,
            json={"surface": "sonarr", "keys": ["other-subs"]},
        )

    assert created.status_code == 201, created.text
    assert created.json()["specifications"][0]["parameters"] == {
        "language": "english",
        "others_only": "true",
    }
    assert title.status_code == 201, title.text
    assert tested.status_code == 200, tested.text
    assert tested.json()["release"]["subtitle_languages"] == ["spanish"]
    assert tested.json()["score"] == -10000
    verdicts = {item["key"]: item["matched"] for item in tested.json()["formats"]}
    assert verdicts["other-subs"] is True
    # Upstream has no subtitle condition: the format is absent there, the
    # profile's score for it survives a write that could not mention it.
    assert upstream_formats.status_code == 200, upstream_formats.text
    assert [row["name"] for row in upstream_formats.json()] == ["x265"]
    assert [item["name"] for item in anime["formatItems"]] == ["x265"]
    assert written.status_code == 202, written.text
    assert stored.json()["format_scores"] == {"other-subs": -10000, "x265": 7}
    assert export.json()["formats"][0]["losses"] == [
        {"implementation": "subtitle-language", "reason": "native-only"}
    ]
