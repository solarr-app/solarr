"""What a film's release name states, for a caller that knows it holds one.

A film's name can hold numbers that also read as an episode. Those readings are left
out, so ``parse`` finds the film where the package's own ``parse()`` ranks an episode
first. It does not tell the kinds apart: many episode names read as a film too. A name
that states neither a year nor much else reads as one only under its title's context.
"""

from __future__ import annotations

from . import api
from ._anchor import candidate_title_keys, context_title_keys
from ._kinds import MovieRelease, movie_release
from ._path import mark_spaced_episode, split_path
from .types import ParsedRelease, TitleContext

__all__ = [
    "MovieRelease",
    "parse",
    "parse_candidates",
    "parse_path",
    "parse_path_candidates",
]


def parse(name: str, *, context: TitleContext | None = None) -> MovieRelease | None:
    """The film release ``name`` is; ``None`` when nothing reads it as one."""

    return next(iter(parse_candidates(name, context=context)), None)


def parse_candidates(name: str, *, context: TitleContext | None = None) -> tuple[MovieRelease, ...]:
    """Every film reading of ``name``, the best first."""

    return _every(api.parse_candidates(name, context=context))


def parse_path(path: str, *, context: TitleContext | None = None) -> MovieRelease | None:
    """:func:`parse` for a file's path, reading its folder too."""

    return next(iter(parse_path_candidates(path, context=context)), None)


def parse_path_candidates(
    path: str, *, context: TitleContext | None = None
) -> tuple[MovieRelease, ...]:
    """:func:`parse_candidates` for a file's path, reading its folder too."""

    readings = api.parse_path_candidates(path, context=context)
    if readings and readings[0].episodes is not None:
        # Only the first shared reading is ranked, and it is an episode's. Of the
        # films, one of the context's title comes first, then what the file states.
        keys = context_title_keys(context)
        own = api.parse_candidates(mark_spaced_episode(split_path(path)[1]), context=context)
        readings = tuple(
            sorted(readings, key=lambda one: (not candidate_title_keys(one) & keys, one not in own))
        )
    return _every(readings)


def _every(releases: tuple[ParsedRelease, ...]) -> tuple[MovieRelease, ...]:
    return tuple(one for release in releases if (one := movie_release(release)) is not None)
