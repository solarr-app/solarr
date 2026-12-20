"""External identifiers a release name or a caller states (TMDb, IMDb)."""

from __future__ import annotations

import re

_TMDB_ID_RE = re.compile(r"\{tmdbid-(\d+)\}|[\[{]tmdb-(\d+)[\]}]", re.IGNORECASE)
_IMDB_IN_TITLE_RE = re.compile(r"\[(tt\d{7,8})\]", re.IGNORECASE)
_IMDB_ID_RE = re.compile(r"^(?:tt)?(\d+)$", re.IGNORECASE)


def tmdb_id(raw: str) -> int | None:
    """The TMDb id a name tags itself with (``{tmdbid-603}``, ``[tmdb-603]``)."""
    match = _TMDB_ID_RE.search(raw)
    if match is None:
        return None
    return int(match.group(1) or match.group(2))


def imdb_id(raw: str) -> str | None:
    """The bracketed IMDb id a name carries (``[tt0133093]``)."""
    match = _IMDB_IN_TITLE_RE.search(raw)
    return None if match is None else match.group(1)


def normalize_imdb_id(value: str) -> str | None:
    """``tt``-prefixed, at least seven digits; ``None`` if not an IMDb id."""
    match = _IMDB_ID_RE.match(value)
    if match is None:
        return None
    return f"tt{match.group(1).zfill(7)}"
