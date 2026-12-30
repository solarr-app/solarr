"""Runs every Solarr regression fixture in ``regressions/``.

The fixtures are language-neutral and state one of six contracts, named by
their ``assertion`` key and documented in ``regressions/README.md``. A new
fixture file is picked up here without new test code.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

import solarr_parser as sp

_FIXTURES = Path(__file__).parent / "regressions"

Case = dict[str, Any]


def _context(case: Case) -> sp.TitleContext | None:
    title: str | None = case.get("contextTitle")
    return None if title is None else sp.TitleContext(title)


def _assert_primary(case: Case) -> None:
    name = case["postTitle"]
    release = sp.parse(name, context=_context(case))
    assert release is not None, f"parse() returned None for {name!r}"
    episodes = release.episodes
    assert episodes is not None, "expected the TV numbering facet"
    if "title" in case:
        assert release.title == case["title"]
    if "seasonNumber" in case:
        assert episodes.seasons == (case["seasonNumber"],)
    if "seasonNumbers" in case:
        assert episodes.seasons == tuple(case["seasonNumbers"])
    if "episodeNumbers" in case:
        assert episodes.numbers == tuple(case["episodeNumbers"])
    if "absoluteEpisodeNumbers" in case:
        assert episodes.absolute_numbers == tuple(case["absoluteEpisodeNumbers"])
    if "specialAbsoluteEpisodeNumbers" in case:
        assert episodes.special_absolute_numbers == tuple(case["specialAbsoluteEpisodeNumbers"])
    if "isSpecial" in case:
        assert episodes.is_special is case["isSpecial"]
    if "allTitles" in case:
        assert release.all_titles == tuple(case["allTitles"])


def _assert_movie(case: Case) -> None:
    name = case["postTitle"]
    release = sp.parse(name, context=_context(case))
    assert release is not None, f"parse() returned None for {name!r}"
    assert release.episodes is None, "expected a movie reading"
    if "title" in case:
        assert release.title == case["title"]
    if "year" in case:
        assert release.year == case["year"]
    if "edition" in case:
        assert release.edition == case["edition"]
    if "normalizedTitle" in case:
        assert release.normalized_title == case["normalizedTitle"]


def _assert_reading(case: Case) -> None:
    candidates = sp.parse_candidates(case["postTitle"], context=_context(case))
    readings = {
        (release.title, release.episodes.seasons, release.episodes.absolute_numbers)
        for release in candidates
        if release.episodes is not None
    }
    expected = (
        case["title"],
        tuple(case["seasonNumbers"]),
        tuple(case["absoluteEpisodeNumbers"]),
    )
    assert expected in readings
    assert not {release.title for release in candidates} & set(case.get("absent", ()))
    if case.get("noSeasonPack"):
        # No season pack or range, and no compact ``SxxEyy`` read out of a
        # title number or a size tag (``Series 100``, ``[557.3MB]``).
        misreads = [
            release
            for release in candidates
            if release.episodes is not None
            and (
                release.episodes.is_full_season
                or len(release.episodes.seasons) > 1
                or release.episodes.numbers
            )
        ]
        assert misreads == []


def _assert_candidate_titles(case: Case) -> None:
    name = case["postTitle"]
    candidates = sp.parse_candidates(name, context=_context(case))
    assert {release.title for release in candidates} == set(case["titles"])
    # Monotonic (ADR-0011 Decision 4): the context never removes a neutral reading.
    assert set(sp.parse_candidates(name)) <= set(candidates)


def _assert_subtitles(case: Case) -> None:
    name = case["postTitle"]
    release = sp.parse(name, context=_context(case))
    assert release is not None, f"parse() returned None for {name!r}"
    assert release.subtitle_languages == tuple(
        sp.Language(language) for language in case["subtitleLanguages"]
    )
    if "languages" in case:
        assert release.languages == tuple(sp.Language(language) for language in case["languages"])


def _states(found: dict[str, object], expected: dict[str, object]) -> None:
    assert {key: found[key] for key in expected} == expected


def _assert_kinds(case: Case) -> None:
    name, context = case["postTitle"], _context(case)
    episode = sp.tv_parser.parse(name, context=context)
    film = sp.movie_parser.parse(name, context=context)
    if "tvCandidates" in case:
        assert len(sp.tv_parser.parse_candidates(name, context=context)) == case["tvCandidates"]
    if "tv" in case and case["tv"] is None:
        assert episode is None
    elif "tv" in case:
        assert episode is not None
        _states(
            {
                "title": episode.title,
                "seasonNumbers": list(episode.episodes.seasons),
                "episodeNumbers": list(episode.episodes.numbers),
                "absoluteEpisodeNumbers": list(episode.episodes.absolute_numbers),
            },
            case["tv"],
        )
    if "movie" in case and case["movie"] is None:
        assert film is None
    elif "movie" in case:
        assert film is not None
        _states(
            {
                "title": film.title,
                "year": film.year,
                "edition": film.edition,
                "tmdbId": film.tmdb_id,
            },
            case["movie"],
        )


_ASSERTIONS: dict[str, Callable[[Case], None]] = {
    "primary": _assert_primary,
    "movie": _assert_movie,
    "reading": _assert_reading,
    "candidate-titles": _assert_candidate_titles,
    "subtitles": _assert_subtitles,
    "kinds": _assert_kinds,
}


def _documents() -> list[tuple[Path, dict[str, Any]]]:
    return [
        (path, yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted(_FIXTURES.glob("*.yaml"))
    ]


def _params() -> list[Any]:
    params: list[Any] = []
    for path, document in _documents():
        for index, case in enumerate(document["cases"]):
            context = case.get("contextTitle", "neutral")
            params.append(
                pytest.param(
                    document["assertion"],
                    case,
                    id=f"{path.stem}-{index:03d}-{context}: {case['postTitle']}",
                )
            )
    return params


@pytest.mark.parametrize(("assertion", "case"), _params())
def test_regression_case(assertion: str, case: Case) -> None:
    _ASSERTIONS[assertion](case)


def test_every_fixture_names_a_known_assertion_and_has_cases() -> None:
    documents = _documents()
    assert documents, "no regression fixtures found"
    for path, document in documents:
        assert document.get("assertion") in _ASSERTIONS, f"{path.name}: unknown assertion"
        assert document.get("cases"), f"{path.name}: no cases"
        assert "project" in document.get("source", {}), path.name
