"""TV episode and season-number parsing.

The parser is deliberately kept separate from the public result assembly.  A
release can carry one of several numbering shapes, and the first matching
shape wins: daily dates, episode markers, mini-series markers, then season
packs.  The rules here are corpus-driven rather than a general-purpose title
guessing engine.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date

from ._tokens import (
    NON_EPISODE_NUMBERS,
    RANGE_WORD_SEPARATOR_PATTERN,
    SEASON_MARKER_PATTERN,
    VIDEO_DIMENSION_PATTERN,
    WEBSITE_PREFIX_ANY_TLD_RE,
    WEBSITE_PREFIX_COMMON_TLD_RE,
    YEAR_PATTERN,
    abbreviation_dot_pattern,
    hide_abbreviation_dot,
)
from ._tokens import TOKEN_END as _E
from ._tokens import TOKEN_START as _B
from .types import Episodes

# Titles of address keep their abbreviating dot (``Bros.``) rather than
# losing it to the blanket dot-separator strip in ``_clean_title``.
_ABBREVIATION_DOT_RE = abbreviation_dot_pattern(r"\s|$")


@dataclass(frozen=True, slots=True)
class EpisodeParse:
    """One reading of a name's TV numbering."""

    episodes: Episodes
    title: str
    title_end: int = 0
    """Offset in the parsed text where the title region ends: the start of
    the numbering marker the rule matched. ``0`` when the name states no
    title before its marker."""
    rule: str = ""
    """Name of the rule in ``_RULES`` that produced this reading."""


Spans = tuple[tuple[int, int], ...]
_Rule = Callable[[str, Spans], "EpisodeParse | None"]

# What a rule returns to end the cascade without a reading.
_DECLINED = EpisodeParse(Episodes(), "", rule="declined")


@dataclass(frozen=True, slots=True)
class _DateMatch:
    value: date
    start: int
    end: int


# A decimal episode (``S01E11.5``) is a special. Its fraction is one or two
# digits ending at a token boundary, the shape upstream gives decimal numbers
# (``\d{2,3}(\.\d{1,2})?`` with a ``(?!\d+|[pi])`` guard), so a following
# resolution or codec token (``S01E01.1080p``, ``.4K``, ``.264``) is never
# read as the fraction.
_DECIMAL_FRACTION = rf"(?:[.,]\d{{1,2}}{_E})?"

_STANDARD_RE = re.compile(
    rf"(?<!\d)s(?P<season>\d{{1,4}})[\s._-]*e(?:p)?[\s.]*"
    rf"(?P<episode>\d{{1,5}}{_DECIMAL_FRACTION})(?:[A-DF-Za-df-z]?{_E}|"
    rf"(?=[eEvV]\d))",
    re.IGNORECASE,
)
_X_RE = re.compile(
    rf"{_B}(?!{VIDEO_DIMENSION_PATTERN})(?P<season>\d{{1,4}})\s*x\s*"
    rf"(?P<episode>\d{{1,5}}{_DECIMAL_FRACTION})(?:[A-DF-Za-df-z]?{_E}|(?=[xX]\d))",
    re.IGNORECASE,
)
_DOT_EPISODE_RE = re.compile(
    rf"(?<!\d)s(?P<season>\d{{1,4}})\.+(?P<episode>\d{{1,3}}){_E}",
    re.IGNORECASE,
)
_MINI_EPISODE_RE = re.compile(rf"{_B}(?:episode|ep|e)\s*(?P<episode>\d{{1,5}}){_E}", re.IGNORECASE)
_HASH_EPISODE_RE = re.compile(r"(?<!\d)#(?P<episode>\d{1,4})(?!\d)")
_CAP_EPISODE_RE = re.compile(
    rf"{_B}cap(?:itulo)?\s*\.?\s*(?P<episode>\d{{1,4}}){_E}", re.IGNORECASE
)
_CAP_RANGE_RE = re.compile(
    rf"{_B}cap(?:itulo)?\s*\.?\s*(?P<first>\d{{3}})\s*[-_]\s*"
    rf"(?P<last>\d{{3}}){_E}",
    re.IGNORECASE,
)
_OF_EPISODE_RE = re.compile(rf"{_B}(?P<episode>\d{{1,5}})of\d{{1,5}}{_E}", re.IGNORECASE)
_LEADING_SEASON_EPISODE_RE = re.compile(r"(?<!\d)(?P<season>\d{1,4})-(?P<episode>\d{1,3})(?!\d)")
# Sonarr's "Supports Season 01 Episode 03": the words with any separators,
# ``Show.Season.2.Episode.5`` as well as spaces, and a run of episodes after
# the word.
_SEASON_EPISODE_WORDS_RE = re.compile(
    rf"{_B}season\W?(?P<season>(?<!\d)\d{{1,2}}(?!\d))(?:\W|_)+episode\W"
    r"(?P<episodes>[-_. ]?\d{1,2}(?!\d)(?:[-_. ]?\d{1,2}(?!\d))*)",
    re.IGNORECASE,
)
_JAPANESE_SEASON_EP_RE = re.compile(
    rf"{_B}(?:s(?:eason)?|temporada)\s*(?P<season>\d{{1,4}})\s*"
    rf"(?:ep|e)\s*(?P<episode>\d{{1,5}}){_E}",
    re.IGNORECASE,
)
_SE_EPISODE_RE = re.compile(
    rf"{_B}se\.?\s*(?P<season>\d{{1,4}})\s+afl\.?\s*"
    rf"(?P<episode>\d{{1,5}})(?:\s*[-_]\s*(?P<last>\d{{1,5}}))?",
    re.IGNORECASE,
)
_PART_RE = re.compile(rf"{_B}part\s*\.?\s*(?P<number>\d{{1,3}}){_E}", re.IGNORECASE)
_PART_WORD_RE = re.compile(
    rf"{_B}part[\s.]+(?P<number>one|two|three|four|five|six|seven|eight|nine|ten){_E}",
    re.IGNORECASE,
)
_PART_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_SEASON_RE = re.compile(
    rf"{_B}(?:{SEASON_MARKER_PATTERN})\s*\.?\s*"
    rf"(?P<season>\d{{1,4}}){_E}",
    re.IGNORECASE,
)
_SERIES_SEASON_RE = re.compile(
    rf"{_B}series\s+(?P<season>\d{{1,2}})(?=\s*(?:\(\d{{4}}\)|divx|$))",
    re.IGNORECASE,
)
_COMPACT_RE = re.compile(rf"{_B}(?P<number>\d{{3,4}}){_E}")
_COMPACT_MULTI_RE = re.compile(rf"{_B}(?P<number>0?\d{{5}}){_E}")

_YEAR_FIRST_RE = re.compile(
    rf"(?<!\d)(?P<year>{YEAR_PATTERN})[-._ ]+"
    r"(?P<month>\d{1,2})[-._ ]+(?P<day>\d{1,2})(?!\d)"
)
_MONTH_DAY_YEAR_RE = re.compile(
    r"(?<!\d)(?P<first>\d{1,2})(?P<separator>[-._ ])+"
    rf"(?P<second>\d{{1,2}})(?P=separator)+(?P<year>{YEAR_PATTERN})(?!\d)"
)
_COMPACT_DATE_RE = re.compile(r"(?<!\d)(?P<value>\d{8})(?!\d)")
_SHORT_DATE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
    rf"Nov(?:ember)?|Dec(?:ember)?)\s+(?P<year>{YEAR_PATTERN})(?!\d)",
    re.IGNORECASE,
)
_SHORT_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


# ``_clean_title`` runs for every proposal and ``_collect_marked_episodes`` for
# every marked one, so their patterns are compiled once here rather than
# looked up in the ``re`` cache on each call.
_LEADING_SQUARE_GROUPS_RE = re.compile(r"^(?:\s*\[[^]]*\])+(?:\s*)")
_LEADING_CJK_GROUPS_RE = re.compile(r"^(?:\s*【[^】]*】)+(?:\s*)")
_LEADING_DATE_CODE_RE = re.compile(r"^\s*\d{6}\s+")
_LEADING_CJK_TITLE_RE = re.compile(r"^[\u3400-\u9fff]+\s*[. ]+?(?=[A-Za-z])")
_MINISERIE_RE = re.compile(r"\s*\(miniserie\)\s*", re.IGNORECASE)
_TRAILING_NON_YEAR_GROUPS_RE = re.compile(rf"(?:\s*\[(?!{YEAR_PATTERN}\])[^]]*\])+$")
_UNCLOSED_GROUP_RE = re.compile(r"\s*\[[^]]*$")
_TRAILING_TLD_PAREN_RE = re.compile(r"\s*\([^()]*\.(?:com|net|org)\)\s*$", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")
_LEADING_SLASH_RE = re.compile(r"^\s*/\s*")
_LEADING_DASH_OR_SLASH_RE = re.compile(r"^\s*[-/]\s*")
_TRAILING_DASH_OR_SLASH_RE = re.compile(r"\s*(?:/|-)\s*$")
_TRAILING_CODEC_RE = re.compile(r"\s*[- ]x26[45]\s*$", re.IGNORECASE)
_TRAILING_QUESTION_RE = re.compile(r"\?\s*$")
# Pack wording in front of the season marker (`Show.Complete.S01-S10`). Upstream
# takes only `Complete Series`; the bare word is taken too.
_COMPLETE_SERIES_RE = re.compile(r"\s+Complete(?:\s+Series)?\s*$", re.IGNORECASE)
_TRAILING_OPEN_PAREN_RE = re.compile(r"\s*\($")

_E_SUFFIX_RE = re.compile(r"(?:[._ ]+|\s*)e\s*(\d{1,4})", re.IGNORECASE)
_X_SUFFIX_RE = re.compile(r"(?:[._ ]*)x\s*(\d{1,4})", re.IGNORECASE)
_SPACED_NUMBER_SUFFIX_RE = re.compile(r"[_ ]+(\d{1,4})(?![A-Za-z0-9])")
_WORD_RANGE_SUFFIX_RE = re.compile(
    rf"{RANGE_WORD_SEPARATOR_PATTERN}(\d{{1,4}})(?![A-Za-z0-9])", re.IGNORECASE
)
_NEXT_S_MARKER_RE = re.compile(r"\s*-\s*s\d", re.IGNORECASE)
_NEXT_X_MARKER_RE = re.compile(r"\s*-\s*\d+x", re.IGNORECASE)
_MARKED_RANGE_SUFFIX_RE = re.compile(
    r"\s*-\s*(?:(?:s\d{1,4})?e(?:p)?|x)\s*(\d{1,5})(?![A-Za-z0-9])", re.IGNORECASE
)
_BARE_RANGE_SUFFIX_RE = re.compile(r"\s*-(\d{1,5})(?![A-Za-z0-9])")
_SEPARATOR_GAP_RE = re.compile(r"[\s._-]*")


def _number(value: str) -> int:
    return int(value.split(".", 1)[0].split(",", 1)[0])


def expand(first: int, last: int) -> list[int]:
    """Inclusive range between two episode numbers. A backwards or absurdly
    wide range is not expanded — the two endpoints are kept as stated."""
    if last < first or last - first > 1000:
        return [first, last]
    return list(range(first, last + 1))


def find_daily_date(text: str) -> date | None:
    """The air date a name carries, if any. Used to arbitrate daily vs anime."""
    match = _daily_date(text)
    return match.value if match is not None else None


def _overlaps_protected(match: re.Match[str], protected_spans: tuple[tuple[int, int], ...]) -> bool:
    start, end = match.span()
    return any(
        protected_start < end and start < protected_end
        for protected_start, protected_end in protected_spans
    )


def clean_title(value: str, keep_trailing_brackets: bool = False) -> str:
    """Title cleanup. Anime names put a bracketed alias *inside* the title
    (``Some Show [Anime] - 01``), so that path keeps a trailing bracket group
    the standard path would strip."""
    tail = re.search(r"(?:\s*\[[^]]*\])+$", value) if keep_trailing_brackets else None
    if tail is None:
        return _clean_title(value)
    return f"{_clean_title(value[: tail.start()])} {tail.group(0).strip()}".strip()


def _clean_title(value: str) -> str:
    value = _LEADING_SQUARE_GROUPS_RE.sub("", value)
    value = _LEADING_CJK_GROUPS_RE.sub("", value)
    value = _LEADING_DATE_CODE_RE.sub("", value)
    value = WEBSITE_PREFIX_ANY_TLD_RE.sub("", value)
    value = WEBSITE_PREFIX_COMMON_TLD_RE.sub("", value)
    # A titles-of-address abbreviating dot is punctuation, not a release-name
    # separator (``The Series Bros. (2006)``); hide it from the blanket dot
    # strip below and restore it afterward.
    value = _ABBREVIATION_DOT_RE.sub(hide_abbreviation_dot, value)
    value = value.replace(".", " ").replace("_", " ")
    value = value.replace("\x00", ".")
    value = value.replace("?", "")
    value = value.replace("<", " ").replace(">", " ")
    value = _LEADING_CJK_TITLE_RE.sub("", value)
    value = _MINISERIE_RE.sub(" ", value)
    value = _TRAILING_NON_YEAR_GROUPS_RE.sub("", value)
    value = _UNCLOSED_GROUP_RE.sub("", value)
    value = _TRAILING_NON_YEAR_GROUPS_RE.sub("", value)
    value = _TRAILING_TLD_PAREN_RE.sub("", value)
    value = _WHITESPACE_RE.sub(" ", value)
    value = _LEADING_SLASH_RE.sub("", value)
    value = _LEADING_DASH_OR_SLASH_RE.sub("", value)
    value = _TRAILING_DASH_OR_SLASH_RE.sub("", value)
    value = _TRAILING_CODEC_RE.sub("", value)
    value = _TRAILING_QUESTION_RE.sub("", value)
    value = _COMPLETE_SERIES_RE.sub("", value)
    value = _TRAILING_OPEN_PAREN_RE.sub("", value)
    if value.startswith("(") and value.count("(") > value.count(")"):
        value = value[1:].lstrip()
    if value.count("(") > value.count(")"):
        value += ")"
    return value.strip()


def _episode_title(text: str, start: int) -> str:
    value = text[:start]
    if "/" in value:
        pieces = [piece for piece in value.split("/") if piece.strip()]
        if pieces:
            value = pieces[-1]
    return _clean_title(value)


def _make_date(year: int, month: int, day: int) -> date | None:
    if not 1900 <= year <= 2100:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def has_series_season_marker(text: str) -> bool:
    """Return whether ``text`` numbers its season the British way (``Series 1``)."""
    return _SERIES_SEASON_RE.search(text) is not None


def _daily_date(text: str) -> _DateMatch | None:
    candidates: list[_DateMatch] = []
    for match in _YEAR_FIRST_RE.finditer(text):
        value = _make_date(
            int(match.group("year")), int(match.group("month")), int(match.group("day"))
        )
        if value is None:
            value = _make_date(
                int(match.group("year")), int(match.group("day")), int(match.group("month"))
            )
        if value is not None:
            candidates.append(_DateMatch(value, match.start(), match.end()))

    for match in _COMPACT_DATE_RE.finditer(text):
        raw = match.group("value")
        value = _make_date(int(raw[:4]), int(raw[4:6]), int(raw[6:]))
        if value is not None:
            candidates.append(_DateMatch(value, match.start(), match.end()))

    for match in _SHORT_DATE_RE.finditer(text):
        value = _make_date(
            int(match.group("year")),
            _SHORT_MONTHS[match.group("month").casefold()],
            int(match.group("day")),
        )
        if value is not None:
            candidates.append(_DateMatch(value, match.start(), match.end()))

    for match in _MONTH_DAY_YEAR_RE.finditer(text):
        first, second = int(match.group("first")), int(match.group("second"))
        if first <= 12 and second <= 12:
            continue
        if first > 12:
            day, month = first, second
        else:
            month, day = first, second
        value = _make_date(int(match.group("year")), month, day)
        if value is not None:
            candidates.append(_DateMatch(value, match.start(), match.end()))

    # Korean variety names use a six-digit YYMMDD date after the episode tag.
    # Japanese variety names also begin with six digits, but those are a
    # release-date prefix for an E/ep marker and are handled as normal episodes.
    for match in re.finditer(r"(?<!\d)(?P<value>\d{6})(?!\d)", text):
        if match.start() == 0:
            continue
        before = text[: match.start()]
        if re.search(r"e\.?\s*$", before, re.IGNORECASE) or re.search(
            r"e\d{1,4}\s*-\s*e\d{1,4}\.?\s*$", before, re.IGNORECASE
        ):
            continue
        raw = match.group("value")
        value = _make_date(2000 + int(raw[:2]), int(raw[2:4]), int(raw[4:]))
        if value is not None:
            candidates.append(_DateMatch(value, match.start(), match.end()))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item.start)
    return candidates[0]


def _has_daily_shape(text: str) -> bool:
    return bool(
        _YEAR_FIRST_RE.search(text)
        or _SHORT_DATE_RE.search(text)
        or _MONTH_DAY_YEAR_RE.search(text)
    )


def is_daily_rejection(text: str) -> bool:
    """Return whether a date-shaped name is a known non-daily release."""
    if re.search(r"\(\s*\d{1,2}[._-]\d{1,2}[._-]\d{4}\s*\)", text):
        return False
    if _daily_date(text) is not None:
        for match in _MONTH_DAY_YEAR_RE.finditer(text):
            if int(match.group("first")) <= 12 and int(match.group("second")) <= 12:
                return True
        return False
    return _has_daily_shape(text)


def _daily_parse(text: str) -> EpisodeParse | None:
    match = _daily_date(text)
    if match is None:
        return None
    for ambiguous in _MONTH_DAY_YEAR_RE.finditer(text):
        if int(ambiguous.group("first")) <= 12 and int(ambiguous.group("second")) <= 12:
            return None

    standard = _STANDARD_RE.search(text)
    x_episode = _X_RE.search(text)
    mini = _MINI_EPISODE_RE.search(text)
    number_match = standard or x_episode or mini
    seasons: tuple[int, ...] = ()
    numbers: tuple[int, ...] = ()
    title_start = match.start
    if standard is not None:
        seasons, numbers = (int(standard.group("season")),), (_number(standard.group("episode")),)
        if standard.start() < match.start:
            title_start = standard.start()
    elif x_episode is not None:
        seasons, numbers = (int(x_episode.group("season")),), (_number(x_episode.group("episode")),)
        if x_episode.start() < match.start:
            title_start = x_episode.start()
    elif mini is not None and mini.start() < match.start:
        seasons, numbers = (1,), (_number(mini.group("episode")),)
        title_start = mini.start()
    elif number_match is not None and number_match.start() < match.start:
        title_start = number_match.start()

    daily_part_match = re.search(
        rf"{_B}part\s*\.?\s*(?P<number>\d{{1,3}}){_E}", text[match.end :], re.IGNORECASE
    )
    daily_part = int(daily_part_match.group("number")) if daily_part_match else 0
    title = "" if title_start == 0 else _episode_title(text, title_start)
    return EpisodeParse(
        Episodes(
            seasons=seasons,
            numbers=numbers,
            air_date=match.value,
            daily_part=daily_part,
        ),
        title,
        title_end=title_start,
    )


def _collect_marked_episodes(
    text: str,
    first: re.Match[str],
    marker: str,
) -> tuple[int, ...]:
    season = int(first.group("season"))
    numbers = [_number(first.group("episode"))]
    end = first.end()

    while True:
        suffix = text[end:]
        suffix_match = _E_SUFFIX_RE.match(suffix)
        if marker == "x":
            suffix_match = _X_SUFFIX_RE.match(suffix)
            if suffix_match is None:
                suffix_match = _SPACED_NUMBER_SUFFIX_RE.match(suffix)
        if suffix_match is not None:
            numbers.extend(expand(numbers[-1] + 1, int(suffix_match.group(1))))
            end += suffix_match.end()
            continue

        # ``1x01 to 10`` states the range in words rather than with a dash. The
        # word itself comes from the separator vocabulary ``_absolute`` shares
        # (see ``_tokens``), so neither module can learn a spelling alone.
        to_match = _WORD_RANGE_SUFFIX_RE.match(suffix)
        if to_match is not None:
            numbers.extend(expand(numbers[-1] + 1, int(to_match.group(1))))
            end += to_match.end()
            continue

        range_match = None
        if not (
            (marker == "s" and _NEXT_S_MARKER_RE.match(suffix))
            or (marker == "x" and _NEXT_X_MARKER_RE.match(suffix))
        ):
            range_match = _MARKED_RANGE_SUFFIX_RE.match(suffix)
            if range_match is None:
                range_match = _BARE_RANGE_SUFFIX_RE.match(suffix)
        if range_match is not None:
            numbers.extend(expand(numbers[-1] + 1, int(range_match.group(1))))
            end += range_match.end()
            continue
        break

    # Repeated complete markers, e.g. S03E01.S03E02 or 2x04.2x05. The two
    # marker styles mix in one name (``S07E22 - 7x23``), so both are scanned:
    # what makes a marker a repeat is the season and an empty gap, not its
    # spelling.
    last_end = end
    while True:
        candidates = [
            match
            for pattern in (_STANDARD_RE, _X_RE)
            for match in [pattern.search(text, last_end)]
            if match is not None
        ]
        if not candidates:
            break
        match = min(candidates, key=lambda found: found.start())
        gap = text[last_end : match.start()]
        if int(match.group("season")) != season or not _SEPARATOR_GAP_RE.fullmatch(gap):
            break
        numbers.append(_number(match.group("episode")))
        last_end = match.end()
    return tuple(numbers)


def _standard_sxxeyy(text: str, protected_spans: Spans) -> EpisodeParse | None:
    """``S01E02`` and its multi-episode forms."""
    matches = [
        match
        for match in _STANDARD_RE.finditer(text)
        if not _overlaps_protected(match, protected_spans)
    ]
    match = matches[-1] if "/" in text and len(matches) > 1 else (matches[0] if matches else None)
    if match is not None:
        numbers = _collect_marked_episodes(text, match, "s")
        decimal = "." in match.group("episode") or "," in match.group("episode")
        return EpisodeParse(
            Episodes(
                seasons=(int(match.group("season")),),
                numbers=numbers,
                is_special=decimal,
                is_split_episode=_PART_RE.search(text[match.end() :]) is not None,
            ),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _standard_nxm(text: str, protected_spans: Spans) -> EpisodeParse | None:
    """``1x02`` and its multi-episode forms."""
    matches = [
        match for match in _X_RE.finditer(text) if not _overlaps_protected(match, protected_spans)
    ]
    match = matches[-1] if "/" in text and len(matches) > 1 else (matches[0] if matches else None)
    if match is not None:
        numbers = _collect_marked_episodes(text, match, "x")
        decimal = "." in match.group("episode") or "," in match.group("episode")
        return EpisodeParse(
            Episodes(
                seasons=(int(match.group("season")),),
                numbers=numbers,
                is_special=decimal,
            ),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _standard_dot(text: str, protected_spans: Spans) -> EpisodeParse | None:
    """``S01.02``: a season and a dot-separated episode."""
    match = next(
        (
            candidate
            for candidate in _DOT_EPISODE_RE.finditer(text)
            if not _overlaps_protected(candidate, protected_spans)
        ),
        None,
    )
    if match is not None:
        return EpisodeParse(
            Episodes(
                seasons=(int(match.group("season")),),
                numbers=(int(match.group("episode")),),
            ),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _collect_mini_episodes(text: str, first: re.Match[str]) -> tuple[int, ...]:
    numbers = [int(first.group("episode"))]
    end = first.end()
    while True:
        suffix = text[end:]
        range_match = re.match(
            r"-\s*(?:episode|ep|e)?\s*(\d{1,5})(?![A-Za-z0-9])", suffix, re.IGNORECASE
        )
        if range_match is None:
            break
        numbers.extend(expand(numbers[-1] + 1, int(range_match.group(1))))
        end += range_match.end()
    return tuple(numbers)


def _full_season_from_episode(text: str) -> EpisodeParse | None:
    match = re.search(
        rf"{_B}s(?P<season>\d{{1,4}})e\d{{1,4}}\s*-\s*"
        rf"(?P<last>\d{{1,4}})\s+of\s+(?P<total>\d{{1,4}}){_E}",
        text,
        re.IGNORECASE,
    )
    if match is None or match.group("last") != match.group("total"):
        return None
    return EpisodeParse(
        Episodes(seasons=(int(match.group("season")),), is_full_season=True),
        _episode_title(text, match.start()),
        title_end=match.start(),
    )


def _season_pack(text: str) -> EpisodeParse | None:
    match = _SEASON_RE.search(text)
    if match is None:
        match = _SERIES_SEASON_RE.search(text)
    if match is None:
        return None

    first = int(match.group("season"))
    seasons = [first]
    end = match.end()

    range_match = re.match(
        rf"\s*-\s*(?:(?:{SEASON_MARKER_PATTERN})\s*\.?\s*)?"
        r"(\d{1,4})(?!\d)",
        text[end:],
        re.IGNORECASE,
    )
    if range_match is not None:
        seasons = expand(first, int(range_match.group(1)))
        end += range_match.end()
    else:
        for next_match in _SEASON_RE.finditer(text, match.end()):
            gap = text[end : next_match.start()]
            if not re.fullmatch(r"[\s._-]*", gap):
                break
            seasons.append(int(next_match.group("season")))
            end = next_match.end()
        # A fansub name (``[Group] Title S01 12 13``) never states a second
        # season as a bare number; upstream reads it as a season-1 pack.
        if len(seasons) == 1 and not text.lstrip().startswith("["):
            bare = re.match(r"\s+(\d{1,2})(?![A-Za-z0-9])", text[end:])
            if bare is not None and int(bare.group(1)) <= 99:
                seasons.append(int(bare.group(1)))
                end += bare.end()
        # Upstream lists the seasons a pack names, except that exactly two
        # are its bounds: ``S01 S03 S04`` is three seasons, ``S01 S04`` four.
        distinct = sorted(set(seasons))
        seasons = expand(distinct[0], distinct[-1]) if len(distinct) == 2 else distinct

    remainder = text[match.end() :]
    extra_match = re.search(rf"{_B}extras?{_E}", remainder, re.IGNORECASE)
    # ``[Season 1 + EXTRA]`` is the season *plus* its extras — still a full
    # pack, unlike ``S05 EXTRAS`` which is the extras alone.
    is_extra = (
        extra_match is not None and re.search(r"\+\s*$", remainder[: extra_match.start()]) is None
    )
    is_subpack = re.search(rf"{_B}subpack{_E}", remainder, re.IGNORECASE) is not None
    part_match = re.search(
        rf"{_B}(?:part|vol(?:ume)?|p)\s*\.?\s*(?P<number>\d{{1,2}}){_E}",
        remainder,
        re.IGNORECASE,
    )
    season_part = int(part_match.group("number")) if part_match else 0
    full = not is_extra and not is_subpack and season_part == 0
    return EpisodeParse(
        Episodes(
            seasons=tuple(seasons),
            is_full_season=full,
            season_part=season_part,
            is_season_extra=is_extra,
        ),
        _episode_title(text, match.start()),
        title_end=match.start(),
    )


def _n_of_m(text: str, _protected: Spans) -> EpisodeParse | None:
    """``2of6``: an episode out of a stated total."""
    match = _OF_EPISODE_RE.search(text)
    if match is not None:
        return EpisodeParse(
            Episodes(seasons=(1,), numbers=(int(match.group("episode")),)),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _leading_season_episode(text: str, _protected: Spans) -> EpisodeParse | None:
    """A name that opens with ``1-05``."""
    match = _LEADING_SEASON_EPISODE_RE.search(text)
    if match is not None and match.start() == 0:
        return EpisodeParse(
            Episodes(
                seasons=(int(match.group("season")),),
                numbers=(int(match.group("episode")),),
            ),
            "",
        )
    return None


def _dutch_season_episode(text: str, _protected: Spans) -> EpisodeParse | None:
    """``Se.1 afl.5``, with its ranges."""
    match = _SE_EPISODE_RE.search(text)
    if match is not None:
        first = int(match.group("episode"))
        last = match.group("last")
        numbers = list(expand(first, int(last))) if last is not None else [first]
        end = match.end()
        while True:
            extra = re.match(r"\s*[-_]\s*(\d{1,5})(?!\d)", text[end:])
            if extra is None:
                break
            numbers.extend(expand(numbers[-1] + 1, int(extra.group(1))))
            end += extra.end()
        extra = re.match(r"\s+en\s+(\d{1,5})(?!\d)", text[end:], re.IGNORECASE)
        if extra is not None:
            numbers.append(int(extra.group(1)))
        return EpisodeParse(
            Episodes(seasons=(int(match.group("season")),), numbers=tuple(numbers)),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _season_ep_words(text: str, _protected: Spans) -> EpisodeParse | None:
    """``Season 1 Ep 5`` with the season spelled out."""
    match = _JAPANESE_SEASON_EP_RE.search(text)
    if match is not None:
        return EpisodeParse(
            Episodes(
                seasons=(int(match.group("season")),),
                numbers=(int(match.group("episode")),),
            ),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _season_episode_words(text: str, _protected: Spans) -> EpisodeParse | None:
    """``Show.Season.2.Episode.5``: the words with separators other than spaces.

    The spaced form is ``_episode_word``'s, which runs first.
    """
    words = _SEASON_EPISODE_WORDS_RE.search(text)
    if words is None:
        return None
    return EpisodeParse(
        Episodes(
            seasons=(int(words.group("season")),),
            numbers=tuple(int(number) for number in re.findall(r"\d+", words["episodes"])),
        ),
        _episode_title(text, words.start()),
        title_end=words.start(),
    )


def _episode_word(text: str, _protected: Spans) -> EpisodeParse | None:
    """``Episode 5`` / ``E05`` with no season marker."""
    match = _MINI_EPISODE_RE.search(text)
    if match is not None:
        season = _SEASON_RE.search(text[: match.start()])
        is_word_episode = text[match.start() : match.end()].casefold().startswith("episode")
        if season is not None and is_word_episode:
            return EpisodeParse(
                Episodes(
                    seasons=(int(season.group("season")),),
                    numbers=_collect_mini_episodes(text, match),
                ),
                _episode_title(text, season.start()),
                title_end=season.start(),
            )
        return EpisodeParse(
            Episodes(
                seasons=(1,), numbers=_collect_mini_episodes(text, match), is_mini_series=True
            ),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _hash_episode(text: str, _protected: Spans) -> EpisodeParse | None:
    """``#05``."""
    match = _HASH_EPISODE_RE.search(text)
    if match is not None:
        return EpisodeParse(
            Episodes(seasons=(1,), numbers=(int(match.group("episode")),)),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _capitulo_range(text: str, _protected: Spans) -> EpisodeParse | None:
    """``Cap.102_103``: a Spanish compact range."""
    match = _CAP_RANGE_RE.search(text)
    if match is not None:
        season = _SEASON_RE.search(text[: match.start()])
        first, last = int(match.group("first")) % 100, int(match.group("last")) % 100
        title_start = season.start() if season is not None else match.start()
        return EpisodeParse(
            Episodes(
                seasons=(int(season.group("season")),) if season is not None else (1,),
                numbers=tuple(expand(first, last)),
            ),
            _episode_title(text, title_start),
            title_end=title_start,
        )
    return None


def _capitulo(text: str, _protected: Spans) -> EpisodeParse | None:
    """``Cap.102`` / ``Capitulo 5``."""
    match = _CAP_EPISODE_RE.search(text)
    if match is not None:
        season = _SEASON_RE.search(text[: match.start()])
        raw_number = match.group("episode")
        if len(raw_number) >= 3:
            parsed_season = int(raw_number[:-2])
            parsed_episode = int(raw_number[-2:])
        else:
            parsed_season = int(season.group("season")) if season is not None else 1
            parsed_episode = int(raw_number)
        title_start = season.start() if season is not None else match.start()
        return EpisodeParse(
            Episodes(
                seasons=(parsed_season,),
                numbers=(parsed_episode,),
            ),
            _episode_title(text, title_start),
            title_end=title_start,
        )
    return None


def _part(text: str, _protected: Spans) -> EpisodeParse | None:
    """``Part 2`` / ``Part Two`` of a mini-series."""
    match = _PART_RE.search(text)
    if match is not None:
        if _SEASON_RE.search(text) is not None:
            return None
        return EpisodeParse(
            Episodes(
                seasons=(1,),
                numbers=(int(match.group("number")),),
                is_mini_series=True,
                is_split_episode=True,
            ),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    match = _PART_WORD_RE.search(text)
    if match is not None:
        return EpisodeParse(
            Episodes(
                seasons=(1,),
                numbers=(_PART_WORDS[match.group("number").casefold()],),
                is_mini_series=True,
                is_split_episode=True,
            ),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


def _compact_episode(text: str) -> EpisodeParse | None:
    for match in _COMPACT_MULTI_RE.finditer(text):
        digits = match.group("number")
        if len(digits) == 6 and digits[0] == "0":
            digits = digits[1:]
        if len(digits) != 5 or digits[0] == "0":
            continue
        season = int(digits[0])
        first, last = int(digits[1:3]), int(digits[3:])
        return EpisodeParse(
            Episodes(seasons=(season,), numbers=tuple(expand(first, last))),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )

    matches = list(_COMPACT_RE.finditer(text))
    for index, match in enumerate(matches):
        value = int(match.group("number"))
        if value in NON_EPISODE_NUMBERS or 1900 <= value <= 2100:
            continue
        digits = match.group("number")
        season = int(digits[:-2])
        episode = int(digits[-2:])
        if season == 0:
            continue
        numbers = [episode]
        end = match.end()
        for next_match in matches[index + 1 :]:
            gap = text[end : next_match.start()]
            next_value = int(next_match.group("number"))
            if not re.fullmatch(r"[\s._]+", gap) or next_value in NON_EPISODE_NUMBERS:
                break
            next_digits = next_match.group("number")
            next_season = int(next_digits[:-2])
            if next_season != season:
                break
            numbers.append(int(next_digits[-2:]))
            end = next_match.end()
        return EpisodeParse(
            Episodes(seasons=(season,), numbers=tuple(numbers)),
            _episode_title(text, match.start()),
            title_end=match.start(),
        )
    return None


# A leading fansub group, as ``_anchor._LEADING_GROUPS_RE`` reads one.
_LEADING_GROUP_RE = re.compile(r"^\s*(?:\[[^]]*\]|【[^】]*】)")
_SEASON_DASH_NUMBER_RE = re.compile(r"\s+-\s+\d{1,4}(?![\dp])", re.IGNORECASE)


def _is_fansub_season_absolute(text: str) -> bool:
    """Whether a fansub name states a season before an absolute episode.

    ``[Group] Title S3 - 07`` is no season pack, range or compact episode:
    upstream's anime rules come first and read it as title ``Title S3`` and
    absolute 7, so its season and episode recognizers never see it.
    """
    if _LEADING_GROUP_RE.match(text) is None:
        return False
    match = _SEASON_RE.search(text)
    return match is not None and _SEASON_DASH_NUMBER_RE.match(text, match.end()) is not None


def _fansub_season_absolute(text: str, _protected: Spans) -> EpisodeParse | None:
    """Stops the cascade: the anime rules own ``[Group] Title S3 - 07``."""
    return _DECLINED if _is_fansub_season_absolute(text) else None


def _ignoring_spans(rule: Callable[[str], EpisodeParse | None]) -> _Rule:
    """A rule that reads the whole name and has no marker scan to protect."""

    def with_spans(text: str, _protected: Spans) -> EpisodeParse | None:
        return rule(text)

    return with_spans


_STANDARD_RULES: tuple[tuple[str, _Rule], ...] = (
    ("standard:sxxeyy", _standard_sxxeyy),
    ("standard:nxm", _standard_nxm),
    ("standard:dot", _standard_dot),
)

# First match wins, in this order: an air date outranks a marker, an explicit
# marker outranks the looser mini-series spellings, and a season pack or a
# compact number is read only when nothing more specific is stated.
_RULES: tuple[tuple[str, _Rule], ...] = (
    ("daily", _ignoring_spans(_daily_parse)),
    ("season-complete-range", _ignoring_spans(_full_season_from_episode)),
    *_STANDARD_RULES,
    ("mini:n-of-m", _n_of_m),
    ("mini:leading-season-episode", _leading_season_episode),
    ("mini:dutch-season-episode", _dutch_season_episode),
    ("mini:season-ep-words", _season_ep_words),
    ("mini:episode-word", _episode_word),
    ("mini:season-episode-words", _season_episode_words),
    ("mini:hash", _hash_episode),
    ("mini:capitulo-range", _capitulo_range),
    ("mini:capitulo", _capitulo),
    ("mini:part", _part),
    ("fansub-season-absolute", _fansub_season_absolute),
    ("season-pack", _ignoring_spans(_season_pack)),
    ("compact", _ignoring_spans(_compact_episode)),
)

# The rule names a proposal can carry. ``fansub-season-absolute`` only ever
# declines, so it names no proposal.
RULE_NAMES = frozenset(name for name, _ in _RULES) - {"fansub-season-absolute"}


def _first_match(
    rules: tuple[tuple[str, _Rule], ...], text: str, protected_spans: Spans
) -> EpisodeParse | None:
    for name, rule in rules:
        result = rule(text, protected_spans)
        if result is _DECLINED:
            return None
        if result is not None:
            return replace(result, rule=name)
    return None


def parse_standard_marker(text: str, protected_spans: Spans = ()) -> EpisodeParse | None:
    """Only the ``SxxEyy``/``2x04`` path, for names that also carry an
    absolute number.

    Caller-proven title spans are excluded from marker matching (ADR-0010).
    """
    return _first_match(_STANDARD_RULES, text, protected_spans)


def parse_episode_name(text: str, protected_spans: Spans = ()) -> EpisodeParse | None:
    """Parse one of the standard, season, mini-series, or daily shapes.

    The rules are the ordered table above and the first one that reads the
    name wins; the proposal carries that rule's name. ``protected_spans`` are
    caller-proven title regions excluded from standard ``SxxEyy``/``NxMM``/
    dot-marker scans. Other rules retain their normal precedence; this
    evidence narrows marker positions, not parser modes.
    """
    return _first_match(_RULES, text, protected_spans)
