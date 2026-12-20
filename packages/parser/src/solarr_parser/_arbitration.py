"""Decisions between recognizers.

A recognizer reads one numbering shape and knows nothing of the others. Where
two of them can both read a name, which reading stands is decided here, at the
seam ADR-0010 names, and not inside either recognizer.
"""

from __future__ import annotations

import re

from ._absolute import AbsoluteParse, fold_digits, parse_absolute
from ._episodes import EpisodeParse, Spans, find_daily_date, has_series_season_marker
from ._markers import has_tv_marker
from ._movie import MovieParse
from ._tokens import TOKEN_END, TOKEN_START

_BARE_NUMBER_RE = re.compile(rf"{TOKEN_START}\d{{3,4}}{TOKEN_END}")


def absolute_reading(raw: str, protected_spans: Spans = ()) -> AbsoluteParse | None:
    """The anime reading of ``raw``, unless an air date outranks it.

    A name that states an air date is a daily release, and the digits the
    absolute recognizer found belong to that date or to the title. A reading
    the recognizer marks as not yielding (the Turkish episode word, the
    CJK-prefixed pack) stands regardless.
    """
    absolute = parse_absolute(raw, protected_spans)
    if absolute is None or not absolute.yields_to_air_date:
        return absolute
    return None if find_daily_date(fold_digits(raw)) is not None else absolute


def prefers_movie(raw: str, episode: EpisodeParse | None, movie: MovieParse) -> bool:
    """Whether the legacy primary-result heuristic selects the movie reading.

    The episode parser claims bare numbers as compact season/episode markers
    (``1776`` → S17E76), which is exactly what a movie year looks like. A name
    with a stated year, no explicit TV marker and no air date is therefore a
    movie unless another compact number follows the year.

    This function chooses only the compatibility primary; ADR-0010 keeps both
    structurally valid readings in the candidate set.
    """
    if episode is None or movie.is_anime:
        return True
    if movie.year is None or episode.episodes.air_date is not None:
        return False
    if has_tv_marker(raw) or has_series_season_marker(raw):
        return False
    tail = raw if movie.year_end is None else raw[movie.year_end :]
    return _BARE_NUMBER_RE.search(tail) is None
