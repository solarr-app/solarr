"""Candidate ordering (ADR-0010, ADR-0011)."""

from __future__ import annotations

from ._anchor import candidate_title_keys, context_title_keys
from .types import InterpretationShape, ParsedRelease, TitleContext


def _states_shape(release: ParsedRelease, shape: InterpretationShape) -> bool:
    """Whether an interpretation states the structure a target expects.

    The four shapes are predicates over parsed evidence rather than disjoint
    kinds, so one interpretation can satisfy several of them.
    """
    episodes = release.episodes
    if shape is InterpretationShape.UNNUMBERED:
        return episodes is None
    if episodes is None:
        return False
    if shape is InterpretationShape.SEASON_EPISODE:
        return bool(episodes.seasons or episodes.numbers or episodes.is_full_season)
    if shape is InterpretationShape.ABSOLUTE_EPISODE:
        return bool(episodes.absolute_numbers or episodes.special_absolute_numbers)
    return episodes.air_date is not None


def _canonical_key(release: ParsedRelease) -> tuple[str, int, str]:
    """Stable final ordering for candidates tied on every meaningful preference."""
    return (release.title.casefold(), release.year or -1, repr(release))


def rank(
    releases: set[ParsedRelease],
    legacy: ParsedRelease | None,
    context: TitleContext | None,
) -> tuple[ParsedRelease, ...]:
    """Order candidates by title evidence, shape preference and compatibility.

    Title evidence precedes shape preference because identity is more specific
    than numbering policy, and a shape preference is local to the context's
    title group: a candidate the context does not claim keeps its neutral
    order, so no unrelated interpretation can be promoted (ADR-0011). The
    numeric values are private implementation detail. Publicly, only the first
    candidate is primary; tail position must not be read as confidence.
    """
    if len(releases) <= 1:
        # Nothing to order; skip building sort keys for the common case.
        return tuple(releases)
    keys = context_title_keys(context)
    shape = None if context is None else context.preferred_shape

    def shape_rank(release: ParsedRelease, anchored: bool) -> int:
        if not anchored or shape is None or _states_shape(release, shape):
            return 0
        return 1

    def sort_key(release: ParsedRelease) -> tuple[bool, int, bool, tuple[str, int, str]]:
        anchored = bool(candidate_title_keys(release) & keys)
        return (
            not anchored,
            shape_rank(release, anchored),
            release != legacy,
            _canonical_key(release),
        )

    return tuple(sorted(releases, key=sort_key))
