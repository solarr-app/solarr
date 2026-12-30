"""One kind's result types, taken from the readings both kinds share (ADR-0097).

``ParsedRelease`` holds every fact of a film or an episode. A TV reading never
states a film's facts, nor a film reading an episode's, so nothing is lost here.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any

from .types import Episodes, Language, ParsedRelease, Quality


@dataclass(frozen=True, slots=True)
class VideoRelease:
    """What a film's and an episode's name both state; as in ``ParsedRelease``."""

    release_title: str
    title: str
    title_without_year: str
    normalized_title: str
    all_titles: tuple[str, ...] = ()
    year: int | None = None
    quality: Quality = field(default_factory=Quality)
    languages: tuple[Language, ...] = (Language.UNKNOWN,)
    release_group: str | None = None
    release_hash: str | None = None
    subtitle_languages: tuple[Language, ...] = ()


@dataclass(frozen=True, slots=True)
class TvRelease(VideoRelease):
    """What a TV release's name states."""

    episodes: Episodes = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class MovieRelease(VideoRelease):
    """What a film's release name states."""

    edition: str | None = None
    """``Director's Cut``, ``IMAX``, …"""
    tmdb_id: int | None = None
    imdb_id: str | None = None
    hardcoded_subs: str | None = None
    """Hardcoded-subtitle tag (``KORSUB``) or ``Generic Hardcoded Subs``."""


def _facts(kind: type[VideoRelease], release: ParsedRelease) -> dict[str, Any]:
    return {one.name: getattr(release, one.name) for one in fields(kind)}


def tv_release(release: ParsedRelease) -> TvRelease | None:
    """``release`` as a TV reading; ``None`` for a film's."""

    return None if release.episodes is None else TvRelease(**_facts(TvRelease, release))


def movie_release(release: ParsedRelease) -> MovieRelease | None:
    """``release`` as a film's reading; ``None`` for a TV one."""

    return MovieRelease(**_facts(MovieRelease, release)) if release.episodes is None else None
