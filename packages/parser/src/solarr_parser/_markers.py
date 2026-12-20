"""Detection-only views of episode and season numbering.

``_episodes`` and ``_absolute`` own *extraction*: which numbers a name states.
Other modules only need to ask whether a name carries a marker at all, and
each question tolerates a different amount of noise. Those questions used to
be private patterns in six modules, so a marker spelling learned by one was
unknown to the rest. They live together here; a difference between two of
them is deliberate and stated beside the pattern.
"""

from __future__ import annotations

import re

from ._tokens import (
    SEASON_WORD_PATTERN,
    TOKEN_END,
    TOKEN_START,
    VIDEO_DIMENSION_PATTERN,
)

_B = TOKEN_START
_E = TOKEN_END

# --- does the name state TV numbering at all? --------------------------------

# The widest net: any explicit marker spelling, in any language the season
# words cover. The seam uses it to keep a name with a year from being read as
# a movie when it also states an episode.
TV_MARKER_RE = re.compile(
    rf"{TOKEN_START}(?:s[\s_-]*\d{{1,4}}[\s._-]*(?:e(?:p)?[\s.]*\d{{1,5}})?"
    rf"|(?:{SEASON_WORD_PATTERN})\s*\d{{1,4}}"
    rf"|(?:episode|ep|e|part|cap(?:itulo)?)\s*\.?\s*\d{{1,5}}"
    rf"|\d{{1,4}}x\d{{1,5}}|\d{{1,4}}-\d{{1,3}}|\d{{1,5}}of\d{{1,5}}"
    rf"|se\.?\d{{1,4}}\s+afl\.?\s*\d{{1,5}})",
    re.IGNORECASE,
)
_DIMENSION_RE = re.compile(VIDEO_DIMENSION_PATTERN, re.IGNORECASE)


def has_tv_marker(text: str) -> bool:
    for marker in TV_MARKER_RE.finditer(text):
        # A bare 1280x720-style token is a video dimension, not ``season x
        # episode``. Other x-markers are release conventions handled here.
        if not _DIMENSION_RE.fullmatch(marker.group(0).strip(" []")):
            return True
    return False


# An explicit ``SxxEyy``, ``NxM`` or ``E``/``EP`` marker and nothing looser.
# Guards the fansub-movie shape against an episode the numbering paths
# declined.
EXPLICIT_EPISODE_MARKER_RE = re.compile(
    rf"{_B}(?:s\d{{1,4}}[\s._-]*e\d{{1,5}}|\d{{1,4}}x\d{{1,5}}|e(?:p)?\.?[\s._]*\d{{1,4}})",
    re.IGNORECASE,
)

# --- where does the title end? ------------------------------------------------

# The season or season-episode token a title's aliases stop before. English
# only: alias splitting runs on names the standard recognizers already read.
TITLE_MARKER_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"s[\s._-]*\d{1,4}(?:[\s._-]*e(?:p)?[\s.]*\d{1,5})?"
    r"|season\s*\d{1,4}"
    r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)

# --- does a file name state its own season? -----------------------------------

# What makes a file name state its *own* season, so no folder may override it.
# ``720p``/``1080p`` are excluded by the trailing word boundary (the ``p`` is a
# word character), which is what keeps ``E05-06 - … HDTV-720p`` season-less.
STATES_OWN_SEASON_RE = re.compile(
    r"\bS\d{1,3}\W?E\d|\bS\d{1,2}\b|\b\d{1,2}x\d{1,3}\b|\bSeason\W*\d|\b\d{3,4}\b",
    re.IGNORECASE,
)


def states_own_season(name: str) -> bool:
    return STATES_OWN_SEASON_RE.search(name) is not None


# --- markers the absolute recognizer weighs an anime number against ----------

# A standard marker by shape only, without the suffix and boundary rules the
# extracting pattern in ``_episodes`` applies: enough to locate it.
STANDARD_LIKE_RE = re.compile(rf"{_B}s\d{{1,4}}[\s._-]{{0,2}}ep?\s*\d{{1,5}}", re.IGNORECASE)
X_LIKE_RE = re.compile(rf"{_B}(?P<season>\d{{1,4}})\s*x\s*\d{{1,5}}{_E}")
# The English season word with its number, which an anime name states beside
# an absolute number (``Title Season 2 - 05``).
SEASON_WORD_RE = re.compile(rf"{_B}season\s*(?P<season>\d{{1,4}}){_E}", re.IGNORECASE)
# A season stated as a whole token, by word or by ``Sxx``.
SEASON_TOKEN_RE = re.compile(rf"{_B}(?:season[\s.]*\d{{1,4}}|s\d{{1,4}}){_E}", re.IGNORECASE)
# The loose form: any way a name can state a season, separators included
# (``Season.04``, ``Se.1``, ``Temporada 1``).
ANY_SEASON_RE = re.compile(rf"{_B}(?:season|se|temporada|s)[\s._]*\d", re.IGNORECASE)
# The fansub ``Series S03 - EP14`` shape: a season, then an absolute episode.
ANIME_SEASON_EP_RE = re.compile(r"(?<![-\s])\s+s\d{1,4}\s+-\s+ep?\s*\d", re.IGNORECASE)

# --- tokens the language scan skips ------------------------------------------

# A whole lowercase token that is a season or season-episode marker, so a
# two-letter code inside it is not read as a language.
SEASON_EPISODE_TOKEN_RE = re.compile(r"s\d{1,2}(?:e\d{1,3})?")
