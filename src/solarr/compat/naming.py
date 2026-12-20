"""Derived title fields the Sonarr/Radarr library reads carry.

Phase 2 slice 2.3. Upstream's ``series``/``movie`` rows are not just the
title a user typed: each one also carries a ``sortTitle``, a ``cleanTitle``
(used for fuzzy matching against release names) and a ``titleSlug`` (used in
URLs and, for Radarr, folder-linking heuristics). Slice 2.0's capture
(``docs/compat-scope-capture.md``, extracted in ``tests/compat_library.py``)
recorded exactly two rows of these fields — Sonarr's "Breaking Bad" and
Radarr's "Blade Runner 2049" — so every rule below is only as well-pinned as
those two examples allow; see each function's docstring for what is and is
not actually observed.
"""

from __future__ import annotations

import re
from functools import lru_cache

from solarr_parser import normalize_title

# Articles upstream's sort-title rule drops when they open a title. Only
# English ones: neither captured case exercises another language, so this is
# an assumption about upstream behaviour, not a pinned fact.
_LEADING_ARTICLES = ("the", "a", "an")
_WHITESPACE_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


@lru_cache(maxsize=16384)
def clean_title(title: str) -> str:
    """Upstream's ``cleanTitle``: a normalized key used for fuzzy matching.

    This delegates to :func:`solarr_parser.normalize_title` rather than
    reimplementing the rule, because the parser's normalizer already
    reproduces both captured values exactly (``"Breaking Bad"`` ->
    ``"breakingbad"``, ``"Blade Runner 2049"`` -> ``"bladerunner2049"``) and
    the parser is the one place title-normalization logic is meant to live
    (``packages/parser`` has zero dependencies and is meant to be reused
    outside Solarr). The parser's normalizer is more aggressive than
    upstream's real rule — it also strips embedded common words like "of"
    and folds accented letters — but neither captured case contains those, so
    this module cannot tell where the two rules would actually diverge.
    """

    return normalize_title(title)


@lru_cache(maxsize=16384)
def sort_title(title: str) -> str:
    """Upstream's ``sortTitle``: lowercased, with a leading article dropped.

    Both captured values ("breaking bad", "blade runner 2049") are just the
    lowercased title with whitespace collapsed — neither one opens with an
    article, so this function's article-dropping branch is written from
    general knowledge of upstream's behaviour, not from anything the capture
    actually exercised. Treat it as the best guess it is until a capture with
    a leading "The"/"A"/"An" title pins it.
    """

    collapsed = _WHITESPACE_RE.sub(" ", title.strip()).lower()
    for article in _LEADING_ARTICLES:
        prefix = f"{article} "
        if collapsed.startswith(prefix):
            return collapsed[len(prefix) :]
    return collapsed


@lru_cache(maxsize=16384)
def series_slug(title: str) -> str:
    """Upstream's Sonarr ``titleSlug``: a kebab-case form of the title.

    Pinned by the one captured case: ``"Breaking Bad"`` -> ``"breaking-bad"``.
    Non-alphanumeric runs become a single hyphen, and the result never has a
    leading or trailing hyphen. The keep-set is ASCII ``a-z0-9``, so a
    non-ASCII letter is treated as a separator rather than preserved or
    transliterated — the capture never exercises a non-ASCII title, so this
    is a documented choice, not an observed fact.
    """

    return _NON_ALNUM_RE.sub("-", title.lower()).strip("-")


def movie_slug(tmdb_id: int | None) -> str:
    """Upstream's Radarr ``titleSlug``: the TMDB id itself, as a string.

    Pinned by the captured case: Radarr answers ``"335984"`` for "Blade
    Runner 2049", whose ``tmdbId`` is ``335984`` — not a kebab-cased title as
    Sonarr's ``series_slug`` produces. That asymmetry is upstream's own; this
    function reproduces it rather than papering over it with a consistent
    scheme. Radarr can carry a movie with no TMDB id (not yet matched); the
    capture never exercises that case, so this returns ``""`` rather than
    guessing at a fallback upstream was never observed to use.
    """

    if tmdb_id is None:
        return ""
    return str(tmdb_id)
