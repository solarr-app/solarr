"""Anime absolute-episode numbering.

Anime releases number episodes across the whole run rather than per season, so
the name carries an *absolute* number instead of (or beside) an ``SxxEyy``
marker.  The shapes are corpus-driven: an optional bracketed sub-group prefix,
a title, then the number as a dash-separated token, a bracketed token, an
``E``/``EP``/``Episode``-prefixed token, or a bare trailing number.

The scan is deliberately two-tier.  A *strong* candidate is followed by
tag-like material (a bracket, a technical token, a known tag word, the end of
the name) or carries an episode prefix; a *weak* one is followed by an episode
title.  The first strong candidate wins, else the first weak one — that is what
separates ``Series - 11 - 511 Kinderheim`` (episode 11, the 511 is part of the
episode title) from ``Series - 100 Years Quest - 01`` (episode 1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from ._episodes import (
    clean_title,
    expand,
    parse_standard_marker,
)
from ._markers import (
    ANIME_SEASON_EP_RE,
    ANY_SEASON_RE,
    SEASON_TOKEN_RE,
    SEASON_WORD_RE,
    STANDARD_LIKE_RE,
    X_LIKE_RE,
)
from ._tokens import COMMON_RELEASE_TAGS, RANGE_SEPARATOR_PATTERN, YEAR_PATTERN
from ._tokens import TOKEN_END as _E
from ._tokens import TOKEN_START as _B
from .types import Episodes

_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")

_HAN = "぀-ヿ㐀-鿿"
_HAN_RE = re.compile(f"[{_HAN}]")
_LATIN_RE = re.compile(r"[A-Za-z]")


# Tokens that are never an episode number: resolutions, codecs, audio layouts,
# season/episode markers, dates, release hashes, sizes, CJK season counters.
_EXCLUDED_RES = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"{_B}\d{{3,4}}\s*[x*]\s*\d{{3,4}}{_E}",
        rf"{_B}\d{{3,4}}[pi]{_E}",
        rf"{_B}[xh]\.?26[45]{_E}",
        rf"{_B}(?:hi)?\d{{1,2}}\s*-?\s*bits?{_E}",
        rf"{_B}(?:aac|ac3|eac3|e-ac3|dts|ddp?|opus|flac|mp3|dd)\s*\d(?:\.\d)?{_E}",
        rf"{_B}h\.\d{{3}}{_E}",
        rf"{_B}mp\d{_E}",
        rf"{_B}s\d{{1,4}}(?:[\s._-]{{0,2}}ep?\s*\d{{1,5}}(?:-\d{{1,3}})*)?{_E}",
        rf"{_B}\d{{1,4}}\s*x\s*\d{{1,5}}{_E}",
        rf"{_B}{YEAR_PATTERN}[-._]\d{{1,2}}[-._]\d{{1,2}}{_E}",
        rf"{_B}\d{{1,2}}[-._]\d{{1,2}}[-._]{YEAR_PATTERN}{_E}",
        rf"{_B}[0-9A-Fa-f]{{8}}{_E}",
        rf"{_B}v\d{_E}",
        rf"{_B}\d+(?:\.\d+)?\s*[mg]b{_E}",
        rf"{_B}season\s*\d{{1,4}}{_E}",
        r"第\d{1,2}季",
        r"全\d{1,4}[集话話]",
        r"\d{1,2}月新番",
        rf"{_B}\d{{1,2}}(?:st|nd|rd|th){_E}",
    )
)


# What may follow an anime episode number instead of an episode title: the
# shared release tags plus fansub words (``batch``, ``ncop``, ``vostfr``) and
# the Turkish episode/season words.
_TAG_WORDS = COMMON_RELEASE_TAGS | frozenset(
    {
        "amzn",
        "audio",
        "avi",
        "batch",
        "blm",
        "bolum",
        "bölüm",
        "censored",
        "chs",
        "cht",
        "dual",
        "dub",
        "dvd",
        "end",
        "eng",
        "english",
        "esp",
        "fin",
        "final",
        "finale",
        "flac",
        "french",
        "german",
        "hardsub",
        "hardsubs",
        "hd",
        "hi10",
        "hi10p",
        "ita",
        "jap",
        "jpn",
        "latino",
        "mkv",
        "mp3",
        "mp4",
        "multi",
        "nced",
        "ncop",
        "nf",
        "opus",
        "ova",
        "ovd",
        "proper",
        "raw",
        "repack",
        "sezon",
        "softsub",
        "spanish",
        "special",
        "specials",
        "sub",
        "subs",
        "subtitle",
        "subtitles",
        "uncensored",
        "uncut",
        "vf",
        "vo",
        "vost",
        "vostf",
        "vostfr",
        "webdl",
    }
)

_TURKISH_EPISODE_RE = re.compile(r"^[\s.]*(?:blm|bolum|bölüm)", re.IGNORECASE)
_SPECIAL_WORD_RE = re.compile(
    rf"{_B}(?:special(?![\s._]*edition)|ova|ovd|oad|ncop|nced){_E}", re.IGNORECASE
)
_RECAP_RE = re.compile(rf"[-–]\s*(?P<number>\d{{1,4}})\.(?P<fraction>\d)(?:\.\d)?{_E}")
_CANDIDATE_RE = re.compile(
    rf"{_B}(?P<prefix>(?:episodio|episode|ep|e|第|#)[\s._]*)?"
    rf"(?P<numbers>\d{{1,4}}(?:-\d{{1,4}})*)"
    rf"(?:v\d)?\s*(?:end|fin|完|集|话|話)?{_E}",
    re.IGNORECASE,
)
# ``- 01 - 119``, ``- 01 ~ 12``, ``- 01 to 12``: the batch separator vocabulary is
# shared with ``_episodes`` rather than restated here (see ``_tokens``).
_SPACED_RANGE_RE = re.compile(rf"^{RANGE_SEPARATOR_PATTERN}(?P<last>\d{{1,4}}){_E}", re.IGNORECASE)
_BRACKET_GROUP_RE = re.compile(r"\[(?P<square>[^\]]*)\]|【(?P<cjk>[^】]*)】")
_ALIAS_RE = re.compile(rf"\s*[/|·・／｜]\s*|\s+_\s+|(?<=[{_HAN}！？…～])\s*_\s*")
# A pipe only introduces an alias next to a CJK title; between two Latin
# halves it is part of the title (``Anime, Title | Japanse Anime, Title``).
_LATIN_ALIAS_RE = re.compile(rf"\s*[/·・／]\s*|\s+_\s+|(?<=[{_HAN}！？…～])\s*_\s*")
_DECORATION_RE = re.compile(r"[★☆]?\s*\d{1,2}月新番[★☆]?|[★☆]")
_TAG_BRACKET_RE = re.compile(
    rf"^(?:{YEAR_PATTERN}|\d{{3,4}}[pi]|gb|big5|mp4|mkv|avc|hevc|aac|flac|chs|cht|"
    r"web|web-dl|webrip|batch|end|fin)$",
    re.IGNORECASE,
)
_HASH_GROUP_RE = re.compile(r"[\[(](?P<hash>[0-9A-Fa-f]{8})[\])]")
_TRAILING_GROUP_RE = re.compile(r"-(?P<group>[A-Za-z][A-Za-z0-9]*)\s*$")
_CJK_EPISODE_RANGE_RE = re.compile(r"第(?P<first>\d{1,4})-(?P<last>\d{1,4})[集话話]")
_SEASON_SUFFIX_RE = re.compile(r"(?<=[\s.])S0*(?P<season>\d{1,4})$", re.IGNORECASE)
# ``[Group] Title S01 12 13``: bare numbers spaced off a season token, with no
# `` - `` before them, leave a season pack (upstream's ``[SubGroup] Title S##``
# full-season shape) rather than absolute episodes.
_SUBGROUP_SEASON_PACK_RE = re.compile(
    rf"{_B}s\d{{1,2}}(?:[\s._]+\d{{1,4}})*[\s._]+$", re.IGNORECASE
)
# Groups whose ``Title S02 - 11`` names upstream rewrites into its Chinese
# bracket shape, which unpads the season (``ParserCommon.PreSubstitutionRegex``).
_CHINESE_RAWS_GROUP_RE = re.compile(r"LoliHouse|ZERO|Lilith-Raws|Skymoon-Raws|orion origin")


@dataclass(frozen=True, slots=True)
class AbsoluteParse:
    """An anime-numbered release: numbering plus the anime-only metadata."""

    episodes: Episodes
    title: str
    release_group: str | None = None
    release_hash: str | None = None
    title_end: int = 0
    """Offset in the parsed text where the title region ends: the start of
    the first numbering marker."""
    rule: str = ""
    """Name of the rule that produced this reading (see ``RULE_NAMES``)."""
    yields_to_air_date: bool = False
    """Whether an air date in the name outranks this reading. The recognizer
    only states the fact; deciding between readings is the seam's job
    (``_arbitration``)."""


@dataclass(frozen=True, slots=True)
class _Marker:
    numbers: tuple[int, ...]
    specials: tuple[float, ...]
    start: int
    end: int
    strong: bool
    turkish: bool
    paren_only: bool
    prefix: str
    width: int

    @property
    def prefixed(self) -> bool:
        return bool(self.prefix)


# Cached: one parse asks for the same string's spans from several rule paths
# (``_candidates``, ``_find_marker``, ``_followed_by_tag``), and the 18-regex
# scan is the expensive part. Deterministic, so the cache stays a pure-function
# memoization rather than state.
@lru_cache(maxsize=64)
def _excluded_spans(text: str) -> tuple[tuple[int, int], ...]:
    spans: list[tuple[int, int]] = []
    for pattern in _EXCLUDED_RES:
        spans.extend(match.span() for match in pattern.finditer(text))
    return tuple(spans)


def _overlaps(span: tuple[int, int], spans: tuple[tuple[int, int], ...]) -> bool:
    return any(start < span[1] and span[0] < end for start, end in spans)


def _split_subgroup(text: str) -> tuple[str | None, int]:
    match = re.match(r"\s*(?:\[(?P<square>[^\]]*)\]|【(?P<cjk>[^】]*)】)", text)
    if match is None:
        return None, 0
    square = match.group("square")
    content = square if square is not None else match.group("cjk")
    end = match.end()
    if square is not None and text[end : end + 1] == "[":
        # ``[OPFans楓雪動漫][Title][01]`` — the bracket-chained form names the
        # sub-group in Latin script and decorates it with its CJK name.
        latin = re.match(r"[A-Za-z0-9][A-Za-z0-9 ._&+-]*", content)
        if latin is not None:
            content = latin.group(0)
    content = content.strip()
    return (content or None), end


def _trailing_subgroup(text: str) -> str | None:
    """``… - The Resolution to Kill [Lunar].avi`` names its sub-group last."""
    match = re.search(r"\[(?P<group>[^\][\s]+)\](?:\s*\.\w{2,4})?\s*$", text)
    if match is None:
        return None
    content = match.group("group")
    if _TAG_BRACKET_RE.match(content) or re.fullmatch(r"[0-9A-Fa-f]{8}", content):
        return None
    return content


def _release_hash(text: str) -> str | None:
    """The CRC hash a fansub name carries, or ``None`` — never ``""``, which
    would give ``ParsedRelease.release_hash`` two spellings of "absent"."""
    matches = list(_HASH_GROUP_RE.finditer(text))
    return matches[-1].group("hash") if matches else None


def _is_strong(body: str, end: int, spans: tuple[tuple[int, int], ...]) -> tuple[bool, bool]:
    """Return ``(strong, turkish)`` for the material following a candidate."""
    after = body[end:]
    if _TURKISH_EPISODE_RE.match(after):
        return True, True
    rest = after.lstrip(" _.-")
    if not rest.strip():
        return True, False
    if rest[0] in "[](){}":
        return True, False
    if _HAN_RE.match(rest[0]):
        return True, False
    offset = end + len(after) - len(rest)
    if any(start == offset for start, _ in spans):
        return True, False
    word = re.match(r"[A-Za-z0-9']+", rest)
    if word is not None and word.group(0).casefold() in _TAG_WORDS:
        return True, False
    return False, False


def _followed_by_tag(body: str, end: int) -> bool:
    """The number is followed by release tags (``06 720p x265``, ``484 VOSTFR``)
    rather than by an episode title."""
    rest = body[end:].lstrip(" _.-[({【")
    if not rest.strip():
        return True
    offset = len(body) - len(rest)
    if any(start == offset for start, _ in _excluded_spans(body)):
        return True
    word = re.match(r"[A-Za-z0-9']+", rest)
    return word is not None and word.group(0).casefold() in _TAG_WORDS


def _candidates(body: str, protected_spans: tuple[tuple[int, int], ...] = ()) -> list[_Marker]:
    spans = _excluded_spans(body) + protected_spans
    markers: list[_Marker] = []
    for match in _CANDIDATE_RE.finditer(body):
        span = match.span("numbers")
        if _overlaps(span, spans):
            continue
        if re.search(r"(?:\bof|\bpart|\bvol|\bcap)[\s._]*$", body[: match.start()], re.IGNORECASE):
            continue
        if re.search(rf"{_B}s\d{{1,2}}-s?$", body[: match.start()], re.IGNORECASE):
            # ``S01-04`` — the number closes a season range.
            continue
        if re.match(
            rf"[\s._-]*(?:season\s*\d{{1,4}}|s\d{{1,4}}){_E}", body[match.end() :], re.IGNORECASE
        ):
            # ``Mobile Series 00 S01`` — the number belongs to the title.
            continue
        digits = match.group("numbers").split("-")
        numbers = [int(value) for value in digits]
        if len(numbers) == 1 and 1800 <= numbers[0] <= 2100 and len(digits[0]) == 4:
            continue
        end = match.end()
        strong, turkish = _is_strong(body, end, spans)
        if len(numbers) == 1 and digits[0].startswith("0"):
            # A spaced range only reads as one when the first number is
            # zero-padded: ``01 - 119`` is a batch, ``Series 2 - 05`` is not.
            spaced = _SPACED_RANGE_RE.match(body[end:])
            if spaced is not None:
                extended = end + spaced.end()
                extended_strong, extended_turkish = _is_strong(body, extended, spans)
                if extended_strong and not _overlaps(spaced.span("last"), spans):
                    numbers.append(int(spaced.group("last")))
                    end, strong, turkish = extended, extended_strong, extended_turkish
        if len(numbers) > 1:
            numbers = expand(numbers[0], numbers[-1])
        start = match.start()
        before = body[:start].rstrip()
        markers.append(
            _Marker(
                numbers=tuple(numbers),
                specials=(),
                start=start,
                end=end,
                strong=strong or match.group("prefix") is not None,
                turkish=turkish,
                paren_only=before.endswith("(") and body[end : end + 1] == ")",
                prefix=match.group("prefix") or "",
                width=len(digits[0]),
            )
        )
    return markers


def _find_marker(body: str, protected_spans: tuple[tuple[int, int], ...] = ()) -> _Marker | None:
    excluded = _excluded_spans(body) + protected_spans
    recap = _RECAP_RE.search(body)
    if recap is not None and not _overlaps(recap.span("number"), excluded):
        value = int(recap.group("number")) + int(recap.group("fraction")) / 10
        return _Marker(
            numbers=(),
            specials=(value,),
            start=recap.start("number"),
            end=recap.end(),
            strong=True,
            turkish=False,
            paren_only=False,
            prefix="",
            width=0,
        )

    markers = _candidates(body, protected_spans)
    if markers:
        pool = [marker for marker in markers if not marker.paren_only] or markers
        strong = [marker for marker in pool if marker.strong]
        ranges = [marker for marker in strong if len(marker.numbers) > 1]
        if ranges:
            return ranges[-1]
        return strong[-1] if strong else pool[0]

    special = _SPECIAL_WORD_RE.search(body)
    if special is not None:
        return _Marker(
            numbers=(),
            specials=(),
            start=special.start(),
            end=special.end(),
            strong=True,
            turkish=False,
            paren_only=False,
            prefix="",
            width=0,
        )
    return None


def _standard_span(
    body: str, protected_spans: tuple[tuple[int, int], ...] = ()
) -> re.Match[str] | None:
    """A real ``SxxEyy``/``2x04`` marker — never a resolution like 1280x720."""
    match = next(
        (
            candidate
            for candidate in STANDARD_LIKE_RE.finditer(body)
            if not _overlaps(candidate.span(), protected_spans)
        ),
        None,
    )
    if match is not None:
        return match
    return next(
        (
            found
            for found in X_LIKE_RE.finditer(body)
            if int(found.group("season")) < 100 and not _overlaps(found.span(), protected_spans)
        ),
        None,
    )


def _strip_trailing_han(value: str) -> str:
    if not _LATIN_RE.search(value):
        return value
    return re.sub(rf"[\s　]*[{_HAN}]+[\s　]*$", "", value)


def _alias_title(value: str) -> str:
    splitter = _ALIAS_RE if _HAN_RE.search(value) else _LATIN_ALIAS_RE
    parts = [part for part in splitter.split(value) if part is not None]
    chosen = parts[-1] if len(parts) > 1 and parts[-1].strip() else value
    return _strip_trailing_han(clean_title(chosen, keep_trailing_brackets=True))


def _bracket_title(region: str) -> str | None:
    groups: list[str] = []
    for match in _BRACKET_GROUP_RE.finditer(region):
        square = match.group("square")
        content = (square if square is not None else match.group("cjk")).strip()
        if not content or _TAG_BRACKET_RE.match(content):
            continue
        groups.append(content)
    if not groups:
        return None
    latin = [group for group in groups if _LATIN_RE.search(group) and not _HAN_RE.search(group)]
    chosen = latin[0] if latin else groups[-1]
    return _alias_title(chosen)


def _region_title(region: str) -> str:
    plain = _DECORATION_RE.sub("", region).strip(" _.-").rstrip("[({【#")
    if plain.strip() and not _BRACKET_GROUP_RE.sub("", plain).strip():
        bracketed = _bracket_title(plain)
        if bracketed:
            return bracketed
    return _alias_title(plain)


def _title_of(body: str, start: int) -> str:
    season = SEASON_WORD_RE.search(body[:start])
    region = body[: season.start() if season is not None else start]
    return _region_title(region)


def _cjk_prefixed_release(text: str) -> AbsoluteParse | None:
    """``【site】<CJK title>[全24集][…].Series.Title.S01.2023.1080p…-Group``."""
    if not text.startswith("【"):
        return None
    season_match = re.search(rf"{_B}s(?P<season>\d{{1,4}}){_E}", text, re.IGNORECASE)
    if season_match is None:
        return None
    head = text[: season_match.start()]
    cut = max(head.rfind("]"), head.rfind("】"))
    title = clean_title(head[cut + 1 :])
    if not title:
        return None
    episodes_match = _CJK_EPISODE_RANGE_RE.search(text)
    numbers = (
        tuple(expand(int(episodes_match.group("first")), int(episodes_match.group("last"))))
        if episodes_match is not None
        else ()
    )
    group = _TRAILING_GROUP_RE.search(text)
    return AbsoluteParse(
        episodes=Episodes(
            seasons=(int(season_match.group("season")),),
            numbers=numbers,
            is_full_season=not numbers,
        ),
        title=title,
        release_group=group.group("group") if group is not None else None,
        title_end=season_match.start(),
        rule="absolute:cjk-prefixed",
    )


def _is_anime_shaped(
    text: str,
    body: str,
    marker: _Marker,
    standard_marker: re.Match[str] | None,
    protected_spans: tuple[tuple[int, int], ...] = (),
) -> bool:
    """Guard the absolute path against ordinary TV names.

    Standard numbering wins outright unless the absolute number *follows* the
    ``SxxEyy`` marker — that is the anime-with-scene-numbering shape
    (``S01E01.001``).  Without a standard marker the name still has to look
    like an anime release rather than a bare ``Series - 5``.
    """
    if re.match(r"\d{6}[\s.]", text):
        # Japanese variety releases lead with the air date and number normally.
        return False
    # A fansub-style name (``[Group] … [ABCD1234]``) only states an absolute
    # number when the number is trailed by release tags; otherwise the digits
    # belong to the title (``[Arid] 5 Centimeters per Second (BDRip …)``).
    fansub = _HASH_GROUP_RE.search(text) is not None or text.lstrip().startswith(("[", "【"))
    if standard_marker is not None:
        # ``S01E01.001`` states the absolute after the standard marker;
        # ``[Group] Anime - 05 - S01E05`` states it just before. Anything
        # further away is part of the title.
        if marker.start >= standard_marker.end():
            directly_suffixed = (
                marker.start == standard_marker.end() + 1
                and body[standard_marker.end() : marker.start] in ".,"
            )
            ordinary_suffix = marker.width <= 2 or marker.numbers in ((264,), (265,))
            anime_suffix = fansub or (marker.width == 3 and _trailing_subgroup(text) is not None)
            if directly_suffixed and (marker.width == 1 or (ordinary_suffix and not anime_suffix)):
                # A one-digit suffix is a decimal episode, and bare two-digit
                # or codec-like ``.264``/``.265`` suffixes have no anime
                # evidence. Fansub/hash-backed two-digit and subgroup-backed
                # three-digit suffixes remain valid double numbering.
                return False
            return (
                not marker.prefixed
                and re.fullmatch(
                    r"(?:-\d{1,3})*[\s._()-]*", body[standard_marker.end() : marker.start]
                )
                is not None
            )
        gap = body[marker.end : standard_marker.start()]
        # ``[VARYG] Series at Age 29 S01E03 …`` — a short number merely spaced
        # off the standard marker still belongs to the title.
        return (
            fansub
            and re.fullmatch(r"[\s._()-]*", gap) is not None
            and (marker.width >= 3 or re.search(r"[-–(]", gap) is not None)
        )
    if marker.turkish:
        return True
    if not marker.strong and SEASON_TOKEN_RE.search(text):
        return False
    delimited = (
        marker.prefixed
        or not marker.numbers
        or (marker.width >= 2 and body[marker.start] == "0")
        or body[: marker.start].endswith("_")
        or re.search(r"[\s._][-–][\s._]*$", body[: marker.start]) is not None
    )
    if (
        _HAN_RE.search(text)
        or (fansub and (delimited or _followed_by_tag(body, marker.end)))
        or body[: marker.start].rstrip().endswith(("[", "{", "("))
        or (not marker.prefixed and re.search(r"[\s._]-[\s._]+$", body[: marker.start]))
        # ``Abc Abc 484 VOSTFR …`` — a subtitle tag right after the number is
        # the French fansub shape, which numbers absolutely.
        or re.match(rf"[\s._-]*(?:vostfr|vostf|vosta){_E}", body[marker.end :], re.IGNORECASE)
        # ``Series Title 2018 06 720p x265`` — zero-padded and trailed by tags.
        or (
            marker.width >= 2
            and body[marker.start] == "0"
            and ANY_SEASON_RE.search(text) is None
            and _followed_by_tag(body, marker.end)
        )
        # ``Some Anime Show 1-13 [720p]`` — a hyphen range of bare numbers is a
        # batch of absolute numbers, never a standard episode marker.
        or (marker.strong and len(marker.numbers) > 1 and ANY_SEASON_RE.search(text) is None)
        or (
            not marker.prefixed
            and marker.width >= 3
            and re.search(r"(?<![.\-_])s\d{1,4} +$", body[: marker.start], re.IGNORECASE)
        )
    ):
        return True
    if (
        SEASON_TOKEN_RE.search(body[: marker.start])
        or parse_standard_marker(text, protected_spans) is not None
    ):
        # A season is already stated: the number is a normal episode unless the
        # name uses the fansub ``Series S03 - EP14`` shape.
        return ANIME_SEASON_EP_RE.search(text) is not None
    if marker.prefix.strip(" ._").casefold() == "e":
        # A bare ``E`` reads as an episode marker (``Show.2016.E04.Power``)
        # unless the number is too long for one (``SeriesTitle.E1135``) or the
        # name uses underscore separators (``Some_Anime_Show_e66_time``).
        return marker.width >= 3 or body[: marker.start].endswith("_")
    return marker.prefixed


# Every rule name an absolute proposal can carry.
RULE_NAMES = frozenset(
    {
        "absolute:cjk-prefixed",
        "absolute:decimal-special",
        "absolute:number",
        "absolute:special-word",
    }
)


def _rule_of(marker: _Marker) -> str:
    if marker.specials:
        return "absolute:decimal-special"
    return "absolute:number" if marker.numbers else "absolute:special-word"


def fold_digits(text: str) -> str:
    """Full-width digits as ASCII digits, as every scan in this module reads
    them."""
    return text.translate(_FULLWIDTH_DIGITS)


def parse_absolute(
    text: str, protected_spans: tuple[tuple[int, int], ...] = ()
) -> AbsoluteParse | None:
    """Parse an anime-numbered release name, or ``None`` when it is not one.

    ``protected_spans`` are caller-proven title regions from ADR-0010. They are
    excluded from episode-marker scans so a numeric-shaped title such as
    ``3x3 Eyes`` is not consumed as numbering. Spans refer to ``text`` before
    an optional release-group prefix is removed.
    """
    text = fold_digits(text)
    prefixed = _cjk_prefixed_release(text)
    if prefixed is not None:
        return prefixed

    subgroup, body_start = _split_subgroup(text)
    body = text[body_start:]
    body_spans = tuple(
        (max(0, start - body_start), end - body_start)
        for start, end in protected_spans
        if end > body_start
    )
    marker = _find_marker(body, body_spans)
    if marker is None:
        return None
    if text.lstrip().startswith("[") and _SUBGROUP_SEASON_PACK_RE.search(body[: marker.start]):
        return None

    standard_marker = _standard_span(body, body_spans)
    if not _is_anime_shaped(text, body, marker, standard_marker, protected_spans):
        return None

    start = marker.start
    if standard_marker is not None:
        start = min(start, standard_marker.start())
    title = _title_of(body, start)
    if not title:
        # ``(500).Days.Of.Movie.(2009)…`` — the number *is* the name.
        return None
    if not marker.prefixed and (
        _HAN_RE.search(text)
        or body[: marker.start].endswith("[")
        or (subgroup is not None and _CHINESE_RAWS_GROUP_RE.search(subgroup))
    ):
        # Upstream's Chinese-release rewrites unpad the season they keep in the
        # title (``… / Title S04 - 12``, ``[Title S02][01]`` → ``Title S4``);
        # any other name keeps it as written (``[Group] Title S01 - 01-12``).
        title = _SEASON_SUFFIX_RE.sub(lambda m: f"S{int(m.group('season'))}", title)

    standard = parse_standard_marker(text, protected_spans) if standard_marker is not None else None
    seasons: tuple[int, ...] = ()
    numbers: tuple[int, ...] = ()
    if standard is not None:
        seasons, numbers = standard.episodes.seasons, standard.episodes.numbers
    else:
        season_word = SEASON_WORD_RE.search(body)
        if season_word is not None:
            seasons = (int(season_word.group("season")),)

    is_special = bool(_SPECIAL_WORD_RE.search(body[marker.start :]))
    return AbsoluteParse(
        episodes=Episodes(
            seasons=seasons,
            numbers=numbers,
            absolute_numbers=marker.numbers,
            special_absolute_numbers=marker.specials,
            is_special=is_special or bool(marker.specials),
        ),
        title=title,
        release_group=subgroup if subgroup is not None else _trailing_subgroup(text),
        release_hash=_release_hash(text),
        title_end=body_start + start,
        rule=_rule_of(marker),
        yields_to_air_date=not marker.turkish,
    )
