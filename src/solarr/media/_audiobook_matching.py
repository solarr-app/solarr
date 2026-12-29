"""Which book a release name is, and whether to take it unasked.

The library's titles and authors are looked up in the name; a name is never
split into them. A wrong grab costs more than a refused one, which a person can
overrule.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from solarr_parser import Language, parse_languages

from ._audiobook_names import ReleaseName, name_parts, name_words, read_release_name

type Words = tuple[str, ...]
#: Where a phrase stands in a name: the first word and the one past the last.
type Span = tuple[int, int]

#: Explained only beside the book's own series position.
_VOLUME_WORDS = frozenset({"book", "vol", "volume"})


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


def _phrase(text: str) -> Words:
    """``text`` as matched: an inner ``and`` may be written ``&`` or left out."""

    return tuple(word for index, word in enumerate(name_words(text)) if not index or word != "and")


def _forms(text: str) -> set[Words]:
    """``text`` as a name may hold it: with or without a leading "The"."""

    words = _phrase(text)
    return {words, _without_the(words)} if words else set()


def _bindings(titles: Iterable[str]) -> tuple[frozenset[Words], dict[Words, str]]:
    """The phrases that name a book by these titles.

    First the whole ones: a title, or what stands before its bracket. Then what
    only stands before a subtitle, with the words it leaves out.
    """

    whole: set[Words] = set()
    short: dict[Words, str] = {}
    for title in titles:
        head = title.split("(", 1)[0]
        whole |= _forms(title) | _forms(head)
        start, _, subtitle = head.partition(":")
        if left := " ".join(name_words(subtitle)):
            short.update(dict.fromkeys(_forms(start), left))
    return frozenset(whole), {words: left for words, left in short.items() if words not in whole}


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
            )
            for binding in bindings:
                self._titles.setdefault(binding[0], set()).add(book.key)
            for asin in book.asins:
                self._asins.setdefault(asin, set()).add(book.key)

    def discover(self, name: ReleaseName) -> tuple[str, ...]:
        """The books a release found without a search can be."""

        words = _name(name)
        by_asin = self._asins.get(name.asin or "", set())
        found = set(by_asin)
        # How long the longest title of each book found by its title is.
        lengths: dict[str, int] = {}
        for key in {key for word in words for key in self._titles.get(word, ())}:
            if (runs := self._title_runs(key, words)) and (
                self._author_named(key, words) or self._author_stated(key, name)
            ):
                found.add(key)
                lengths[key] = max(map(len, runs))
        if len(found) > 1:
            if by_asin:
                found = set(by_asin)
            else:
                longest = max(lengths.values())
                found = {key for key in found if lengths[key] == longest}
            if len(found) > 1:
                found = {key for key in found if self.mismatch(key, name) is None}
        return tuple(key for key in self._books if key in found)

    def has_asin(self, asin: str) -> bool:
        return asin in self._asins

    def names(self, key: str, name: ReleaseName) -> bool:
        """Whether a release found for this book can be it: its title or ASIN."""

        return name.asin in self._books[key].book.asins or bool(self._title_runs(key, _name(name)))

    def mismatch(self, key: str, name: ReleaseName) -> str | None:
        indexed = self._books[key]
        book = indexed.book
        if name.asin in self._asins and name.asin not in book.asins:
            return "it states the ASIN of another recording"
        if None not in (name.abridged, book.abridged) and name.abridged != book.abridged:
            return "it is abridged" if name.abridged else "it is unabridged"
        if name.narrators and book.narrators and not self._narrator_shared(indexed, name):
            return f"it is read by {', '.join(name.narrators)}"
        # As above, a recording with no narrator on record is contradicted by none.
        named = self._named_recordings(key, _name(name)) if book.narrators else {}
        if named and key not in named:
            return f"it is read by {', '.join(dict.fromkeys(named.values()))}"
        language = parse_languages(book.language)[0] if book.language else Language.UNKNOWN
        languages = dict.fromkeys((*name.languages, *name.stated.languages))
        if languages and language is not Language.UNKNOWN and language not in languages:
            return f"it is in {', '.join(languages)}"
        return None

    def refusal(self, key: str, name: ReleaseName) -> str | None:
        indexed = self._books[key]
        book = indexed.book
        words = _name(name)
        if (disagreement := self._stated_otherwise(key, name)) is not None:
            return disagreement
        if not self._author_named(key, words) and not self._author_stated(key, name):
            return "the name does not say who wrote it"
        titles = self._title_runs(key, words)
        authors = [span for person in indexed.author_words for span in _person_runs(words, person)]
        narrators = [
            span for person in indexed.narrator_words for span in _person_runs(words, person)
        ]
        series = [span for phrase in _forms(book.series) for span in _runs(words, phrase)]
        title_spans = [span for spans in titles.values() for span in spans]
        covered = _positions(words, book.series_position)
        for start, end in (*title_spans, *authors, *narrators, *series):
            covered.update(range(start, end))
        years = {str(year) for year in book.years}
        left = [
            word.text
            for index, word in enumerate(name.words)
            if not word.explained and index not in covered and word.text not in years
        ]
        if left:
            return f"the name also says: {' '.join(left)}"
        if name.asin in book.asins:
            return None
        # "Dune Chronicles" names the series, not the book "Dune".
        others = (*authors, *narrators, *series)
        alone = [
            binding
            for binding, spans in titles.items()
            if any(
                not any(a <= start and end <= b and b - a > end - start for a, b in others)
                for start, end in spans
            )
        ]
        if not alone:
            return "the name does not give the title on its own"
        if all(binding in indexed.short for binding in alone):
            return f"the name leaves out: {indexed.short[max(alone, key=len)]}"
        if name.asin is not None:
            return "the name states another ASIN"
        if self._namesake(key, name, titles):
            return "the library has two recordings of this book; the name does not say which"
        return None

    def preference(self, key: str, name: ReleaseName) -> tuple[int, ...]:
        return (
            int(name.asin in self._books[key].book.asins),
            int(bool(name.narrators)),
            int(name.abridged is False),
        )

    def _title_runs(self, key: str, words: Words) -> dict[Words, list[Span]]:
        return {
            binding: spans
            for binding in self._books[key].bindings
            if (spans := _runs(words, binding))
        }

    def _author_named(self, key: str, words: Words) -> bool:
        return any(author <= frozenset(words) for author in self._books[key].authors)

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
        if name_words(stated.title) and not self._title_agrees(key, stated.title):
            return f"the indexer calls it {stated.title}"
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

    def _title_agrees(self, key: str, stated: str) -> bool:
        """Whether a title the indexer states is this book's and says nothing else of it.

        One that leaves the subtitle out agrees: the name is what must give it.
        """

        indexed = self._books[key]
        read = read_release_name(stated)
        if (
            read is None
            or self.mismatch(key, read) is not None
            or (read.asin is not None and read.asin not in indexed.book.asins)
        ):
            return False
        words = _name(read)
        others = [
            span
            for person in (*indexed.author_words, *indexed.narrator_words)
            for span in _person_runs(words, person)
        ]
        others += [span for form in _forms(indexed.book.series) for span in _runs(words, form)]
        titles = [span for spans in self._title_runs(key, words).values() for span in spans]
        if not any(
            not any(a <= start and end <= b and b - a > end - start for a, b in others)
            for start, end in titles
        ):
            return False
        covered = _positions(words, indexed.book.series_position)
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
        # Only the first of "read by A, B" is stated. An author named there is
        # more likely the byline than a second narrator.
        words = _name(name)
        after = next(
            (end for _, end in _runs(words, ("read", "by")) + _runs(words, ("narrated", "by"))),
            None,
        )
        return after is not None and any(
            _significant(person) not in indexed.authors and _person_runs(words[after:], person)
            for person in narrators
        )

    def _namesake(self, key: str, name: ReleaseName, titles: dict[Words, list[Span]]) -> bool:
        """Whether another recording of this title and author fits the name too."""

        return any(self.mismatch(other, name) is None for other in self._namesakes(key, titles))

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

    def _named_recordings(self, key: str, words: Words) -> dict[str, str]:
        """Which of the recordings of this title a narrator's full name stands for,
        each with that narrator.

        A name several of them share says nothing, and neither do words that
        are the title's or the author's.
        """

        namesakes = self._namesakes(key, self._title_runs(key, words))
        if not namesakes:
            return {}
        group = (key, *sorted(namesakes))
        taken = [
            span
            for one in group
            for spans in self._title_runs(one, words).values()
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
