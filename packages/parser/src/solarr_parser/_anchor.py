"""Title anchoring: readings a caller-proven title adds (ADR-0011).

A ``TitleContext`` names one library target. Where the release name states
that target's title at the title position, the span is protected from
numbering scans and the recognizers are re-run, and a title-only reading is
admitted when release evidence — not more title words — follows the span.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from ._absolute import AbsoluteParse
from ._arbitration import absolute_reading
from ._assemble import (
    RawFacts,
    assemble_absolute,
    assemble_episode,
    assemble_movie,
    clean_alias,
)
from ._episodes import parse_episode_name
from ._language import LANGUAGE_NAMES
from ._movie import EDITION_TERM_RE, title_only_reading
from ._path import remove_file_extension
from ._quality import parse_quality
from ._title import normalize_title
from ._tokens import SCENE_TAGS, TECHNICAL_TOKEN_RE, TECHNICAL_WORD_RE
from .types import Modifier, ParsedRelease, Resolution, Source, TitleContext

_LEADING_GROUPS_RE = re.compile(r"^\s*(?:(?:\[[^]]*\]|【[^】]*】)\s*)*")
# ``Black Clover 2nd Season - 02``: the fansub way of naming a later season of
# the anchored series. Upstream reaches the season only through a scene
# mapping for the whole title (docs/divergences.md D-17).
_SEASON_ORDINAL_RE = re.compile(
    r"[\s._]+(?P<season>\d{1,2})(?P<suffix>st|nd|rd|th)[\s._]+season(?![^\W_])", re.IGNORECASE
)
# ``Title S3 - 07``: a season token followed by an absolute episode.
# An anchor span ends at the title's last word, so a title's own closing
# ``!`` or ``?`` (``Series Title! S2 - 07``) may come first.
_SEASON_TOKEN_RE = re.compile(
    r"[!?]*[\s._]+s(?P<season>\d{1,2})(?=\s+-\s+\d{1,4}(?![\dp]))", re.IGNORECASE
)


def _ordinal_suffix(number: int) -> str:
    """English ordinal suffix: 1st, 2nd, 3rd, 4th … 11th-13th, 21st."""
    if 10 <= number % 100 <= 20:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")


_FIRST_WORD_RE = re.compile(r"[^\W_]+")
_TAG_SEPARATORS_RE = re.compile(r"[\s._-]+")
_AUDIO_WORD_RE = re.compile(
    r"dd\+?p?\d*|e?ac3d?\d*|dts[a-z]*\d*|aac\d*|atmos|opus|flac\d*|truehd\d*", re.IGNORECASE
)
# Release tags the shared vocabularies (technical words, scene tags, editions,
# languages) do not cover: streaming services and scene flags. Only tags that
# are not also ordinary title words; an unknown word ends the anchor's claim.
_RELEASE_TAGS = frozenset(
    {
        "amzn",
        "atvp",
        "dsnp",
        "hmax",
        "hulu",
        "nf",
        "pcok",
        "pmtp",
        "internal",
        "limited",
        "multi",
        "readnfo",
        "dirfix",
        "nfofix",
        "hybrid",
    }
)
# Language tags a title word never stands for: the full language names, plus
# the abbreviations upstream's language parsers (Sonarr and Radarr
# ``LanguageParser.LanguageRegex``) take as scene markers. A bare ISO code
# outside this set ('ice', 'is', 'it') reads as a title word.
_SCENE_LANGUAGE_MARKERS = frozenset(
    {
        "ing",
        "eng",
        "ita",
        "ger",
        "swissgerman",
        "videomann",
        "truefrench",
        "vostfr",
        "vf",
        "vf2",
        "vff",
        "vfi",
        "vfq",
        "fre",
        "fra",
        "rus",
        "hun",
        "hundub",
        "hebdub",
        "hebdubbed",
        "pldub",
        "dubpl",
        "lekpl",
        "pllek",
        "bgaudio",
        "esp",
        "spa",
        "castellano",
        "español",
        "ukr",
        "rodubbed",
        "dublado",
        "catalán",
        "català",
        "lat",
        "lav",
        "tur",
        "tel",
        "vie",
        "jap",
        "kor",
        "geo",
        "kat",
        "khalkha",
        "rumantsch",
        "romansch",
        "orig",
    }
)
# Upstream's case-sensitive two-letter markers: a tag only in capitals.
_CAPITAL_LANGUAGE_MARKERS = frozenset(
    {"EN", "DE", "ES", "FR", "VO", "RU", "KA", "LT", "LV", "CZ", "PL", "BG", "SK"}
)
# Words that name a source or audio layout yet are ordinary title words too
# ('Dark Web', 'Dual Survival', 'Cam Girl'). They never end the anchor's
# title, since upstream titles end at a year or numbering, not at these words;
# a following title word still refutes the anchor. DVD, DVD-R, CAM,
# Remux and PAL are release evidence before a group or the end of the name,
# as upstream reads a bare DVD/DVD-R/CAM/Remux as a source unconditionally
# (Radarr ``QualityParser.SourceRegex``/``RemuxRegex``) and Solarr's quality
# parser reads PAL as DVD. A bare WEB or DUAL (group ``bare``) is no evidence:
# upstream reads WEB as WEB-DL only beside a codec, resolution or service and
# has no DUAL source. Compound forms (WEB-DL, WEBRip, DVDRip) stay terminators.
_AMBIGUOUS_TECHNICAL_RE = re.compile(
    r"(?:(?P<bare>web|dual)|dvd|remux|cam|pal)"
    r"(?![^\W_])(?![-_. ](?:dl|rip|audio)(?![^\W_]))",
    re.IGNORECASE,
)


# The rule name of the one reading no recognizer proposes: a title the caller
# proved, followed by release evidence and no numbering.
ANCHORED_TITLE_RULE = "movie:anchored-title"


@dataclass(frozen=True, slots=True)
class TitleAnchor:
    start: int
    end: int
    title: str
    key: str


def candidate_title_keys(release: ParsedRelease) -> frozenset[str]:
    """Normalized title and alias keys by which a context can claim a result."""
    return frozenset(
        key for value in (release.title, *release.all_titles) if (key := normalize_title(value))
    )


def _context_names(context: TitleContext | None) -> tuple[str, ...]:
    """The target's canonical title and aliases, blanks dropped.

    Every name here belongs to the same library target, so a match on any of
    them is a match on the one title group the context describes.
    """
    if context is None:
        return ()
    return tuple(value for value in (context.title, *context.aliases) if value.strip())


def context_title_keys(context: TitleContext | None) -> frozenset[str]:
    """Order-independent, blank-free normalized keys for the context's target."""
    return frozenset(key for value in _context_names(context) if (key := normalize_title(value)))


def _anchor_pattern(title: str) -> re.Pattern[str] | None:
    """Match a known title across release separators at real token boundaries."""
    words: list[str] = re.findall(r"[^\W_]+", title, re.UNICODE)
    if not words:
        return None
    joined = r"[\W_]+".join(re.escape(word) for word in words)
    return re.compile(rf"(?<![^\W_]){joined}(?![^\W_])", re.IGNORECASE)


def title_anchors(raw: str, context: TitleContext | None) -> tuple[TitleAnchor, ...]:
    """Locate deterministic contextual-title spans at the release-title position.

    Only the start of the name after optional bracketed release groups is a
    title position. Matching later text would let episode titles or technical
    tags become false library anchors. Alias order and normalized duplicates
    cannot affect the returned spans.
    """
    title_start = _LEADING_GROUPS_RE.match(raw)
    required_start = 0 if title_start is None else title_start.end()
    anchors: dict[tuple[int, int, str], TitleAnchor] = {}
    unique = sorted(
        {(key, title) for title in _context_names(context) if (key := normalize_title(title))},
        key=lambda item: (item[0], item[1].casefold()),
    )
    for key, title in unique:
        pattern = _anchor_pattern(title)
        if pattern is None:
            continue
        for match in pattern.finditer(raw):
            if match.start() != required_start:
                continue
            source_title = clean_alias(raw[match.start() : match.end()])
            if source_title:
                anchor = TitleAnchor(match.start(), match.end(), source_title, key)
                anchors[(anchor.start, anchor.end, anchor.key)] = anchor
    return tuple(
        sorted(anchors.values(), key=lambda anchor: (anchor.start, -anchor.end, anchor.key))
    )


def synthesized_for_anchor(facts: RawFacts, anchor: TitleAnchor) -> tuple[ParsedRelease, ...]:
    """Re-run recognizers while protecting one caller-proven title span.

    The real source span is excluded from numbering scans; the source text is
    retained as the parsed title. No placeholder substitution or caller-owned
    spelling is written into a result. A title-only reading is admitted only
    when quality or release-group evidence says the string is release-shaped.
    """
    raw = facts.raw
    protected = ((anchor.start, anchor.end),)
    synthesized: list[ParsedRelease] = []
    # An anchor proves a title only when it *is* the title: a reading whose
    # own title runs past the span names a different title that merely starts
    # with the target's ('Primal Survivor S01E03' is not 'Primal'),
    # as upstream binds a series by exact clean-title equality.
    absolute = absolute_reading(raw, protected)
    if absolute is not None:
        absolute_release = assemble_absolute(facts, _season_ordinal(raw, anchor, absolute))
        if anchor.key in candidate_title_keys(absolute_release):
            synthesized.append(absolute_release)

    episode = parse_episode_name(raw, protected)
    if episode is not None and anchor.key in candidate_title_keys(assemble_episode(facts, episode)):
        anchored_episode = replace(episode, title=anchor.title)
        synthesized.append(assemble_episode(facts, anchored_episode))

    if synthesized:
        return tuple(synthesized)

    quality = facts.quality
    group = facts.release_group
    if (
        quality.source is Source.UNKNOWN
        and quality.resolution is Resolution.UNKNOWN
        and quality.modifier is Modifier.NONE
        and group is None
    ):
        return ()
    if not _anchor_ends_title(raw, anchor, group):
        return ()
    generic = title_only_reading(raw, anchor.title, anchor.end, group, ANCHORED_TITLE_RULE)
    return (assemble_movie(facts, generic),)


def _season_ordinal(raw: str, anchor: TitleAnchor, absolute: AbsoluteParse) -> AbsoluteParse:
    """Read ``<anchored title> 2nd Season - 02`` as the anchored series' season 2.

    Only an absolute-only reading qualifies, and only when the ordinal follows
    the caller-proven title directly. The title becomes the anchored source
    span (never the caller's spelling) and the ordinal its season, so the
    number reads as upstream's ``Title Season 2 - 02`` form does. A season
    token (``<anchored title> S3 - 07``) reads the same way: upstream
    keeps ``Title S3`` as the series title and reaches season 3 through a
    scene mapping for it.
    """
    episodes = absolute.episodes
    if episodes.seasons or episodes.numbers or not episodes.absolute_numbers:
        return absolute
    match = _SEASON_ORDINAL_RE.match(raw, anchor.end)
    if match is not None:
        season = int(match.group("season"))
        if season < 1 or match.group("suffix").casefold() != _ordinal_suffix(season):
            # ``2th Season`` is not an ordinal, so it states no season.
            return absolute
    else:
        match = _SEASON_TOKEN_RE.match(raw, anchor.end)
        if match is None:
            return absolute
        season = int(match.group("season"))
        if season < 1:
            return absolute
    if normalize_title(absolute.title) != normalize_title(raw[anchor.start : match.end()]):
        return absolute
    return replace(
        absolute,
        title=anchor.title,
        episodes=replace(episodes, seasons=(season,)),
    )


def _anchor_ends_title(raw: str, anchor: TitleAnchor, group: str | None) -> bool:
    """Whether release evidence, not more title words, follows the anchor.

    A title-only reading has no numbering to end its title, so the anchor must
    be followed by the end of the name or its container extension, a bracketed
    block, the release group or a quality/technical token, with only release
    tags (edition, language, HDR, audio, service and scene tags) in between. A
    year is not a tag: a name stating one has a neutral movie reading already,
    and 'Blade Runner 2049 2017' must not read as 'Blade Runner'. 'Primal
    Survivor 1080p' and 'Alien Covenant HDR 2160p' therefore
    give no 'Primal' or 'Alien' reading, while 'Alien Directors Cut 1080p' and
    'Alien.HDR.2160p' still do.

    The release group alone is not enough: a release tag must come first, so
    'X-Men.mkv' gives no 'X' reading while 'Heat.mkv' still reads as 'Heat'.
    A bare 'web', 'dual', 'dvd', 'remux', 'cam' or 'pal' never ends the title,
    so 'Dark.Web.Cicada.3301' and 'Dark.DVD.Man' give no 'Dark' reading; of
    those only a bare 'web' or 'dual' is also no evidence, so 'Dark Web-GRP'
    gives none either while 'Title.DVD-GRP' does.
    """
    rest = remove_file_extension(raw)[anchor.end :]
    position = 0
    audio = False
    evidence = False
    bare = False
    while True:
        if group is not None and rest[position:].lstrip(" ._").rstrip() == f"-{group}":
            return evidence
        separators = _TAG_SEPARATORS_RE.match(rest, position)
        position = position if separators is None else separators.end()
        if position == len(rest) or rest[position] in "[(":
            return evidence or not bare or _states_quality(rest[position:])
        ambiguous = _AMBIGUOUS_TECHNICAL_RE.match(rest, position)
        if ambiguous is not None:
            position, audio = ambiguous.end(), False
            if ambiguous.group("bare") is None:
                evidence = True
            else:
                bare = True
            continue
        if TECHNICAL_TOKEN_RE.match(rest, position):
            return True
        edition = EDITION_TERM_RE.match(rest, position)
        if edition is not None:
            position, audio, evidence = edition.end(), False, True
            continue
        word = _FIRST_WORD_RE.match(rest, position)
        if word is None or word.start() != position:
            return False
        value = word.group()
        if _states_quality(value):
            return True
        if audio and len(value) == 1 and value.isdigit():
            # The channel count of 'DDP5.1' / 'DD 5 1'.
            position, audio = word.end(), False
            continue
        if not _is_release_tag(value):
            return False
        position, audio, evidence = word.end(), _AUDIO_WORD_RE.fullmatch(value) is not None, True


def _states_quality(word: str) -> bool:
    quality = parse_quality(word)
    return (
        quality.source is not Source.UNKNOWN
        or quality.resolution is not Resolution.UNKNOWN
        or quality.modifier is not Modifier.NONE
        or quality.revision.version > 1
    )


def _is_release_tag(word: str) -> bool:
    """A word that marks a release rather than naming its title."""
    lower = word.casefold()
    return (
        TECHNICAL_WORD_RE.match(word) is not None
        or lower in SCENE_TAGS
        or lower in _RELEASE_TAGS
        or lower in LANGUAGE_NAMES
        or lower in _SCENE_LANGUAGE_MARKERS
        or word in _CAPITAL_LANGUAGE_MARKERS
    )
