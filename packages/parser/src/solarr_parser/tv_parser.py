"""What a TV release's name states, for a caller that knows it holds one.

Anime is TV: a name's absolute numbers are in ``episodes.absolute_numbers``, and
``TitleContext.preferred_shape`` says that a series is numbered that way.

Film names often hold numbers that also read as an episode, ``1776.1979.720p`` as
S17E76. ``parse`` and ``parse_path`` therefore return ``None`` for a name that, read
without a context, is best read as a film's. The candidate functions return every TV
reading, however weak.
"""

from __future__ import annotations

from . import api
from ._kinds import TvRelease, tv_release
from .types import ParsedRelease, TitleContext

__all__ = [
    "TvRelease",
    "parse",
    "parse_candidates",
    "parse_path",
    "parse_path_candidates",
    "parse_season_title",
]


def parse(name: str, *, context: TitleContext | None = None) -> TvRelease | None:
    """The TV release ``name`` is; ``None`` when it reads best as a film's or as nothing.

    ``context`` chooses between TV readings and has no part in that decision: it would
    favor the film reading "Dark" of ``Dark.2017.S01E01`` over the episode, whose
    title reads "Dark 2017".
    """

    readings = api.parse_candidates(name, context=context)
    return _best(readings if context is None else api.parse_candidates(name), readings)


def parse_candidates(name: str, *, context: TitleContext | None = None) -> tuple[TvRelease, ...]:
    """Every TV reading of ``name``, the best first."""

    return _every(api.parse_candidates(name, context=context))


def parse_path(path: str, *, context: TitleContext | None = None) -> TvRelease | None:
    """:func:`parse` for a file's path, reading its folder too."""

    readings = api.parse_path_candidates(path, context=context)
    return _best(readings if context is None else api.parse_path_candidates(path), readings)


def parse_path_candidates(
    path: str, *, context: TitleContext | None = None
) -> tuple[TvRelease, ...]:
    """:func:`parse_candidates` for a file's path, reading its folder too."""

    return _every(api.parse_path_candidates(path, context=context))


def parse_season_title(name: str) -> TvRelease | None:
    """A whole season that ``name`` states only by that season's own title.

    Almost any title reads as one, so this is a guess to check against the season
    titles you know. ``None`` when the name also reads as an episode or a film.
    """

    if api.parse_candidates(name):
        return None
    release = api.parse_season_title(name)
    return None if release is None else tv_release(release)


def _best(
    neutral: tuple[ParsedRelease, ...], readings: tuple[ParsedRelease, ...]
) -> TvRelease | None:
    if neutral and neutral[0].episodes is None:
        return None
    return next(iter(_every(readings)), None)


def _every(releases: tuple[ParsedRelease, ...]) -> tuple[TvRelease, ...]:
    return tuple(one for release in releases if (one := tv_release(release)) is not None)
