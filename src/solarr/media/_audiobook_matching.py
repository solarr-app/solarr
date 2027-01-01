"""Which book a release name is, and whether to take it unasked.

The library's titles and authors are looked up in the name; a name is never
split into them. A wrong grab costs more than a refused one, which a person can
overrule.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from solarr_parser import Language, parse_languages

from ._audiobook_files import normalize_asin
from ._audiobook_names import (
    CREDIT_PHRASES,
    NameWord,
    ReleaseName,
    name_parts,
    name_words,
    read_release_name,
    written_words,
)
from ._audiobook_productions import (
    Production,
    describe,
    only_states_a_production,
    recorded_productions,
    stated_productions,
    without_productions,
)
from ._audiobook_records import (
    AudiobookState,
    default_edition,
    edition_abridged,
    edition_release_date,
    record_narrators,
)
from ._audiobook_verification import _duration, _length_doubt

type Words = tuple[str, ...]
#: Where a phrase stands in a name: the first word and the one past the last.
type Span = tuple[int, int]

#: Explained only beside the book's own series position.
_VOLUME_WORDS = frozenset({"book", "bk", "vol", "volume"})

_UNITS = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_NUMBER_WORDS = {
    **{word: value for value, word in enumerate(_UNITS, 1)},
    **{word: value * 10 for value, word in enumerate(_TENS, 2)},
}
#: Up to 39: ``MIX``, ``CD`` and ``DL`` are words.
_ROMAN = {
    tens + ones: ten * 10 + one
    for ten, tens in enumerate(("", "x", "xx", "xxx"))
    for one, ones in enumerate(("", "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix"))
    if ten or one
}

#: Between an owner without an apostrophe and what they own: ``Herberts Dune``.
_OWNER_GAP_RE = re.compile(r"""[\s._'"‘“]+""")

_SPACE_RE = re.compile(r"[\s._]+")
_HYPHEN_OR_SPACE_RE = re.compile(r"[\s._-]+")
#: Between a series and its number: no bracket and no ``&``.
_SERIES_GAP_RE = re.compile(r"[\s._,:#-]+")

_VOLUME_PLURALS = frozenset({"books", "bks", "vols", "volumes"})
#: Several books, or the series one book belongs to.
_SERIES_WORDS = frozenset(
    {
        "duology",
        "trilogy",
        "tetralogy",
        "quadrilogy",
        "pentalogy",
        "hexalogy",
        "heptalogy",
        "octology",
    }
)
_PACK_WORDS = _SERIES_WORDS | {"omnibus", "boxset"}
_COLLECTIONS = frozenset({"series", "saga", "collection", "works", *_PACK_WORDS})
_PART_WORDS = frozenset({"part", "pt", "cd", "dvd", "disc", "disk", "track"})
#: ``CD1`` as one word; ``17CD`` counts the discs of a whole book.
_PART_RE = re.compile(r"(?:part|pt|cd|dvd|disc|disk|track)\d{1,3}")
_RANGE_GAP_RE = re.compile(r"\s*[-–—&]\s*")
# ``Book 1 - 3 hours`` is no range.
_CLOSE_RANGE_GAP_RE = re.compile(r"[-–—]|\s*&\s*")
_NUMBER_SIGN_GAP_RE = re.compile(r"[\s._#-]*")
_TITLE_BRACKET_RE = re.compile(r"[(\[]([^()\[\]]*)[)\]]")
#: "Part 1, 2" is two parts; a bracket between them starts something else.
_JOINED_GAP_RE = re.compile(r"[^()\[\]{}]*")
_JOINERS = frozenset({"and", "to", "through", "thru"})
#: Behind a number these count the discs of a whole book.
_DISC_UNITS = frozenset({"cd", "cds", "dvd", "dvds", "disc", "discs", "disk", "disks"})
_UNIT_GAP_RE = re.compile(r"[\s._]+|-")
_OPENING_RE = re.compile(r"[(\[{]")
_BRACKET_RANGE_GAP_RE = re.compile(r"\s*[-–—&/]\s*")


@dataclass(frozen=True, slots=True)
class Book:
    """What the library knows of one recording, for matching names against."""

    key: str
    titles: tuple[str, ...]
    authors: tuple[str, ...]
    narrators: tuple[str, ...]
    series: str
    series_position: str
    asins: frozenset[str]
    language: str
    abridged: bool | None
    years: frozenset[int]
    publisher: str = ""
    runtime_minutes: int | None = None


def matched_book(state: AudiobookState) -> Book:
    record = state.record
    default = default_edition(record)
    asins = (record.asin, *(edition.audible_asin for edition in record.editions))
    released = (record.release_date, edition_release_date(record, default))
    years = {found.year for found in released if found is not None}
    return Book(
        key=record.target.key,
        titles=(record.title, *record.aliases),
        authors=record.authors,
        narrators=record_narrators(record),
        series=record.series,
        series_position=record.series_position,
        asins=frozenset(asin for value in asins if (asin := normalize_asin(value))),
        language=default.language,
        abridged=edition_abridged(record, default),
        years=frozenset(years if record.year is None else {*years, record.year}),
        publisher=record.publisher,
        runtime_minutes=default.runtime_minutes,
    )


def _phrase(text: str) -> Words:
    """``text`` as matched: an inner ``and`` may be written ``&`` or left out."""

    return tuple(word for index, word in enumerate(name_words(text)) if not index or word != "and")


def _forms(text: str) -> set[Words]:
    """``text`` as a name may hold it: with or without a leading "The"."""

    words = _phrase(text)
    return {words, _without_the(words)} if words else set()


def _heads(titles: Iterable[str]) -> list[tuple[str, str]]:
    """Each title and what stands before its bracket, without its production."""

    found: list[tuple[str, str]] = []
    for title in map(without_productions, titles):
        head = title.split("(", 1)[0]
        before, _, bracket = head.partition("[")
        found.append((title, before if stated_productions(name_words(bracket))[0] else head))
    return found


def _bindings(titles: Iterable[str]) -> tuple[frozenset[Words], dict[Words, str]]:
    """The phrases that name a book by these titles.

    First the whole ones: a title, or what stands before its bracket. Then what
    only stands before a subtitle, with the words it leaves out.
    """

    whole: set[Words] = set()
    short: dict[Words, str] = {}
    for title, head in _heads(titles):
        whole |= _forms(title) | _forms(head)
        start, _, subtitle = head.partition(":")
        if left := " ".join(name_words(subtitle)):
            short.update(dict.fromkeys(_forms(start), left))
    return frozenset(whole), {words: left for words, left in short.items() if words not in whole}


def _numbered_bindings(titles: Iterable[str], bindings: Iterable[Words]) -> dict[Words, _Numbered]:
    """Those of ``bindings`` that hold a number, read from the title as written."""

    known = frozenset(bindings)
    found: dict[Words, _Numbered] = {}
    for title, head in _heads(titles):
        for part in (title, head, head.partition(":")[0]):
            words = _phrase(part)
            if words in known and (numbered := _numbered(part)):
                found.setdefault(words, numbered)
    return found


def _without_the(phrase: Words) -> Words:
    return phrase[1:] if len(phrase) > 1 and phrase[0] == "the" else phrase


def _significant(words: Iterable[str]) -> frozenset[str]:
    """A person's words without single initials, unless they have nothing else."""

    every = frozenset(words)
    return frozenset(word for word in every if len(word) > 1) or every


def _runs(words: Words, phrase: Words) -> list[Span]:
    """Where ``phrase`` stands in ``words``."""

    found: list[Span] = []
    for start in range(len(words)):
        position = start
        for index, wanted in enumerate(phrase):
            while index and wanted != "and" and words[position : position + 1] == ("and",):
                position += 1
            if words[position : position + 1] != (wanted,):
                break
            position += 1
        else:
            found.append((start, position))
    return found


def _person_runs(words: Words, person: Words) -> list[Span]:
    """Where a person is named: their words together, in any order."""

    own = frozenset(person)
    wanted = _significant(own)
    found: list[Span] = []
    start = 0
    for end in range(len(words) + 1):
        if end < len(words) and words[end] in own:
            continue
        if wanted and wanted <= frozenset(words[start:end]):
            found.append((start, end))
        start = end + 1
    return found


def _possessive_runs(words: Sequence[NameWord], person: Words) -> list[Span]:
    """Where a person is named as an owner: ``Frank Herbert's Dune``.

    Without its apostrophe the ``s`` may belong to another name, so that needs
    more than a surname, and the owned thing directly behind it.
    """

    own = frozenset(person)
    wanted = _significant(own)
    found: list[Span] = []
    for last, word in enumerate(words):
        if not person or word.text != f"{person[-1]}s":
            continue
        if word.raw[-2:-1] not in ("'", "’") and (
            len(wanted) < 2
            or last + 1 == len(words)
            or _OWNER_GAP_RE.fullmatch(words[last + 1].gap) is None
        ):
            continue
        start = last
        while start and words[start - 1].text in own:
            start -= 1
        if wanted <= {person[-1], *(before.text for before in words[start:last])}:
            found.append((start, last + 1))
    return found


def _full_name_runs(words: Words, person: Words) -> list[Span]:
    """Where a person is named in full: a surname alone does not count."""

    return [
        (start, end)
        for start, end in _person_runs(words, person)
        if end - start >= min(2, len(person))
    ]


def _overlaps(span: Span, others: Iterable[Span]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in others)


def _fits(stated: str, own: Words) -> bool:
    """Whether ``stated`` can be a short form of a name: "S Brick", "Brick"."""

    words, initials = name_parts(stated)
    full = {word for word in words if word in own or (len(word) > 1 and word not in initials)}
    if not full or not full <= set(own):
        return False
    rest = [word for word in own if word not in full]
    agree = True
    for letter in (letter for word in words if word not in full for letter in word):
        found = next((word for word in rest if word.startswith(letter)), None)
        if found is None:
            agree = False
        else:
            rest.remove(found)
    # An initial the library does not know of contradicts nothing.
    return agree or not rest


#: Between the people an indexer credits. A comma may also stand inside a name.
_CREDIT_GAP_RE = re.compile(r"[;&/|]|\band\b", re.IGNORECASE)


def _people(stated: str, person: Words) -> list[str]:
    """The people an indexer lists, each first name first, to look for ``person`` among.

    "Herbert, Brian, Anderson, Kevin J." is two. A lone word beside others may
    be half a name, so it is listed only when it is all of ``person``.
    """

    found: list[str] = []
    for group in _CREDIT_GAP_RE.split(stated):
        parts = [part for part in group.split(",") if name_words(part)]
        words = {word for part in parts for word in name_words(part)}
        if len(parts) == 2 and _significant(person) <= words <= set(person):
            # A surname of several words: "Le Guin, Ursula K.".
            found.append(f"{parts[1]} {parts[0]}")
            continue
        index = 0
        while index < len(parts):
            part, own = parts[index], name_words(parts[index])
            index += 1
            if len(own) > 1 or len(parts) == 1:
                found.append(part)
                continue
            given = name_words(parts[index]) if index < len(parts) else ()
            if given and len(_significant(given)) == 1:
                found.append(f"{parts[index]} {part}")
                index += 1
            elif own == person:
                found.append(part)
    return found


def _credits(stated: str, person: Words) -> bool:
    """Whether an indexer's list of people has this one."""

    wanted = _significant(person)
    return bool(wanted) and any(
        wanted <= frozenset(name_words(one))
        # One word is little to go by: June Lockhart is not E. Lockhart.
        and (len(wanted) > 1 or _fits(one, person))
        for one in _people(stated, person)
    )


@dataclass(frozen=True, slots=True)
class _Indexed:
    book: Book
    bindings: frozenset[Words]
    #: The bindings that leave a subtitle out, with what they leave out.
    short: dict[Words, str]
    #: Each author's significant words.
    authors: frozenset[frozenset[str]]
    author_words: tuple[Words, ...]
    narrator_words: tuple[Words, ...]
    #: Empty for a plain reading, ``None`` when nothing on record says.
    productions: frozenset[Production] | None
    #: The bindings that hold a number, by how they are found however it is written.
    numbered: dict[Words, _Numbered]


class BookIndex:
    """The library's books, found by the first word of a title or by ASIN."""

    def __init__(self, books: Iterable[Book]) -> None:
        self._books: dict[str, _Indexed] = {}
        self._titles: dict[str, set[str]] = {}
        self._asins: dict[str, set[str]] = {}
        for book in books:
            whole, short = _bindings(book.titles)
            bindings = whole | frozenset(short)
            author_words = tuple(map(name_words, book.authors))
            self._books[book.key] = _Indexed(
                book,
                bindings,
                short,
                frozenset(significant for w in author_words if (significant := _significant(w))),
                author_words,
                tuple(map(name_words, book.narrators)),
                recorded_productions(book.titles, book.publisher, book.narrators),
                numbered := _numbered_bindings(book.titles, bindings),
            )
            for binding in bindings:
                self._titles.setdefault(binding[0], set()).add(book.key)
            for title in numbered.values():
                self._titles.setdefault(title.units[0], set()).add(book.key)
            for asin in book.asins:
                self._asins.setdefault(asin, set()).add(book.key)

    def discover(self, name: ReleaseName) -> tuple[str, ...]:
        """The books a release found without a search can be."""

        by_asin = self._asins.get(name.asin or "", set())
        found = set(by_asin)
        # How long the longest title of each book found by its title is.
        lengths: dict[str, int] = {}
        for key in self._candidates(name):
            if (standing := self._standing(key, name)) and (
                self._author_named(key, name) or self._author_stated(key, name)
            ):
                found.add(key)
                lengths[key] = standing[0]
        if len(found) > 1:
            if by_asin:
                found = set(by_asin)
            else:
                found = {key for key in found if not self._numbered_rival(key, name)}
                uncontradicted = {key for key in found if self.mismatch(key, name) is None}
                if any(self.refusal(key, name) is None for key in uncontradicted):
                    found = uncontradicted
                longest = max((lengths[key] for key in found), default=0)
                found = {key for key in found if lengths[key] == longest}
            if len(found) > 1:
                found = {key for key in found if self.mismatch(key, name) is None}
                # Only for one that is taken: else a person would not see the rest.
                fitting = {key for key in found if self._doubt(key, name) is None}
                if any(self.refusal(key, name) is None for key in fitting):
                    found = fitting
        return tuple(key for key in self._books if key in found)

    def has_asin(self, asin: str) -> bool:
        return asin in self._asins

    def names(self, key: str, name: ReleaseName) -> bool:
        """Whether a release found for this book can be it: its title or ASIN."""

        return name.asin in self._books[key].book.asins or bool(self._title_runs(key, name))

    def mismatch(self, key: str, name: ReleaseName) -> str | None:
        return self._contradiction(key, name) or self._not_this_production(key, name)

    def _not_this_production(self, key: str, name: ReleaseName) -> str | None:
        """Whether the name states a production and this is a plain reading."""

        indexed = self._books[key]
        productions, _ = stated_productions(_name(name))
        # The book's own ASIN outweighs what its credits suggest.
        if (
            productions
            and indexed.productions == frozenset()
            and name.asin not in indexed.book.asins
        ):
            return f"it is {describe(productions)}"
        return None

    def _contradiction(self, key: str, name: ReleaseName) -> str | None:
        """How the name contradicts this recording in anything but its production."""

        indexed = self._books[key]
        book = indexed.book
        if name.asin in self._asins and name.asin not in book.asins:
            return "it states the ASIN of another recording"
        stated_asin = normalize_asin(name.stated.asin)
        if stated_asin in self._asins and stated_asin not in book.asins:
            return "the indexer states the ASIN of another recording"
        if None not in (name.abridged, book.abridged) and name.abridged != book.abridged:
            return "it is abridged" if name.abridged else "it is unabridged"
        if (
            None not in (name.stated.abridged, book.abridged)
            and name.stated.abridged != book.abridged
        ):
            return (
                "the indexer says it is abridged"
                if name.stated.abridged
                else "the indexer says it is unabridged"
            )
        # "Read by Full Cast" names no narrator to compare.
        readers = [stated for stated in name.narrators if not only_states_a_production(stated)]
        if readers and book.narrators and not self._narrator_shared(indexed, name):
            return f"it is read by {', '.join(readers)}"
        lead = name.stated.lead_narrator
        if (
            lead
            and not only_states_a_production(lead)
            and indexed.narrator_words
            and not any(_fits(lead, known) for known in indexed.narrator_words)
        ):
            return f"the indexer credits {lead} as narrator"
        # As above, a recording with no narrator on record is contradicted by none.
        named = self._named_recordings(key, name) if book.narrators else {}
        if named and key not in named:
            return f"it is read by {', '.join(dict.fromkeys(named.values()))}"
        language = parse_languages(book.language)[0] if book.language else Language.UNKNOWN
        languages = dict.fromkeys((*name.languages, *name.stated.languages))
        if languages and language is not Language.UNKNOWN and language not in languages:
            return f"it is in {', '.join(languages)}"
        return self._runtime_mismatch(indexed, name)

    def refusal(self, key: str, name: ReleaseName) -> str | None:
        detail = self._refusal_detail(key, name)
        return None if detail is None else detail[0]

    def _refusal_detail(
        self, key: str, name: ReleaseName
    ) -> tuple[str, Literal["other", "production", "namesake", "rival"]] | None:
        indexed = self._books[key]
        book = indexed.book
        words = _name(name)
        if (disagreement := self._stated_otherwise(key, name)) is not None:
            return disagreement, "other"
        if not self._author_named(key, name) and not self._author_stated(key, name):
            return "the name does not say who wrote it", "other"
        productions, production_words = stated_productions(words)
        unknown = productions - (indexed.productions or frozenset())
        doubt = self._production_doubt_detail(key, name)
        if doubt is not None and (unknown or name.asin not in book.asins):
            return doubt[0], "production" if doubt[1] and name.asin is None else "other"
        titles = self._title_runs(key, name)
        authors = [span for person in indexed.author_words for span in _person_runs(words, person)]
        authors += [
            span for person in indexed.author_words for span in _possessive_runs(name.words, person)
        ]
        narrators = [
            span for person in indexed.narrator_words for span in _person_runs(words, person)
        ]
        series = [span for phrase in _forms(book.series) for span in _runs(words, phrase)]
        title_spans = [span for spans in titles.values() for span in spans]
        covered = _positions(words, book.series_position)
        covered |= _written_positions(name.words, book.series_position, title_spans, series)
        positioned = bool(covered) and not _in_range(name.words, covered)
        covered |= _phrase_words(production_words, title_spans)
        covered |= _part_words(name.words, _part(book))
        for start, end in (*title_spans, *authors, *narrators, *series):
            covered.update(range(start, end))
        years = {str(year) for year in book.years}
        left = [
            index
            for index, word in enumerate(name.words)
            if not word.explained and index not in covered and word.text not in years
        ]
        if left:
            # "Mistborn Trilogy, Book 2: The Well of Ascension" is one book.
            one_of_series = {
                end for start, end in series if any(a >= end or b <= start for a, b in title_spans)
            }
            if positioned:
                one_of_series.update(left)
            if found := _several_books(name.words, left, one_of_series):
                return f"it holds several books: {_quoted(name.words, found)}", "other"
            if found := _one_part(name.words, left):
                return f"it is only one part of the book: {_quoted(name.words, found)}", "other"
            return f"the name also says: {' '.join(words[index] for index in left)}", "other"
        if (other := self._other_part(key, name)) is not None:
            return other, "other"
        if name.asin in book.asins:
            return None
        # "Dune Chronicles" names the series, not the book "Dune".
        others = (*authors, *narrators, *series)
        standalone_by_binding = {
            binding: kept
            for binding, spans in titles.items()
            if (
                kept := [
                    (start, end)
                    for start, end in spans
                    if not any(a <= start and end <= b and b - a > end - start for a, b in others)
                ]
            )
        }
        alone = list(standalone_by_binding)
        if not alone:
            return "the name does not give the title on its own", "other"
        if all(binding in indexed.short for binding in alone):
            return f"the name leaves out: {indexed.short[max(alone, key=len)]}", "other"
        if name.asin is not None:
            return "the name states another ASIN", "other"
        if self._namesake(key, name, titles):
            return (
                "the library has two recordings of this book; the name does not say which",
                "namesake",
            )
        standalone = [
            span
            for binding, spans in standalone_by_binding.items()
            if binding not in indexed.short
            for span in spans
        ]
        if self._longer_title_rival(key, name, standalone):
            return "the library has another book whose title fits the name better", "rival"
        if self._numbered_rival(key, name):
            return "the library has another book whose title fits the name as well", "rival"
        return None

    def needs_nfo(self, key: str, name: ReleaseName) -> bool:
        """Whether reading a release's NFO could confirm, reject or disambiguate it."""

        if self.mismatch(key, name) is not None:
            return False
        indexed = self._books[key]
        book = indexed.book
        if name.asin in book.asins or normalize_asin(name.stated.asin) in book.asins:
            return False
        has_narrator = (
            any(not only_states_a_production(stated) for stated in name.narrators)
            or (
                bool(name.stated.lead_narrator)
                and not only_states_a_production(name.stated.lead_narrator)
            )
            or bool(self._named_recordings(key, name))
        )
        has_runtime = name.runtime is not None or name.stated.runtime_minutes is not None
        has_abridged = name.abridged is not None or name.stated.abridged is not None
        detail = self._refusal_detail(key, name)
        if detail is None:
            return (bool(indexed.narrator_words) and not has_narrator) or (
                not indexed.narrator_words and bool(book.runtime_minutes) and not has_runtime
            )
        if detail[1] == "production":
            return (not has_narrator and bool(indexed.narrator_words)) or bool(book.asins)
        if detail[1] in {"namesake", "rival"}:
            return (
                (bool(indexed.narrator_words) and not has_narrator)
                or (bool(book.runtime_minutes) and not has_runtime)
                or (book.abridged is not None and not has_abridged)
                or bool(book.asins)
            )
        return False

    def needs_discovery_nfo(self, keys: Iterable[str], name: ReleaseName) -> bool:
        """Whether reading an NFO could disambiguate a release matching multiple books."""

        unique = tuple(dict.fromkeys(keys))
        if len(unique) <= 1:
            return False
        stated_asin = normalize_asin(name.stated.asin)
        if any(
            name.asin in self._books[key].book.asins or stated_asin in self._books[key].book.asins
            for key in unique
        ):
            return False
        has_narrator = any(not only_states_a_production(stated) for stated in name.narrators) or (
            bool(name.stated.lead_narrator)
            and not only_states_a_production(name.stated.lead_narrator)
        )
        has_runtime = name.runtime is not None or name.stated.runtime_minutes is not None
        has_abridged = name.abridged is not None or name.stated.abridged is not None
        for key in unique:
            indexed = self._books[key]
            if self.mismatch(key, name) is not None:
                continue
            if (
                (bool(indexed.narrator_words) and not has_narrator)
                or (bool(indexed.book.runtime_minutes) and not has_runtime)
                or (indexed.book.abridged is not None and not has_abridged)
                or bool(indexed.book.asins)
            ):
                return True
        return False

    def preference(self, key: str, name: ReleaseName) -> tuple[int, ...]:
        asins = self._books[key].book.asins
        stated_narrator = bool(name.stated.lead_narrator) and not only_states_a_production(
            name.stated.lead_narrator
        )
        return (
            int(name.asin in asins or normalize_asin(name.stated.asin) in asins),
            int(bool(name.narrators) or stated_narrator),
            int(name.abridged is False or name.stated.abridged is False),
        )

    def _candidates(self, name: ReleaseName) -> set[str]:
        """The books a title in the name can be."""

        first = {*_name(name), *(unit.text for unit in _units(name.words))}
        return {key for word in first for key in self._titles.get(word, ())}

    def _written_runs(self, key: str, words: Words) -> dict[Words, list[Span]]:
        return {
            binding: spans
            for binding in self._books[key].bindings
            if (spans := _runs(words, binding))
        }

    def _title_runs(
        self, key: str, name: ReleaseName, *, own_asin: bool = False
    ) -> dict[Words, list[Span]]:
        """Where a book's titles stand, as written or with a number written differently.

        A title may hold a whole running time ("24 Hours") but not end inside
        one: "The Chosen [1 hr 5 min]" is not "The Chosen One". The same goes for
        a stated part: "Rocky (2 of 2)" is not "Rocky II". Nor does a number that
        measures something complete a title: "Station [11 CD]" is not "Station
        Eleven", unless the book's own ASIN says so, here or (``own_asin``) in the
        name this title was stated beside.
        """

        titles = self._written_runs(key, _name(name))
        written = [span for spans in titles.values() for span in spans]
        own_asin = own_asin or name.asin in self._books[key].book.asins
        if numbered := self._books[key].numbered:
            units = _units(name.words)
            for binding, title in numbered.items():
                spans = [
                    (start, end)
                    for start, end in _numbered_runs(units, title)
                    if not any(a <= start and end <= b for a, b in written)
                    and (
                        own_asin or not _ends_in_a_measure(name.words, (start, end), written=False)
                    )
                ]
                if spans:
                    titles[binding] = [*titles.get(binding, ()), *spans]
        whole = [(one.start, one.first) for one in _part_statements(name.words)]
        if name.runtime is not None:
            whole.append(name.runtime.words)
        outside = {
            binding: [
                (start, end)
                for start, end in spans
                if all(
                    end <= first or last <= start or (start <= first and last <= end)
                    for first, last in whole
                )
                and (own_asin or not _ends_in_a_measure(name.words, (start, end), written=True))
            ]
            for binding, spans in titles.items()
        }
        return {binding: spans for binding, spans in outside.items() if spans}

    def _standing(self, key: str, name: ReleaseName) -> tuple[int, bool] | None:
        """How well a title fits: its length in the name, then whether it is as written."""

        written = {
            span for spans in self._written_runs(key, _name(name)).values() for span in spans
        }
        return max(
            (
                (end - start, (start, end) in written)
                for spans in self._title_runs(key, name).values()
                for start, end in spans
            ),
            default=None,
        )

    def _longer_title_rival(
        self,
        key: str,
        name: ReleaseName,
        standalone: Sequence[Span],
        *,
        evidence: ReleaseName | None = None,
    ) -> bool:
        """Whether another book's written whole title covers every standalone title span.

        Catches cases like ``George Orwell's 1984`` beside ``1984`` where the
        other book's extra words are explained as a possessive author, without
        letting rewritten numbers or subtitle-only bindings steal a match.
        """

        if not standalone:
            return False
        check = evidence or name
        if check.asin in self._books[key].book.asins:
            return False
        words = _name(name)
        namesakes = self._namesakes(key, self._title_runs(key, name))
        for other in self._candidates(name) - {key} - namesakes:
            other_indexed = self._books[other]
            if not (
                other_indexed.authors & self._books[key].authors
                or self._author_stated(other, check)
            ):
                continue
            if self._contradiction(other, check) is not None or (
                check is not name and self._contradiction(other, name) is not None
            ):
                continue
            rival_spans = [
                span
                for binding, spans in self._written_runs(other, words).items()
                if binding not in other_indexed.short
                for span in spans
            ]
            if rival_spans and all(
                any(a <= start and end <= b and b - a > end - start for a, b in rival_spans)
                for start, end in standalone
            ):
                return True
        return False

    def _numbered_rival(self, key: str, name: ReleaseName) -> bool:
        """Whether a title that fits only by its number fits another book no worse.

        That can also be the other's title with its position in the series:
        "The Chosen 1" is not "The Chosen One" beside "The Chosen".
        """

        own = self._standing(key, name)
        if own is None or own[1]:
            return False
        namesakes = self._namesakes(key, self._title_runs(key, name))
        # Which production of the other book the library has does not say which
        # book the name means: a dramatization of it may well exist.
        return any(
            standing >= own[0] and self._contradiction(other, name) is None
            for other in self._candidates(name) - {key} - namesakes
            if (
                self._books[other].authors & self._books[key].authors
                or self._author_stated(other, name)
            )
            and (standing := self._positioned_length(other, name))
        )

    def _positioned_length(self, key: str, name: ReleaseName) -> int:
        """How long a title is in the name, with its own series position behind it."""

        book = self._books[key].book
        words = _name(name)
        titles = [span for spans in self._title_runs(key, name).values() for span in spans]
        series = [span for phrase in _forms(book.series) for span in _runs(words, phrase)]
        stated = _positions(words, book.series_position)
        stated |= _written_positions(name.words, book.series_position, titles, series)
        longest = 0
        for start, end in titles:
            # Stricter rules explain a numeral behind a title; to doubt another
            # title, any mark may stand between: "The Chosen, I".
            number = _number(name.words, end) if end < len(words) else None
            if (
                number
                and number.style != "word"
                and str(number.value) == book.series_position.lstrip("0")
            ):
                end = number.end
            while end in stated:
                end += 1
            longest = max(longest, end - start)
        return longest

    def _author_named(self, key: str, name: ReleaseName) -> bool:
        indexed = self._books[key]
        words = frozenset(_name(name))
        return any(author <= words for author in indexed.authors) or any(
            _possessive_runs(name.words, person) for person in indexed.author_words
        )

    def _author_stated(self, key: str, name: ReleaseName) -> bool:
        return any(_credits(name.stated.author, person) for person in self._books[key].author_words)

    def _stated_otherwise(self, key: str, name: ReleaseName) -> str | None:
        """How what the indexer states differs from this book or from the name."""

        indexed = self._books[key]
        stated = name.stated
        if (
            name_words(stated.author)
            and not self._author_stated(key, name)
            # "F. Herbert" says too little to name the author, and denies nothing.
            and not any(
                _fits(one, person)
                for person in indexed.author_words
                for one in _people(stated.author, person)
            )
        ):
            return f"the indexer says it is by {stated.author}"
        if name_words(stated.title) and not self._title_agrees(
            key, stated.title, own_asin=name.asin in indexed.book.asins, evidence=name
        ):
            return f"the indexer calls it {stated.title}"
        stated_asin = normalize_asin(stated.asin)
        if stated_asin is not None and stated_asin not in indexed.book.asins:
            return "the indexer states another ASIN"
        if name.languages and stated.languages:
            book = indexed.book.language
            language = parse_languages(book)[0] if book else Language.UNKNOWN
            if not set(name.languages) & set(stated.languages) or (
                (language in name.languages) != (language in stated.languages)
            ):
                return (
                    f"the indexer says it is in {', '.join(stated.languages)}, "
                    f"the name in {', '.join(name.languages)}"
                )
        return None

    def _title_agrees(
        self,
        key: str,
        stated: str,
        *,
        own_asin: bool,
        evidence: ReleaseName | None = None,
    ) -> bool:
        """Whether a title the indexer states is this book's and says nothing else of it.

        One that leaves the subtitle out agrees: the name is what must give it.
        """

        indexed = self._books[key]
        read = read_release_name(stated)
        if (
            read is None
            or self.mismatch(key, read) is not None
            or (read.asin is not None and read.asin not in indexed.book.asins)
            or self._numbered_rival(key, read)
            or self._other_part(key, read) is not None
        ):
            return False
        words = _name(read)
        others = [
            span
            for person in (*indexed.author_words, *indexed.narrator_words)
            for span in _person_runs(words, person)
        ]
        others += [
            span for person in indexed.author_words for span in _possessive_runs(read.words, person)
        ]
        series = [span for form in _forms(indexed.book.series) for span in _runs(words, form)]
        others += series
        titles = [
            span
            for spans in self._title_runs(key, read, own_asin=own_asin).values()
            for span in spans
        ]
        standalone = [
            (start, end)
            for start, end in titles
            if not any(a <= start and end <= b and b - a > end - start for a, b in others)
        ]
        if not standalone:
            return False
        if not own_asin and self._longer_title_rival(key, read, standalone, evidence=evidence):
            return False
        covered = _positions(words, indexed.book.series_position)
        covered |= _written_positions(read.words, indexed.book.series_position, titles, series)
        covered |= _part_words(read.words, _part(indexed.book))
        productions, production_words = stated_productions(words)
        if productions <= (indexed.productions or frozenset()):
            covered |= _phrase_words(production_words, titles)
        for start, end in (*titles, *others):
            covered.update(range(start, end))
        years = {str(year) for year in indexed.book.years}
        return all(
            word.explained or index in covered or word.text in years
            for index, word in enumerate(read.words)
        )

    def _narrator_shared(self, indexed: _Indexed, name: ReleaseName) -> bool:
        narrators = indexed.narrator_words
        if any(_fits(stated, known) for stated in name.narrators for known in narrators):
            return True
        words = _name(name)
        credits = [span for phrase in CREDIT_PHRASES for span in _runs(words, phrase)]
        # "Performed by Candlelight" inside the book's own title credits nobody.
        # A title that is only the label, "Narrator", does not hide a credit.
        titles = [
            span for spans in self._title_runs(indexed.book.key, name).values() for span in spans
        ]
        # The byline may follow it unseparated: "Candlelight.Frank.Herbert".
        of_title = {word for start, end in titles for word in words[start:end]}
        of_title.update(word for person in indexed.author_words for word in person)
        if (
            credits
            and of_title.issuperset(
                word for stated in name.narrators for word in name_words(stated)
            )
            and all(
                any(a <= start and end <= b and b - a > end - start for a, b in titles)
                for start, end in credits
            )
        ):
            return True
        # Only the first of "read by A, B" is stated. An author named there is
        # more likely the byline than a second narrator.
        after = next((end for _, end in credits), None)
        return after is not None and any(
            _significant(person) not in indexed.authors and _person_runs(words[after:], person)
            for person in narrators
        )

    def _other_part(self, key: str, name: ReleaseName) -> str | None:
        """Whether the name states a part that is neither the recording's nor in its title."""

        part = _part(self._books[key].book)
        book = self._books[key].book
        titles = [span for spans in self._title_runs(key, name).values() for span in spans]
        series = [span for form in _forms(book.series) for span in _runs(_name(name), form)]
        behind_series = {end for _, end in series} - {end for _, end in titles}
        for one in _part_statements(name.words):
            if (part and one.states(part)) or any(
                start <= one.start and one.end <= end for start, end in (*titles, *series)
            ):
                continue
            # "Saga 2 of 6" counts the series, as "Book 2 of 6" does.
            if (
                one.start in behind_series
                and name.words[one.start].text not in {"part", "pt"}
                and [str(number) for number in one.numbers[:1]]
                == [book.series_position.lstrip("0")]
            ):
                continue
            stated = _quoted(name.words, (one.start, one.end))
            if not one.numbers:
                return f"it holds several parts: {stated}"
            return f"it is only one part of the book: {stated}"
        return None

    def _doubt(self, key: str, name: ReleaseName) -> str | None:
        return self._production_doubt(key, name) or self._other_part(key, name)

    def _production_doubt(self, key: str, name: ReleaseName) -> str | None:
        detail = self._production_doubt_detail(key, name)
        return None if detail is None else detail[0]

    def _production_doubt_detail(self, key: str, name: ReleaseName) -> tuple[str, bool] | None:
        """Why a person decides whether this is the recording's production.

        The name states one the library does not know of, or leaves out the one
        it does: such a name is mostly the plain reading's. Or the recording is
        one part of a production, and the name does not say which. The boolean
        marks the missing-production branch that an NFO narrator or ASIN can settle.
        """

        indexed = self._books[key]
        words = _name(name)
        stated, _ = stated_productions(words)
        known = indexed.productions or frozenset()
        if unknown := stated - known:
            return f"the library does not say this recording is {describe(unknown)}", False
        part = _part(indexed.book)
        if known and part and not _part_words(name.words, part):
            return f"the name leaves out: part {part.written}", False
        if stated or not known:
            return None
        if normalize_asin(name.stated.asin) in indexed.book.asins:
            return None
        lead = name.stated.lead_narrator
        lead_words, lead_initials = name_parts(lead) if lead else ((), ())
        lead_set = frozenset(lead_words)
        if (
            lead
            and not only_states_a_production(lead)
            and len(lead_set) > 1
            and any(
                len(person) > 1
                and _significant(person) not in indexed.authors
                and _significant(person) <= lead_set
                and len(lead_set & set(person)) >= min(2, len(set(person)))
                and set(lead_initials) <= set(person)
                and _fits(lead, person)
                for person in indexed.narrator_words
            )
        ):
            return None
        # One of its narrators in full says which recording it is, unless they
        # wrote it or the words are the title's.
        titles = [span for spans in self._title_runs(key, name).values() for span in spans]
        if any(
            len(person) > 1
            and _significant(person) not in indexed.authors
            and any(not _overlaps(span, titles) for span in _full_name_runs(words, person))
            for person in indexed.narrator_words
        ):
            return None
        return f"the name does not say it is {describe(known)}", True

    def _runtime_mismatch(self, indexed: _Indexed, name: ReleaseName) -> str | None:
        """Whether the check of the finished download would refuse the stated length."""

        book = indexed.book.runtime_minutes
        if not book:
            return None
        stated = name.runtime
        if stated is not None:
            words = _name(name)
            # A title or a series may be called "24 Hours"; one that also stands
            # elsewhere in the name leaves this a running time.
            own = [*self._title_runs(indexed.book.key, name).values()]
            own += [_runs(words, phrase) for phrase in _forms(indexed.book.series)]
            if not any(
                spans and all(_overlaps(stated.words, [span]) for span in spans) for spans in own
            ):
                # The length nearest to the book's that the name may have rounded.
                nearest = min(
                    max(book, stated.minutes - stated.rounding), stated.minutes + stated.rounding
                )
                if _length_doubt(nearest, book) is not None:
                    return (
                        f"it runs {_duration(stated.minutes * 60)}, the book {_duration(book * 60)}"
                    )
        indexer_runtime = name.stated.runtime_minutes
        if indexer_runtime is not None and _length_doubt(indexer_runtime, book) is not None:
            return (
                f"the indexer says it runs {_duration(indexer_runtime * 60)}, "
                f"the book {_duration(book * 60)}"
            )
        return None

    def _namesake(self, key: str, name: ReleaseName, titles: dict[Words, list[Span]]) -> bool:
        """Whether another recording of this title and author fits the name too."""

        return any(
            self.mismatch(other, name) is None and self._doubt(other, name) is None
            for other in self._namesakes(key, titles)
        )

    def _namesakes(self, key: str, titles: dict[Words, list[Span]]) -> set[str]:
        """The other recordings by this author of the title the name gives."""

        indexed = self._books[key]
        whole = [binding for binding in titles if binding not in indexed.short]
        longest = max(map(len, whole), default=0)
        wanted = {_without_the(binding) for binding in whole if len(binding) == longest}
        return {
            other
            for phrase in wanted
            for other in self._titles.get(phrase[0], ())
            if other != key
            and self._books[other].authors & indexed.authors
            and wanted
            & {
                _without_the(binding)
                for binding in self._books[other].bindings - self._books[other].short.keys()
            }
        }

    def _named_recordings(self, key: str, name: ReleaseName) -> dict[str, str]:
        """Which of the recordings of this title a narrator's full name stands for,
        each with that narrator.

        A name several of them share says nothing, and neither do words that
        are the title's or the author's.
        """

        words = _name(name)
        namesakes = self._namesakes(key, self._title_runs(key, name))
        if not namesakes:
            return {}
        group = (key, *sorted(namesakes))
        taken = [
            span
            for one in group
            for spans in self._title_runs(one, name).values()
            for span in spans
        ]
        taken += [
            span
            for one in group
            for person in self._books[one].author_words
            for span in _person_runs(words, person)
        ]
        found = {
            one: {
                span: narrator
                for narrator, person in zip(
                    self._books[one].book.narrators, self._books[one].narrator_words, strict=True
                )
                # "Full Cast" is a production, compared as one.
                if not only_states_a_production(narrator)
                for span in _full_name_runs(words, person)
                if not _overlaps(span, taken)
            }
            for one in group
        }
        return {
            one: narrator
            for one, spans in found.items()
            for span, narrator in spans.items()
            if not any(_overlaps(span, theirs) for other, theirs in found.items() if other != one)
        }


def _name(name: ReleaseName) -> Words:
    return tuple(word.text for word in name.words)


@dataclass(frozen=True, slots=True)
class _PartStatement:
    """ "Part 1", "Part 1 of 2", "(1 of 2)" or "Part 1 and 2" in a name or title."""

    start: int
    #: Behind the first part it names, then behind all of them.
    first: int
    end: int
    #: The part and how many there are; nothing for several parts.
    numbers: tuple[int, ...]
    #: "1 of 2" without "part" or a bracket may count a series.
    clear: bool

    def states(self, part: _TitlePart) -> bool:
        """Whether this is that part; the count may be left out of the title."""

        return (
            self.clear and bool(self.numbers) and part.numbers in (self.numbers, self.numbers[:1])
        )


@dataclass(frozen=True, slots=True)
class _TitlePart:
    """Which part of a production a recording is, as its title's bracket says."""

    numbers: tuple[int, ...]
    written: str


def _part_statements(words: Sequence[NameWord]) -> list[_PartStatement]:
    """Where a name says which part it is, read whole.

    Its numbers are the title's or the series' only together with the rest:
    "Rocky (2 of 2)" is not "Rocky II".
    """

    found: list[_PartStatement] = []
    for index, word in enumerate(words):
        named = word.text in {"part", "pt"}
        number = _counted(words, index + named)
        if number is None or (
            not named and index and words[index - 1].text in {"part", "pt", *_VOLUME_WORDS}
        ):
            continue
        numbers, end = (number.value,), number.end
        of = end < len(words) and words[end].text == "of"
        if (of or (end < len(words) and "/" in words[end].gap)) and (
            count := _counted(words, end + of)
        ):
            numbers, end = (number.value, count.value), count.end
        if not named and len(numbers) == 1:
            continue
        first = end
        joined = end < len(words) and words[end].text in _JOINERS
        more = _counted(words, end + joined)
        if more and _JOINED_GAP_RE.fullmatch(words[end].gap):
            numbers, end = (), more.end
        clear = named or any(mark in word.gap for mark in "([")
        found.append(_PartStatement(index, first, end, numbers, clear))
    return found


def _part(book: Book) -> _TitlePart | None:
    for bracket in _TITLE_BRACKET_RE.findall(book.titles[0]):
        words = written_words(bracket)
        for one in _part_statements(words):
            named = words[one.start].text in {"part", "pt"}
            return _TitlePart(one.numbers, _quoted(words, (one.start + named, one.end)))
    return None


def _part_words(words: Sequence[NameWord], part: _TitlePart | None) -> set[int]:
    """The words stating this part."""

    return {
        index
        for one in _part_statements(words)
        if part and one.states(part)
        for index in range(one.start, one.end)
    }


def _phrase_words(phrases: Iterable[Span], titles: Iterable[Span]) -> set[int]:
    """The words of ``phrases``, but not of one a title takes only a part of.

    "The Full Cast" is not a full-cast production of "The Cast".
    """

    of_title = {index for span in titles for index in range(*span)}
    return {
        index
        for start, end in phrases
        if not 0 < len(of_title.intersection(range(start, end))) < end - start
        for index in range(start, end)
    }


@dataclass(frozen=True, slots=True)
class _Number:
    value: int
    end: int  # one past its last word
    style: Literal["digits", "roman", "word"]


def _number(words: Sequence[NameWord], index: int) -> _Number | None:
    """The number written at ``index``, unless it is part of a decimal.

    A Roman numeral counts only in capitals: ``Vi`` is a name.
    """

    word = words[index]
    before = words[index - 1] if index else None
    after = words[index + 1] if index + 1 < len(words) else None
    if after and after.gap == "." and len(after.text) == 1 and after.text.isdecimal():
        return None
    if word.text.isdecimal():
        decimal = before and before.text.isdecimal() and word.gap == "." and len(word.text) == 1
        # No title or series counts this far, and ``int`` refuses endless digits.
        return (
            None if decimal or len(word.text) > 9 else _Number(int(word.text), index + 1, "digits")
        )
    if word.raw.isupper() and word.text in _ROMAN:
        # "The King and I" ends in a pronoun.
        if word.text == "i" and before and (before.text == "and" or "&" in word.gap):
            return None
        return _Number(_ROMAN[word.text], index + 1, "roman")
    value = _NUMBER_WORDS.get(word.text)
    if value is None:
        return None
    if value >= 20 and index + 1 < len(words):
        ones = _NUMBER_WORDS.get(words[index + 1].text, 10)
        if ones < 10 and _HYPHEN_OR_SPACE_RE.fullmatch(words[index + 1].gap):
            return _Number(value + ones, index + 2, "word")
    return _Number(value, index + 1, "word")


@dataclass(frozen=True, slots=True)
class _Unit:
    """A word, or a number however it is written."""

    text: str
    start: int
    end: int
    number: _Number | None = None
    #: Written as a position in a series is: ``#1``, ``01``.
    position: bool = False


def _units(words: Sequence[NameWord]) -> list[_Unit]:
    """``words`` with their numbers read, and without the ``and`` a name may leave out."""

    units: list[_Unit] = []
    index = 0
    while index < len(words):
        number = _number(words, index)
        end = number.end if number else index + 1
        text = words[index].text
        if number:
            position = "#" in words[index].gap or (text.isdecimal() and text.startswith("0"))
            units.append(_Unit(f"#{number.value}", index, end, number, position))
        elif text != "and":
            units.append(_Unit("book" if text == "bk" else text, index, end))
        index = end
    return units


@dataclass(frozen=True, slots=True)
class _Numbered:
    """A title holding a number, as found however a name writes that number."""

    #: Without a leading "the", and without a "book" before the final number.
    units: tuple[str, ...]
    #: Whether the title has that "the", and that "book" or a sign like it.
    the: bool
    book: bool
    #: How the title writes its final number, if it ends in one.
    style: str | None


def _numbered(title: str) -> _Numbered | None:
    units = _units(written_words(title))
    the = bool(units) and units[0].text == "the"
    if the:
        del units[0]
    final = units[-1].number if units else None
    book = final is not None and len(units) > 1 and units[-2].text == "book"
    if book:
        del units[-2]
    book = book or (final is not None and units[-1].position)
    # A number alone says too little: "5" is not Pynchon's "V".
    if not any(unit.number for unit in units) or all(unit.number for unit in units):
        return None
    return _Numbered(tuple(unit.text for unit in units), the, book, final.style if final else None)


def _numbered_runs(units: Sequence[_Unit], title: _Numbered) -> list[Span]:
    """Where a name holds ``title``, its numbers written in any way.

    "Book" may be added or left out before the final number, but not before a
    number word: "The Chosen, Book One" is not "The Chosen One".
    """

    found: list[Span] = []
    final = len(title.units) - 1
    for start in range(len(units)):
        position = start
        book = False
        for index, wanted in enumerate(title.units):
            if index and index == final and title.style and position < len(units):
                book = units[position].text == "book"
                position += book
            if position >= len(units) or units[position].text != wanted:
                break
            position += 1
        else:
            last = units[position - 1]
            book = book or (title.style is not None and last.position)
            if title.style and book != title.book:
                without = title.style if book else last.number and last.number.style
                if without == "word":
                    continue
            the = title.the and start and units[start - 1].text == "the"
            found.append((units[start - 1 if the else start].start, last.end))
    return found


def _opens_bracket(word: NameWord) -> bool:
    return _OPENING_RE.search(word.gap) is not None


def _measures(words: Sequence[NameWord], index: int) -> bool:
    """Whether the digits at ``index`` state a size, a bitrate, a running time or
    a number of discs: ``64 kbps``, ``11 CD``, ``11-12 hours``.

    At the front of a bracket more spellings count, as no title stands before
    them there: ``[11 MP3 CD]``, ``[64 VBR]``, ``[11.25 hrs]``.
    """

    word, front = words[index], _opens_bracket(words[index])
    # Longer ones are years, which the name reader explains too.
    if not word.text.isdecimal() or len(word.text) > 3:
        return False
    # "Book 11 CD" and "#11 CD" are a book on disc; "The Jungle Book [2 CD]" is not.
    numbered = index and not front and words[index - 1].text in {"part", "pt", *_VOLUME_WORDS}
    if "#" in word.gap or numbered:
        return False
    if word.explained:
        return True
    return _counts(words, index, front=front) or _begins_a_measure(words, index, front=front)


def _counts(words: Sequence[NameWord], index: int, *, front: bool) -> bool:
    """Whether a unit stands behind the number at ``index``."""

    unit = index + 1
    # "[11 MP3 CD]" and "[11 Unabridged CD]" count discs as "[11 CD]" does.
    while (
        front
        and unit + 1 < len(words)
        and words[unit].text not in _DISC_UNITS
        and words[unit].explained
        and not words[unit].text[0].isdecimal()
        and words[unit + 1].text in _DISC_UNITS
        and _SPACE_RE.fullmatch(words[unit].gap)
    ):
        unit += 1
    if unit >= len(words):
        return False
    after = words[unit]
    gap = after.gap.removeprefix("+") if front else after.gap
    if _UNIT_GAP_RE.fullmatch(gap) is None:
        return False
    if after.text in _DISC_UNITS:
        # "11 CD 2" is the second disc of "11".
        return (
            _counted(words, unit + 1) is None
            or _NUMBER_SIGN_GAP_RE.fullmatch(words[unit + 1].gap) is None
        )
    return after.text == "kbps" or (front and after.text in {"cbr", "vbr", "abr"})


def _begins_a_measure(words: Sequence[NameWord], index: int, *, front: bool) -> bool:
    """Whether the number at ``index`` is the front of a longer one or of a range:
    ``1,024 MB``, ``11-12 CD``.
    """

    if index + 1 >= len(words):
        return False
    word, after = words[index], words[index + 1]
    if not after.text.isdecimal() or len(after.text) > 3 or not _measures(words, index + 1):
        return False
    if after.gap == "," or (front and after.gap in {".", ":"}):
        return True
    low, high = int(word.text), int(after.text)
    if front:
        return low < high and _BRACKET_RANGE_GAP_RE.fullmatch(after.gap) is not None
    # "Room 21-64 kbps" is a title and a bitrate, "64-128 kbps" a range.
    return low < high <= 2 * low and _CLOSE_RANGE_GAP_RE.fullmatch(after.gap) is not None


def _ends_in_a_measure(words: Sequence[NameWord], span: Span, *, written: bool) -> bool:
    """Whether a title found at ``span`` takes its last number from a measure.

    One written with these very digits may stand before "CD" as the source:
    "Station 11 CD" is "Station 11" on disc, but "Station [11 CD]" is not.
    Outside a bracket only a plain "11 MB" takes the number from it.
    """

    start, last = span[0], span[1] - 1
    if start == last or not _measures(words, last):
        return False
    plain = words[last].explained and not any(
        after.text.isdecimal() for after in words[last + 1 : last + 2]
    )
    return not written or plain or _opens_bracket(words[last])


def _positions(words: Words, position: str) -> set[int]:
    """The words stating this series position, with "book" and the like beside them."""

    wanted = name_words(position)
    if not wanted or not all(part.isdecimal() for part in wanted):
        return set()
    numbers = [int(part) for part in wanted]
    found: set[int] = set()
    for start in range(len(words) - len(wanted) + 1):
        stated = words[start : start + len(wanted)]
        if not all(part.isdecimal() for part in stated) or [int(p) for p in stated] != numbers:
            continue
        found.update(range(start, start + len(wanted)))
        found.update(
            index
            for index in (start - 1, start + len(wanted))
            if 0 <= index < len(words) and words[index] in _VOLUME_WORDS
        )
    return found


def _written_positions(
    words: Sequence[NameWord], position: str, titles: Sequence[Span], series: Sequence[Span]
) -> set[int]:
    """The words stating this series position in Roman numerals or number words.

    These are words of their own too ("I", "One"), so they count only behind
    "book" and the like or the series. Behind the title only a Roman numeral
    does: "The Chosen One" is another book than "The Chosen".
    """

    if not position.strip().isdecimal():
        return set()
    title_ends = {end for _, end in titles}
    series_ends = {end for _, end in series} - title_ends
    found: set[int] = set()
    for index in range(1, len(words)):
        number = _number(words, index)
        if number is None or number.style == "digits" or number.value != int(position):
            continue
        gap = words[index].gap
        if words[index - 1].text in _VOLUME_WORDS:
            found.add(index - 1)
        elif not (
            (index in series_ends and _SERIES_GAP_RE.fullmatch(gap))
            or (number.style == "roman" and index in title_ends and _SPACE_RE.fullmatch(gap))
        ):
            continue
        found.update(range(index, number.end))
    return found


def _quoted(words: Sequence[NameWord], span: Span) -> str:
    """The words of ``span`` as the name writes them."""

    first, *rest = words[slice(*span)]
    return first.raw + "".join(
        (" " if _SPACE_RE.fullmatch(word.gap) else word.gap) + word.raw for word in rest
    )


def _counted(words: Sequence[NameWord], index: int) -> _Number | None:
    """The number of a book or a part at ``index``: no year, no bitrate."""

    if index >= len(words) or words[index].explained:
        return None
    number = _number(words, index)
    return number if number and number.value < 1000 else None


def _several_books(
    words: Sequence[NameWord], left: Sequence[int], of_series: Collection[int]
) -> Span | None:
    """Which words say that a release holds more than one book.

    Only what nothing explains is asked: a library title may say "Omnibus". At
    ``of_series``, "Trilogy" names the series of the one book.
    """

    unexplained = frozenset(left)
    for index, word in enumerate(words):
        named = index in unexplained
        if (
            named
            and word.text in _PACK_WORDS
            and not (index in of_series and word.text in _SERIES_WORDS)
        ):
            return index, index + 1
        after = words[index + 1].text if index + 1 < len(words) else ""
        if named and word.text in {"box", "boxed"} and after == "set":
            return index, index + 2
        if named and word.text == "complete":
            # "Complete Dune Series": nothing unknown stands between.
            end = next((i for i in range(index + 1, len(words)) if i in unexplained), len(words))
            for other in range(index + 1, min(end + 1, len(words))):
                if words[other].text in _COLLECTIONS:
                    return index, other + 1
        if (
            word.text in _VOLUME_PLURALS | _VOLUME_WORDS
            and (span := _book_range(words, index))
            and not unexplained.isdisjoint(range(*span))
        ):
            return span
    return None


def _in_range(words: Sequence[NameWord], positions: Iterable[int]) -> bool:
    """Whether one of these numbers begins or ends a range: ``1-6``."""

    return any(
        words[index].text.isdecimal()
        and words[index - 1].text.isdecimal()
        and _RANGE_GAP_RE.fullmatch(words[index].gap)
        for position in positions
        for index in (position, position + 1)
        if 0 < index < len(words)
    )


def _book_range(words: Sequence[NameWord], index: int) -> Span | None:
    """``Books 1-6``, ``Vol. 1 to 3`` or ``Books 1 & 2``, from its first word on."""

    first = _counted(words, index + 1)
    if first is None or not _NUMBER_SIGN_GAP_RE.fullmatch(words[index + 1].gap):
        return None
    position = first.end
    joined = position < len(words) and words[position].text in {"to", "through", "thru", "and"}
    last = _counted(words, position + joined)
    plural = words[index].text in _VOLUME_PLURALS
    gap_re = _RANGE_GAP_RE if plural else _CLOSE_RANGE_GAP_RE
    if (
        last is not None
        and last.value > first.value
        and (joined or gap_re.fullmatch(words[position].gap))
    ):
        return index, last.end
    return (index, first.end) if plural else None


def _one_part(words: Sequence[NameWord], left: Sequence[int]) -> Span | None:
    """Which words say that a release is one part of a book: ``CD 1``, ``1 of 2``."""

    unexplained = frozenset(left)
    for index, word in enumerate(words):
        if index in unexplained and _PART_RE.fullmatch(word.text):
            return index, index + 1
        named = word.text in _PART_WORDS
        start = index + named
        number = _counted(words, start)
        if number is None or (named and not _NUMBER_SIGN_GAP_RE.fullmatch(words[start].gap)):
            continue
        end = number.end
        if end < len(words) and words[end].text == "of" and (count := _counted(words, end + 1)):
            # "Book 1 of 6" counts the books of a series.
            if not named and index and words[index - 1].text in _VOLUME_WORDS:
                continue
            if count.value >= number.value:
                end = count.end
        elif not named:
            continue
        if not unexplained.isdisjoint(range(index, end)):
            return index, end
    return None
