"""Whether an audiobook is a dramatized or full-cast production, from words.

One vocabulary reads a release name and what the library holds of a recording,
so both sides mean the same by a word. It follows Chaptarr's
``AudioProductionConstants.cs`` (GPLv3), without its weaker cues: a word not
listed here stays unexplained and a person decides.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import Enum

from solarr_parser.audiobook import name_words

type Words = tuple[str, ...]
type Span = tuple[int, int]


class Production(Enum):
    """What a production is called; the value completes "it is …"."""

    GRAPHIC_AUDIO = "a GraphicAudio production"
    RADIO = "a radio drama"
    DRAMATIZED = "dramatized"
    FULL_CAST = "a full-cast production"


_DRAMATIZATIONS = ("dramatization", "dramatizations", "dramatisation", "dramatisations")
_PHRASES: dict[Words, Production] = {
    ("graphicaudio",): Production.GRAPHIC_AUDIO,
    ("graphic", "audio"): Production.GRAPHIC_AUDIO,
    ("full", "cast"): Production.FULL_CAST,
    ("fullcast",): Production.FULL_CAST,
    ("dramatized",): Production.DRAMATIZED,
    ("dramatised",): Production.DRAMATIZED,
    ("audio", "drama"): Production.DRAMATIZED,
    ("radio", "drama"): Production.RADIO,
    **{(word,): Production.DRAMATIZED for word in _DRAMATIZATIONS},
    **{("radio", word): Production.RADIO for word in _DRAMATIZATIONS},
}
#: Part of the phrase when directly behind it: "Dramatized Adaptation".
_NOUNS = frozenset({"adaptation", "edition", "production", "recording"})
#: What else a recording of the first is, so a name may call it that.
_IMPLIED = {
    Production.GRAPHIC_AUDIO: {Production.DRAMATIZED, Production.FULL_CAST},
    Production.RADIO: {Production.DRAMATIZED},
}
_BRACKET_RE = re.compile(r"\s*[(\[][^()\[\]]*[)\]]")
#: Words of a credit that names no one person: a group, a company, two people.
_GROUPS = frozenset(
    {
        "and",
        "anonymous",
        "bbc",
        "cast",
        "company",
        "con",
        "diverse",
        "e",
        "ensemble",
        "et",
        "mit",
        "multiple",
        "narrators",
        "others",
        "players",
        "productions",
        "radio",
        "studios",
        "theater",
        "theatre",
        "uncredited",
        "und",
        "unknown",
        "vari",
        "varios",
        "various",
        "with",
        "works",
        "y",
    }
)


def stated_productions(words: Words) -> tuple[frozenset[Production], tuple[Span, ...]]:
    """The productions ``words`` state, and where each phrase stands."""

    found: set[Production] = set()
    phrases: list[Span] = []
    index = 0
    while index < len(words):
        # The longest phrase first: "radio dramatisation" is not just the latter.
        phrase = next(
            (one for size in (2, 1) if (one := words[index : index + size]) in _PHRASES), None
        )
        if phrase is None:
            index += 1
            continue
        end = index + len(phrase)
        while end < len(words) and words[end] in _NOUNS:
            end += 1
        found.add(_PHRASES[phrase])
        phrases.append((index, end))
        index = end
    return frozenset(found), tuple(phrases)


def only_states_a_production(text: str) -> bool:
    """Whether ``text`` says nothing else, as the narrator "Full Cast" does."""

    words = name_words(text)
    return bool(words) and sum(b - a for a, b in stated_productions(words)[1]) == len(words)


def without_productions(title: str) -> str:
    """``title`` without a bracket that only states a production.

    How that is worded must not decide between two recordings of one book.
    """

    return _BRACKET_RE.sub(
        lambda bracket: "" if only_states_a_production(bracket[0]) else bracket[0], title
    )


def recorded_productions(
    titles: Iterable[str], publisher: str, narrators: tuple[str, ...]
) -> frozenset[Production] | None:
    """What a library recording is: empty for a plain reading, ``None`` if unknown.

    One person credited alone reads the book. Several may read it in turns or
    act it, and no credit says nothing.
    """

    found: set[Production] = set()
    for text in (*titles, publisher, *narrators):
        found |= stated_productions(name_words(text))[0]
    if found:
        return frozenset(found.union(*(_IMPLIED.get(one, set()) for one in found)))
    if len(narrators) != 1 or any(mark in narrators[0] for mark in ",;&/+"):
        return None
    words = name_words(narrators[0])
    several = _GROUPS & set(words) or any(word.isdigit() for word in words)
    return frozenset() if words and not several else None


def describe(productions: Iterable[Production]) -> str:
    """``productions`` in words, without what one of them implies."""

    wanted = frozenset(productions)
    wanted = wanted.difference(*(_IMPLIED.get(one, set()) for one in wanted))
    return " and ".join(one.value for one in Production if one in wanted)
