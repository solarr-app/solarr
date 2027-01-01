"""What an audiobook release name states, read from the name alone.

A word is *explained* when a rule here says what it is for. The rest is title,
author or something unknown, so a rule that explains too much is the worse error.

The package's own ``solarr_parser.parse()`` is for films and episodes. It returns
``None`` for many audiobook names and misreads others as an episode or a film, so a
caller has to know which kind it holds.

This module reports facts only: which book a name means and how good its audio is
are the caller's to decide. The video functions know nothing of this module, nor it
of theirs beyond languages, revisions and title keys (ADR-0095).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from html import unescape
from pathlib import PurePosixPath

from .api import normalize_title, parse_languages, parse_quality
from .types import Language, Revision

__all__ = [
    "ASIN_RE",
    "CREDIT_PHRASES",
    "ISBN_TAG_RE",
    "AudiobookDescription",
    "AudiobookRelease",
    "NameWord",
    "StatedRuntime",
    "extract_identifiers",
    "name_parts",
    "name_words",
    "normalize_isbn",
    "parse",
    "parse_description",
    "parse_nfo",
    "written_words",
]

ASIN_RE = re.compile(r"(?<![A-Za-z0-9])(B0[A-Z0-9]{8})(?![A-Za-z0-9])", re.IGNORECASE)
ISBN_TAG_RE = re.compile(r"(?:isbn[-_ :]*)(97[89][\d-]{10,16}|\d[\d-]{8,12}[\dXx])", re.IGNORECASE)
_ISBN13_RE = re.compile(r"(?<!\d)(97[89]\d{10})(?!\d)")

_VIDEO_RE = re.compile(
    r"(?<![^\W_])(?:\d{3,4}[pi]|[xh][. ]?26[45]|hevc|xvid|divx|blu-?ray|bdrip|brrip|web-?dl"
    r"|web-?rip|hdtv|dvdrip|dvdscr|hdrip|remux|uhd|s\d{2}(?:e\d{1,3})?|s\de\d{1,3})(?![^\W_])",
    re.IGNORECASE,
)
# What a file is called, unlike the video parser's narrower list of what plays.
_VIDEO_SUFFIXES = frozenset(
    {
        ".3gp", ".asf", ".avc", ".avi", ".bivx", ".divx", ".dv", ".dvr-ms",
        ".fli", ".flv", ".img", ".iso", ".m2ts", ".m2v", ".m4v", ".mkv", ".mov",
        ".mp4", ".mpeg", ".mpg", ".nrg", ".nsv", ".nuv", ".ogm", ".ogv", ".pva",
        ".qt", ".rm", ".rmvb", ".svq3", ".ts", ".ty", ".viv", ".vob", ".vp3",
        ".webm", ".wmv", ".wtv", ".xvid",
    }
)  # fmt: skip


def _spans(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![^\W_])(?:{pattern})(?![^\W_])", re.IGNORECASE)


_BITRATE_RE = _spans(
    r"(?P<rate>\d{2,4})[ ._]?(?:kbps|kbit(?:/s)?|kb/s|kbs)"
    r"|(?P<short>32|40|48|56|64|80|96|112|128|160|192|224|256|320)k"
)
_DURATION = r"\d{1,3}[ ._]?(?:h|hrs?|hours?)"
_MINUTES = r"\d{1,2}[ ._]?(?:m|mins?|minutes?)"
# Sample rates, sizes, running times, and spellings of two words.
_TECHNICAL_SPANS = (
    _spans(r"\d{2}(?:[.,]\d{1,2})?[ ._]?khz|\d{4,6}[ ._]?hz"),
    _spans(r"\d{1,4}(?:[.,]\d{1,2})?[ ._]?[kmg]i?b"),
    _spans(rf"{_DURATION}[ ._]?{_MINUTES}|\d{{1,3}}:\d{{2}}:\d{{2}}"),
    _spans(r"audio[ ._-]book|joint[ ._-]stereo"),
)
# ``24 Hours`` is a title; alone, a running time counts only inside brackets.
_BRACKETED_DURATION_RE = _spans(rf"{_DURATION}|{_MINUTES}")
# The same with their values. Behind "10." or "10-" the number is only the end
# of one: ``10.5 hours``. Behind a date, a clock is a time of day.
_RUNTIME_RE = re.compile(
    r"(?<![^\W_])(?<!\d[.,:-])(?<!\d[-./]\d\d[ T_])(?:"
    r"(?P<hours>\d{1,3})[ ._]?(?:h|hrs?|hours?)"
    r"(?:(?:[ ._,]*|[ ._,]*(?:and|&)[ ._]*)(?P<minutes>[0-5]?\d)[ ._]?(?:m|mins?|minutes?))?"
    r"|(?P<clock>\d{1,3}:[0-5]\d):[0-5]\d"
    r"|(?P<alone>\d{1,2})[ ._]?(?:mins?|minutes?)"
    r")(?![^\W_])",
    re.IGNORECASE,
)
_UNABRIDGED_RE = _spans(r"un[ ._-]?(?:abridged|gek(?:ü|ue)rzt)")

_FORMATS = frozenset({"m4b", "mp3", "flac", "m4a", "aac", "wma", "aiff", "aif"})
# Also title words, so they count only beside other technical words or in brackets.
_CONTEXT_FORMATS = frozenset({"opus", "ogg", "wav"})
_CONTEXT_MODES = frozenset({"mono", "stereo"})
_MODES = frozenset({"vbr", "cbr", "abr", "kbps"})
_AUDIOBOOK = frozenset({"audiobook", "hörbuch", "hoerbuch"})
_ABRIDGED = frozenset({"abridged", "gekürzt", "gekuerzt"})
_TAGS = (
    _AUDIOBOOK
    | _ABRIDGED
    | {
        "unabridged",
        "ungekürzt",
        "ungekuerzt",
        "retail",
        "audible",
        "vip",
        "freeleech",
        "chapterized",
    }
)
#: What stands before a narrator's name, with the "and" of its language.
_CREDITS = {
    ("read", "by"): "and",
    ("narrated", "by"): "and",
    ("performed", "by"): "and",
    ("gelesen", "von"): "und",
    ("lu", "par"): "et",
    ("leído", "por"): "y",
    ("leido", "por"): "y",
}
# "Gelesen von der Autorin" and "lu par l'auteur" give no name. Inside a name
# such a word is part of it: "Jan van der Berg".
_ARTICLE_RE = re.compile(
    r"d(?:er|ie|en|em)|(?:ein|sein|ihr)e[mr]|l(?:[ea]s?|os)?|l['’].+|une?|una|el|s(?:on|a|es|us?)"
)
# Also title words ("The Narrator", "Der Narr", "The Reader"), so they credit
# someone only as a label: at the start of a bracket or behind a dash or comma,
# and punctuated.
_LABELS = frozenset({"narrator", "narr", "reader"})
_LABEL_START_RE = re.compile(r"[-–—,;|/(\[{]")
_LABEL_END_RE = re.compile(r"\.?:|\.[\s_]")
#: The same as a release name's words, the labels last.
CREDIT_PHRASES = tuple(
    dict.fromkeys(
        tuple(map(normalize_title, words))
        for words in (*_CREDITS, *((label,) for label in sorted(_LABELS)))
    )
)
_NOISE = frozenset({"by"})
# Explained anywhere but at the head of the title, where a library keeps them.
_COMMON = frozenset({"a", "an", "the", "and", "of"})
# Where a copy came from: explained only beside a technical word.
_SOURCES = frozenset({"web", "cd", "dvd"})
# Directly before a number these name one disc of several instead, unless it
# is a year or a bitrate.
_DISCS = frozenset({"cd", "dvd"})
_NUMBER_GAP_RE = re.compile(r"[\s._#-]*")
_REVISION_RE = re.compile(r"proper|(?:repack|rerip)\d*|v\d")
# Codes trackers use for books that the parser does not read: film and episode
# names share its table.
_LANGUAGE_CODES = {"DEU": Language.GERMAN, "ROM": Language.ROMANIAN}
_EBOOKS = frozenset({"epub", "azw", "azw3", "mobi", "pdf", "cbz", "kfx", "fb2", "djvu"})
# ``CBR`` is also a bitrate mode and ``Lit`` a word.
_CONTEXT_EBOOKS = frozenset({"cbr", "lit"})
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")
_TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
# Between two words that are "directly next to" each other: no bracket, no dash.
_ADJACENT_GAP_RE = re.compile(r"[\s._/|,+&]*")
_GROUP_RE = re.compile(r"-(?P<group>[^\W_]+)(?:\s*[\[({][^][(){}]*[])}])*\s*$")
_MAX_NARRATOR_WORDS = 4


def normalize_isbn(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[^0-9Xx]", "", value).upper()
    return cleaned if len(cleaned) in {10, 13} else None


def extract_identifiers(text: str) -> tuple[str | None, str | None]:
    """The ASIN and ISBN ``text`` states."""

    asin_match = ASIN_RE.search(text)
    asin = asin_match.group(1).upper() if asin_match is not None else None
    isbn: str | None = None
    isbn_match = ISBN_TAG_RE.search(text) or _ISBN13_RE.search(text)
    if isbn_match is not None:
        isbn = normalize_isbn(isbn_match.group(1))
    return asin, isbn


@dataclass(frozen=True, slots=True)
class NameWord:
    text: str  # normalize_title form of one word
    explained: bool  # format, bitrate, language, year, noise, group …
    raw: str = ""  # as written
    gap: str = ""  # what is written between the word before and this one


@dataclass(frozen=True, slots=True)
class StatedRuntime:
    """A running time a name gives, in minutes."""

    minutes: int
    rounding: int  # how far the real one may be from it: ``21h`` drops the minutes
    words: tuple[int, int]  # the first of the name's words that state it, and past the last


@dataclass(frozen=True, slots=True)
class AudiobookRelease:
    words: tuple[NameWord, ...]
    formats: tuple[str, ...]  # audio formats in small letters: "m4b", "mp3"
    bitrates: tuple[int, ...]  # in kbit/s
    revision: Revision
    languages: tuple[Language, ...]
    abridged: bool | None
    narrators: tuple[str, ...]  # only what "read by" and the like state
    year: int | None
    asin: str | None
    isbn: str | None
    group: str | None
    runtime: StatedRuntime | None = None


@dataclass(slots=True)
class _Token:
    raw: str
    start: int
    end: int
    bracket: int | None  # where the innermost bracket around it opens
    initials: bool = False
    technical: bool = False
    explained: bool = False
    disc_rom: bool = False  # the "ROM" of "CD-ROM"

    @property
    def folded(self) -> str:
        return self.raw.casefold()


def _tokenize(text: str) -> list[_Token]:
    brackets: list[int | None] = []
    stack: list[int] = []
    for index, character in enumerate(text):
        if character in ")]}" and stack:
            stack.pop()
        brackets.append(stack[-1] if stack else None)
        if character in "([{":
            stack.append(index)
    tokens: list[_Token] = []
    for match in _TOKEN_RE.finditer(text):
        token = _Token(match[0], match.start(), match.end(), brackets[match.start()])
        previous = tokens[-1] if tokens else None
        # ``J.R.R.`` and ``J R R`` are the one word ``JRR``.
        if (
            previous is not None
            and len(token.raw) == 1
            and token.raw.isalpha()
            and (previous.initials or (len(previous.raw) == 1 and previous.raw.isalpha()))
            and previous.bracket == token.bracket
            and not text[previous.end : token.start].strip(" ._")
        ):
            previous.raw += token.raw
            previous.end = token.end
            previous.initials = True
            continue
        token.disc_rom = (
            previous is not None
            and token.folded == "rom"
            and previous.folded in _DISCS
            and _NUMBER_GAP_RE.fullmatch(text, previous.end, token.start) is not None
        )
        tokens.append(token)
    return tokens


def name_words(text: str) -> tuple[str, ...]:
    """``text``'s words, split and folded as a release name's are."""

    return name_parts(text)[0]


def name_parts(text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A person's name as words, and which of them were written as initials."""

    tokens = _tokenize(unicodedata.normalize("NFC", text))
    words = tuple((normalize_title(token.raw), token.initials) for token in tokens)
    return (
        tuple(word for word, _ in words if word),
        tuple(word for word, initials in words if word and initials),
    )


def _name_words(text: str, tokens: list[_Token]) -> tuple[NameWord, ...]:
    return tuple(
        NameWord(
            word, token.explained, token.raw, text[tokens[i - 1].end if i else 0 : token.start]
        )
        for i, token in enumerate(tokens)
        if (word := normalize_title(token.raw))
    )


def written_words(text: str) -> tuple[NameWord, ...]:
    """:func:`name_words` with how each is written, none of them explained."""

    text = unicodedata.normalize("NFC", text)
    return _name_words(text, _tokenize(text))


def _beside(text: str, tokens: list[_Token], index: int) -> list[_Token]:
    """The words directly next to one: no bracket or dash between."""

    pairs = ((index - 1, index), (index, index + 1))
    return [
        tokens[left if right == index else right]
        for left, right in pairs
        if left >= 0
        and right < len(tokens)
        and tokens[left].bracket == tokens[right].bracket
        and _ADJACENT_GAP_RE.fullmatch(text, tokens[left].end, tokens[right].start)
    ]


def _completes_abridgement(text: str, tokens: list[_Token], index: int) -> bool:
    """Whether "complete" stands beside "(un)abridged", "and" between or not."""

    beside = _beside(text, tokens, index)
    beside += [
        further
        for other in beside
        if other.folded == "and"
        for further in _beside(text, tokens, tokens.index(other))
    ]
    return any(
        other.folded in _ABRIDGED or _UNABRIDGED_RE.match(text, other.start) for other in beside
    )


def _named_language(token: _Token) -> Language:
    if token.disc_rom:
        return Language.UNKNOWN
    return _LANGUAGE_CODES.get(token.raw) or parse_languages(token.raw)[0]


def _language(token: _Token) -> Language | None:
    """The language a word names; a code must be spelled in capitals."""

    found = _named_language(token)
    if found in (Language.UNKNOWN, Language.ORIGINAL):
        return None
    if len(token.raw) <= 3 and not (token.raw.isupper() or token.raw == "eng"):
        return None
    # Outside brackets two letters are a word: ``IT``.
    if len(token.raw) <= 2 and token.bracket is None:
        return None
    return found


def _is_contextual(token: _Token) -> bool:
    folded = token.folded
    return (
        folded in _CONTEXT_FORMATS
        or folded in _CONTEXT_MODES
        or folded in _EBOOKS
        or folded in _CONTEXT_EBOOKS
        or _REVISION_RE.fullmatch(folded) is not None
        or token.raw == "REAL"
    )


def _numbers_a_disc(text: str, tokens: list[_Token], index: int) -> bool:
    token, after = tokens[index], tokens[index + 1 : index + 2]
    return token.folded in _DISCS and any(
        other.raw.isdigit()
        # A bitrate's number is a technical word.
        and not other.technical
        and _YEAR_RE.fullmatch(other.raw) is None
        and _NUMBER_GAP_RE.fullmatch(text, token.end, other.start)
        for other in after
    )


def _read_context(text: str, tokens: list[_Token]) -> None:
    """Explain the words that mean something only beside technical ones."""

    pending = [
        index
        for index, token in enumerate(tokens)
        if not token.explained
        and (_is_contextual(token) or token.folded in _SOURCES or _language(token) is not None)
        and not _numbers_a_disc(text, tokens, index)
    ]
    changed = True
    while changed:
        changed = False
        for index in pending:
            token = tokens[index]
            if token.explained:
                continue
            language = _language(token) is not None
            bracketed = token.bracket is not None and token.folded not in _SOURCES
            if bracketed or any(
                other.technical
                or (language and (_language(other) or _YEAR_RE.fullmatch(other.raw)))
                for other in _beside(text, tokens, index)
            ):
                token.explained = True
                token.technical = not language
                changed = True
    for index, token in enumerate(tokens):
        if index == 0 or token.explained or _YEAR_RE.fullmatch(token.raw) is None:
            continue
        if token.bracket is not None or any(
            other.technical or (other.explained and _language(other))
            for other in _beside(text, tokens, index)
        ):
            token.explained = True


def _read_group(text: str, tokens: list[_Token], narrated: set[int]) -> str | None:
    match = _GROUP_RE.search(text)
    if match is None:
        return None
    name = match["group"]
    index = next((i for i, token in enumerate(tokens) if token.start == match.start("group")), None)
    if not index or name.isdigit() or tokens[index].explained:
        return None
    before = tokens[index - 1]
    # Directly after: nothing between but the hyphen and closing brackets.
    if text[before.end : match.start()].strip("])}"):
        return None
    if not (before.technical or index - 1 in narrated):
        return None
    tokens[index].explained = True
    return name


def _narrator(text: str, words: list[_Token]) -> str:
    name = ""
    for position, token in enumerate(words):
        raw = ".".join(token.raw) + "." if token.initials else token.raw
        if position:
            gap = text[words[position - 1].end : token.start]
            name += "-" if gap == "-" else " "
        name += raw
    return name


# A second credit ends the first one's name.
_CREDIT_WORDS = _LABELS | {"complete", "read", "narrated", "performed", "gelesen"}


def _credit(text: str, tokens: list[_Token], index: int) -> tuple[int, str] | None:
    """The last word of the narrator credit that starts here, and its "and"."""

    token, after = tokens[index], tokens[index + 1 : index + 2]
    if after and (joiner := _CREDITS.get((token.folded, after[0].folded))):
        return index + 1, joiner
    if (
        index
        and token.folded in _LABELS
        and _LABEL_START_RE.search(text, tokens[index - 1].end, token.start)
        and _LABEL_END_RE.match(text, token.end)
    ):
        return index, "and"
    return None


def _ends_narrator(text: str, tokens: list[_Token], index: int) -> bool:
    """Whether a word cannot be part of a narrator's name."""

    token = tokens[index]
    if token.initials:
        return False
    if (
        token.technical
        or _is_contextual(token)
        or token.folded in _COMMON | _NOISE | _SOURCES | _CREDIT_WORDS
        or any(character.isdigit() for character in token.raw)
    ):
        return True
    if len(token.raw) <= 3:
        return token.raw.isupper() and _named_language(token) is not Language.UNKNOWN
    # ``Dawn French`` is a name, ``GERMAN.MP3`` is not.
    return _language(token) is not None and any(
        other.technical for other in _beside(text, tokens, index)
    )


def _read_narrators(text: str, tokens: list[_Token]) -> tuple[tuple[str, ...], set[int]]:
    """The narrators the name credits, and which words are their names."""

    narrators: list[str] = []
    narrated: set[int] = set()
    tail = _GROUP_RE.search(text)
    for index in range(len(tokens)):
        credit = _credit(text, tokens, index)
        if credit is None:
            continue
        last, joiner = credit
        for token in tokens[index : last + 1]:
            token.explained = True
        by = tokens[last]
        names: list[list[int]] = [[]]
        joiners: list[tuple[_Token, list[int]]] = []
        previous = by
        position = last + 1
        while position < len(tokens):
            token = tokens[position]
            gap = text[previous.end : token.start]
            # A full stop behind initials belongs to them.
            allowed = r"\.?:?[\s._]*" if previous is by else r"[\s._]*|-|\s*&\s*"
            if re.fullmatch(allowed, gap) is None or token.bracket != by.bracket:
                break
            if token.folded in {"and", joiner}:
                names.append([])
                joiners.append((token, names[-1]))
                previous = token
                position += 1
                continue
            if "&" in gap:
                names.append([])
            if _ends_narrator(text, tokens, position):
                break
            name = names[-1]
            if not name and joiner != "and" and _ARTICLE_RE.fullmatch(token.folded):
                break
            if name and tail is not None and tail.start("group") == token.start:
                # ``Scott.Brick-Tribe`` ends in a group. Spaced, ``Robinette-Kowal``
                # may be the name itself: which it is cannot be told.
                start = tokens[name[0]].start if len(name) > 1 else by.end
                spaced = any(c.isspace() for c in text[start : previous.end])
                if spaced and token.raw.istitle():
                    name.clear()
                break
            name.append(position)
            previous = token
            position += 1
        # A run longer than a name is a name and something else: explain neither.
        if any(len(name) > _MAX_NARRATOR_WORDS for name in names):
            continue
        for name in names:
            if name:
                narrators.append(_narrator(text, [tokens[i] for i in name]))
                narrated.update(name)
        for token, name in joiners:
            token.explained = token.explained or bool(name)
    for index in narrated:
        tokens[index].explained = True
    return tuple(narrators), narrated


def _read_runtime(text: str, tokens: list[_Token]) -> StatedRuntime | None:
    """The running time the name states; None when it states two."""

    found: list[StatedRuntime] = []
    # Words that normalize to nothing are not among the name's.
    places = [i for i, token in enumerate(tokens) if normalize_title(token.raw)]
    for match in _RUNTIME_RE.finditer(text):
        within = [
            i for i, t in enumerate(tokens) if match.start() <= t.start and t.end <= match.end()
        ]
        if not within:
            continue
        if match["clock"]:
            hours, minutes = map(int, match["clock"].split(":"))
        else:
            hours, minutes = int(match["hours"] or 0), int(match["minutes"] or match["alone"] or 0)
        whole = match["clock"] is not None or match["minutes"] is not None
        if not whole:
            # ``24 Hours`` and ``(5 Minute Stories)`` are titles, ``[48h Freeleech]``
            # an offer: nothing unknown may share the bracket.
            bracket = tokens[within[0]].bracket
            if bracket is None or any(
                not t.explained or t.folded in _COMMON | _NOISE | {"freeleech"}
                for i, t in enumerate(tokens)
                if t.bracket == bracket and i not in within
            ):
                continue
        if total := hours * 60 + minutes:
            found.append(
                StatedRuntime(
                    total,
                    60 if match["hours"] and not whole else 1,
                    (
                        sum(i < within[0] for i in places),
                        sum(i <= within[-1] for i in places),
                    ),
                )
            )
    return found[0] if len({one.minutes for one in found}) == 1 else None


def parse(name: str) -> AudiobookRelease | None:
    """What ``name`` states, or ``None`` for a film's, an episode's or an e-book's."""

    text = unicodedata.normalize("NFC", name)
    if _VIDEO_RE.search(text) or PurePosixPath(text).suffix.lower() in _VIDEO_SUFFIXES:
        return None
    tokens = _tokenize(text)
    bitrates = [int(match["rate"] or match["short"]) for match in _BITRATE_RE.finditer(text)]
    spans = [
        match.span()
        for pattern in (_BITRATE_RE, *_TECHNICAL_SPANS, _UNABRIDGED_RE)
        for match in pattern.finditer(text)
    ]
    spans += [
        match.span()
        for match in _BRACKETED_DURATION_RE.finditer(text)
        if any(t.start == match.start() and t.bracket is not None for t in tokens)
    ]
    identifiers = [
        match.span()
        for pattern in (ASIN_RE, ISBN_TAG_RE, _ISBN13_RE)
        for match in pattern.finditer(text)
    ]
    for token in tokens:
        folded = token.folded
        token.technical = (
            folded in _FORMATS
            or folded in _MODES
            or folded in _TAGS
            or any(start <= token.start and token.end <= end for start, end in spans)
        )
        token.explained = (
            token.technical
            or folded in _NOISE
            or any(start <= token.start and token.end <= end for start, end in identifiers)
        )
    for index, token in enumerate(tokens):
        if token.folded == "complete" and _completes_abridgement(text, tokens, index):
            token.explained = True
    head = next((token for token in tokens if not token.explained), None)
    for token in tokens:
        if token.folded in _COMMON and token is not head:
            token.explained = True
    narrators, narrated = _read_narrators(text, tokens)
    _read_context(text, tokens)
    group = _read_group(text, tokens, narrated)

    stated = [t for i, t in enumerate(tokens) if t.explained and i not in narrated]
    formats = dict.fromkeys(t.folded for t in stated if t.folded in _FORMATS | _CONTEXT_FORMATS)
    unabridged = _UNABRIDGED_RE.search(text) is not None
    # ``un abridged`` spells the opposite in two words.
    abridged = any(t.folded in _ABRIDGED for t in stated) and not re.search(
        r"un[ ._-](?:abridged|gek(?:ü|ue)rzt)", text, re.IGNORECASE
    )
    ebook = any(
        t.folded in _EBOOKS
        or (t.folded in _CONTEXT_EBOOKS and (t.bracket is not None or t is tokens[-1]))
        for t in tokens
    )
    audio = (
        (formats or bitrates or narrators or unabridged or abridged)
        or any(t.folded in _AUDIOBOOK for t in stated)
        or re.search(r"audio[ ._-]book", text, re.IGNORECASE)
    )
    if ebook and not audio:
        return None

    languages = dict.fromkeys(language for t in stated if (language := _language(t)) is not None)
    revisions = " ".join(
        t.raw for t in stated if _REVISION_RE.fullmatch(t.folded) or t.raw == "REAL"
    )
    year = next((int(t.raw) for t in stated if _YEAR_RE.fullmatch(t.raw) and not t.technical), None)
    asin, isbn = extract_identifiers(text)
    words = _name_words(text, tokens)
    return AudiobookRelease(
        words=words,
        formats=tuple(formats),
        bitrates=tuple(dict.fromkeys(bitrates)),
        revision=parse_quality(revisions).revision if revisions else Revision(),
        languages=tuple(languages),
        # Both said is no answer.
        abridged=None if abridged == unabridged else abridged,
        narrators=narrators,
        year=year,
        asin=asin,
        isbn=isbn,
        group=group,
        runtime=_read_runtime(text, tokens),
    )


_DESCRIPTION_BREAK = re.compile(r"</?(?:p|div|li|br|tr)\b[^<>]*>", re.IGNORECASE)
_DESCRIPTION_TAG = re.compile(r"<[^<>]*>")
_DESCRIPTION_BBCODE = re.compile(
    r"\[/?(?:b|i|u|s|url|color|size|quote|code|center|left|right|font|img|list|\*)(?:=[^\]\n]*)?\]",
    re.IGNORECASE,
)
_DESCRIPTION_NARRATOR = re.compile(
    r"(?:^|[.!?]\s+|\n\s*)"
    r"(?:(?i:read by|narrated by|performed by)\s*:?|(?i:narrators?|narr\.|reader)\s*:)"
    r"[^\S\n]*(?P<name>[^\n,;]{3,80}?)"
    r"(?=\s+(?:and|&)\s+|[,;\n]|(?<![A-Z])\.(?:\s|$)|$)"
)
_DESCRIPTION_RUNTIME_LABEL = re.compile(
    r"(?:^|[.!?]\s+|\n\s*)(?i:runtime|running\s+time|length|duration)\s*:?[^\S\n]*(?P<rest>[^\n]{2,120})"
)
_DESCRIPTION_DURATION = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?P<clock>\d{1,3}:[0-5]\d)(?::(?P<secs>[0-5]\d))?"
    r"|(?P<hours>\d{1,3})\s*(?i:h|hrs?|hours?)"
    r"(?:[^\S\n]*(?:(?:and|&|,)\s*)?(?P<minutes>[0-5]?\d)\s*(?i:m|mins?|minutes?))?"
    r"|(?P<alone>\d{2,4})\s*(?i:m|mins?|minutes?)"
    r")(?![A-Za-z0-9])"
)
_ABRIDGED_FIELD = re.compile(
    r"^\s*(?i:quality|edition|version|format|abridg(?:e)?ment|type)\s*:",
)
_ABRIDGED_LABEL = re.compile(
    r"^\s*(?P<label>unabridged|abridged)\s*:\s*(?P<answer>.+?)\s*$",
    re.IGNORECASE,
)
_STANDALONE_ABRIDGED = re.compile(
    r"^[\s(\[{]*(?P<word>un[ ._-]?abridged|abridged)[\s)\]}.,!]*$",
    re.IGNORECASE,
)
_NOT_ABRIDGED_RE = re.compile(r"\bnot\s+abridged\b", re.IGNORECASE)
_ABRIDGED_WORD = re.compile(r"\babridged\b", re.IGNORECASE)
_DESCRIPTION_ASIN_LINE = re.compile(
    r"(?i:asin\s*[:#-]\s*)(?P<rest>[^\n]{10,80})",
)
_DESCRIPTION_AUDIBLE_URL = re.compile(
    r"audible\.[a-z.]+/(?:pd|ac)/(?:[^/\s\"'\]<>]+/)?(?P<asin>B0[A-Z0-9]{8})(?![A-Za-z0-9])",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class AudiobookDescription:
    """Explicitly labeled facts read from an audiobook indexer description."""

    lead_narrator: str = ""
    runtime_minutes: int | None = None
    abridged: bool | None = None
    asin: str = ""


_MAX_DESCRIPTION_CHARS = 8192
_MAX_NFO_CHARS = 65536
_NFO_BORDER_CHARS = frozenset("|*+=~#" + "".join(chr(code) for code in range(0x2500, 0x25A0)))
_NFO_LEADER_RE = re.compile(
    r"(\w(?:\(s\)|\(in\))?)(?:\.[^\S\n]++|[^\S\n]*+)\.{2,}+(?:[^\S\n]*+:)?[^\S\n]*+(?=[^\s.])"
)
_NFO_HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*+(?:\s[^<>]*+)?/?>")
_NAME_PARTICLES = frozenset({"van", "von", "de", "der", "den", "la", "le", "da", "del", "di", "du"})
_PLACEHOLDER_NARRATORS = frozenset(
    {
        "not stated",
        "not listed",
        "not available",
        "not specified",
        "not applicable",
        "not provided",
        "not known",
        "see below",
        "see above",
        "see nfo",
        "see description",
        "see details",
        "see info",
        "see inside",
        "see notes",
        "see text",
        "to be announced",
        "to be confirmed",
        "to be determined",
        "the author",
        "the authors",
        "the narrator",
        "the cast",
        "the publisher",
        "same as author",
        "unknown narrator",
        "unknown reader",
        "unknown artist",
        "various narrators",
        "various readers",
        "various artists",
        "no narrator",
        "no info",
        "no data",
        "no credit",
        "none listed",
        "none stated",
    }
)
_NFO_NARRATOR = re.compile(
    r"(?:^|[.!?]\s++|\n\s*+)"
    r"(?:(?i:read\s++by|narrated\s++by|performed\s++by|voiced\s++by|gelesen\s++von|lu\s++par|le[íi]do\s++por)[^\S\n]*+[:=]?"
    r"|(?i:narrator(?:\(s\)|s)?|narr\.?|reader(?:\(s\)|s)?|sprecher(?:\(in\)|in)?|narrateur|narrador)[^\S\n]*+[:=])"
    r"[^\S\n]*+(?P<name>[^\n,;(\[{|/\u2500-\u259f]{3,80}?)"
    r"(?=\s++(?:and|&|und|et|y|\+)\s++|[,;(\[{|/\n\u2500-\u259f]|\.{2,}|(?<![A-Z])\.(?:\s|$)|$)"
)
_NFO_RUNTIME_LABEL = re.compile(
    r"(?:^|[.!?]\s++|\n\s*+)"
    r"(?i:runtime|running\s++time|length|duration|playing\s++time|play\s++time"
    r"|total\s++(?:time|length|runtime|duration)|audio\s++length|laufzeit|spieldauer"
    r"|dur[ée]e|duraci[óo]n)"
    r"[^\S\n]*+[:=]?[^\S\n]*+(?:~|(?i:approx\.?|ca\.?)[^\S\n]++)?(?P<rest>[^\n]{2,120})"
)
_NFO_DURATION = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?P<clock>\d{1,3}:[0-5]\d)(?::(?P<secs>[0-5]\d))?"
    r"|(?P<hours>\d{1,3})\s*(?i:h|hrs?|hours?|std\.?|stunden?)"
    r"(?:[^\S\n]*(?:(?:and|&|,)\s*)?(?P<minutes>[0-5]?\d)\s*(?i:m|mins?|minutes?|min\.?|minuten?))?"
    r"|(?P<alone>\d{2,4})\s*(?i:m|mins?|minutes?|min\.?|minuten?)"
    r")(?![A-Za-z0-9])"
)
_NFO_ABRIDGED_FIELD = re.compile(
    r"^\s*(?i:quality|edition|version|format|abridg(?:e)?ment|type|audio|codec|bitrate)\s*[:=]",
)
_NFO_ABRIDGED_LABEL = re.compile(
    r"^\s*(?P<label>unabridged|abridged)\s*[:=]\s*(?P<answer>.+?)\s*$",
    re.IGNORECASE,
)


def _plain_description(description: str) -> str:
    text = _DESCRIPTION_BREAK.sub("\n", description[:_MAX_DESCRIPTION_CHARS])
    text = _DESCRIPTION_TAG.sub("", text)
    text = _DESCRIPTION_BBCODE.sub("", text)
    return unescape(text).replace("\xa0", " ").strip()


def _strip_nfo_borders(line: str) -> str:
    start = 0
    end = len(line)
    while start < end and (line[start].isspace() or line[start] in _NFO_BORDER_CHARS):
        start += 1
    while end > start and (line[end - 1].isspace() or line[end - 1] in _NFO_BORDER_CHARS):
        end -= 1
    return line[start:end]


def _plain_nfo(text: str) -> str:
    cleaned = text[:_MAX_NFO_CHARS].replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _DESCRIPTION_BREAK.sub("\n", cleaned)
    cleaned = _NFO_HTML_TAG.sub("", cleaned)
    cleaned = _DESCRIPTION_BBCODE.sub("", cleaned)
    cleaned = unescape(cleaned).replace("\xa0", " ")
    lines: list[str] = []
    for raw_line in cleaned.split("\n"):
        line = _strip_nfo_borders(raw_line)
        if line:
            line = _NFO_LEADER_RE.sub(r"\1: ", line, count=1)
        lines.append(line)
    return "\n".join(lines).strip()


def _valid_narrator_name(name: str) -> bool:
    if name.casefold() in _PLACEHOLDER_NARRATORS:
        return False
    words = name.split()
    if not 2 <= len(words) <= 6:
        return False
    if words[0].casefold() in {"not", "unknown", "none", "various", "uncredited", "multiple"}:
        return False
    for index, word in enumerate(words):
        letters = word.replace("-", "").replace("'", "").replace("’", "").replace(".", "")
        if not letters.isalpha():
            return False
        if index in (0, len(words) - 1):
            if not word[0].isupper():
                return False
        elif not word[0].isupper() and word.casefold() not in _NAME_PARTICLES:
            return False
    return True


def _description_narrator(plain: str) -> str:
    found: set[str] = set()
    for credit in _DESCRIPTION_NARRATOR.finditer(plain):
        name = credit["name"].strip()
        words = name.split()
        if 2 <= len(words) <= 6 and all(
            word[0].isupper()
            and word.replace("-", "").replace("'", "").replace("’", "").replace(".", "").isalpha()
            for word in words
        ):
            found.add(name)
    return next(iter(found)) if len(found) == 1 else ""


def _nfo_narrator(plain: str) -> str:
    found: dict[tuple[str, ...], str] = {}
    for credit in _NFO_NARRATOR.finditer(plain):
        name = credit["name"].strip()
        if not _valid_narrator_name(name):
            continue
        key = name_words(name)
        if not key:
            continue
        existing = found.get(key)
        if existing is None or (existing.isupper() and not name.isupper()):
            found[key] = name
    return next(iter(found.values())) if len(found) == 1 else ""


def _extract_runtime(
    plain: str, label_re: re.Pattern[str], duration_re: re.Pattern[str]
) -> int | None:
    found: set[int | None] = set()
    for label in label_re.finditer(plain):
        rest = label["rest"]
        matches = list(duration_re.finditer(rest))
        if not matches or matches[0].start() > 0:
            continue
        for match in matches:
            if match["clock"]:
                hours, minutes = map(int, match["clock"].split(":"))
                secs = int(match["secs"]) if match["secs"] else 0
                total: int | None = hours * 60 + minutes + (1 if secs >= 30 else 0)
            elif match["hours"]:
                hours = int(match["hours"])
                minutes = int(match["minutes"]) if match["minutes"] else 0
                # Hours-only under 10 h can round by more than 10 %; record as
                # imprecise so it still conflicts with another duration.
                total = None if match["minutes"] is None and hours < 10 else hours * 60 + minutes
            else:
                total = int(match["alone"])
            if total is None or total > 0:
                found.add(total)
    if len(found) != 1:
        return None
    return next(iter(found))


def _description_runtime(plain: str) -> int | None:
    return _extract_runtime(plain, _DESCRIPTION_RUNTIME_LABEL, _DESCRIPTION_DURATION)


def _extract_abridged(
    plain: str, field_re: re.Pattern[str], label_re: re.Pattern[str]
) -> bool | None:
    states: set[bool] = set()
    for line in plain.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if labeled := label_re.match(stripped):
            answer = labeled["answer"].strip().rstrip(".").casefold()
            is_unabridged = labeled["label"].casefold() == "unabridged"
            if answer in {"yes", "true"}:
                states.add(not is_unabridged)
            elif answer in {"no", "false"}:
                states.add(is_unabridged)
            continue
        if standalone := _STANDALONE_ABRIDGED.match(stripped):
            states.add(not _UNABRIDGED_RE.fullmatch(standalone["word"]))
            continue
        if not field_re.match(stripped) or "?" in stripped:
            continue
        if _UNABRIDGED_RE.search(stripped) or _NOT_ABRIDGED_RE.search(stripped):
            states.add(False)
        cleaned = _NOT_ABRIDGED_RE.sub(" ", _UNABRIDGED_RE.sub(" ", stripped))
        if _ABRIDGED_WORD.search(cleaned):
            states.add(True)
    return next(iter(states)) if len(states) == 1 else None


def _description_abridged(plain: str) -> bool | None:
    return _extract_abridged(plain, _ABRIDGED_FIELD, _ABRIDGED_LABEL)


def _description_asin(raw: str, plain: str, *, limit: int = _MAX_DESCRIPTION_CHARS) -> str:
    # Check raw unescaped text too so <a href="...audible.../B0..."> and [url=...] are preserved.
    found = {
        match["asin"].upper() for match in _DESCRIPTION_AUDIBLE_URL.finditer(unescape(raw[:limit]))
    }
    for line in _DESCRIPTION_ASIN_LINE.finditer(plain):
        found.update(match.group(1).upper() for match in ASIN_RE.finditer(line["rest"]))
    return next(iter(found)) if len(found) == 1 else ""


def parse_description(description: str) -> AudiobookDescription:
    """Read explicitly labeled narrator, runtime, abridgement and ASIN from a description.

    Strips HTML and formatting BBCode without treating synopsis prose as evidence.
    """

    plain = _plain_description(description)
    if not plain and not description.strip():
        return AudiobookDescription()
    return AudiobookDescription(
        lead_narrator=_description_narrator(plain),
        runtime_minutes=_description_runtime(plain),
        abridged=_description_abridged(plain),
        asin=_description_asin(description, plain),
    )


def parse_nfo(text: str) -> AudiobookDescription:
    """Read explicitly labeled narrator, runtime, abridgement and ASIN from a release NFO.

    Strips ASCII/box-drawing borders, leader dots, HTML and BBCode without treating
    synopsis prose as evidence.
    """

    plain = _plain_nfo(text)
    if not plain and not text.strip():
        return AudiobookDescription()
    return AudiobookDescription(
        lead_narrator=_nfo_narrator(plain),
        runtime_minutes=_extract_runtime(plain, _NFO_RUNTIME_LABEL, _NFO_DURATION),
        abridged=_extract_abridged(plain, _NFO_ABRIDGED_FIELD, _NFO_ABRIDGED_LABEL),
        asin=_description_asin(text, plain, limit=_MAX_NFO_CHARS),
    )
