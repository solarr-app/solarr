"""Golden layouts for configurable naming (ADR-0050).

The defaults are pinned by ``test_media_naming.py``, which predates
configuration and still passes unchanged; these cases pin what configured
templates render, against Sonarr's and Radarr's token and multi-episode
semantics, and what a template is refused for.
"""

from __future__ import annotations

from datetime import date
from pathlib import PurePosixPath

import pytest

from solarr.media import (
    MOVIE_NAMING,
    TV_NAMING,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    TvModule,
    TvRecord,
)
from solarr.media._naming import (
    NamingTemplateError,
    TokenRule,
    check_template,
    render_template,
    resolve_values,
    text_value,
)
from solarr_parser import InterpretationShape

_SHOW = LibraryTarget("tv", "the-show")
_MOVIE = LibraryTarget("movie", "aeon-flux")
_THREE = tuple(MediaItem(_SHOW, f"s01e{number:02d}") for number in (1, 2, 3))
_SPECIAL = MediaItem(_SHOW, "s00e01")


def _show(
    settings: dict[str, str] | None = None, shape: InterpretationShape | None = None
) -> TvModule:
    return TvModule(
        "tv",
        (
            TvRecord(
                _SHOW,
                "The Show: Revisited?",
                (),
                (
                    *(
                        EpisodeRecord(
                            item,
                            1,
                            number,
                            absolute_numbers=(number + 12,),
                            air_date=date(2020, 1, number),
                        )
                        for number, item in enumerate(_THREE, start=1)
                    ),
                    EpisodeRecord(_SPECIAL, 0, 1),
                ),
                preferred_shape=shape,
                tvdb_id=4242,
            ),
        ),
        settings,
    )


@pytest.mark.parametrize(
    ("style", "expected"),
    [
        # Sonarr's renderings of one S01E01-E03 file, style by style.
        ("extend", "The Show Revisited - S01E01-02-03"),
        ("duplicate", "The Show Revisited - S01E01 - S01E02 - S01E03"),
        ("repeat", "The Show Revisited - S01E01E02E03"),
        ("scene", "The Show Revisited - S01E01-E02-E03"),
        ("range", "The Show Revisited - S01E01-03"),
        ("prefixed_range", "The Show Revisited - S01E01-E03"),
    ],
)
def test_multi_episode_styles_render_as_sonarr_does(style: str, expected: str) -> None:
    module = _show({"multi_episode_style": style})
    assert module.import_layout(_THREE).parts[-1] == expected
    # One episode is unaffected by the style.
    assert module.import_layout(_THREE[:1]).parts[-1] == "The Show Revisited - S01E01"


def test_episode_templates_follow_the_series_numbering_and_specials_folder() -> None:
    settings = {
        "standard_episode": "{Series.CleanTitle}.S{season:00}E{episode:00}",
        "daily_episode": "{Series Title} - {Air-Date}",
        "anime_episode": "{Series TitleThe} - {absolute:000}",
        "season_folder": "Season {season}",
        "specials_folder": "Specials",
        "multi_episode_style": "range",
    }
    standard = _show(settings)
    assert standard.import_layout(_THREE[:2]) == (
        PurePosixPath("The Show Revisited") / "Season 1" / "The.Show.Revisited.S01E01-02"
    )
    assert standard.import_layout((_SPECIAL,)).parts[1] == "Specials"
    dated = _show(settings, InterpretationShape.DATED_EPISODE)
    assert dated.import_layout(_THREE[1:2]).parts[-1] == "The Show Revisited - 2020-01-02"
    # A dated series whose episode has no date falls back to the standard
    # template rather than naming a file "Unknown".
    assert dated.import_layout((_SPECIAL,)).parts[-1] == "The.Show.Revisited.S00E01"
    anime = _show(settings, InterpretationShape.ABSOLUTE_EPISODE)
    assert anime.import_layout(_THREE).parts[-1] == "Show Revisited, The - 013-015"


def test_token_case_separator_and_optional_affixes_follow_upstream() -> None:
    values = {"Movie Title": text_value("The Thing: Part 2"), "Release Year": text_value(None)}
    assert render_template("{movie title}", values) == "the thing part 2"
    assert render_template("{MOVIE TITLE}", values) == "THE THING PART 2"
    assert render_template("{Movie_Title}", values) == "The_Thing_Part_2"
    # An empty value drops its prefix and suffix with it.
    assert render_template("{Movie Title}{ (Release Year)}", values) == "The Thing Part 2"
    assert render_template("{{literal}} {Movie Title}", values) == "{literal} The Thing Part 2"


def test_radarr_tag_wrappers_render_with_their_value_and_vanish_without_it() -> None:
    values = {"ImdbId": text_value("tt0083658"), "Edition Tags": text_value(None)}
    assert render_template("{imdb-{ImdbId}}", values) == "{imdb-tt0083658}"
    assert render_template("{imdbid-{ImdbId}}", values) == "{imdbid-tt0083658}"
    assert render_template("x{edition-{Edition Tags}}", values) == "x"
    assert (
        MOVIE_NAMING.problems(
            resolve_values(
                MOVIE_NAMING.fields,
                {
                    "movie_file": "{Movie Title} ({Release Year}) {imdb-{ImdbId}} {edition-{Edition Tags}}"
                },
            )
        )
        == {}
    )
    # A wrapper upstream has no tag for is not a token.
    assert (
        "malformed"
        in MOVIE_NAMING.problems(
            resolve_values(MOVIE_NAMING.fields, {"movie_folder": "{Movie Title} {tmdb-{TmdbId}}"})
        )["movie_folder"]
    )


def test_movie_templates_render_unicode_unsafe_titles_and_editions() -> None:
    module = MovieModule(
        "movie",
        (
            MovieRecord(
                _MOVIE,
                "The Æon Flux <Redux>",
                (),
                2005,
                (
                    MovieEdition(MediaItem(_MOVIE, "default"), is_default=True),
                    MovieEdition(MediaItem(_MOVIE, "final-cut"), ("Final Cut",)),
                ),
                imdb_id="tt0402022",
            ),
        ),
        {
            "movie_folder": "{Movie TitleFirstCharacter} {Movie CleanTitleThe} {Release Year}",
            "movie_file": "{Movie Title} {Release Year}{ [Edition Tags]}{ ImdbId}",
        },
    )
    assert module.import_layout((MediaItem(_MOVIE, "default"),)) == (
        PurePosixPath("Æ Æon Flux Redux, The 2005") / "The Æon Flux Redux 2005 tt0402022"
    )
    assert module.import_layout((MediaItem(_MOVIE, "final-cut"),)).parts[-1] == (
        "The Æon Flux Redux 2005 [Final Cut] tt0402022"
    )


def test_examples_are_the_import_layout_under_the_add_time_folder() -> None:
    values = resolve_values(TV_NAMING.fields, {"series_folder": "{Series TitleYear} [{TvdbId}]"})
    examples = {example.key: example.path for example in TV_NAMING.examples(values)}
    assert examples["series_folder"] == "The Séries Part 2 (2010) [12345]"
    assert examples["episode"] == (
        "The Séries Part 2 (2010) [12345]/Season 01/The Séries Part 2 - S01E01.mkv"
    )
    movie = resolve_values(MOVIE_NAMING.fields, None)
    assert [example.key for example in MOVIE_NAMING.examples(movie)] == [
        "movie_folder",
        "movie",
        "movie_edition",
    ]


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"standard_episode": "{Series Title} - {episode}"}, "standard_episode", "season and"),
        ({"season_folder": "Season"}, "season_folder", "season number"),
        ({"daily_episode": "{Series Title}"}, "daily_episode", "air date"),
        ({"anime_episode": "{Series Title}"}, "anime_episode", "absolute"),
        ({"series_folder": "{TvdbId}"}, "series_folder", "series title"),
        (
            # Radarr's alone: Sonarr has no 3D token.
            {"standard_episode": "{Series Title} S{season}E{episode} {MediaInfo 3D}"},
            "standard_episode",
            "unsupported token {MediaInfo 3D}",
        ),
        (
            {"standard_episode": "{Series Title} S{season}E{episode} {Custom Formats:-HDR}"},
            "standard_episode",
            "unsupported format",
        ),
        ({"colon_replacement": "custom"}, "colon_replacement", "must be one of"),
        ({"season_folder": "Season {season:xx}"}, "season_folder", "unsupported format"),
        ({"season_folder": "Season {season:00}|"}, "season_folder", "unsafe"),
        ({"multi_episode_style": "sideways"}, "multi_episode_style", "must be one of"),
    ],
)
def test_tv_templates_are_refused_with_the_reason(
    changes: dict[str, str], field: str, message: str
) -> None:
    problems = TV_NAMING.problems(resolve_values(TV_NAMING.fields, changes))
    assert message in problems[field]


def test_resolving_refuses_a_setting_no_scheme_declares() -> None:
    with pytest.raises(ValueError, match="unknown naming setting: bogus"):
        resolve_values(MOVIE_NAMING.fields, {"bogus": "x"})


def test_braced_token_wrapper_renders_braces_only_when_non_empty() -> None:
    rules = (TokenRule("Book Title"), TokenRule("Narrator"))
    assert check_template("{Book Title} {{{Narrator}}}", rules) == ("booktitle", "narrator")
    assert (
        render_template(
            "{Book Title} {{{Narrator}}}",
            {"Book Title": text_value("Dune"), "Narrator": text_value("Scott Brick")},
        )
        == "Dune {Scott Brick}"
    )
    assert (
        render_template(
            "{Book Title} {{{Narrator}}}",
            {"Book Title": text_value("Dune"), "Narrator": text_value("")},
        )
        == "Dune"
    )
    assert (
        render_template(
            "{{{Narrator}}} - {Book Title}",
            {"Book Title": text_value("Dune"), "Narrator": text_value(None)},
        )
        == "Dune"
    )
    assert (
        render_template(
            "A {{{Narrator}}} - {Book Title}",
            {"Book Title": text_value("Dune"), "Narrator": text_value(None)},
        )
        == "A - Dune"
    )
    assert render_template("{{Narrator}}", {"Narrator": text_value("Scott Brick")}) == "{Narrator}"
    with pytest.raises(NamingTemplateError, match="malformed|unmatched"):
        check_template("{{{Narrator}}", rules)
