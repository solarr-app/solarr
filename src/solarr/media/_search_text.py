"""The text an indexer is searched with for a library title (ADR-0099).

One set of rules for every media kind. A module decides what else a search
names: the year, the season and episode, or the author.
"""

from __future__ import annotations

import re
import unicodedata

_BEGINNING_THE_RE = re.compile(r"^the\s", re.IGNORECASE)
#: Removed without a gap: ``Ocean's`` is ``Oceans`` and ``S.W.A.T.`` is ``SWAT``.
_CLOSED_UP_RE = re.compile(r"['.\u0060\u00B4\u2018\u2019]")
#: A leading ``-`` or ``+`` on a word (such as ``-Starting`` in ``Re:ZERO
#: -Starting Life in Another World-``) acts as an exclude/require operator on
#: search engines, so the cleaned form can find releases the written text misses.
_SEARCH_OPERATOR_RE = re.compile(r"(?:^|\s)[-+]\w")
#: Scripts whose marks are optional in a release name, as the parser's title
#: key has them. On other scripts, such as Japanese or Hindi, a mark is part
#: of the word.
_FOLDED_MARK_SCRIPTS = ("LATIN", "GREEK", "CYRILLIC", "ARABIC", "HEBREW")


def clean_search_title(title: str) -> str:
    """``title`` as upstream's ``SearchCriteriaBase.GetCleanSceneTitle`` spells it.

    It departs from upstream where that damages a word: marks that are not
    optional are kept, and Korean stays composed. A title with nothing left
    is returned as written.
    """

    spelled = _BEGINNING_THE_RE.sub("", title.strip()).replace("&", " and ")
    return _words(_CLOSED_UP_RE.sub("", spelled), fold=True) or title.strip()


def respelled(title: str) -> str:
    """The cleaned title when it searches differently from ``title``, else nothing.

    Release names spell such a title either way (``Ocean's`` or ``Oceans``),
    and an indexer that wants every word finds only the spelling it is asked
    for. A leading ``-`` or ``+`` on a word is read as a search operator by
    many indexers, so that also warrants the cleaned spelling. A missing
    ``The`` or other punctuation between the same words is not worth a second
    request.
    """

    cleaned = clean_search_title(title)
    if _SEARCH_OPERATOR_RE.search(title) and cleaned.casefold() != title.strip().casefold():
        return cleaned
    written = _words(_BEGINNING_THE_RE.sub("", title.strip()), fold=False)
    return "" if cleaned.casefold() == (written or title.strip()).casefold() else cleaned


def _words(text: str, *, fold: bool) -> str:
    """The words of ``text`` separated by single spaces, optionally without accents."""

    characters: list[str] = []
    # Whether the last base character is a word's, and drops its marks.
    in_word = drops_marks = False
    for character in unicodedata.normalize("NFD", text):
        if unicodedata.category(character).startswith("M"):
            if in_word and not drops_marks:
                characters.append(character)
            continue
        in_word = character.isalnum() or character == "_"
        drops_marks = fold and unicodedata.name(character, "").startswith(_FOLDED_MARK_SCRIPTS)
        characters.append(character if in_word else " ")
    return " ".join(unicodedata.normalize("NFC", "".join(characters)).split())
