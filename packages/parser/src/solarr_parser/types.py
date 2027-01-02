"""Result types for solarr-parser.

Design (see docs/adr/0001-parser-public-api.md in the Solarr repo): one flat
``ParsedRelease`` carries facts shared by every release; facts that only exist
for one media shape live in optional, self-contained facets (``Episodes``).
There is no media-kind discriminator — a release name alone cannot reliably
distinguish a movie from a one-off TV special, and a tag would force every
consumer to branch on it.

Everything here is immutable (frozen, slotted dataclasses; tuples, not lists)
and depends only on the standard library.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import IntEnum, StrEnum

__all__ = [
    "Detection",
    "Episodes",
    "InterpretationShape",
    "Language",
    "Modifier",
    "ParsedRelease",
    "Quality",
    "Resolution",
    "Revision",
    "Source",
    "SubtitleInfo",
    "TitleContext",
]


class InterpretationShape(StrEnum):
    """The release structure a library target expects a name to state.

    These are ranking predicates over parsed evidence, not disjoint result
    types and not a media kind: a movie target commonly prefers
    :attr:`UNNUMBERED`, and a series may prefer any of the four, including
    unnumbered specials. One interpretation may satisfy more than one
    predicate when the release genuinely states more than one numbering form
    (ADR-0011).
    """

    UNNUMBERED = "unnumbered"
    """No ``Episodes`` facet at all."""
    SEASON_EPISODE = "season-episode"
    """Season/episode numbering or a season pack."""
    ABSOLUTE_EPISODE = "absolute-episode"
    """Absolute or special-absolute episode numbering."""
    DATED_EPISODE = "dated-episode"
    """An episode air date."""


def _is_interpretation_shape(value: object) -> bool:
    """Check the runtime type without trusting the constructor annotation.

    Typed callers can only supply :class:`InterpretationShape`, but Python does
    not enforce annotations at runtime and ``StrEnum`` values compare equal to
    their raw strings. The context contract requires the enum member itself.
    """
    return isinstance(value, InterpretationShape)


@dataclass(frozen=True, slots=True)
class TitleContext:
    """Immutable parser context describing exactly one library target.

    A context is monotonic and local: it may protect title text, add a
    title-anchored interpretation, or reorder interpretations anchored to this
    target, but it never removes an interpretation neutral parsing produces
    and never writes caller spelling into a result (ADR-0011).

    A caller evaluating several plausible targets makes one call per target
    and keeps the target association outside the parser; there is deliberately
    no multi-target context.
    """

    title: str
    """The target's canonical title. Must not be blank."""
    aliases: tuple[str, ...] = ()
    """Further names *for the same target*, never a bag of unrelated library
    entries. Blank and normalized-duplicate values are ignored, and tuple
    order has no effect on parser output."""
    preferred_shape: InterpretationShape | None = None
    """Which structure this target expects, or ``None`` for no preference.

    The preference ranks only interpretations anchored to this context's title
    group; it can neither promote an unrelated candidate nor filter one. Pass
    an :class:`InterpretationShape` member, not its raw string value: accepting
    a merely equal string would defeat the identity-based shape predicates."""

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("TitleContext.title must be a non-blank canonical title")
        if self.preferred_shape is not None and not _is_interpretation_shape(self.preferred_shape):
            raise ValueError(f"unknown interpretation shape: {self.preferred_shape!r}")


class Source(StrEnum):
    """Where the video came from. Superset of Sonarr's and Radarr's source enums.

    Sonarr's ``Television``/``TelevisionRaw`` map to ``TV`` (raw-ness is a
    :class:`Modifier`); Radarr contributes the theatrical-leak sources.
    """

    UNKNOWN = "unknown"
    CAM = "cam"
    TELESYNC = "telesync"
    TELECINE = "telecine"
    WORKPRINT = "workprint"
    DVD = "dvd"
    TV = "tv"
    WEBDL = "webdl"
    WEBRIP = "webrip"
    BLURAY = "bluray"


class Modifier(StrEnum):
    """Refinement of the source (Radarr's modifier set, plus Sonarr's raw HD)."""

    NONE = "none"
    REGIONAL = "regional"
    SCREENER = "screener"
    RAWHD = "rawhd"
    BRDISK = "brdisk"
    REMUX = "remux"


class Resolution(IntEnum):
    """Vertical resolution. ``int(resolution)`` is the pixel height."""

    UNKNOWN = 0
    R360 = 360
    R480 = 480
    R540 = 540
    R576 = 576
    R720 = 720
    R1080 = 1080
    R2160 = 2160


class Detection(StrEnum):
    """How a quality attribute was determined."""

    UNKNOWN = "unknown"
    NAME = "name"
    EXTENSION = "extension"


@dataclass(frozen=True, slots=True)
class Revision:
    """Re-release information: PROPER/REPACK/REAL and anime v2/v3 versions."""

    version: int = 1
    """1 for a first release; 2+ for PROPER/REPACK or anime v2/v3."""
    real: int = 0
    """Number of REAL tags (a re-release fixing a mislabeled earlier one)."""
    is_repack: bool = False


@dataclass(frozen=True, slots=True)
class Quality:
    """Parsed quality: source × resolution × modifier × revision."""

    source: Source = Source.UNKNOWN
    resolution: Resolution = Resolution.UNKNOWN
    modifier: Modifier = Modifier.NONE
    revision: Revision = Revision()
    source_detection: Detection = Detection.UNKNOWN
    resolution_detection: Detection = Detection.UNKNOWN


class Language(StrEnum):
    """Audio/subtitle languages the parser can detect.

    Members are corpus-driven (every language asserted by the Sonarr/Radarr
    parser test suites). ``ORIGINAL`` is the release's original language as a
    placeholder, produced by e.g. German ``DL``/``ML`` tags. The *arr numeric
    language IDs are deliberately not part of this package; the compat API
    layer owns that mapping.
    """

    UNKNOWN = "unknown"
    ORIGINAL = "original"
    AFRIKAANS = "afrikaans"
    ALBANIAN = "albanian"
    ARABIC = "arabic"
    AZERBAIJANI = "azerbaijani"
    BENGALI = "bengali"
    BOSNIAN = "bosnian"
    BULGARIAN = "bulgarian"
    CATALAN = "catalan"
    CHINESE = "chinese"
    CROATIAN = "croatian"
    CZECH = "czech"
    DANISH = "danish"
    DUTCH = "dutch"
    ENGLISH = "english"
    ESTONIAN = "estonian"
    FINNISH = "finnish"
    FLEMISH = "flemish"
    FRENCH = "french"
    GEORGIAN = "georgian"
    GERMAN = "german"
    GREEK = "greek"
    HEBREW = "hebrew"
    HINDI = "hindi"
    HUNGARIAN = "hungarian"
    ICELANDIC = "icelandic"
    INDONESIAN = "indonesian"
    IRISH = "irish"
    ITALIAN = "italian"
    JAPANESE = "japanese"
    KANNADA = "kannada"
    KOREAN = "korean"
    LATVIAN = "latvian"
    LITHUANIAN = "lithuanian"
    MACEDONIAN = "macedonian"
    MALAY = "malay"
    MALAYALAM = "malayalam"
    MARATHI = "marathi"
    MONGOLIAN = "mongolian"
    NORWEGIAN = "norwegian"
    PERSIAN = "persian"
    POLISH = "polish"
    PORTUGUESE = "portuguese"
    PORTUGUESE_BRAZIL = "portuguese-brazil"
    ROMANIAN = "romanian"
    ROMANSH = "romansh"
    RUSSIAN = "russian"
    SERBIAN = "serbian"
    SLOVAK = "slovak"
    SLOVENIAN = "slovenian"
    SPANISH = "spanish"
    SPANISH_LATINO = "spanish-latino"
    SWEDISH = "swedish"
    TAGALOG = "tagalog"
    TAMIL = "tamil"
    TELUGU = "telugu"
    THAI = "thai"
    TURKISH = "turkish"
    UKRAINIAN = "ukrainian"
    URDU = "urdu"
    UZBEK = "uzbek"
    VIETNAMESE = "vietnamese"

    @classmethod
    def from_iso639(cls, code: str) -> Language | None:
        """Look up a language from an ISO 639-1/639-2 code or IETF tag.

        Returns None for codes with no mapping. Only specific regional tags
        that upstream recognizes (e.g. ``en-US``) resolve; others do not.
        """
        parts = code.split("-")
        base = parts[0].casefold()
        alternate = _ALTERNATE_ISO_CODES.get(code.casefold())
        if alternate is not None:
            return alternate
        if len(base) == 2:
            entries = [entry for entry in ISO_LANGUAGES if entry[0] == base]
            if len(parts) > 1:
                country = parts[1].casefold()
                specific = [entry for entry in entries if entry[1] == country]
                entries = specific or [entry for entry in entries if not entry[1]]
            return entries[0][4] if entries else None
        if len(base) == 3:
            base = _ISO_639_2_B_TO_T.get(base, base)
            return next((entry[4] for entry in ISO_LANGUAGES if entry[2] == base), None)
        return None

    @property
    def iso639_1(self) -> str | None:
        """The language's ISO 639-1 code (``en``), or None for one upstream's
        ISO table does not name (``UNKNOWN``, ``ORIGINAL``)."""
        return next((entry[0] for entry in ISO_LANGUAGES if entry[4] is self), None)

    @property
    def iso639_2(self) -> str | None:
        """The language's ISO 639-2/T code (``eng``), or None for one upstream's
        ISO table does not name (``UNKNOWN``, ``ORIGINAL``)."""
        return next((entry[2] for entry in ISO_LANGUAGES if entry[4] is self), None)


# ISO 639 codes are attributes of the languages themselves, so their tables
# sit beside the enum: this module stays a leaf that imports nothing else from
# the package, and ``Language.from_iso639`` needs no deferred import.
# Upstream's ``IsoLanguages`` table: ISO 639-1 code, the country an entry is
# specific to (``pt-BR``), ISO 639-2/T code and English name. Sonarr's and
# Radarr's tables merged — Radarr adds the languages only it parses — in
# Sonarr's order, so a code two entries share (``nl`` for Dutch and Flemish,
# ``no``/``nb``) resolves as Sonarr's does: to the first.
ISO_LANGUAGES: tuple[tuple[str, str, str, str, Language], ...] = (
    ("en", "", "eng", "English", Language.ENGLISH),
    ("fr", "fr", "fra", "French", Language.FRENCH),
    ("es", "", "spa", "Spanish", Language.SPANISH),
    ("de", "de", "deu", "German", Language.GERMAN),
    ("it", "", "ita", "Italian", Language.ITALIAN),
    ("da", "", "dan", "Danish", Language.DANISH),
    ("nl", "", "nld", "Dutch", Language.DUTCH),
    ("ja", "", "jpn", "Japanese", Language.JAPANESE),
    ("is", "", "isl", "Icelandic", Language.ICELANDIC),
    ("zh", "cn", "zho", "Chinese", Language.CHINESE),
    ("ru", "", "rus", "Russian", Language.RUSSIAN),
    ("pl", "", "pol", "Polish", Language.POLISH),
    ("vi", "", "vie", "Vietnamese", Language.VIETNAMESE),
    ("sv", "", "swe", "Swedish", Language.SWEDISH),
    ("no", "", "nor", "Norwegian", Language.NORWEGIAN),
    ("nb", "", "nob", "Norwegian Bokmal", Language.NORWEGIAN),
    ("fi", "", "fin", "Finnish", Language.FINNISH),
    ("tr", "", "tur", "Turkish", Language.TURKISH),
    ("pt", "pt", "por", "Portuguese", Language.PORTUGUESE),
    ("nl", "", "nld", "Flemish", Language.FLEMISH),
    ("el", "", "ell", "Greek", Language.GREEK),
    ("ko", "", "kor", "Korean", Language.KOREAN),
    ("hu", "", "hun", "Hungarian", Language.HUNGARIAN),
    ("he", "", "heb", "Hebrew", Language.HEBREW),
    ("lt", "", "lit", "Lithuanian", Language.LITHUANIAN),
    ("cs", "", "ces", "Czech", Language.CZECH),
    ("ar", "", "ara", "Arabic", Language.ARABIC),
    ("hi", "", "hin", "Hindi", Language.HINDI),
    ("bg", "", "bul", "Bulgarian", Language.BULGARIAN),
    ("ml", "", "mal", "Malayalam", Language.MALAYALAM),
    ("uk", "", "ukr", "Ukrainian", Language.UKRAINIAN),
    ("sk", "", "slk", "Slovak", Language.SLOVAK),
    ("th", "th", "tha", "Thai", Language.THAI),
    ("pt", "br", "por", "Portuguese (Brazil)", Language.PORTUGUESE_BRAZIL),
    ("es", "mx", "spa", "Spanish (Latino)", Language.SPANISH_LATINO),
    ("ro", "", "ron", "Romanian", Language.ROMANIAN),
    ("lv", "", "lav", "Latvian", Language.LATVIAN),
    ("fa", "", "fas", "Persian", Language.PERSIAN),
    ("ca", "", "cat", "Catalan", Language.CATALAN),
    ("hr", "", "hrv", "Croatian", Language.CROATIAN),
    ("sr", "", "srp", "Serbian", Language.SERBIAN),
    ("bs", "", "bos", "Bosnian", Language.BOSNIAN),
    ("et", "", "est", "Estonian", Language.ESTONIAN),
    ("ta", "", "tam", "Tamil", Language.TAMIL),
    ("id", "", "ind", "Indonesian", Language.INDONESIAN),
    ("mk", "", "mkd", "Macedonian", Language.MACEDONIAN),
    ("sl", "", "slv", "Slovenian", Language.SLOVENIAN),
    ("az", "", "aze", "Azerbaijani", Language.AZERBAIJANI),
    ("uz", "", "uzb", "Uzbek", Language.UZBEK),
    ("ms", "", "msa", "Malay", Language.MALAY),
    ("ur", "", "urd", "Urdu", Language.URDU),
    ("rm", "", "roh", "Romansh", Language.ROMANSH),
    ("ka", "", "kat", "Georgian", Language.GEORGIAN),
    ("ga", "", "gle", "Irish", Language.IRISH),
    ("bn", "", "ben", "Bengali", Language.BENGALI),
    ("te", "", "tel", "Telugu", Language.TELUGU),
    ("kn", "", "kan", "Kannada", Language.KANNADA),
    ("sq", "", "sqi", "Albanian", Language.ALBANIAN),
    ("af", "", "afr", "Afrikaans", Language.AFRIKAANS),
    ("mr", "", "mar", "Marathi", Language.MARATHI),
    ("tl", "", "tgl", "Tagalog", Language.TAGALOG),
    ("mn", "", "mon", "Mongolian", Language.MONGOLIAN),
)
# Codes outside the table that upstream still resolves: Sonarr's
# ``AlternateIsoCodeMappings`` and Radarr's (``cn``, and the Mongolian
# individual-language codes its pinned corpus resolves).
_ALTERNATE_ISO_CODES: dict[str, Language] = {
    "cze": Language.CZECH,
    "dut": Language.DUTCH,
    "mac": Language.MACEDONIAN,
    "rum": Language.ROMANIAN,
    "yue": Language.CHINESE,
    "zhtw": Language.CHINESE,
    "cn": Language.CHINESE,
    "khk": Language.MONGOLIAN,
    "mvf": Language.MONGOLIAN,
}
# ISO 639-2/B codes as their 639-2/T spelling (upstream's ``Iso639BTMap``).
_ISO_639_2_B_TO_T: dict[str, str] = {
    "alb": "sqi",
    "arm": "hye",
    "baq": "eus",
    "bur": "mya",
    "chi": "zho",
    "cze": "ces",
    "dut": "nld",
    "fre": "fra",
    "geo": "kat",
    "ger": "deu",
    "gre": "ell",
    "gsw": "deu",
    "ice": "isl",
    "mac": "mkd",
    "mao": "mri",
    "may": "msa",
    "per": "fas",
    "rum": "ron",
    "slo": "slk",
    "tib": "bod",
    "wel": "cym",
}


@dataclass(frozen=True, slots=True)
class Episodes:
    """TV numbering facet. Present on :class:`ParsedRelease` whenever TV
    structure was found in the name — episode numbers, a season pack, a daily
    date — and ``None`` otherwise. A season pack with no episode numbers still
    gets this facet (``seasons=(4,), is_full_season=True``).

    Empty tuples mean "not stated in the release name".
    """

    seasons: tuple[int, ...] = ()
    """Season numbers. More than one entry = multi-season pack (``S01-S05``)."""
    numbers: tuple[int, ...] = ()
    """Episode numbers within the season; multiple entries for multi-episode
    releases. Decimal episode numbers on the standard path truncate
    (``S01E11.5`` → 11)."""
    absolute_numbers: tuple[int, ...] = ()
    """Anime absolute episode numbers."""
    special_absolute_numbers: tuple[float, ...] = ()
    """Decimal special/recap numbers (``- 12.5``); distinct from
    ``absolute_numbers`` and may coexist with standard numbering."""
    air_date: date | None = None
    """Air date for daily shows and date-numbered releases (Korean variety)."""
    is_full_season: bool = False
    season_part: int = 0
    """Partial season packs: ``S02 Part 1`` → 1. 0 = not a partial pack."""
    daily_part: int = 0
    """Multi-part daily episodes: ``2015.09.07.Part2`` → 2."""
    is_special: bool = False
    is_season_extra: bool = False
    is_split_episode: bool = False
    is_mini_series: bool = False
    is_season_title: bool = False
    """The name states a whole season only by that season's own title, with
    no season number (:func:`~solarr_parser.parse_season_title`). Always with
    ``is_full_season`` and empty ``seasons``: which season it is, is a fact
    of the caller's library, not of the name."""


@dataclass(frozen=True, slots=True)
class SubtitleInfo:
    """Parsed subtitle file name: language plus title/tag decorations
    (``.testtitle.default.eng.forced.ass``).

    ``language`` is never ``None`` — a subtitle name that states no language
    yields ``Language.UNKNOWN``, the same "real value" convention
    :attr:`ParsedRelease.languages` uses. "Not a subtitle name at all" is the
    function returning ``None``, not a field."""

    language: Language = Language.UNKNOWN
    title: str | None = None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ParsedRelease:
    """Everything extractable from a release name.

    Shared facts are flat; TV numbering lives in the optional ``episodes``
    facet. Movie-specific facts (``edition``, ids, hardcoded subs) stay flat
    because each is an independently meaningful scalar — see the ADR.
    """

    release_title: str
    """The input with a trailing container extension removed. Nothing else is
    cleaned: a website prefix or request tag the name carries stays here and
    is dropped only from ``title``."""
    title: str
    """Series/movie title as parsed; retains a year that is part of the name."""
    title_without_year: str
    """``title`` with a trailing year stripped; equals ``title`` if no year."""
    normalized_title: str
    """Aggressively normalized matching key (Sonarr ``CleanSeriesTitle``
    semantics: lowercase, no separators, common words dropped)."""
    all_titles: tuple[str, ...] = ()
    """Alternative titles from AKA/`/`-separated names, most complete first.
    Empty when the name carries a single title."""
    year: int | None = None
    """Year attached to the *title*. Never the air date of a daily episode —
    that is ``episodes.air_date``."""
    quality: Quality = Quality()
    languages: tuple[Language, ...] = (Language.UNKNOWN,)
    """Detected audio languages; ``(Language.UNKNOWN,)`` when none detected
    (upstream parity — quality profiles treat unknown as a real value). The
    constructor default matches what the parser emits, so a hand-built
    instance and a parse result agree on what "nothing detected" looks like."""
    release_group: str | None = None
    release_hash: str | None = None
    """Anime release CRC hash (``[6B7FD717]``)."""
    edition: str | None = None
    """Movie edition (``Director's Cut``, ``IMAX``, …)."""
    episodes: Episodes | None = None
    tmdb_id: int | None = None
    imdb_id: str | None = None
    hardcoded_subs: str | None = None
    """Hardcoded-subtitle tag (``KORSUB``) or ``Generic Hardcoded Subs``."""
    subtitle_languages: tuple[Language, ...] = ()
    """Subtitle languages the name states (``Sub. Español``, ``VOSTFR``,
    ``Eng Subs``); empty when it says nothing about subtitles.
    ``Language.UNKNOWN`` means subtitles are named without a language
    (``MultiSub``)."""
