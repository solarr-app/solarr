"""Assembly of recognizer proposals into public ``ParsedRelease`` values.

A recognizer states numbering and a title. Everything else a result carries is
either a fact of the whole name (quality, languages, group, ids) or derived
from the title (year, aliases, matching key), and is added here so that every
release shape gets it the same way.
"""

from __future__ import annotations

import re
from functools import cached_property

from ._absolute import AbsoluteParse
from ._episodes import EpisodeParse
from ._ids import imdb_id, tmdb_id
from ._language import parse_languages, parse_subtitle_languages
from ._markers import TITLE_MARKER_RE
from ._movie import MovieParse
from ._path import remove_file_extension
from ._quality import parse_quality
from ._release_group import parse_release_group
from ._title import normalized_title
from ._tokens import YEAR_PATTERN
from .types import Episodes, Language, ParsedRelease, Quality

_ALIAS_SEPARATOR_RE = re.compile(r"\s*/\s*|[\s._]+aka[\s._]+", re.IGNORECASE)
_KORSUB_RE = re.compile(r"(?<![A-Za-z0-9])(korsubs?)(?![A-Za-z0-9])", re.IGNORECASE)
_GENERIC_HARDCODED_SUBS_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:hc|subbed)(?![A-Za-z0-9])", re.IGNORECASE
)
_TRAILING_YEAR_RE = re.compile(rf"[\s._-]+\(?({YEAR_PATTERN})\)?$")
_TITLE_YEAR_RE = re.compile(rf"(?:^|[\s._(\-])({YEAR_PATTERN})\)?$")
_PAREN_ALIAS_RE = re.compile(r"(.+?)\s+\(([^()]+)\)")
_YEAR_RE = re.compile(YEAR_PATTERN)
_ALIAS_LEADING_GROUPS_RE = re.compile(r"^(?:\s*\[[^]]*\])+(?:\s*)")
_ALIAS_LEADING_CJK_GROUPS_RE = re.compile(r"^(?:\s*【[^】]*】)+\s*")
_PATH_START_RE = re.compile(r"^\s*(?:[A-Za-z]:)?[\\/]")
_BRACKET_PAIRS = {"[": "]", "(": ")", "【": "】"}
_BRACKET_CLOSERS = frozenset(_BRACKET_PAIRS.values())
_ALIAS_TRAILING_PARENS_RE = re.compile(r"(?:\s*\([^()]*\))+\s*$")
_ALIAS_OPEN_PAREN_RE = re.compile(r"\s*\(?\s*$")
_WHITESPACE_RE = re.compile(r"\s+")


def clean_alias(value: str) -> str:
    value = _ALIAS_LEADING_GROUPS_RE.sub("", value)
    value = _ALIAS_TRAILING_PARENS_RE.sub("", value)
    value = _ALIAS_OPEN_PAREN_RE.sub("", value)
    value = value.replace(".", " ").replace("_", " ")
    return _WHITESPACE_RE.sub(" ", value).strip(" -/()")


def _within_brackets(piece: str) -> tuple[str, bool]:
    """One piece of a split title region without what the split cut off, and
    whether the split did cut a bracket.

    A separator inside a bracket leaves each side with half of the pair. Past
    a closer that was never opened is the next group (``Title][``). An opener
    that never closes is where a bracketed list of titles starts
    (``★新番★[Title``), so the title is what follows it; an open parenthesis
    starts an annotation (``Title (2024``), so the title is what precedes it.
    """
    piece = _ALIAS_LEADING_CJK_GROUPS_RE.sub("", _ALIAS_LEADING_GROUPS_RE.sub("", piece))
    open_at: list[int] = []
    cut = False
    for index, character in enumerate(piece):
        if character in _BRACKET_PAIRS:
            open_at.append(index)
        elif character in _BRACKET_CLOSERS:
            if not open_at or _BRACKET_PAIRS[piece[open_at[-1]]] != character:
                piece, cut = piece[:index], True
                break
            open_at.pop()
    for index in reversed(open_at):
        before, after = piece[:index], piece[index + 1 :]
        if piece[index] != "(" and after.strip():
            return after, True
        piece = before
    return piece, cut or bool(open_at)


def _alternative_titles(raw: str, title: str, title_end: int | None) -> tuple[str, ...]:
    """Alternative titles stated before the numbering (``A / B``, ``A AKA B``).

    The titles end at the last season or season-episode token, since a name
    can repeat its marker per title (``A (S2E1) / B (S2E1)``). A name with no
    such token ends them where the recognizer's own marker starts
    (``title_end``), so a slash in an episode title, a path or a ``[01/24]``
    part counter is not read as an alias separator. A reading composed without
    a recognizer (a folder-supplied season) has no offset and searches the
    whole name.

    A path states no alternative titles: its slashes separate folders.
    """
    if _PATH_START_RE.match(raw):
        return ()
    markers = list(TITLE_MARKER_RE.finditer(raw))
    if markers:
        prefix = raw[: markers[-1].start()]
    elif title_end is not None:
        prefix = raw[:title_end]
    else:
        prefix = raw
    if not _ALIAS_SEPARATOR_RE.search(prefix):
        return ()

    candidates: list[str] = []
    for piece in _ALIAS_SEPARATOR_RE.split(prefix):
        inside, cut = _within_brackets(piece)
        candidate = clean_alias(inside.rstrip(" -"))
        # Half of a part counter (``[01/54]``) is a number; a title stated
        # whole may be one too (``1923 / Other Title``).
        if not candidate or candidate in candidates or (cut and candidate.isdigit()):
            continue
        candidates.append(candidate)
    if title and title not in candidates:
        candidates.append(title)
    return tuple(candidates)


def _hardcoded_subs(raw: str) -> str | None:
    match = _KORSUB_RE.search(raw)
    if match is not None:
        return match.group(1)
    return "Generic Hardcoded Subs" if _GENERIC_HARDCODED_SUBS_RE.search(raw) else None


class RawFacts:
    """Facts that depend only on the raw name, read at most once per name.

    Quality, languages and the shared release-group reading are functions of
    the whole string, not of an interpretation, so every candidate assembled
    from one name shares them instead of re-running the facet parsers per
    candidate. Lazy: a name no recognizer claims never pays for them.
    """

    def __init__(self, raw: str) -> None:
        self.raw = raw

    @cached_property
    def release_title(self) -> str:
        return remove_file_extension(self.raw)

    @cached_property
    def quality(self) -> Quality:
        return parse_quality(self.raw)

    @cached_property
    def languages(self) -> tuple[Language, ...]:
        return parse_languages(self.raw)

    @cached_property
    def subtitle_languages(self) -> tuple[Language, ...]:
        return parse_subtitle_languages(self.raw)

    @cached_property
    def release_group(self) -> str | None:
        return parse_release_group(self.raw)


def _release_group_of(facts: RawFacts, from_facet: str | None) -> str | None:
    """The group for a whole parse: whatever the facet read, else the shared
    group parser over the raw name.

    Upstream assigns ``ReleaseGroup = ParseReleaseGroup(releaseTitle)`` once for
    every release shape, so the field and the companion ``parse_release_group``
    can never disagree. Ours used to, on every path but anime (gap G-1) — the
    facets only fill the field when their own regex happens to capture a
    subgroup. A facet's reading still wins: the anime paths capture a bracketed
    fansub prefix from a name whose *shape* they already know.
    """
    return from_facet if from_facet is not None else facts.release_group


def assemble_movie(facts: RawFacts, movie: MovieParse) -> ParsedRelease:
    raw = facts.raw
    title = movie.title
    title_without_year = _TRAILING_YEAR_RE.sub("", title)
    return ParsedRelease(
        release_title=facts.release_title,
        title=title,
        title_without_year=title_without_year,
        normalized_title=normalized_title(title, movie.year if movie.year_follows_title else None),
        all_titles=movie.all_titles,
        year=movie.year,
        quality=facts.quality,
        languages=facts.languages,
        release_group=_release_group_of(facts, movie.release_group),
        release_hash=movie.release_hash,
        edition=movie.edition,
        tmdb_id=tmdb_id(raw),
        imdb_id=imdb_id(raw),
        hardcoded_subs=_hardcoded_subs(raw),
        subtitle_languages=facts.subtitle_languages,
    )


def assemble(
    facts: RawFacts,
    title: str,
    episodes: Episodes,
    release_group: str | None = None,
    release_hash: str | None = None,
    title_end: int | None = None,
) -> ParsedRelease:
    raw = facts.raw
    title_without_year = _TRAILING_YEAR_RE.sub("", title)
    title_year = _TITLE_YEAR_RE.search(title)
    year = (
        int(title_year.group(1)) if title_year is not None and episodes.air_date is None else None
    )
    aliases = _alternative_titles(raw, title, title_end)
    alias_match = _PAREN_ALIAS_RE.fullmatch(title)
    if alias_match is not None and not aliases:
        # ``Title (Other Title)`` states two titles; ``Title (2011)`` states
        # one and its year, and the year is not a title a library can hold.
        named, bracketed = alias_match.groups()
        aliases = (named,) if _YEAR_RE.fullmatch(bracketed) else (named, bracketed)
    return ParsedRelease(
        release_title=facts.release_title,
        title=title,
        title_without_year=title_without_year,
        normalized_title=normalized_title(title),
        all_titles=aliases,
        year=year,
        quality=facts.quality,
        languages=facts.languages,
        release_group=_release_group_of(facts, release_group),
        release_hash=release_hash,
        episodes=episodes,
        subtitle_languages=facts.subtitle_languages,
    )


def assemble_absolute(facts: RawFacts, parsed: AbsoluteParse) -> ParsedRelease:
    return assemble(
        facts,
        parsed.title,
        parsed.episodes,
        parsed.release_group,
        parsed.release_hash,
        parsed.title_end,
    )


def assemble_episode(facts: RawFacts, parsed: EpisodeParse) -> ParsedRelease:
    return assemble(facts, parsed.title, parsed.episodes, title_end=parsed.title_end)
