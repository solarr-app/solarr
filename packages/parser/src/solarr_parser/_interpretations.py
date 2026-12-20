"""Release-interpretation collection: the single ambiguity seam.

ADR-0010 makes this the one place where recognizer proposals meet, scoped to
one library target per call by ADR-0011. Recognizer provenance and ranking
weights stay private; callers receive homogeneous ``ParsedRelease`` values
through the public candidate functions. Assembly, title anchoring, ranking and
path composition each have their own module (``assemble``, ``_anchor``,
``rank``, ``_path_candidates``).
"""

from __future__ import annotations

import re

from ._absolute import AbsoluteParse
from ._anchor import candidate_title_keys, synthesized_for_anchor, title_anchors
from ._arbitration import absolute_reading, prefers_movie
from ._assemble import RawFacts, assemble_absolute, assemble_episode, assemble_movie
from ._episodes import (
    EpisodeParse,
    is_daily_rejection,
    parse_episode_name,
)
from ._movie import MovieParse, parse_movie
from ._rank import rank
from .types import ParsedRelease, TitleContext

_HASH_TOKEN_RE = re.compile(r"[A-Za-z0-9]{8,}")
_UNPACK_PREFIX_RE = re.compile(r"^_unpack\s+", re.IGNORECASE)
_FILE_EXTENSION_RE = re.compile(r"\.[A-Za-z0-9]{2,4}$")
_DOTTED_HEX_TAIL_RE = re.compile(r"^[a-z]+(?:\.[a-z]+)*\.[a-f0-9]{6,}$")
_GLUED_WORD_NUMBER_RE = re.compile(r"^[a-z]+\d+[a-z]+$")
_OBFUSCATED_DATE_CODE_RE = re.compile(r"^[a-z]+-\d{6}_\d{3,4}-\d{3,4}-?$", re.IGNORECASE)
_INVALID_COMPLETE_RE = re.compile(
    r"\(\s*(?:\d{4}|s\d{1,4}e\d{1,4})\s*\)\s*complete\s+\d{3,4}p\b", re.IGNORECASE
)
_ALL_CAPS_RE = re.compile(r"[A-Z ]+")


def _is_crap(raw: str) -> bool:
    """Whether ``raw`` is not a release name at all.

    This rejects random tokens, hashes and obfuscated filenames rather than a
    release shape the parser merely does not understand. The rules match both
    upstream projects' ``crap_parser_fixture`` cases.
    """
    lowered = raw.casefold()
    if "yenc" in lowered or "specials/" in lowered:
        return True
    stripped = _UNPACK_PREFIX_RE.sub("", raw)
    stem = _FILE_EXTENSION_RE.sub("", stripped)
    if _GLUED_WORD_NUMBER_RE.fullmatch(stem):
        return True
    if _DOTTED_HEX_TAIL_RE.fullmatch(stem):
        return True
    if _OBFUSCATED_DATE_CODE_RE.fullmatch(raw):
        return True
    tokens = stem.split()
    if tokens and all(_HASH_TOKEN_RE.fullmatch(token) for token in tokens):
        return True
    if _ALL_CAPS_RE.fullmatch(raw):
        return True
    return bool(_INVALID_COMPLETE_RE.search(raw))


def _proposals(
    raw: str,
) -> tuple[AbsoluteParse | None, EpisodeParse | None, MovieParse | None]:
    """What each recognizer reads in ``raw``, before any is assembled."""
    return absolute_reading(raw), parse_episode_name(raw), parse_movie(raw)


def trace(release_title: str) -> tuple[tuple[str, ParsedRelease], ...]:
    """Each neutral reading of a name beside the rule that produced it.

    Private diagnostics: rule names are provenance, not contract, and may be
    renamed. Answers "why did this name parse that way" without a debugger,
    and lets the suite check that no rule is dead. Unranked, and without the
    garbage and daily-rejection gates the public functions apply.
    """
    raw = release_title.strip()
    facts = RawFacts(raw)
    absolute, episode, movie = _proposals(raw)
    readings: list[tuple[str, ParsedRelease]] = []
    if absolute is not None:
        readings.append((absolute.rule, assemble_absolute(facts, absolute)))
    if episode is not None:
        readings.append((episode.rule, assemble_episode(facts, episode)))
    if movie is not None:
        readings.append((movie.rule, assemble_movie(facts, movie)))
    return tuple(readings)


def parse_candidates(
    release_title: str, context: TitleContext | None = None
) -> tuple[ParsedRelease, ...]:
    """Collect, deduplicate and rank every valid release interpretation.

    Absolute, standard-episode and movie recognizers are proposals behind this
    private seam. Global garbage/daily-rejection rules run before proposals are
    exposed, and a context may add/rank candidates without removing the neutral
    set. The legacy arbitration result remains primary without a context, and
    also under a context whose title group the name does not state.
    """
    raw = release_title.strip()
    if not raw or _is_crap(raw):
        return ()

    absolute, episode, movie = _proposals(raw)
    if absolute is None and episode is None and is_daily_rejection(raw):
        return ()

    facts = RawFacts(raw)
    absolute_release = None if absolute is None else assemble_absolute(facts, absolute)
    episode_release = None if episode is None else assemble_episode(facts, episode)
    movie_release = None if movie is None else assemble_movie(facts, movie)

    if absolute_release is not None:
        legacy = absolute_release
    elif movie is not None and movie_release is not None and prefers_movie(raw, episode, movie):
        legacy = movie_release
    else:
        legacy = episode_release

    releases = {
        release
        for release in (absolute_release, episode_release, movie_release)
        if release is not None
    }
    for anchor in title_anchors(raw, context):
        if any(anchor.key in candidate_title_keys(release) for release in releases):
            continue
        releases.update(synthesized_for_anchor(facts, anchor))
    return rank(releases, legacy, context)


_SPECIAL_WORD_RE = re.compile(r"\bspecial\b", re.IGNORECASE)


def is_possible_special(release: ParsedRelease) -> bool:
    """Whether a reading may name a special: the ``E00`` slot, or the word
    "special" stated by the release but not by its title."""
    episodes = release.episodes
    if episodes is not None and 0 in episodes.numbers:
        return True
    if _SPECIAL_WORD_RE.search(release.release_title) is None:
        return False
    return _SPECIAL_WORD_RE.search(release.title) is None
