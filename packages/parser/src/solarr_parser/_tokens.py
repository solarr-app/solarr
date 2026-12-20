"""Shared token vocabulary.

The facet modules deliberately stay independent of each other, but several of
them need the same *data*: container-extension lists, titles-of-address
abbreviations, the arbitrary-TLD website-prefix rule. Those used to be
hand-copied per module and had already drifted apart unaudited. They live here
once; each consumer extends the base set *explicitly*, so a difference between
two modules is a declared decision rather than an accident.
"""

from __future__ import annotations

import re

# Containers every facet agrees on. Consumers union in their own extras:
# ``_quality``/``_path``/``_scene`` add ``webm``/``xvid``; ``_movie`` and
# ``_release_group`` (a C# port — its list is upstream's) add ``mpeg`` and the
# download-job extensions instead.
CONTAINER_EXTENSIONS = frozenset(
    {
        "avi",
        "divx",
        "flv",
        "img",
        "iso",
        "m2ts",
        "m4v",
        "mkv",
        "mov",
        "mp4",
        "mpg",
        "ts",
        "vob",
        "wmv",
    }
)


def extension_alternation(extensions: frozenset[str]) -> str:
    """A sorted regex alternation over an extension set. Sorted only for
    determinism — with a ``\\.`` prefix and an ``$`` anchor no member can
    shadow another."""
    return "|".join(sorted(extensions))


# Titles of address whose abbreviating dot is punctuation, not a release-name
# separator (``Dr.Dolittle``, ``The Series Bros. (2006)``).
ABBREVIATIONS = frozenset({"bros", "dr", "jr", "mr", "mrs", "ms", "prof", "sr", "st"})

# The dot is hidden behind this sentinel before a destructive separator strip
# runs, and restored afterward.
ABBREVIATION_DOT_SENTINEL = "\x00"


def abbreviation_dot_pattern(followed_by: str) -> re.Pattern[str]:
    """A pattern matching an abbreviation *with* its dot, when the dot is
    followed by ``followed_by`` (a lookahead body — the callers accept
    slightly different neighbourhoods)."""
    return re.compile(rf"\b(?:{'|'.join(sorted(ABBREVIATIONS))})\.(?={followed_by})", re.IGNORECASE)


def hide_abbreviation_dot(match: re.Match[str]) -> str:
    """``re.sub`` callback: swap the matched abbreviation's dot for the
    sentinel."""
    return match.group(0)[:-1] + ABBREVIATION_DOT_SENTINEL


# The ways a release states a range between two numbers. ``_absolute`` knew the
# symbols (``- 01 - 12``, ``- 01 ~ 12``) and ``_episodes`` knew the word
# (``1x01 to 10``), and neither knew the other's — so the same batch release read
# differently depending on which spelling it used (gap G-2). One vocabulary: a
# separator learned here is known to both.
RANGE_SEPARATOR_SYMBOLS = "-~"
RANGE_SEPARATOR_WORDS = ("to",)
# What may pad a separator. A release name's word separators are interchangeable,
# so ``_-_`` and ``.to.`` are the same statement as ``- ... -`` and `` to ``.
_RANGE_PADDING = r"[\s._]"

# The word form needs padding on *both* sides or it would find the ``to`` inside
# a title word; the symbol form needs none (``01-12``).
RANGE_WORD_SEPARATOR_PATTERN = (
    rf"{_RANGE_PADDING}+(?:{'|'.join(RANGE_SEPARATOR_WORDS)}){_RANGE_PADDING}+"
)
RANGE_SEPARATOR_PATTERN = (
    rf"(?:{_RANGE_PADDING}*[{RANGE_SEPARATOR_SYMBOLS}]{_RANGE_PADDING}*"
    rf"|{RANGE_WORD_SEPARATOR_PATTERN})"
)


# A website prefix with an arbitrary TLD (``co.za``) needs the ``-`` separator
# to be recognizable at all: without it, a dotted release name is itself a
# sequence of ``word.word`` runs.
WEBSITE_PREFIX_ANY_TLD_RE = re.compile(
    r"^\s*(?:www\.)?[A-Za-z0-9][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+)*"
    r"\.[A-Za-z]{2,6}(?:\.[A-Za-z]{2})?\s+[-–]\s+",
)

# A video frame size (``1280x720``, ``1920x1080``). Its ``NxM`` shape is also a
# season-by-episode marker, so ``_episodes`` must refuse it where
# ``_markers`` already did: one definition keeps the two in step.
VIDEO_DIMENSION_PATTERN = r"(?<!\d)(?:[6-9]\d{2}|[1-4]\d{3})x(?:[3-9]\d{2}|[12]\d{3})(?!\d)"

# Token boundaries. ``\b`` is wrong for release names: ``_`` is a common
# separator (``_FHD.mp4``, ``ws_dvdrip_xvid``) but is also a word character,
# so ``\b`` sees no boundary there. These look only at letters and digits.
TOKEN_START = r"(?<![A-Za-z0-9])"
TOKEN_END = r"(?![A-Za-z0-9])"

# A four-digit year. Titles and air dates state the 1900s and 2000s; a movie's
# release year reaches back to the 1800s, where a silent film can sit.
YEAR_PATTERN = r"(?:19|20)\d{2}"
EARLY_YEAR_PATTERN = r"(?:1[89]|20)\d{2}"

# Three- and four-digit numbers that name a codec or a resolution, never a
# compact season-and-episode (``264`` is not S02E64).
NON_EPISODE_NUMBERS = frozenset({264, 265, 360, 480, 540, 576, 720, 1080, 2160})

# The word for a season in the languages release names use. ``SEASON_MARKER``
# also takes the bare ``S`` of ``S01``; ``season`` comes first so the longer
# spelling wins.
SEASON_WORDS = ("season", "saison", "stagione", "sezon", "temporada")
SEASON_WORD_PATTERN = "|".join(SEASON_WORDS)
SEASON_MARKER_PATTERN = "|".join(("s(?:eason)?", *SEASON_WORDS[1:]))

# Files a player opens, and the files a download job is delivered as.
PLAYABLE_EXTENSIONS = CONTAINER_EXTENSIONS | {"webm", "xvid"}
DOWNLOAD_JOB_EXTENSIONS = frozenset({"nzb", "torrent"})

# A website prefix with one of the TLDs release sites use may be bracketed,
# and the movie path lists more TLDs than the episode path. A title can itself
# read as `word.tld`, or hold one inside a word (`The.Secret`,
# `Despicable.Me (2010)`; `The.Commuter.S01E01`), so an
# unbracketed site counts only when it starts with `www.` and ends there, or
# when a spaced dash sets it apart from the title. The episode path is handed
# the text in front of the numbering, which a rule may already have cut at
# that dash: there a site that is all of it counts too.
_LISTED_SITE = (
    r"[A-Za-z0-9-]+\.(?:com|net|org|info|tv|cc|me|tc|ca|de|nl|se|to|ws|xyz)(?:\.[A-Za-z]{2})?"
)
WEBSITE_PREFIX_LISTED_TLD_RE = re.compile(
    r"^\s*(?:\[\s*[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\s*\]"
    rf"|\(\s*(?:www\.)?{_LISTED_SITE}\s*\)"
    rf"|www\.{_LISTED_SITE}(?![A-Za-z0-9._])"
    rf"|{_LISTED_SITE}(?=\s*[-–—]\s))"
    r"\s*[-–—]?\s*",
    re.IGNORECASE,
)
_COMMON_SITE = r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:com|net|org)"
WEBSITE_PREFIX_COMMON_TLD_RE = re.compile(
    rf"^\s*(?:\(\s*{_COMMON_SITE}\s*\)"
    rf"|www\.{_COMMON_SITE}(?![A-Za-z0-9._])"
    rf"|{_COMMON_SITE}(?=\s*[-–—](?:\s|$)|$))"
    r"\s*[-–]?\s*",
    re.IGNORECASE,
)

# Release tags the anime and movie recognizers both treat as the end of a
# title. Each extends this base explicitly with its own vocabulary.
COMMON_RELEASE_TAGS = frozenset(
    {
        "aac",
        "ac3",
        "avc",
        "bd",
        "bdrip",
        "bluray",
        "brrip",
        "complete",
        "dts",
        "dubbed",
        "dvdrip",
        "hdtv",
        "hevc",
        "subbed",
        "uhd",
        "web",
        "webrip",
        "x264",
        "x265",
        "xvid",
    }
)

# Tags a German or French scene name puts behind its language marker, and
# words that mark a release for the title-anchor walk.
SCENE_TAGS = COMMON_RELEASE_TAGS | frozenset(
    {
        "1080i",
        "1080p",
        "2160p",
        "480p",
        "576p",
        "720p",
        "ac3d",
        "ac3ld",
        "ac3md",
        "blu-ray",
        "dd",
        "dd5",
        "divx",
        "dl",
        "dts-hd",
        "h264",
        "h265",
        "hdrip",
        "ld",
        "md",
        "mhd",
        "ml",
        "remux",
        "truehd",
        "untouched",
        "web-dl",
    }
)

# A technical token at a position, with its boundaries.
TECHNICAL_TOKEN_RE = re.compile(
    rf"{TOKEN_START}(?:bd|bdrip|brrip|bluray|blu-ray|dvd|dvdrip|web|webrip|web-dl|remux"
    rf"|hevc|avc|flacx?\d?|aac|opus|ac3|dts|truehd|hi10p?|x26[45]|h\.?26[45]"
    rf"|10bit|8bit|dual-audio|multi-audio|dual|\d{{3,4}}[ip]|\d{{3,4}}x\d{{3,4}})"
    rf"{TOKEN_END}",
    re.IGNORECASE,
)

# Technical vocabulary: a token from this list next to a bare "WEB" settles
# that the WEB is a source tag and not prose.
TECHNICAL_WORD_RE = re.compile(
    r"^(?:\d{3,4}[pi]|\d{3,4}x\d{3,4}"
    r"|[xh]26[45]|hevc|avc|xvid|divx|10bit"
    r"|dd\+?p?\d*|e?ac3d?|dts[a-z]*|aac\d*|atmos|opus|flac|truehd|mp3"
    r"|dv|sdr|hlg|hdr\d*(?:plus)?"
    r"|mkv|mp4|hybrid|multi)$",
    re.IGNORECASE,
)
