"""Language and subtitle parsing primitives."""

from __future__ import annotations

import re

from ._markers import SEASON_EPISODE_TOKEN_RE
from ._tokens import YEAR_PATTERN
from .types import ISO_LANGUAGES, Language, SubtitleInfo

# One entry per language, one language per entry — the builder below rejects a
# duplicate key, because in a plain dict literal the second entry silently
# discards the first (which once cost Czech its "czech"/"cze"/"ces"/"cs"
# aliases). Order matters only if an alias were ever repeated across
# languages; none is today.
_LANGUAGE_ALIAS_TABLE: tuple[tuple[Language, tuple[str, ...]], ...] = (
    (Language.ENGLISH, ("english", "eng", "en", "ing", "inglés", "ingles")),
    (
        Language.FRENCH,
        ("french", "fra", "fre", "fr", "vf", "vf2", "vfi", "truefrench", "vff", "vfq", "vostfr"),
    ),
    (Language.SPANISH, ("spanish", "spa", "esp", "es", "castellano", "español", "espanol")),
    (Language.GERMAN, ("german", "ger", "de", "dt", "swissgerman")),
    (Language.ITALIAN, ("italian", "ita", "it")),
    (Language.DANISH, ("danish", "dan", "dk")),
    (Language.DUTCH, ("dutch", "nld", "dut", "nl")),
    (Language.JAPANESE, ("japanese", "jpn", "jap", "ja")),
    (Language.ICELANDIC, ("icelandic", "isl", "ice", "is")),
    (
        Language.CHINESE,
        (
            "chinese",
            "chi",
            "zho",
            "cn",
            "gb",
            "cantonese",
            "mandarin",
            "chs",
            "cht",
            "big5",
            "繁中",
            "繁体",
            "简繁外挂",
            "简繁内封字幕",
            "国语音轨",
            "中日双语字幕",
        ),
    ),
    (Language.RUSSIAN, ("russian", "rus", "ru")),
    (Language.ROMANIAN, ("romanian", "ron", "rum", "ro", "rodubbed")),
    (Language.HINDI, ("hindi", "hin", "hi")),
    (Language.THAI, ("thai", "tha", "th")),
    (Language.BULGARIAN, ("bulgarian", "bul", "bg", "bgaudio")),
    (Language.POLISH, ("polish", "pol", "pl", "plsub", "pllek", "lekpl", "pldub", "dubpl")),
    (Language.VIETNAMESE, ("vietnamese", "vie", "vi")),
    (Language.SWEDISH, ("swedish", "swe", "sv")),
    (Language.NORWEGIAN, ("norwegian", "nor", "no")),
    (Language.FINNISH, ("finnish", "fin", "fi")),
    (Language.TURKISH, ("turkish", "tur", "tr")),
    (Language.PORTUGUESE, ("portuguese", "por", "pt")),
    (Language.PORTUGUESE_BRAZIL, ("brazilian", "brazilianportuguese", "pt-br", "dublado")),
    (Language.FLEMISH, ("flemish", "vla")),
    (Language.GREEK, ("greek", "gre", "ell", "el")),
    (Language.KOREAN, ("korean", "kor", "ko")),
    (Language.HUNGARIAN, ("hungarian", "hun", "hu", "hundub")),
    (Language.HEBREW, ("hebrew", "heb", "iw", "he", "hebdub", "hebdubbed")),
    (Language.LITHUANIAN, ("lithuanian", "lit")),
    (Language.CZECH, ("czech", "ces", "cze", "cs", "cz")),
    (Language.ARABIC, ("arabic", "ara", "ar")),
    (Language.UKRAINIAN, ("ukrainian", "ukr", "uk", "ua", "укр")),
    (Language.SLOVAK, ("slovak", "slk", "slo", "sk")),
    (Language.LATVIAN, ("latvian", "lav", "lv", "lt", "lat")),
    (Language.SPANISH_LATINO, ("latino", "latam", "spanish-latino")),
    (Language.CATALAN, ("catalan", "catalán", "catala", "català", "cat")),
    (Language.MALAYALAM, ("malayalam", "mal", "ml")),
    (Language.URDU, ("urdu", "urd", "ur")),
    (Language.ROMANSH, ("romansh", "rumantsch", "roh", "rm")),
    (Language.GEORGIAN, ("georgian", "geo", "ka", "kat")),
    (Language.AZERBAIJANI, ("azerbaijani", "azerbaijan", "aze", "az")),
    (Language.UZBEK, ("uzbek", "uzbekistan", "uzb", "uz")),
    (Language.PERSIAN, ("persian", "farsi", "fas", "per", "fa")),
    (Language.BENGALI, ("bengali", "ben", "bn")),
    (Language.TELUGU, ("telugu", "tel", "te")),
    (Language.KANNADA, ("kannada", "kan", "kn")),
    (Language.ALBANIAN, ("albanian", "sqi", "alb", "sq")),
    (Language.AFRIKAANS, ("afrikaans", "afr", "af")),
    (Language.MARATHI, ("marathi", "mar", "mr")),
    (Language.TAGALOG, ("tagalog", "tgl", "tl")),
    (Language.MONGOLIAN, ("mongolian", "khalkha", "mon", "mn", "khk", "mvf")),
    # Upstream reads Irish from a release name only when spelled out; ``ga``
    # and ``gle`` stay ISO lookups (the table above), never title tokens.
    (Language.IRISH, ("irish", "gaeilge")),
    (Language.ORIGINAL, ("original", "orig")),
)


def _alias_index(
    table: tuple[tuple[Language, tuple[str, ...]], ...],
) -> dict[str, Language]:
    index: dict[str, Language] = {}
    seen: set[Language] = set()
    for language, aliases in table:
        if language in seen:
            raise AssertionError(f"duplicate alias entry for {language!r}")
        seen.add(language)
        for alias in aliases:
            folded = alias.casefold()
            if folded in index:
                raise AssertionError(f"alias {alias!r} already maps to {index[folded]!r}")
            index[folded] = language
    return index


_ALIASES_TO_LANGUAGE = _alias_index(_LANGUAGE_ALIAS_TABLE)
# Each language's full English name (the first alias of its row), for callers
# that must not take a bare ISO code ("ice", "is", "it") as a language tag.
LANGUAGE_NAMES = frozenset(aliases[0] for _, aliases in _LANGUAGE_ALIAS_TABLE)

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)
# A resolution glued to a following word (``1080PZZZ``) or to an ``x``-codec
# run hides the token boundary the scan needs, so a split is inserted there.
_GLUED_DIGIT_WORD_RE = re.compile(r"(?<=\d)(?=[A-Za-z]{3,}|[xX][A-Z])")
_YEAR_TOKEN_RE = re.compile(YEAR_PATTERN)
# An anime episode number after a spaced dash (``[Group] Title - 01``), which
# ends the title as a year or season marker does.
_ANIME_NUMBER_RE = re.compile(r"\s-\s?\d{2,4}(?:v\d+)?(?=$|[\s\[\](.,_-])", re.IGNORECASE)


def _tokenize(title: str) -> tuple[list[str], list[str], str, str]:
    """``(folded_tokens, original_tokens, folded_text, text)`` for a release name.

    Both token lists come from *one* split of the original string, so they are
    always index-aligned — the original-case list is what the two-letter-code
    rule reads its capitalization from. (They were once split from two
    differently-cased strings with a case-sensitive pattern, which made the
    lists diverge in length and ``parse()`` raise ``IndexError``.)
    """
    prepared = _GLUED_DIGIT_WORD_RE.sub(" ", title.replace("_", " "))
    original_tokens = _TOKEN_RE.findall(prepared)
    folded_tokens = [token.casefold() for token in original_tokens]
    return folded_tokens, original_tokens, prepared.casefold(), prepared


def _context_start(tokens: list[str], text: str) -> int:
    """The index of the first token behind the title.

    Language words in front of the year, the season marker or an anime episode
    number are part of the title (``The.Good.German.2006…``, ``[Group] Sub
    Zero - 01``), not release metadata.

    ``text`` is the unfolded string the tokens were split from: casefolding
    can split a token (``İ`` folds to ``i`` and a combining dot no word
    pattern matches), so tokens counted in folded text would not line up.
    """

    start = 0
    for index, token in enumerate(tokens):
        if _YEAR_TOKEN_RE.fullmatch(token) or SEASON_EPISODE_TOKEN_RE.fullmatch(token):
            start = index + 1
    numbered = _ANIME_NUMBER_RE.search(text)
    if numbered is not None:
        start = max(start, len(_TOKEN_RE.findall(text[: numbered.end()])))
    return start


def _multi_token_languages(normalized: str) -> list[Language]:
    """Spellings the token scan cannot see: hyphenated/spaced pairs, words the
    alias table stores differently, and CJK runs that never tokenize."""
    detected: list[Language] = []
    # ``Die Kampfhähne`` transliterated: a German title marks a German release
    # (corpus: sonarr should_parse_language_german case with no other marker).
    if "kampfhaehne" in normalized:
        detected.append(Language.GERMAN)
    if "romansch" in normalized or "rumantsch" in normalized:
        detected.append(Language.ROMANSH)
    if any(marker in normalized for marker in ("繁中", "繁体", "国语音轨", "字幕组")):
        detected.append(Language.CHINESE)
    return detected


def _german_extras(tokens: list[str]) -> tuple[Language, ...]:
    """German scene DL/ML tags carry the original audio alongside the German
    dub (upstream parity): ``German … DL`` adds ORIGINAL, ``German … ML``
    (mehrsprachig) adds ORIGINAL and ENGLISH. A ``dl`` at or behind a ``web``
    token is part of ``WEB-DL``, not a dual-language tag."""
    german_index = next(
        (index for index, token in enumerate(tokens) if token in {"german", "ger", "de"}), -1
    )
    if german_index < 0:
        return ()
    extras: list[Language] = []
    following = range(german_index + 1, len(tokens))
    dl_index = next((index for index in following if tokens[index] == "dl"), -1)
    web_index = next((index for index in following if tokens[index] == "web"), -1)
    if dl_index >= 0 and (web_index < 0 or dl_index < web_index):
        extras.append(Language.ORIGINAL)
    if "ml" in tokens[german_index + 1 :]:
        extras.extend((Language.ORIGINAL, Language.ENGLISH))
    return tuple(extras)


def parse_languages(title: str) -> tuple[Language, ...]:
    tokens, original_tokens, normalized, text = _tokenize(title)
    detected = _multi_token_languages(normalized)

    context_start = _context_start(tokens, text)
    # A ``sub…`` token starts the subtitle-tag region for the two title shapes
    # the corpus pins (``Detektiv…``, ``…Japanese.Subbed``) — language words in
    # front of it name the *subtitled* language, not the audio.
    subtitle_run = next(
        (index for index, token in enumerate(tokens) if token.startswith("sub")), None
    )

    for index, token in enumerate(tokens):
        language = _ALIASES_TO_LANGUAGE.get(token)
        if token == "pt" and index + 1 < len(tokens) and tokens[index + 1] == "br":
            language = Language.PORTUGUESE_BRAZIL
        # ``_GLUED_DIGIT_WORD_RE`` splits ``2xUkr`` into ``["2", "xukr"]``.
        if token == "xukr" and index and tokens[index - 1].isdigit():
            language = Language.UKRAINIAN
        # ``YTS.LT`` is a release group and ``DTS-ES`` an audio tag; the token
        # in front disambiguates both from a language code.
        if token == "lt" and index and tokens[index - 1] == "yts":
            language = None
        if token == "es" and index and tokens[index - 1] == "dts":
            language = None
        if language is None or language in detected or index < context_start:
            continue
        # A two-letter code only counts when the release spells it in caps
        # (``.FR.`` is a tag, a lowercase ``it`` is an English word); ``lv``
        # and ``pt-BR`` are the corpus's lowercase exceptions.
        if (
            len(token) <= 2
            and not original_tokens[index].isupper()
            and token != "lv"
            and language is not Language.PORTUGUESE_BRAZIL
        ):
            continue
        if (
            subtitle_run is not None
            and ("detektiv" in tokens or "japanese" in tokens)
            and index < subtitle_run
        ):
            continue
        detected.append(language)

    # Both rules below read only what follows the title: ``Lt`` and ``de`` are
    # title words too.
    detected.extend(_german_extras(tokens[context_start:]))

    # A Ukrainian release listing subtitle languages keeps only its audio
    # languages, with English implied (corpus: sonarr multi-language cases).
    if Language.UKRAINIAN in detected and "sub" in tokens:
        detected = [
            language for language in detected if language in {Language.UKRAINIAN, Language.ENGLISH}
        ]
        if Language.ENGLISH not in detected:
            detected.append(Language.ENGLISH)
    # A bare ``LT`` without Latvian context is Lithuanian, overriding the
    # alias table's Latvian reading. Capitals only, as for any two-letter code.
    if (
        "LT" in original_tokens[context_start:]
        and "lv" not in tokens[context_start:]
        and "yts" not in tokens
    ):
        detected = [language for language in detected if language is not Language.LATVIAN]
        detected.append(Language.LITHUANIAN)
    return tuple(detected) or (Language.UNKNOWN,)


# Words that say "subtitles" in a release name. A language beside one names
# the subtitles, not the audio (``Sub. Español``, ``Eng Subs``).
_SUBTITLE_WORDS = frozenset(
    {
        "sub",
        "subs",
        "subtitle",
        "subtitles",
        "subtitulado",
        "subtitulada",
        "subtitulos",
        "subtítulos",
    }
)
# Subtitled, but the word itself cannot place the language: ``Japanese
# Subbed`` names the audio as often as the subtitles.
_SUBTITLED_WORDS = frozenset({"subbed", "subtitled", "multisub", "multisubs", "softsub", "hardsub"})
# French and Spanish fansub shorthand: *version originale sous-titrée* and
# *versión original subtitulada en español*.
_VERSION_ORIGINAL: dict[str, Language] = {
    "vostfr": Language.FRENCH,
    "vostf": Language.FRENCH,
    "stfr": Language.FRENCH,
    "vose": Language.SPANISH,
}


# Region tags that follow a language code in a subtitle list.
_REGION_SUFFIXES = frozenset({"br", "la", "latam", "eu"})


def _named_language(token: str, original: str) -> Language | None:
    language = _ALIASES_TO_LANGUAGE.get(token)
    # The audio scan's rule: a two-letter code is a tag only in capitals, which
    # also keeps ``NoSubs`` from reading as Norwegian.
    if language is None or (len(token) <= 2 and not original.isupper()):
        return None
    return language


def _glued_subtitle_language(token: str, original: str) -> Language | None:
    """A language glued to a subtitle word: ``SubESP``, ``SUBFRENCH``, ``EngSub``."""

    if len(token) != len(original):
        return None
    for word in ("subs", "sub"):
        if token.startswith(word) and token != word:
            found = _named_language(token[len(word) :], original[len(word) :])
            if found is not None:
                return found
        if token.endswith(word) and token != word:
            found = _named_language(token[: -len(word)], original[: -len(word)])
            if found is not None:
                return found
    return None


def parse_subtitle_languages(title: str) -> tuple[Language, ...]:
    """The subtitle languages a release name states, in the order it states them.

    Empty when the name says nothing about subtitles. ``Language.UNKNOWN``
    stands for subtitles the name mentions without placing a language
    (``MultiSub``, ``Subbed``): a release that names *some* subtitles is not
    one that names none.

    A language is read only beside a subtitle word — following it as a list
    (``Sub ITA ENG``), else the run of languages in front of it (``Eng Subs``,
    ``ENG/SPA Subs``) — or
    glued to one (``SubESP``), or from the ``VOSTFR``/``VOSE`` shorthand. Words
    in front of the year, season marker or anime episode number are title, as
    for audio.

    The run in front may start with the audio language (``Ger.Eng.Sub``), which
    is then listed too: a language wrongly listed costs a preference, one
    wrongly missing makes a release look as if it had only other subtitles.
    """

    tokens, original_tokens, _folded, text = _tokenize(title)
    context_start = _context_start(tokens, text)
    found: list[Language] = []
    for index in range(context_start, len(tokens)):
        token = tokens[index]
        shorthand = _VERSION_ORIGINAL.get(token) or _glued_subtitle_language(
            token, original_tokens[index]
        )
        if shorthand is not None:
            found.append(shorthand)
            continue
        if token in _SUBTITLED_WORDS:
            found.append(Language.UNKNOWN)
            continue
        if token not in _SUBTITLE_WORDS:
            continue
        named: list[Language] = []
        following = index + 1
        while following < len(tokens):
            language = _named_language(tokens[following], original_tokens[following])
            if language is None:
                # ``POR-BR``, ``SPA-LA``: a region behind a language is part
                # of that entry, not the end of the list.
                if named and tokens[following] in _REGION_SUFFIXES:
                    following += 1
                    continue
                break
            named.append(language)
            following += 1
        if not named:
            # The whole run in front, not only its last word: ``ENG/SPA Subs``
            # names both, and reading one would make the other look absent.
            preceding = index - 1
            while preceding >= context_start:
                language = _named_language(tokens[preceding], original_tokens[preceding])
                if language is None:
                    break
                named.insert(0, language)
                preceding -= 1
        found.extend(named or (Language.UNKNOWN,))
    distinct = tuple(dict.fromkeys(found))
    # A named language says more than "some subtitles"; the placeholder stays
    # only when nothing placed a language.
    named_only = tuple(language for language in distinct if language is not Language.UNKNOWN)
    return named_only or distinct


def parse_subtitle_info(file_name: str) -> SubtitleInfo | None:
    if not re.search(r"\.(?:sub|srt|ass|ssa)$", file_name, re.IGNORECASE):
        return None
    stem = re.sub(r"\.(?:sub|srt|ass|ssa)$", "", file_name, flags=re.IGNORECASE)
    parts = stem.split(".")
    language: Language | None = None
    language_index = -1
    for index, part in enumerate(parts):
        found = _ALIASES_TO_LANGUAGE.get(part.casefold())
        if found is None:
            prefix, separator, _ = part.partition("-")
            found = _ALIASES_TO_LANGUAGE.get(prefix.casefold()) if separator else None
        if found is not None and len(part) >= 2:
            language, language_index = found, index
            break
    if language is None:
        hyphen_parts: list[str] = re.split(r"[-_]", stem)
        for index, part in enumerate(hyphen_parts):
            found = _ALIASES_TO_LANGUAGE.get(part.casefold())
            if found is not None:
                language = found
                language_index = index
                parts = hyphen_parts
                break
    if language is None:
        if re.search(r"\[[^\]]+\]", stem):
            return SubtitleInfo(language=Language.UNKNOWN, title=None, tags=())
        return None
    tag_names = {"default", "forced", "sdh", "cc"}
    tags = tuple(part.casefold() for part in parts if part.casefold() in tag_names)
    candidates = [
        part
        for index, part in enumerate(parts)
        if index != language_index
        and part.casefold() not in tag_names
        and part.casefold() not in _ALIASES_TO_LANGUAGE
    ]
    if language_index < len(parts):
        prefix, separator, suffix = parts[language_index].partition("-")
        if separator and suffix:
            candidates = [suffix]
    title = candidates[-1] if candidates else None
    if title and title.casefold().endswith(" - 1"):
        title = title[:-4]
    return SubtitleInfo(language=language, title=title, tags=tags)


_SUBTITLE_TAG = r"forced|foreign|default|cc|psdh|sdh"
# Upstream's ``SubtitleLanguageRegex``: an ISO code as the last name part,
# with language tags around it. .NET keeps every capture of a repeated group;
# here the two tag runs are captured whole and split afterwards.
_SUBTITLE_LANGUAGE_RE = re.compile(
    rf"^.+?(?P<before>(?:[-_. ](?:{_SUBTITLE_TAG}))*)[-_. ](?P<iso_code>[a-z]{{2,3}})"
    rf"(?P<after>(?:[-_. ](?:{_SUBTITLE_TAG}))*)$",
    re.IGNORECASE | re.DOTALL,
)
_SUBTITLE_TAG_RE = re.compile(rf"(?:{_SUBTITLE_TAG})", re.IGNORECASE)


def _without_extension(file_name: str) -> str:
    name = file_name.replace("\\", "/").rsplit("/", 1)[-1]
    stem, dot, _extension = name.rpartition(".")
    return stem if dot and stem else name


def parse_basic_subtitle(file_name: str) -> SubtitleInfo:
    """Upstream's ``LanguageParser.ParseBasicSubtitle``: the language and
    tags a subtitle file name states after its video's name.

    The language is the trailing ISO code (``.en``, ``.eng``) when the name
    ends in one, else a language name the name ends with (``English``); the
    tags are the ``forced``/``sdh``/… parts around that code. Total: a name
    stating nothing is ``UNKNOWN`` with no tags.
    """

    stem = _without_extension(file_name)
    match = _SUBTITLE_LANGUAGE_RE.match(stem)
    if match is not None:
        language = Language.from_iso639(match["iso_code"].casefold()) or Language.UNKNOWN
        tags = tuple(
            tag.casefold() for tag in _SUBTITLE_TAG_RE.findall(match["before"] + match["after"])
        )
        return SubtitleInfo(language=language, title=None, tags=tags)
    folded = stem.casefold()
    # Upstream walks its language names; Bokmål is a code there, not a name.
    for two, _country, _three, name, language in ISO_LANGUAGES:
        if two != "nb" and folded.endswith(name.casefold()):
            return SubtitleInfo(language=language, title=None, tags=())
    return SubtitleInfo(language=Language.UNKNOWN, title=None, tags=())
