"""``tv_parser`` and ``movie_parser`` against the reading they share.

``regressions/kinds.yaml`` states what they return for single names.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields

import pytest
from golden_candidates import golden_inputs

import solarr_parser as sp
from solarr_parser import movie_parser, tv_parser

_TV_FACTS = {field.name for field in fields(tv_parser.TvRelease)}
_MOVIE_FACTS = {field.name for field in fields(movie_parser.MovieRelease)}
_ALL_FACTS = {field.name for field in fields(sp.ParsedRelease)}


def _facts(release: object, names: set[str]) -> dict[str, object]:
    return {name: getattr(release, name) for name in names}


def _same(release: object, parsed: sp.ParsedRelease, names: set[str]) -> bool:
    return _facts(release, names) == _facts(parsed, names)


@pytest.mark.parametrize(
    ("shared", "tv", "movie"),
    [
        (sp.parse_candidates, tv_parser.parse_candidates, movie_parser.parse_candidates),
        (
            sp.parse_path_candidates,
            tv_parser.parse_path_candidates,
            movie_parser.parse_path_candidates,
        ),
    ],
)
def test_the_kinds_divide_every_shared_reading(
    shared: Callable[[str], tuple[sp.ParsedRelease, ...]],
    tv: Callable[[str], tuple[tv_parser.TvRelease, ...]],
    movie: Callable[[str], tuple[movie_parser.MovieRelease, ...]],
) -> None:
    blank = sp.ParsedRelease("", "", "", "")
    both = 0
    for name in golden_inputs():
        readings = shared(name)
        episodes = [one for one in readings if one.episodes is not None]
        films = [one for one in readings if one.episodes is None]
        both += bool(episodes and films)
        for found, expected, names in (
            (tv(name), episodes, _TV_FACTS),
            (movie(name), films, _MOVIE_FACTS),
        ):
            assert len(found) == len(expected), name
            assert sorted(repr(_facts(one, names)) for one in found) == sorted(
                repr(_facts(one, names)) for one in expected
            ), name
            # What the kind's type leaves out, no reading of that kind states.
            for reading in expected:
                assert _facts(reading, _ALL_FACTS - names) == _facts(blank, _ALL_FACTS - names)
    assert both


@pytest.mark.parametrize(
    ("shared", "tv", "movie", "films"),
    [
        (sp.parse, tv_parser.parse, movie_parser.parse, movie_parser.parse_candidates),
        (
            sp.parse_path,
            tv_parser.parse_path,
            movie_parser.parse_path,
            movie_parser.parse_path_candidates,
        ),
    ],
)
def test_a_film_is_never_returned_as_tv(
    shared: Callable[[str], sp.ParsedRelease | None],
    tv: Callable[[str], tv_parser.TvRelease | None],
    movie: Callable[[str], movie_parser.MovieRelease | None],
    films: Callable[[str], tuple[movie_parser.MovieRelease, ...]],
) -> None:
    for name in golden_inputs():
        best, episode = shared(name), tv(name)
        if best is None or best.episodes is None:
            assert episode is None, name
        else:
            assert episode is not None and _same(episode, best, _TV_FACTS), name
        assert movie(name) == next(iter(films(name)), None), name


def test_a_context_reaches_both_kinds() -> None:
    eyes = sp.TitleContext("3x3 Eyes")
    name = "[Group] 3x3 Eyes - 01 [720p].mkv"
    release = tv_parser.parse(name, context=eyes)
    assert release is not None
    assert (release.title, release.episodes.absolute_numbers) == ("3x3 Eyes", (1,))
    assert release in tv_parser.parse_candidates(name, context=eyes)
    path = f"Downloads/{name}"
    assert tv_parser.parse_path(path, context=eyes) == release
    assert release in tv_parser.parse_path_candidates(path, context=eyes)
    assert release not in tv_parser.parse_path_candidates(path)
    film, alien = "Alien.Directors.Cut.1080p.BluRay-GRP.mkv", sp.TitleContext("Alien")
    found = movie_parser.parse_path(film, context=alien)
    assert found is not None
    assert found.title == "Alien"


@pytest.mark.parametrize(
    ("shared_parse", "parse"),
    [(sp.parse, tv_parser.parse), (sp.parse_path, tv_parser.parse_path)],
)
def test_a_series_title_as_context_loses_no_episode(
    shared_parse: Callable[..., sp.ParsedRelease | None],
    parse: Callable[..., tv_parser.TvRelease | None],
) -> None:
    # The film reading often states that title and the episode's keeps the year.
    promoted = 0
    for name in golden_inputs():
        best = shared_parse(name)
        if best is None or best.episodes is None or not best.title_without_year.strip():
            continue
        context = sp.TitleContext(best.title_without_year)
        shared = shared_parse(name, context=context)
        promoted += shared is not None and shared.episodes is None
        assert parse(name, context=context) is not None, name
    assert promoted


def test_a_context_makes_no_episode_of_a_film() -> None:
    name = "1776.1979.EXTENDED.720p.BluRay.X264-AMIABLE"
    context = sp.TitleContext("1776", preferred_shape=sp.InterpretationShape.SEASON_EPISODE)
    assert tv_parser.parse(name, context=context) is None
    assert tv_parser.parse_path(f"Downloads/{name}.mkv", context=context) is None


def test_a_film_is_named_by_its_file_before_its_folder() -> None:
    path = "Movies.2018/Zulu.2018.700.MB.mkv"
    release = movie_parser.parse_path(path)
    assert release is not None
    assert (release.title, release.year) == ("Zulu", 2018)
    # The path rules write ``S02 01`` as ``S02E01`` before they read it.
    spaced = movie_parser.parse_path("Alpha (2018)/Zulu 2018 S02 01 1080p.mkv")
    assert spaced is not None
    assert spaced.title.startswith("Zulu")


def test_a_title_given_as_context_comes_before_the_file() -> None:
    path = "Show (2018)/Show.S01E02.2019.1080p.mkv"
    own = movie_parser.parse_path(path)
    named = movie_parser.parse_path(path, context=sp.TitleContext("Show"))
    assert own is not None
    assert named is not None
    assert (own.year, named.title, named.year) == (2019, "Show", 2018)


def test_a_season_named_by_its_title_alone_is_asked_for() -> None:
    name = "[Group] Series Title Curse (BD 1080p)"
    assert tv_parser.parse(name) is None
    # A film's name is not a season's.
    assert tv_parser.parse_season_title("Alien.1979.1080p") is None
    release = tv_parser.parse_season_title(name)
    assert release is not None
    assert (release.title, release.episodes.is_season_title) == ("Series Title Curse", True)


@pytest.mark.parametrize("parser", [tv_parser, movie_parser])
def test_all_names_resolve(parser: object) -> None:
    for name in getattr(parser, "__all__"):  # noqa: B009
        assert getattr(parser, name) is not None
