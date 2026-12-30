"""Normalized, typo-tolerant matching and relevance ranking for library search."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

_NON_WORD_RUNS = re.compile(r"[\W_]+", re.UNICODE)
_LEADING_ARTICLES = frozenset({"the", "a", "an"})
_UNCONDITIONAL_ROMAN: dict[str, str] = {
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
}
_CONTEXTUAL_BEFORE_NUMERAL = frozenset({"part", "episode", "chapter", "vol", "volume", "act"})
_CONTEXTUAL_MAP: dict[str, str] = {
    "i": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
}


@dataclass(frozen=True, slots=True)
class _PreparedQuery:
    empty: bool
    raw_needle: str
    folded: str
    compact: str
    tokens: tuple[str, ...]
    canon_folded: str
    canon_compact: str
    canon_tokens: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _PreparedTarget:
    raw_title_lower: str
    raw_sort_lower: str
    raw_key_lower: str
    f_title: str
    c_title: str
    t_title: tuple[str, ...]
    cf_title: str
    cc_title: str
    f_sort: str
    c_sort: str
    t_sort: tuple[str, ...]
    cf_sort: str
    cc_sort: str
    f_key: str
    c_key: str
    searchable_tokens: tuple[str, ...]
    initials: tuple[str, ...]


def normalize_query(text: str) -> str:
    """Fold apostrophes, ``&``, accents, case, and punctuation into single spaces."""

    cleaned = text.replace("'", "").replace("’", "").replace("&", " and ")
    if not cleaned.isascii():
        decomposed = unicodedata.normalize("NFKD", cleaned)
        cleaned = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return _NON_WORD_RUNS.sub(" ", cleaned.casefold()).strip()


def _canonical_tokens(tokens: tuple[str, ...]) -> tuple[str, ...]:
    if not tokens:
        return ()
    out: list[str] = []
    for index, tok in enumerate(tokens):
        mapped = _UNCONDITIONAL_ROMAN.get(tok)
        if mapped is not None:
            out.append(mapped)
        elif tok == "v" and index > 0:
            out.append("5")
        elif (
            index > 0 and tokens[index - 1] in _CONTEXTUAL_BEFORE_NUMERAL and tok in _CONTEXTUAL_MAP
        ):
            out.append(_CONTEXTUAL_MAP[tok])
        else:
            out.append(tok)
    return tuple(out)


def damerau_within(a: str, b: str, max_edits: int) -> bool:
    """Return True when optimal string alignment distance between a and b is <= max_edits."""

    if max_edits <= 0:
        return a == b
    if abs(len(a) - len(b)) > max_edits:
        return False
    if a == b:
        return True

    m = len(a)
    n = len(b)
    prev_prev = [0] * (n + 1)
    prev = list(range(n + 1))

    for i in range(1, m + 1):
        curr = [max_edits + 1] * (n + 1)
        curr[0] = i
        row_min = i
        a_char = a[i - 1]
        a_prev = a[i - 2] if i > 1 else ""

        for j in range(1, n + 1):
            b_char = b[j - 1]
            cost = 0 if a_char == b_char else 1
            best = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a_char == b[j - 2] and a_prev == b_char:
                best = min(best, prev_prev[j - 2] + 1)
            curr[j] = best
            row_min = min(row_min, best)

        if row_min > max_edits:
            return False
        prev_prev = prev
        prev = curr

    return prev[n] <= max_edits


def _max_edits(length: int) -> int:
    if length <= 4:
        return 0
    if length <= 8:
        return 1
    return 2


def _normalize_fields(text: str) -> tuple[str, str, tuple[str, ...]]:
    folded = normalize_query(text)
    if not folded:
        return ("", "", ())
    return (folded, folded.replace(" ", ""), tuple(folded.split()))


def _initials_for(tokens: tuple[str, ...]) -> list[str]:
    if len(tokens) < 3:
        return []
    values = ["".join(tok[0] for tok in tokens if tok)]
    if len(tokens) >= 4 and tokens[0] in _LEADING_ARTICLES:
        values.append("".join(tok[0] for tok in tokens[1:] if tok))
    return [value for value in values if len(value) >= 3]


@lru_cache(maxsize=256)
def _prepare_query(query: str) -> _PreparedQuery:
    if not query.strip():
        return _PreparedQuery(True, "", "", "", (), "", "", ())
    raw_needle = " ".join(query.casefold().split())
    folded, compact, tokens = _normalize_fields(query)
    if not folded:
        return _PreparedQuery(False, raw_needle, "", "", (), "", "", ())
    canon_tokens = _canonical_tokens(tokens)
    canon_folded = " ".join(canon_tokens)
    canon_compact = canon_folded.replace(" ", "")
    return _PreparedQuery(
        False,
        raw_needle,
        folded,
        compact,
        tokens,
        canon_folded,
        canon_compact,
        canon_tokens,
    )


@lru_cache(maxsize=16384)
def _prepare_target(title: str, sort_title: str, key: str) -> _PreparedTarget:
    f_title, c_title, t_title = _normalize_fields(title)
    f_sort, c_sort, t_sort = _normalize_fields(sort_title)
    f_key, c_key, _ = _normalize_fields(key)

    ct_title = _canonical_tokens(t_title)
    cf_title = " ".join(ct_title)
    cc_title = cf_title.replace(" ", "")

    ct_sort = _canonical_tokens(t_sort)
    cf_sort = " ".join(ct_sort)
    cc_sort = cf_sort.replace(" ", "")

    # Preserve order while deduplicating across raw and canonical title/sort tokens.
    searchable_tokens = tuple(dict.fromkeys((*t_title, *t_sort, *ct_title, *ct_sort)))

    initials: list[str] = [*_initials_for(t_title), *_initials_for(t_sort)]
    if ":" in title:
        sub_tokens = _normalize_fields(title.split(":", 1)[1])[2]
        initials.extend(_initials_for(sub_tokens))

    return _PreparedTarget(
        raw_title_lower=title.casefold(),
        raw_sort_lower=sort_title,
        raw_key_lower=key.casefold(),
        f_title=f_title,
        c_title=c_title,
        t_title=t_title,
        cf_title=cf_title,
        cc_title=cc_title,
        f_sort=f_sort,
        c_sort=c_sort,
        t_sort=t_sort,
        cf_sort=cf_sort,
        cc_sort=cc_sort,
        f_key=f_key,
        c_key=c_key,
        searchable_tokens=searchable_tokens,
        initials=tuple(dict.fromkeys(initials)),
    )


def _token_fuzzy_matches(qtok: str, ctok: str, budget: int) -> bool:
    if qtok in ctok:
        return True
    if budget <= 0:
        return False
    if damerau_within(qtok, ctok, budget):
        return True
    qlen = len(qtok)
    if qlen >= 6 and len(ctok) > qlen and qtok[0] == ctok[0]:
        if damerau_within(qtok, ctok[:qlen], budget):
            return True
        if len(ctok) > qlen and damerau_within(qtok, ctok[: qlen + 1], budget):
            return True
    return False


def library_match_rank(query: str, *, title: str, sort_title: str, key: str) -> int | None:
    """Score a library target against ``query``. Lower ranks match better; None means no match."""

    q = _prepare_query(query)
    if q.empty:
        return 0

    target = _prepare_target(title, sort_title, key)
    if not q.folded:
        if (
            q.raw_needle in target.raw_title_lower
            or q.raw_needle in target.raw_sort_lower
            or q.raw_needle in target.raw_key_lower
        ):
            return 3
        return None

    # Tier 0: exact match on display title or sort title (raw or canonical numeral form).
    if (
        q.folded in (target.f_title, target.f_sort)
        or q.compact in (target.c_title, target.c_sort)
        or q.canon_folded in (target.cf_title, target.cf_sort)
        or q.canon_compact in (target.cc_title, target.cc_sort)
    ):
        return 0

    # Tier 1: prefix match on display title or sort title.
    if (
        target.f_title.startswith(q.folded)
        or target.f_sort.startswith(q.folded)
        or target.c_title.startswith(q.compact)
        or target.c_sort.startswith(q.compact)
        or target.cf_title.startswith(q.canon_folded)
        or target.cf_sort.startswith(q.canon_folded)
        or target.cc_title.startswith(q.canon_compact)
        or target.cc_sort.startswith(q.canon_compact)
    ):
        return 1

    # Tier 2: every query token matches the prefix of a word in title/sort_title.
    if target.searchable_tokens and all(
        any(ctok.startswith(qtok) for ctok in target.searchable_tokens) for qtok in q.canon_tokens
    ):
        return 2

    # Tier 3: normalized, canonical, or raw substring across title, sort_title, or key.
    if (
        q.folded in target.f_title
        or q.folded in target.f_sort
        or q.compact in target.c_title
        or q.compact in target.c_sort
        or q.canon_folded in target.cf_title
        or q.canon_folded in target.cf_sort
        or q.canon_compact in target.cc_title
        or q.canon_compact in target.cc_sort
        or q.folded in target.f_key
        or q.compact in target.c_key
        or q.raw_needle in target.raw_title_lower
        or q.raw_needle in target.raw_sort_lower
        or q.raw_needle in target.raw_key_lower
    ):
        return 3

    # Tier 4: acronym/initials match for single tokens of >= 3 characters (including subtitles).
    if (
        len(q.tokens) == 1
        and len(q.compact) >= 3
        and any(initials.startswith(q.compact) for initials in target.initials)
    ):
        return 4

    # Tier 5: bounded typo tolerance (full-token and >= 6-char prefix typos).
    if target.searchable_tokens and all(
        any(
            _token_fuzzy_matches(qtok, ctok, _max_edits(len(qtok)))
            for ctok in target.searchable_tokens
        )
        for qtok in q.canon_tokens
    ):
        return 5

    if len(q.tokens) == 1 and len(q.compact) >= 5:
        budget = _max_edits(len(q.compact))
        if (target.c_title and damerau_within(q.compact, target.c_title, budget)) or (
            target.c_sort and damerau_within(q.compact, target.c_sort, budget)
        ):
            return 5

    return None
