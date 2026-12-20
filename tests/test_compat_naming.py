"""Derived-title behavior outside the examples owned by compatibility replay."""

from __future__ import annotations

from solarr.compat.naming import clean_title, movie_slug, series_slug, sort_title


def test_movie_slug_with_no_tmdb_id_is_empty() -> None:
    assert movie_slug(None) == ""


def test_sort_title_drops_a_leading_article() -> None:
    assert sort_title("The Wire") == "wire"
    assert sort_title("A Beautiful Mind") == "beautiful mind"
    assert sort_title("An Education") == "education"


def test_sort_title_leaves_an_article_embedded_mid_title() -> None:
    assert sort_title("Once Upon a Time") == "once upon a time"


def test_sort_title_collapses_whitespace() -> None:
    assert sort_title("Blade   Runner   2049") == "blade runner 2049"


def test_sort_title_empty_string() -> None:
    assert sort_title("") == ""


def test_series_slug_punctuation_becomes_single_hyphens() -> None:
    assert series_slug("Marvel's Agents of S.H.I.E.L.D.") == "marvel-s-agents-of-s-h-i-e-l-d"


def test_series_slug_has_no_leading_or_trailing_hyphen() -> None:
    assert series_slug("!Breaking Bad!") == "breaking-bad"


def test_series_slug_empty_string() -> None:
    assert series_slug("") == ""


def test_series_slug_unicode_title() -> None:
    # Non-ASCII letters are not in the a-z0-9 keep-set, so they are treated
    # like any other separator rather than preserved; this pins that choice
    # rather than asserting it is what upstream would answer, since no
    # captured title exercises non-ASCII characters.
    assert series_slug("Émile & Fils") == "mile-fils"


def test_clean_title_empty_string() -> None:
    assert clean_title("") == ""


def test_clean_title_unicode_accents_fold() -> None:
    assert clean_title("Café") == "cafe"
