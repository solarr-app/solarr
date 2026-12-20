"""Movie title/year extraction.

Reached from :func:`solarr_parser.parse` when a name carries no TV numbering:
what is left is a movie-shaped name (or a folder name), whose title is
everything before the release year.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ._markers import EXPLICIT_EPISODE_MARKER_RE
from ._tokens import (
    ABBREVIATIONS,
    CONTAINER_EXTENSIONS,
    DOWNLOAD_JOB_EXTENSIONS,
    EARLY_YEAR_PATTERN,
    SCENE_TAGS,
    TECHNICAL_TOKEN_RE,
    WEBSITE_PREFIX_ANY_TLD_RE,
    WEBSITE_PREFIX_LISTED_TLD_RE,
    abbreviation_dot_pattern,
    extension_alternation,
    hide_abbreviation_dot,
)
from ._tokens import TOKEN_END as _E
from ._tokens import TOKEN_START as _B


@dataclass(frozen=True, slots=True)
class MovieParse:
    """Movie facts recovered from a release name."""

    title: str
    year: int | None
    all_titles: tuple[str, ...]
    edition: str | None = None
    release_group: str | None = None
    release_hash: str | None = None
    is_anime: bool = False
    """Fansub-shaped name (``[Group] Title (year) [hash].mkv``), which is a
    movie even without a stated year."""
    year_end: int | None = None
    """Offset in the parsed name just behind the year token that produced
    :attr:`year`, when that token's position is known. Lets a caller reason
    about what follows *the* year rather than re-finding the digits."""
    year_follows_title: bool = False
    """Whether that year token stands directly behind the title
    (``Title (2011)``, not ``Title Extended 2011`` or ``(2011) Title``)."""
    rule: str = ""
    """Name of the rule that produced this reading (see ``RULE_NAMES``)."""


_EXTENSION_RE = re.compile(
    rf"\.(?:{extension_alternation(CONTAINER_EXTENSIONS | DOWNLOAD_JOB_EXTENSIONS | {'mpeg', 'ogm', 'rmvb'})})$",
    re.IGNORECASE,
)
_AKA_DOTTED_RE = re.compile(rf"{_B}a\.k\.a\.?{_E}", re.IGNORECASE)
_AKA_SPLIT_RE = re.compile(r"(?<=.)[\s(]+aka[\s]+", re.IGNORECASE)
_SLASH_SPLIT_RE = re.compile(r"\s+/\s+")
_YEAR_RE = re.compile(rf"(?<!\d){EARLY_YEAR_PATTERN}(?![ip\d])(?!\s*[xX]\s*\d)")
_DIMENSION_RE = re.compile(r"(?<!\d)\d{3,4}\s*[xX]\s*\d{3,4}(?!\d)")
_TRAILING_JUNK_RE = re.compile(r"[\s._\-([{<+&,~]+$")
# After the acronym join a trailing dot is part of the title (``U.N.C.L.E.``).
_TRAILING_JUNK_JOINED_RE = re.compile(r"[\s_\-([{<+&,~]+$")

# Edition markers. A run of them sits directly beside the release year — on
# either side of it — or directly before a scene-language marker; anywhere else
# the same words are ordinary title words (``Uncut.Movie.2019``,
# ``The.Christmas.Edition.1941``). Words that stand alone are separated from
# words that only form an edition together with a qualifier, which is what
# keeps ``Movie.Holiday.Special.1978`` and ``Directors.Cut.German.2006``
# edition-less. The run is also what a title drops from its tail.
# Alternatives must not overlap: ``director'?s`` already matches both
# spellings, and a second ``directors`` branch would let the engine match each
# word two ways — which is exactly the ambiguity that made ``_EDITION_RUN``
# backtrack exponentially on adversarial input (each extra term multiplied the
# partitions to enumerate when the anchored tail failed to match).
_EDITION_STANDALONE = (
    r"extended|recut|uncut|unrated|remastered|uncensored|imax|theatrical"
    r"|despecialized|restored|director'?s|ultimate"
)
_EDITION_QUALIFIED = (
    r"final|special|collector'?s|limited|assembly|diamond|signature|imperial"
    r"|hunter|rekall"
)
_EDITION_QUALIFIER = r"cut|edition|version|edit"
# Self-contained literal terms that do not fit the adjective(+qualifier) shape.
_EDITION_ANNIVERSARY = rf"\d+(?:st|nd|rd|th)[\s._]+anniversary[\s._]+(?:{_EDITION_QUALIFIER})"
_EDITION_NIN1 = r"\d+in\d+"
_EDITION_OPEN_MATTE = r"open[\s._]+matte"
_EDITION_FAN_EDIT = r"fan[\s._-]*edit"
_EDITION_TERM = (
    rf"(?:{_EDITION_ANNIVERSARY}|{_EDITION_OPEN_MATTE}|{_EDITION_FAN_EDIT}|{_EDITION_NIN1}"
    rf"|(?:{_EDITION_STANDALONE})(?:[\s._]+(?:{_EDITION_QUALIFIER}))?"
    rf"|(?:{_EDITION_QUALIFIED})[\s._]+(?:{_EDITION_QUALIFIER}))"
)
_EDITION_RUN = rf"{_EDITION_TERM}(?:[\s._]+{_EDITION_TERM})*"
_EDITION_TAIL_RE = re.compile(rf"[\s._]+{_EDITION_RUN}$", re.IGNORECASE)
_EDITION_BEFORE_RE = re.compile(rf"[\s._-]({_EDITION_RUN})[\s._(]*$", re.IGNORECASE)
_EDITION_AFTER_RE = re.compile(rf"^\)?[\s._-]+(?:the[\s._-]+)?({_EDITION_RUN}){_E}", re.IGNORECASE)
_PAREN_BLOCK_RE = re.compile(r"\(([^()]+)\)")
_EDITION_RUN_FULL_RE = re.compile(rf"^{_EDITION_RUN}$", re.IGNORECASE)
# One edition term at a position, for callers walking release tags word by word.
EDITION_TERM_RE = re.compile(rf"(?:{_EDITION_TERM}){_E}", re.IGNORECASE)

# Language markers that a German/French scene name puts directly after the
# title. Recognized only when a release tag follows, so ordinary title words
# (``The.French.Movie.2013``) are left alone.
_SCENE_LANGUAGE_RE = re.compile(
    rf"{_B}(?:german|deutsch|truefrench|french|dutch|flemish){_E}",
    re.IGNORECASE,
)

# German-scene tags that only ever mark the release, never the title. They are
# what tells a scene-language marker followed by a year (``…Lebens.German.2011.
# PAL.DVDR-ETM``) apart from a title that happens to end in a language word
# (``The.Good.German.2006.720p.BluRay.x264-RlsGrp``).
_GERMAN_SCENE_TAGS = frozenset(
    {"ac3d", "ac3ld", "ac3md", "dl", "dubbed", "ld", "md", "mhd", "ml", "ntsc", "pal", "dvdr"}
)

# Titles of address keep their abbreviating dot when a dotted name is joined
# (shared vocabulary; the movie path also allows ``(`` after the dot).
_ABBREVIATION_DOT_RE = abbreviation_dot_pattern(r"[\s(]|$")

# A folder name states its year first: ``(1995) Movie Name``.
_YEAR_FIRST_RE = re.compile(rf"^\s*\(\s*({EARLY_YEAR_PATTERN})\s*\)\s*(?P<title>.+)$")

# Fansub-shaped anime movie: ``[Group] Title (year) v2 [CRC32].mkv``. The
# trailing bracket/parenthesis blocks are technical decorations, the CRC hash
# or the parenthesised year is what marks the shape as a release name at all.
_FANSUB_PREFIX_RE = re.compile(r"^\s*\[(?P<group>[^\[\]]+)\]\s*")
_TRAILING_BLOCK_RE = re.compile(r"[\s._-]*(?:\[(?P<square>[^\[\]]*)\]|\((?P<round>[^()]*)\))\s*$")
_VERSION_TAIL_RE = re.compile(r"[\s._-]+v\d+\s*$", re.IGNORECASE)
_HASH_RE = re.compile(r"^[0-9A-Fa-f]{8}$")
_PAREN_YEAR_RE = re.compile(rf"^{EARLY_YEAR_PATTERN}$")
_FIRST_PAREN_YEAR_RE = re.compile(rf"\s*\((?P<year>{EARLY_YEAR_PATTERN})\)")
_YEAR_TAIL_RE = re.compile(rf"(?:^|[\s._-]){EARLY_YEAR_PATTERN}\s*$")
_TV_NUMBERING_RE = re.compile(
    rf"{_B}(?:s(?:eason)?|e(?:p)?|part|vol(?:ume)?)\.?[\s._]*\d{{1,4}}{_E}|{_B}s\d{{1,4}}e\d",
    re.IGNORECASE,
)
# An anime *episode* keeps its number at the end of the title run, or states
# it as an explicit marker; a movie does neither. Guards the shape against
# episode names the numbering paths declined
# (``[Impatience] Series - 0x01 [720p][34073169].mkv``).
_EPISODE_TAIL_RE = re.compile(r"(?:^|[\s._-])\d{1,4}(?:[.,]\d+)?\s*$")


def _join_dotted(value: str) -> str:
    """Turn dot separators into spaces while keeping acronyms intact.

    ``The.Movie.from.U.N.C.L.E`` → ``The Movie from U.N.C.L.E.``: a
    single-letter part belongs to an acronym when it follows one or when the
    next part is also a single letter (``A.Movie.Name`` is not an acronym).
    Titles of address keep their abbreviating dot (``Dr.Dolittle`` →
    ``Dr. Dolittle``).
    """
    parts = value.split(".")
    out = ""
    previous_acronym = False
    for index, part in enumerate(parts):
        following = parts[index + 1] if index + 1 < len(parts) else ""
        is_letter = len(part) == 1 and part.isalpha()
        next_is_letter = len(following) == 1 and following.isalpha()
        if is_letter and (previous_acronym or next_is_letter):
            out += part + "."
            previous_acronym = True
            continue
        if previous_acronym:
            out += " "
            previous_acronym = False
        last_word = part.rsplit(None, 1)[-1] if part.strip() else ""
        if following and last_word.casefold() in ABBREVIATIONS:
            out += part + ". "
            continue
        out += part + " "
    return out.strip(" ")


def _clean_title(value: str) -> str:
    # A titles-of-address abbreviating dot (``Bros.``) is punctuation, not a
    # release-name separator; hide it from the trailing-junk strip below,
    # which would otherwise eat it along with real separator junk, and
    # restore it once ``_join_dotted`` has run.
    value = _ABBREVIATION_DOT_RE.sub(hide_abbreviation_dot, value)
    value = _TRAILING_JUNK_RE.sub("", value)
    value = value.replace("_", " ")
    value = _join_dotted(value)
    value = value.replace("\x00", ".")
    value = _TRAILING_JUNK_JOINED_RE.sub("", value)
    previous = ""
    while previous != value:
        previous = value
        value = _EDITION_TAIL_RE.sub("", value)
    return value.strip()


def _clean_alias(value: str) -> str:
    return value.strip().strip("()[]").strip()


def _alternative_titles(title: str) -> tuple[str, ...]:
    for separator in (_AKA_SPLIT_RE, _SLASH_SPLIT_RE):
        pieces = separator.split(title)
        if len(pieces) < 2:
            continue
        aliases = [_clean_alias(piece) for piece in pieces]
        if all(aliases):
            return (title, *aliases)
    return (title,)


def _year_candidates(text: str) -> list[re.Match[str]]:
    dimensions = [span.span() for span in _DIMENSION_RE.finditer(text)]
    candidates: list[re.Match[str]] = []
    for match in _YEAR_RE.finditer(text):
        if any(start <= match.start() < end for start, end in dimensions):
            continue
        candidates.append(match)
    return candidates


def _last_of_year_run(text: str, years: list[re.Match[str]], index: int) -> re.Match[str]:
    """The release year of a run of adjacent years.

    ``Movie.Klasse.von.1999.1990.German…`` states a year inside its title and
    the release year right behind it; the last of the run is the release year
    and everything before it is the title.
    """
    while index + 1 < len(years):
        gap = text[years[index].end() : years[index + 1].start()]
        if gap == "" or not re.fullmatch(r"[\s._-]+", gap):
            break
        index += 1
    return years[index]


def _scene_language_cut(text: str, years: list[re.Match[str]]) -> int | None:
    """Index where a German/French scene name's title ends, if it is one."""
    for match in _SCENE_LANGUAGE_RE.finditer(text):
        if any(year.start() < match.start() for year in years):
            return None
        following = re.match(r"[\s._-]+([^\s._-]+)(?:[\s._-]+([^\s._-]+))?", text[match.end() :])
        if following is None:
            continue
        tag: str = following.group(1).casefold()
        if _PAREN_YEAR_RE.match(tag):
            # ``…German.2011.PAL.DVDR-ETM``: the marker still ends the title,
            # but only a German-scene tag behind the year proves it — plain
            # international tags mean the word belongs to the title instead
            # (``The.Good.German.2006.720p.BluRay.x264``).
            second: str | None = following.group(2)
            if second is None or second.casefold() not in _GERMAN_SCENE_TAGS:
                continue
        elif tag not in SCENE_TAGS:
            continue
        if _clean_title(text[: match.start()]):
            return match.start()
    return None


def _edition_before(text: str) -> str | None:
    match = _EDITION_BEFORE_RE.search(text)
    return None if match is None else _clean_edition(match.group(1))


def _scene_language_edition(text: str) -> tuple[str, str] | None:
    """A scene-language marker with no year at all, followed only by an
    edition run to the end of the string (``My.Movie.GERMAN.Extended.Cut``).

    Unlike :func:`_scene_language_cut`, this needs no release tag behind the
    marker — the trailing edition run is itself unambiguous evidence.
    """
    for match in _SCENE_LANGUAGE_RE.finditer(text):
        remainder = text[match.end() :].strip(" ._-")
        normalized = re.sub(r"[._]+", " ", remainder).strip()
        if not normalized or not _EDITION_RUN_FULL_RE.match(normalized):
            continue
        title = _clean_title(text[: match.start()])
        if title:
            return title, _clean_edition(normalized)
    return None


def _paren_edition(text: str) -> str | None:
    """An edition run fully wrapped in ``(...)``, anywhere in the name.

    Position-independent: ``(Despecialized)`` before or after the year, or a
    standalone block in the middle of the name, are all unambiguous once the
    parenthesized content is nothing but an edition run.
    """
    for match in _PAREN_BLOCK_RE.finditer(text):
        normalized = re.sub(r"[._]+", " ", match.group(1)).strip()
        if normalized and _EDITION_RUN_FULL_RE.match(normalized):
            return _clean_edition(normalized)
    return None


def _clean_edition(value: str) -> str:
    return re.sub(r"[\s._]+", " ", value).strip()


def _parse_anime_movie(text: str) -> MovieParse | None:
    """Parse a fansub-shaped movie: ``[Group] Title (year) v2 [CRC32]``.

    These carry no episode number at all — the numbering paths decline them —
    and no year in the general case, so the fansub decorations are the only
    evidence that the name is a release rather than garbage.
    """
    prefix = _FANSUB_PREFIX_RE.match(text)
    if prefix is None:
        return None
    rest = text[prefix.end() :]
    release_hash: str | None = None
    year: int | None = None
    # Blocks come off the end, so the year stands behind the title only while
    # nothing else is taken off after it.
    year_follows_title = False
    while rest:
        stripped = _VERSION_TAIL_RE.sub("", rest)
        if stripped != rest:
            rest = stripped
            year_follows_title = False
            continue
        block = _TRAILING_BLOCK_RE.search(rest)
        if block is None:
            break
        content = (block.group("square") or block.group("round") or "").strip()
        if _HASH_RE.match(content):
            release_hash = content
            year_follows_title = False
        elif _PAREN_YEAR_RE.match(content):
            year = int(content)
            year_follows_title = True
        elif not TECHNICAL_TOKEN_RE.search(content):
            break
        else:
            year_follows_title = False
        rest = rest[: block.start()]

    if release_hash is None and year is None:
        # ``[Sub] Title 1993 (1993) [VHS]``: a parenthesised year ends the
        # title whatever decorations follow it.
        # A season or episode after the year makes it a series name instead
        # (``[GROUP] Series (2023) (Season 1)``, ``[Judas] Series (2024) - S01E14``).
        paren_year = _FIRST_PAREN_YEAR_RE.search(rest)
        if (
            paren_year is None
            or paren_year.start() == 0
            or _TV_NUMBERING_RE.search(rest, paren_year.end())
        ):
            return None
        year, rest = int(paren_year.group("year")), rest[: paren_year.start()]
        year_follows_title = True
    tail = _EPISODE_TAIL_RE.search(rest)
    if (tail is not None and not (year is not None and _YEAR_TAIL_RE.search(rest))) or (
        EXPLICIT_EPISODE_MARKER_RE.search(rest)
    ):
        # A year-shaped number ending a title the year already closes is part
        # of the title (``Rokudenashi Blues 1993 (1993)``), not an episode.
        return None
    title = _clean_title(rest)
    if not title:
        return None
    return MovieParse(
        title=title,
        year=year,
        all_titles=_alternative_titles(title),
        release_group=prefix.group("group").strip(),
        release_hash=release_hash,
        is_anime=True,
        year_follows_title=year_follows_title and _is_title_region(rest, title),
        rule="movie:fansub",
    )


# Every rule name a movie proposal can carry.
RULE_NAMES = frozenset(
    {
        "movie:fansub",
        "movie:scene-language",
        "movie:scene-language-edition",
        "movie:year",
        "movie:year-first",
    }
)


_FLATTEN_RE = re.compile(r"[\s._-]+")


def _is_title_region(region: str, title: str) -> bool:
    """Whether ``region`` holds the title and nothing else, so that whatever
    follows it follows the title directly."""
    flat = _FLATTEN_RE.sub(" ", region).rstrip(" ([{,").lstrip()
    return flat.casefold() == _FLATTEN_RE.sub(" ", title).strip().casefold()


def title_only_reading(
    raw: str, title: str, title_end: int, release_group: str | None, rule: str
) -> MovieParse:
    """A yearless reading of a name whose title a caller has located.

    The title and its end come from outside; the edition is read by the same
    rules as for a name that states a year.
    """
    after = _EDITION_AFTER_RE.match(raw[title_end:])
    edition = _clean_edition(after.group(1)) if after is not None else _paren_edition(raw)
    return MovieParse(
        title=title,
        year=None,
        all_titles=(),
        edition=edition,
        release_group=release_group,
        rule=rule,
    )


def parse_movie(release_title: str) -> MovieParse | None:
    """Parse a movie-shaped release name; ``None`` when no title survives."""
    stripped = release_title.strip()
    text = _EXTENSION_RE.sub("", stripped)
    without_prefix = WEBSITE_PREFIX_LISTED_TLD_RE.sub("", WEBSITE_PREFIX_ANY_TLD_RE.sub("", text))
    prefix_length = len(text) - len(without_prefix)
    akas = list(_AKA_DOTTED_RE.finditer(without_prefix))
    text = _AKA_DOTTED_RE.sub("AKA", without_prefix)
    if not text:
        return None

    def offset(position: int) -> int:
        """``position`` in the cleaned text as an offset in the stripped name."""
        shift = 0
        for aka in akas:
            if aka.start() - shift + len("AKA") > position:
                break
            shift += len(aka.group(0)) - len("AKA")
        return prefix_length + position + shift

    anime = _parse_anime_movie(text)
    if anime is not None:
        return anime

    years = _year_candidates(text)
    cut = _scene_language_cut(text, years)
    year = int(years[0].group(0)) if years else None
    year_token = years[0] if years else None
    title = ""
    edition: str | None = None
    rule = "movie:scene-language" if cut is not None else "movie:year"
    if cut is not None:
        title = _clean_title(text[:cut])
        edition = _edition_before(text[:cut])
    else:
        for index in range(len(years)):
            candidate = _last_of_year_run(text, years, index)
            title = _clean_title(text[: candidate.start()])
            if title:
                year = int(candidate.group(0))
                year_token = candidate
                after = _EDITION_AFTER_RE.match(text[candidate.end() :])
                edition = (
                    _clean_edition(after.group(1))
                    if after is not None
                    else _edition_before(text[: candidate.start()])
                )
                break

    if not title and not years:
        scene_edition = _scene_language_edition(text)
        if scene_edition is not None:
            title, edition = scene_edition
            cut = 0
            rule = "movie:scene-language-edition"

    if not title:
        # A folder name states the year first: ``(1995) Movie Name``.
        leading = _YEAR_FIRST_RE.match(text)
        if leading is None:
            return None
        title = _clean_title(leading.group("title"))
        year = int(leading.group(1))
        year_end, year_follows_title = offset(leading.end(1)), False
        rule = "movie:year-first"
    elif year_token is not None:
        year_end = offset(year_token.end())
        year_follows_title = _is_title_region(text[: year_token.start()], title)
    else:
        year_end, year_follows_title = None, False
    if not title or (year is None and cut is None):
        # No year and no scene-language marker: nothing here says "movie".
        return None
    if edition is None:
        edition = _paren_edition(text)
    return MovieParse(
        title=title,
        year=year,
        all_titles=_alternative_titles(title),
        edition=edition,
        year_end=year_end,
        year_follows_title=year_follows_title,
        rule=rule,
    )
