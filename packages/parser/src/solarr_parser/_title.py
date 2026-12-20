"""Shared title matching keys used by parsing and public normalization."""

from __future__ import annotations

import re
import unicodedata

_SEPARATOR_RE = re.compile(r"[\s._-]+")


# Scripts whose combining marks are optional decoration in release names
# (accents, tonos, ё/й, harakat, niqqud). Marks on other scripts — Japanese
# dakuten, Thai tone marks — change the word and are kept.
_FOLDED_MARK_SCRIPTS = ("LATIN", "GREEK", "CYRILLIC", "ARABIC", "HEBREW")
_ASCII_NON_KEY_RE = re.compile(r"[^a-z0-9]+")


def strip_accents(value: str) -> str:
    """Fold optional marks while preserving marks significant in other scripts."""
    if value.isascii():
        return value
    characters: list[str] = []
    folded_base = False
    for character in unicodedata.normalize("NFD", value):
        if unicodedata.category(character).startswith("M"):
            if not folded_base:
                characters.append(character)
        else:
            name = unicodedata.name(character, "")
            folded_base = name.startswith(_FOLDED_MARK_SCRIPTS)
            characters.append(character)
    return unicodedata.normalize("NFC", "".join(characters))


def title_key_characters(value: str) -> str:
    """Keep letters, digits and their attached script-significant marks."""
    if value.isascii():
        return _ASCII_NON_KEY_RE.sub("", value.lower())
    characters: list[str] = []
    attached = False
    for character in value.casefold():
        if character.isalnum():
            characters.append(character)
            attached = True
        elif attached and unicodedata.category(character).startswith("M"):
            characters.append(character)
        else:
            attached = False
    return "".join(characters)


_NORMALIZE_COMMON_WORD_RE = re.compile(
    r"(?<!^)(?:\b|_)(?:a|an|the|and|or|of)(?:\b|_)(?!$)", re.IGNORECASE
)
_PERCENT_AFTER_DIGIT_RE = re.compile(r"(?<=\d)%")
# Letters that Unicode doesn't decompose into base+combining-mark (NFD can't
# fold these the way it folds à/é/etc.), so they need an explicit transliteration.
_NORMALIZE_LETTER_TRANSLITERATIONS = str.maketrans({"ð": "d", "Ð": "D"})


def normalize_title(title: str) -> str:
    """The matching key for a title, and the only one.

    Accents are folded and letters, digits and their script-significant marks
    kept. A common word is dropped only *inside* the title: ``The Daily
    Series`` keeps its leading ``The`` and ``Series of the`` its trailing one,
    while ``Series of the Day`` becomes ``seriesday``. ``%`` after a digit is
    spelled ``percent`` and ``ð`` is transliterated. Upstream has one such
    function per project (``CleanSeriesTitle``, ``CleanMovieTitle``) and uses
    it for a parsed release and a library title alike.
    """
    folded = strip_accents(title.translate(_NORMALIZE_LETTER_TRANSLITERATIONS))
    folded = _PERCENT_AFTER_DIGIT_RE.sub("percent", folded)
    folded = _NORMALIZE_COMMON_WORD_RE.sub("", folded)
    return title_key_characters(folded)


def normalized_title(title: str, year_behind_title: int | None = None) -> str:
    """Matching key for a parsed release.

    A year stated directly behind the title is part of the key (``Series
    (2011)`` → ``series2011``), which disambiguates a title from a remake. A
    year anywhere else in the release name is metadata and stays out. The
    recognizer says which it is; a title that already ends in its year needs
    no ``year_behind_title``.
    """
    if year_behind_title is None:
        return normalize_title(title)
    head = _SEPARATOR_RE.sub(" ", title).strip()
    return normalize_title(f"{head} {year_behind_title}" if head else title)


_EPISODE_TITLE_FROM_RELEASE_RE = re.compile(
    r"^.+?[.\s]s\d{1,4}(?:e\d{1,4})?(?:[.\s]special)?[.\s]"
    r"(?P<title>.+?)[.\s](?:\d{3,4}p|hdtv|web-?dl|web-?rip|bluray|dvdrip|x264|x265|h264|h265)\b",
    re.IGNORECASE,
)
_TRAILING_DUPLICATE_MARKER_RE = re.compile(r"\s*\(\d+\)\s*$")
_NON_ALPHANUMERIC_RE = re.compile(r"[^A-Za-z0-9]+")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_episode_title(title: str) -> str:
    """Lowercased episode title with punctuation folded to single spaces; a
    full release name has its episode-title span extracted first."""
    match = _EPISODE_TITLE_FROM_RELEASE_RE.match(title)
    text = match.group("title") if match else title
    text = _TRAILING_DUPLICATE_MARKER_RE.sub("", text)
    text = _NON_ALPHANUMERIC_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip().casefold()
