"""Filesystem-safe segment rendering and the naming-template engine.

The engine is media-neutral: it knows the token grammar, how a value is
cased, separated, prefixed and sanitized, and how a template is refused. Which
tokens exist, what they mean and which template names what is each media
module's business (ADR-0050), so nothing here names a series or a movie.

The grammar is upstream's ``FileNameBuilder`` token syntax:
``{Prefix Token Name:format Suffix}`` where the prefix may only be drawn from
``- ._[(`` and the suffix from ``- ._)]``, and where both are dropped together
with an empty value. ``{{`` and ``}}`` are literal braces. Token names match
case-, space- and punctuation-insensitively; an all-lowercase spelling
lowercases the value, an all-uppercase one uppercases it, and a separator
inside the name (``{Series.Title}``) replaces the value's spaces.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Literal, Protocol

from solarr.media_info import (
    AudioTrack,
    MediaFacts,
    SubtitleTrack,
    VideoTrack,
    audio_channels,
    audio_codec,
    dynamic_range,
    dynamic_range_type,
    video_codec,
)
from solarr_parser import Language
from solarr_plugin_api import MetadataResult

_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')

#: One token, or one escaped brace. Upstream's ``TitleRegex``, with the movie
#: application's tag wrapper (``{imdb-{ImdbId}}`` renders ``{imdb-tt123}``,
#: nothing when the value is empty); the wrapper's closing brace is required
#: with it. The grammar is shared by every media module, so TV templates take
#: the wrapper too, where the TV application has no tag and writes the braces
#: literally (``{imdb-}`` for an empty value) — ADR-0050 Decision 2.
TOKEN = re.compile(
    r"(?P<escaped>\{\{|\}\})"
    r"|(?P<tag>\{(?:imdb|imdbid|edition)-)?\{(?P<prefix>[- ._\[(]*)"
    r"(?P<token>(?:[a-z0-9]+)(?:(?P<separator>[- ._]+)(?:[a-z0-9]+))?)"
    r"(?::(?P<custom>[ ,a-z0-9+-]+(?<![- ])))?"
    r"(?P<suffix>[- ._)\]]*)\}(?(tag)\})",
    re.IGNORECASE,
)

_SIMPLE = re.compile(r"\s|_|\W")
_NUMBER_FORMAT = re.compile(r"0+")

FieldRole = Literal["folder", "file", "choice"]


def safe_segment(text: str) -> str:
    """One path segment: forbidden characters dropped, whitespace collapsed."""

    cleaned = " ".join(_FORBIDDEN.sub(" ", text).split()).strip(" .")
    if not cleaned:
        raise ValueError("path segment is empty after sanitization")
    return cleaned


_BETWEEN_WORDS = re.compile(r'(?<=\w)[\\/:*?"<>|\x00-\x1f]+(?=\w)')


#: Upstream's ``ColonReplacementFormat`` members Solarr renders, in its order.
COLON_REPLACEMENTS = ("delete", "dash", "space_dash", "space_dash_space", "smart")
_COLON = {"delete": "", "dash": "-", "space_dash": " -", "space_dash_space": " - "}
#: Upstream's ``BadCharacters`` → ``GoodCharacters`` under *replace illegal characters*.
_REPLACEMENTS = str.maketrans(
    {"\\": "+", "/": "+", "<": "", ">": "", "?": "!", "*": "-", "|": "", '"': ""}
)


@dataclass(frozen=True, slots=True)
class Cleaning:
    """How unsafe characters in a token value are handled (ADR-0050 Decision 9).

    ``replace`` off is Solarr's own cleaning, and the colon format has no
    effect, as upstream ignores it without *replace illegal characters*.
    """

    replace: bool = False
    colon: str = "delete"


#: Solarr's own cleaning: what every scheme renders with by default.
SOLARR_CLEANING = Cleaning()


def clean_value(text: str, cleaning: Cleaning = SOLARR_CLEANING) -> str:
    """One token value made path-safe, as upstream's ``CleanFileName`` does.

    By default unsafe characters are removed, except that a run of them
    joining two words becomes a space: ``Heist: Part 2?`` is ``Heist Part 2``,
    and ``AC/DC`` stays two words (``AC DC``) the way Solarr always spelled it.
    With replacement on, the colon format applies first (``smart`` turns
    ``: `` into `` - `` and any other colon into ``-``), then upstream's
    character table (``AC/DC`` is ``AC+DC``, ``What?`` is ``What!``).
    """

    if cleaning.replace:
        if cleaning.colon == "smart":
            text = text.replace(": ", " - ").replace(":", "-")
        else:
            text = text.replace(":", _COLON[cleaning.colon])
        return " ".join(_FORBIDDEN.sub("", text.translate(_REPLACEMENTS)).split())
    return " ".join(_FORBIDDEN.sub("", _BETWEEN_WORDS.sub(" ", text)).split())


def token_key(name: str) -> str:
    """The comparison key upstream's token equality uses: letters and digits only."""

    return _SIMPLE.sub("", name).lower()


class NamingTemplateError(ValueError):
    """A template this host refuses to store, with the reason in words."""


@dataclass(frozen=True, slots=True)
class TokenRule:
    """One token a template field accepts.

    ``numeric`` tokens take an optional zero-padding format (``{season:00}``);
    every other token takes none, so a format suffix on one is refused rather
    than silently ignored, except ``languages`` tokens, which take upstream's
    language filter (``{MediaInfo AudioLanguages:EN+JA}``).
    """

    name: str
    numeric: bool = False
    languages: bool = False


@dataclass(frozen=True, slots=True)
class NamingField:
    """One setting a media module's naming scheme declares.

    ``tokens`` is empty for a ``choice`` field; ``choices`` is empty for a
    template. ``default`` is the value an install that never saved naming
    renders with, and is always the pre-configuration behavior.
    """

    key: str
    role: FieldRole
    default: str
    tokens: tuple[TokenRule, ...] = ()
    choices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class NamingExample:
    """One sample destination, relative to the root folder it is filed under."""

    key: str
    path: str


Value = Callable[[str | None], str]

REPLACE_ILLEGAL_CHARACTERS = "replace_illegal_characters"
COLON_REPLACEMENT = "colon_replacement"
#: The character-replacement settings every scheme declares, with upstream's
#: switch and colon format (ADR-0050 Decision 9). Defaults keep Solarr's names.
CLEANING_FIELDS = (
    NamingField(REPLACE_ILLEGAL_CHARACTERS, "choice", "no", choices=("no", "yes")),
    NamingField(COLON_REPLACEMENT, "choice", "delete", choices=COLON_REPLACEMENTS),
)


def cleaning_of(values: Mapping[str, str]) -> Cleaning:
    """The cleaning a scheme's resolved settings select."""

    return Cleaning(values[REPLACE_ILLEGAL_CHARACTERS] == "yes", values[COLON_REPLACEMENT])


@dataclass(frozen=True, slots=True)
class FileFacts:
    """What the host knows about the file a name is rendered for (ADR-0050 Decision 9).

    Built from the facts every file record keeps: its quality definition's
    title, revision and release title. ``custom_formats`` are the names of the
    matched formats marked *include when renaming*, in the host's order.
    ``media`` is what ffprobe read from the file, None while nothing has, so
    the ``{MediaInfo ...}`` tokens render empty as upstream's do (ADR-0050 Decision 10).
    """

    quality_title: str
    version: int = 1
    real: int = 0
    release_title: str = ""
    release_group: str | None = None
    custom_formats: tuple[str, ...] = ()
    media: MediaFacts | None = None


def quality_values(facts: FileFacts | None, proper: str) -> dict[str, Value]:
    """Upstream's quality tokens; ``proper`` is how this module spells a revision."""

    title = "" if facts is None else facts.quality_title
    proper_text = proper if facts is not None and facts.version > 1 else ""
    real_text = "REAL" if facts is not None and facts.real > 0 else ""
    return {
        "Quality Full": text_value(f"{title} {proper_text} {real_text}"),
        "Quality Title": text_value(title),
        "Quality Proper": text_value(proper_text),
        "Quality Real": text_value(real_text),
    }


def file_values(facts: FileFacts | None) -> dict[str, Value]:
    """Release group and custom formats, as upstream names a file."""

    return {
        "Release Group": text_value(None if facts is None else facts.release_group),
        "Custom Formats": text_value("" if facts is None else " ".join(facts.custom_formats)),
    }


#: Upstream renders a bare ``{Release Group}`` (no prefix or suffix) of a file
#: with no group as the application's name (``TokenMatch.DefaultValue``).
BARE_DEFAULTS: Mapping[str, str] = {"Release Group": "Solarr"}

#: Upstream's ``FileNameBuilder.Iso639BTMap`` languages the parser's table lacks,
#: by either 639-2 code, as upstream's culture lookup names them.
_TWO_LETTER_EXTRA = {
    "arm": "HY",
    "hye": "HY",
    "baq": "EU",
    "eus": "EU",
    "bur": "MY",
    "mya": "MY",
    "gsw": "DE",
    "mao": "MI",
    "mri": "MI",
    "tib": "BO",
    "bod": "BO",
    "wel": "CY",
    "cym": "CY",
}
#: Stands for "whatever is read": every media token renders, so a name that
#: differs with it states media facts (:func:`states_media`).
ANY_MEDIA = MediaFacts("", 0.0, None)
_MEDIA_NAMES = (
    "MediaInfo Video",
    "MediaInfo VideoCodec",
    "MediaInfo VideoBitDepth",
    "MediaInfo Audio",
    "MediaInfo AudioCodec",
    "MediaInfo AudioChannels",
    "MediaInfo Simple",
    "MediaInfo VideoDynamicRange",
    "MediaInfo VideoDynamicRangeType",
)
_MEDIA_LANGUAGE_NAMES = (
    "MediaInfo AudioLanguages",
    "MediaInfo AudioLanguagesAll",
    "MediaInfo SubtitleLanguages",
    "MediaInfo SubtitleLanguagesAll",
    "MediaInfo Full",
)
MEDIA_3D = "MediaInfo 3D"

FILE_TOKENS = (
    TokenRule("Quality Full"),
    TokenRule("Quality Title"),
    TokenRule("Quality Proper"),
    TokenRule("Quality Real"),
    TokenRule("Release Group"),
    TokenRule("Custom Formats"),
    *(TokenRule(name) for name in _MEDIA_NAMES),
    *(TokenRule(name, languages=True) for name in _MEDIA_LANGUAGE_NAMES),
)


def _two_letter(code: str) -> str:
    """A stated language as upstream names it: upper-case ISO 639-1 when known."""

    folded = code.lower()
    extra = _TWO_LETTER_EXTRA.get(folded)
    if extra is not None:
        return extra
    language = Language.from_iso639(folded)
    two_letter = None if language is None else language.iso639_1
    return code if two_letter is None else two_letter.upper()


def _languages_token(
    stated: tuple[str, ...], custom: str | None, *, skip_english_only: bool
) -> str:
    """Upstream's ``FileNameBuilder.GetLanguagesToken``, always quoted as its tokens ask."""

    tokens = list(
        dict.fromkeys(
            _two_letter(code.strip()) for code in stated if code.strip() and code.strip() != "und"
        )
    )
    chosen = tokens
    if custom:
        if custom.startswith("-"):
            excluded = custom.split("-")
            chosen = [token for token in tokens if token not in excluded]
        else:
            chosen = [token for token in dict.fromkeys(custom.split("+")) if token in tokens]
        if custom.endswith("+") and len(chosen) != len(tokens):
            chosen = [*chosen, "--"]
    if skip_english_only and chosen == ["EN"]:
        return ""
    return f"[{'+'.join(chosen)}]" if chosen else ""


def media_values(file: FileFacts | None, *, names_vvc: bool) -> dict[str, Value]:
    """Upstream's ``AddMediaInfoTokens``; each upstream names its own video codecs."""

    names = (*_MEDIA_NAMES, *_MEDIA_LANGUAGE_NAMES)
    facts = None if file is None else file.media
    if file is None or facts is None:
        return {name: text_value("") for name in names}
    if facts is ANY_MEDIA:
        return {name: text_value("media") for name in names}
    primary = facts.audio[0] if facts.audio else None
    video = video_codec(facts, file.release_title, names_vvc=names_vvc)
    audio = audio_codec(primary)
    channels = audio_channels(primary)
    hdr = "none" if facts.video is None else facts.video.hdr
    languages = tuple(track.language for track in facts.audio)
    subtitles = tuple(track.language for track in facts.subtitles)

    def audio_languages(*, skip_english_only: bool) -> Value:
        return lambda custom: _languages_token(
            languages, custom, skip_english_only=skip_english_only
        )

    def subtitle_languages(custom: str | None) -> str:
        return _languages_token(subtitles, custom, skip_english_only=False)

    def full(custom: str | None) -> str:
        spoken = _languages_token(languages, custom, skip_english_only=True)
        return f"{video} {audio}{spoken} {subtitle_languages(custom)}"

    depth = facts.video.bit_depth if facts.video is not None else 0
    return {
        "MediaInfo Video": text_value(video),
        "MediaInfo VideoCodec": text_value(video),
        "MediaInfo VideoBitDepth": text_value(str(depth if depth > 0 else 8)),
        "MediaInfo Audio": text_value(audio),
        "MediaInfo AudioCodec": text_value(audio),
        "MediaInfo AudioChannels": text_value(f"{channels:.1f}" if channels > 0 else ""),
        "MediaInfo AudioLanguages": audio_languages(skip_english_only=True),
        "MediaInfo AudioLanguagesAll": audio_languages(skip_english_only=False),
        "MediaInfo SubtitleLanguages": subtitle_languages,
        "MediaInfo SubtitleLanguagesAll": subtitle_languages,
        "MediaInfo Simple": text_value(f"{video} {audio}"),
        "MediaInfo Full": full,
        "MediaInfo VideoDynamicRange": text_value(dynamic_range(hdr)),
        "MediaInfo VideoDynamicRangeType": text_value(dynamic_range_type(hdr)),
    }


def media_3d_value(file: FileFacts | None) -> Value:
    """``{MediaInfo 3D}``: only upstream's movie application has this token."""

    facts = None if file is None else file.media
    if facts is ANY_MEDIA:
        return text_value("media")
    stereo = facts is not None and facts.video is not None and facts.video.stereo
    return text_value("3D" if stereo else "")


def states_media(layout: Callable[[FileFacts], object], facts: FileFacts | None) -> bool:
    """Whether a name rendered by ``layout`` depends on what is in the file.

    Lets a host read a file only for a name that says what is in it.
    """

    base = FileFacts("") if facts is None else facts
    try:
        return layout(replace(base, media=ANY_MEDIA)) != layout(replace(base, media=None))
    except (LookupError, ValueError):
        return False


#: What a preview's sample file holds, so an example shows the media tokens.
SAMPLE_MEDIA = MediaFacts(
    "matroska",
    2700.0,
    VideoTrack("h264", "x264", bit_depth=10, hdr="hdr10"),
    (
        AudioTrack("dts", channels=6, channel_layout="5.1(side)", language="eng"),
        AudioTrack("dts", channels=6, channel_layout="5.1(side)", language="jpn"),
    ),
    (SubtitleTrack("subrip", "eng"), SubtitleTrack("subrip", "jpn")),
)


def text_value(value: str | None) -> Value:
    """A token value that ignores its format: absent or blank renders as nothing."""

    rendered = "" if value is None else value
    return lambda _custom: rendered


def number_value(value: int | None) -> Value:
    """A number token value: ``{n}`` unpadded, ``{n:000}`` zero-padded to the width."""

    def render(custom: str | None) -> str:
        if value is None:
            return ""
        width = len(custom) if custom else 1
        return f"{value:0{width}d}"

    return render


def check_template(text: str, rules: tuple[TokenRule, ...]) -> tuple[str, ...]:
    """Refuse ``text`` unless every token is one ``rules`` names, used as declared.

    Returns the canonical keys of the tokens used, in order, so a module can
    state its own requirements ("must name the season") on top of the grammar.
    Unsafe literal characters are refused rather than dropped: a template is
    what a person typed, and silently rewriting it would make the preview lie
    about what was saved.
    """

    if not text.strip():
        raise NamingTemplateError("must not be empty")
    allowed = {token_key(rule.name): rule for rule in rules}
    used: list[str] = []
    literal: list[str] = []
    position = 0
    for match in TOKEN.finditer(text):
        literal.append(text[position : match.start()])
        position = match.end()
        if match.group("escaped") is not None:
            continue
        name = match.group("token")
        rule = allowed.get(token_key(name))
        if rule is None:
            raise NamingTemplateError(f"unsupported token {match.group(0)}")
        custom = match.group("custom")
        if (
            custom is not None
            and not rule.languages
            and not (rule.numeric and _NUMBER_FORMAT.fullmatch(custom))
        ):
            raise NamingTemplateError(f"unsupported format in {match.group(0)}")
        used.append(token_key(rule.name))
    literal.append(text[position:])
    rest = "".join(literal)
    if "{" in rest or "}" in rest:
        raise NamingTemplateError("contains a malformed token or an unmatched brace")
    unsafe = sorted(set(_FORBIDDEN.findall(rest)))
    if unsafe:
        shown = " ".join(repr(character)[1:-1] for character in unsafe)
        raise NamingTemplateError(f"contains characters that are unsafe in a path: {shown}")
    return tuple(used)


def render_template(
    text: str,
    values: Mapping[str, Value],
    cleaning: Cleaning = SOLARR_CLEANING,
    defaults: Mapping[str, str] = BARE_DEFAULTS,
) -> str:
    """``text`` with every token replaced, before segment sanitization.

    A token ``values`` does not name renders as nothing, as upstream's does;
    templates are checked before they are stored, so reaching that branch
    means a module offered a token it cannot fill here, which the empty value
    states honestly rather than leaving template syntax in a path.
    """

    keyed = {token_key(name): value for name, value in values.items()}
    fallbacks = {token_key(name): value for name, value in defaults.items()}

    def replace(match: re.Match[str]) -> str:
        escaped = match.group("escaped")
        if escaped is not None:
            return escaped[0]
        name = match.group("token")
        value = keyed.get(token_key(name))
        rendered = "" if value is None else value(match.group("custom"))
        # Each value is made path-safe before it meets a separator, as
        # upstream cleans each token: "Heist: Part 2?" with "." separators is
        # "Heist.Part.2", not a dot stranded beside a removed colon.
        if not rendered.strip() and not match.group("prefix") and not match.group("suffix"):
            rendered = fallbacks.get(token_key(name), "")
        rendered = clean_value(rendered, cleaning)
        if all(not character.isalpha() or character.islower() for character in name):
            rendered = rendered.lower()
        elif all(not character.isalpha() or character.isupper() for character in name):
            rendered = rendered.upper()
        separator = match.group("separator")
        if separator and separator.strip():
            rendered = rendered.replace(" ", separator)
        if not rendered.strip():
            return _EMPTY
        rendered = f"{match.group('prefix')}{rendered}{match.group('suffix')}"
        tag = match.group("tag")
        return rendered if tag is None else f"{tag}{rendered}}}"

    return _STRANDED.sub(_tidy, TOKEN.sub(replace, text))


#: Where a token rendered empty, until the separators it stranded are tidied.
_EMPTY = "\x01"
_STRANDED = re.compile(r"[- ._]*(?:(?:\{\x01\}|\x01)[- ._]*)+")
_REPEATED = re.compile(r"([- ._])\1+")


def _tidy(match: re.Match[str]) -> str:
    """Upstream's ``FileNameCleanupRegex`` and ``TrimSeparatorsRegex`` around an empty token.

    ``S01E01 - {Episode Title} {Quality Full}`` with neither known is
    ``S01E01``, ``{Book Title} {{{Narrator}}}`` with no narrator is
    ``{Book Title}``, and ``.{Episode.Title}.`` leaves one dot. Only
    separators an empty token stranded are touched, so a name that lost no
    token keeps its own punctuation (``Who Are You...`` stays as written).
    """

    if match.start() == 0 or match.end() == len(match.string):
        return ""
    return _REPEATED.sub(r"\1", match.group().replace(f"{{{_EMPTY}}}", "").replace(_EMPTY, ""))


def render_segment(
    text: str, values: Mapping[str, Value], cleaning: Cleaning = SOLARR_CLEANING
) -> str:
    """One sanitized path segment rendered from a checked template."""

    return safe_segment(render_template(text, values, cleaning))


def metadata_identifiers(metadata: MetadataResult) -> dict[str, str]:
    """First identifier value per case-folded namespace."""

    identifiers: dict[str, str] = {}
    for identifier in metadata.identifiers:
        identifiers.setdefault(identifier.namespace.casefold(), identifier.value)
    return identifiers


class NamingScheme(Protocol):
    """What a media module declares about its configurable naming (ADR-0050).

    ``values`` is always a complete set, one entry per declared field, as
    :func:`resolve_values` produces it. ``metadata_folder`` is the folder a new
    target is filed under; ``examples`` render sample destinations through the
    same code the module's ``import_layout`` uses, so a preview cannot drift
    from what an import writes.
    """

    @property
    def fields(self) -> tuple[NamingField, ...]: ...

    def problems(self, values: Mapping[str, str]) -> dict[str, str]: ...

    def examples(self, values: Mapping[str, str]) -> tuple[NamingExample, ...]: ...

    def metadata_folder(self, values: Mapping[str, str], metadata: MetadataResult) -> str: ...


def resolve_values(
    fields: tuple[NamingField, ...], values: Mapping[str, str] | None
) -> dict[str, str]:
    """Every declared field's value: the given one, else the field's default.

    A key no field declares is refused: a setting this scheme has never heard
    of is a client mistake, and storing it would keep a value nothing reads.
    """

    given = dict(values or {})
    known = {field.key for field in fields}
    unknown = sorted(set(given) - known)
    if unknown:
        raise ValueError(f"unknown naming setting: {', '.join(unknown)}")
    return {field.key: given.get(field.key, field.default) for field in fields}


def check_fields(
    fields: tuple[NamingField, ...], values: Mapping[str, str]
) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
    """The grammar check of every field: tokens used per template, and problems."""

    used: dict[str, tuple[str, ...]] = {}
    problems: dict[str, str] = {}
    for field in fields:
        value = values[field.key]
        if field.role == "choice":
            if value not in field.choices:
                problems[field.key] = f"must be one of: {', '.join(field.choices)}"
            continue
        try:
            used[field.key] = check_template(value, field.tokens)
        except NamingTemplateError as error:
            problems[field.key] = str(error)
    return used, problems


# -- title transforms: upstream's FileNameBuilder helpers ------------------

_TITLE_PREFIX = re.compile(r"^(The|An|A) (.*?)((?: *\([^)]+\))*)$", re.IGNORECASE)
_YEAR_SUFFIX = re.compile(r"\(\d{4}\)$")
_SCENIFY_REMOVE = re.compile(
    r"(?<=\s)(,|<|>|\/|\\|;|:|'|\"|\||`|’|~|!|\?|@|$|%|^|\*|-|_|=){1}(?=\s)"
    r"|('|`|’|:|\?|,)(?=(?:(?:s|m|t|ve|ll|d|re)\s)|\s|$)"
    r"|(\(|\)|\[|\]|\{|\})",
    re.IGNORECASE,
)


def clean_title(title: str) -> str:
    """Upstream's ``CleanTitle``: ``&`` spelled out, punctuation dropped."""

    return _SCENIFY_REMOVE.sub("", title.replace("&", "and").replace("/", " "))


def title_the(title: str) -> str:
    """Upstream's ``TitleThe``: a leading article moved to the end."""

    return _TITLE_PREFIX.sub(r"\2, \1\3", title)


def clean_title_the(title: str) -> str:
    match = _TITLE_PREFIX.match(title)
    if match is None:
        return clean_title(title)
    return f"{clean_title(match.group(2)).strip()}, {match.group(1)}{clean_title(match.group(3))}"


def title_year(title: str, year: int | None) -> str:
    """Upstream's ``TitleYear``: the year appended unless absent or already there."""

    if not year or _YEAR_SUFFIX.search(title):
        return title
    return f"{title} ({year})"


def title_first_character(title: str) -> str:
    """Upstream's ``TitleFirstCharacter``: the first letter or digit, unaccented."""

    for character in title[:2]:
        if character.isalnum():
            decomposed = unicodedata.normalize("NFKD", character.upper())
            return decomposed[0]
    return "_"
