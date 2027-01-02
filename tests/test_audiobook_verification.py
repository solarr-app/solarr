"""Whether a finished download is the requested audiobook, whole (ADR-0091)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from solarr.media import (
    AudiobookEdition,
    AudiobookModule,
    AudiobookRecord,
    ImportUnit,
    LibraryTarget,
    MediaItem,
    UnitCompleteness,
)
from solarr.media.info import AudioTrack, MediaFacts, read_probe

ROOT = Path("/downloads/release")
ASIN = "B002V1OF70"
OTHER_RECORDING = "B00OTHER00"
RUNTIME = 600  # minutes
SECONDS = RUNTIME * 60

COMPLETE = UnitCompleteness.COMPLETE
AMBIGUOUS = UnitCompleteness.AMBIGUOUS
INCOMPLETE = UnitCompleteness.INCOMPLETE


def _record(
    key: str,
    *,
    asin: str,
    runtime: int | None = RUNTIME,
    language: str = "english",
    abridged: bool | None = False,
    title: str = "",
    aliases: tuple[str, ...] = (),
) -> AudiobookRecord:
    target = LibraryTarget("audiobook", key)
    edition = AudiobookEdition(
        MediaItem(target, "default"),
        is_default=True,
        language=language,
        abridged=abridged,
        runtime_minutes=runtime,
        audible_asin=asin,
    )
    return AudiobookRecord(
        target, title or key.title(), aliases, 1965, (edition,), "Frank Herbert", asin=asin
    )


@dataclass
class Book:
    module: AudiobookModule
    items: tuple[MediaItem, ...]


def _book(
    *,
    runtime: int | None = RUNTIME,
    language: str = "english",
    abridged: bool | None = False,
    title: str = "",
    aliases: tuple[str, ...] = (),
) -> Book:
    record = _record(
        "dune",
        asin=ASIN,
        runtime=runtime,
        language=language,
        abridged=abridged,
        title=title,
        aliases=aliases,
    )
    other = _record("emma", asin=OTHER_RECORDING)
    module = AudiobookModule("audiobook", (record, other))
    return Book(module, module.expand(record.target))


def _facts(
    seconds: float,
    tags: Mapping[str, str] | None = None,
    *,
    codec: str = "mp3",
    bitrate: int = 64_000,
    language: str = "",
) -> MediaFacts:
    return MediaFacts(
        codec,
        seconds,
        None,
        (AudioTrack(codec, bitrate=bitrate, language=language),),
        tags=tuple((tags or {}).items()),
    )


def _download(
    names: Sequence[str],
    tags: Mapping[str, Mapping[str, str]] | None = None,
    *,
    seconds: float = SECONDS,
    unread: Sequence[str] = (),
) -> tuple[list[Path], dict[Path, MediaFacts]]:
    files = [ROOT / name for name in names]
    facts = {
        ROOT / name: _facts(seconds / len(names), (tags or {}).get(name))
        for name in names
        if name not in unread
    }
    return files, facts


def _settle(book: Book, files: list[Path], facts: Mapping[Path, MediaFacts]) -> ImportUnit:
    unit = book.module.settle_units(book.items, files, facts)
    assert unit is not None
    assert sorted(part.source for part in unit.parts) == sorted(files)
    return unit


def _order(unit: ImportUnit) -> list[str]:
    assert [part.position for part in unit.parts] == list(range(1, len(unit.parts) + 1))
    return [part.source.relative_to(ROOT).as_posix() for part in unit.parts]


def _numbered(numbers: Sequence[int], folder: str = "") -> list[str]:
    return [f"{folder}{number:02} - Dune.mp3" for number in numbers]


REFUSED: dict[str, tuple[list[str], dict[str, dict[str, str]], str]] = {
    "gap": (_numbered([1, 3]), {}, "chapter 2 is missing"),
    "39 of 40": (
        _numbered(range(1, 40)),
        {name: {"track": f"{n}/40"} for n, name in enumerate(_numbered(range(1, 40)), 1)},
        "it states 40 tracks, but has 39",
    ),
    "39 of 40 by name": (
        [f"Dune {n:02} of 40.mp3" for n in range(1, 40)],
        {},
        "part 40 of 40 is missing",
    ),
    "part 1 of 2 alone": (["Dune - Part 1 of 2.m4b"], {}, "part 2 of 2 is missing"),
    "disc 1 of 2": (["Dune.m4b"], {"Dune.m4b": {"disc": "1/2"}}, "it states 2 discs, but has 1"),
    "disc total": (
        ["Dune.m4b"],
        {"Dune.m4b": {"disc": "1", "disc_total": "2"}},
        "it states 2 discs, but has 1",
    ),
    "track total": (
        ["Dune.m4b"],
        {"Dune.m4b": {"track": "1", "track_total": "3"}},
        "it states 3 tracks, but has 1",
    ),
    "disc 1 and 3": (
        ["CD1/01 - Dune.mp3", "CD3/01 - Dune.mp3"],
        {},
        "disc 2 is missing",
    ),
    "a chapter of one disc": (
        ["CD1/01.mp3", "CD1/02.mp3", "CD2/01.mp3", "CD2/03.mp3"],
        {},
        "chapter 2 of disc 2 is missing",
    ),
    "a disc numbered anew": (
        ["1-01.mp3", "1-02.mp3", "2-02.mp3"],
        {},
        "chapter 1 of disc 2 is missing",
    ),
    "each file a whole set": (
        _numbered([1, 2]),
        {n: {"track": "1/1"} for n in _numbered([1, 2])},
        "it states 1 track, but has 2",
    ),
    "duplicate": (["01 - Dune.mp3", "01 - Dune.flac"], {}, "chapter 1 appears twice"),
    "duplicate tags": (
        _numbered([1, 2, 3]),
        {n: {"track": t} for n, t in zip(_numbered([1, 2, 3]), "122", strict=True)},
        "chapter 2 appears twice",
    ),
    "two names": (["Book A.mp3", "Book B.mp3"], {}, "it may hold more than one book"),
    "two books m4b": (["Book A.m4b", "Book B.m4b"], {}, "it may hold more than one book"),
    "two folders": (["Book A/01.mp3", "Book B/02.mp3"], {}, "it may hold more than one book"),
    "two volumes": (
        ["Volume 1/01.mp3", "Volume 2/02.mp3"],
        {},
        "it may be one volume of several",
    ),
    "one volume": (["Vol 2/CD1/01.mp3"], {}, "it may be one volume of several"),
    "two albums": (
        _numbered([1, 2]),
        {"01 - Dune.mp3": {"album": "Dune"}, "02 - Dune.mp3": {"album": "Emma"}},
        "it may hold more than one book",
    ),
    "two series books": (
        _numbered([1, 2]),
        {
            "01 - Dune.mp3": {"album": "Dune, Book 1"},
            "02 - Dune.mp3": {"album": "Dune, Book 2"},
        },
        "it may hold more than one book",
    ),
    "two asins": (
        _numbered([1, 2]),
        {"01 - Dune.mp3": {"asin": ASIN}, "02 - Dune.mp3": {"asin": "0441013597"}},
        "it may hold more than one book",
    ),
    "a loose file beside discs": (
        ["CD1/01.mp3", "CD2/01.mp3", "Bonus.mp3"],
        {},
        "it is not clear which disc each file is on",
    ),
    "mixed formats of one name": (
        ["Dune.m4b", "01 - Dune.mp3"],
        {},
        "the files do not say what order they go in",
    ),
}


def _tagged(names: Sequence[str], **tags: str) -> dict[str, dict[str, str]]:
    return {name: dict(tags) for name in names}


def _ordered(names: Sequence[str], **tags: str) -> dict[str, dict[str, str]]:
    return {name: {"track": str(number), **tags} for number, name in enumerate(names, 1)}


SAGA = ["Dune.m4b", "Dune Messiah.m4b"]
CD_OF_10 = [f"CD1/Dune {n:02} of 10.mp3" for n in range(1, 11)] + [
    f"CD2/Dune {n:02} of 10.mp3" for n in range(1, 10)
]
HALVES = ["Dune 1 of 2.mp3", "Dune 2 of 2.mp3"]
IN_HALF = ["Dune Part 1 of 2/01 of 02.mp3", "Dune Part 1 of 2/02 of 02.mp3"]
CREDITS = ["00 - Opening Credits.mp3", *_numbered(range(1, 40))]
ONE_PART = "this may be one part of the book"
MORE_BOOKS = "it may hold more than one book"

REFUSED |= {
    "two m4b books of one album": (SAGA, _ordered(SAGA, album="Dune Saga"), MORE_BOOKS),
    "two m4b books without an album": (SAGA, _ordered(SAGA), MORE_BOOKS),
    "an m4b book beside another's mp3": (
        ["Dune.m4b", "Dune Messiah.mp3"],
        _ordered(["Dune.m4b", "Dune Messiah.mp3"], album="Dune Saga"),
        MORE_BOOKS,
    ),
    "one disc short of its count": (CD_OF_10, {}, "part 10 of 10 is missing"),
    "half an album": (
        HALVES,
        _tagged(HALVES, album="Dune (Part 1 of 2)"),
        "part 2 of 2 is missing",
    ),
    "half a folder": (IN_HALF, {}, "part 2 of 2 is missing"),
    "a disc count met by tracks": (
        ["CD 1 of 2 - 01 of 02.mp3", "CD 1 of 2 - 02 of 02.mp3"],
        {},
        "part 2 of 2 is missing",
    ),
    "a book total met across discs": (
        [f"CD1/{n:02}.mp3" for n in range(1, 8)] + [f"CD2/{n:02}.mp3" for n in range(1, 4)],
        {
            name: {"track": f"{int(name[-6:-4])}/10"}
            for name in [f"CD1/{n:02}.mp3" for n in range(1, 8)]
            + [f"CD2/{n:02}.mp3" for n in range(1, 4)]
        },
        "it states 10 tracks, but has 10",
    ),
    "credits in place of the last chapter": (
        CREDITS,
        {name: {"track": f"{number}/40"} for number, name in enumerate(CREDITS)},
        "it states 40 tracks, but has 40",
    ),
    "the other total of a track": (
        ["Dune.m4b"],
        {"Dune.m4b": {"track": "1/1", "track_total": "3"}},
        "it states 3 tracks, but has 1",
    ),
    "two volumes by album": (
        _numbered([1, 2]),
        {"01 - Dune.mp3": {"album": "Dune Vol 1"}, "02 - Dune.mp3": {"album": "Dune Vol 2"}},
        MORE_BOOKS,
    ),
    "series of which one": (["Dune Chronicles 1 of 6.m4b"], {}, "part 2 of 6 is missing"),
    "a lone second part": (["Dune - Part 2.m4b"], {}, ONE_PART),
    "a lone second CD": (["Dune CD2.mp3"], {}, ONE_PART),
    "a lone second disc folder": (["CD2/Dune.mp3"], {}, ONE_PART),
    "a lone disc tag": (["Dune.m4b"], {"Dune.m4b": {"disc": "2"}}, ONE_PART),
    "a lone album part": (["Dune.m4b"], {"Dune.m4b": {"album": "Dune, Disc 3"}}, ONE_PART),
}


HALF_OF_TWO = [f"Dune 1 of 2 - {n:02} of 02.mp3" for n in (1, 2)]
ONE_OF_THREE = [f"Dune 1 of 3 - {n:02} of 03.mp3" for n in (1, 2, 3)]
IN_A_DISC = [f"CD1/{name}" for name in HALF_OF_TWO]
SAGA_BRACKETS = ["Saga [Dune].m4b", "Saga [Dune Messiah].m4b"]
SERIES = ["01 - Dune.mp3", "02 - Dune.mp3"]

REFUSED |= {
    "half a book of two chapters": (HALF_OF_TWO, {}, "part 2 of 2 is missing"),
    "a third of a book": (ONE_OF_THREE, {}, "part 2 of 3 is missing"),
    "half a book in a disc folder": (IN_A_DISC, {}, "part 2 of 2 is missing"),
    "books named in brackets": (SAGA_BRACKETS, _ordered(SAGA_BRACKETS, album="Saga"), MORE_BOOKS),
    "half a book by its title tag": (
        ["Dune.m4b"],
        {"Dune.m4b": {"title": "Dune (Part 1 of 2)"}},
        "part 2 of 2 is missing",
    ),
    "series albums": (
        SERIES,
        {name: {"album": f"Saga Book ({n} of 2)"} for n, name in enumerate(SERIES, 1)},
        MORE_BOOKS,
    ),
}


#: A count after ``#`` or a title's "Book" that numbers the files themselves.
COUNTED = {
    "hash": "Dune #{:02} of 40.mp3",
    "hash and underscores": "Dune_#{:02}_of_40.mp3",
    "track": "Dune - Track #{:02} of 40.mp3",
    "chapter": "Dune Chapter #{} of 40.mp3",
    "a title ending in book": "The Jungle Book ({:02} of 40).mp3",
}
AUDIO_BOOK = ["01 - Dune.mp3", "02 - Dune.mp3"]
MARKED = ["01 - Dune [Prologue].m4b", "02 - Dune [Arrakis].m4b"]
IDENTIFIED = [f"Dune [{ASIN}] - {n:02}.m4b" for n in (1, 2)]

REFUSED |= {
    f"39 of 40 counted by {case}": (
        [name.format(number) for number in range(1, 40)],
        {},
        "part 40 of 40 is missing",
    )
    for case, name in COUNTED.items()
}
REFUSED["one of a series by its hash"] = (["Dune #1 of 6.m4b"], {}, "part 2 of 6 is missing")


@pytest.mark.parametrize("runtime", [RUNTIME, None])
@pytest.mark.parametrize("case", REFUSED)
def test_gap_duplicate_or_second_book_is_never_one_complete_book(
    case: str, runtime: int | None
) -> None:
    names, tags, reason = REFUSED[case]
    files, facts = _download(names, tags)

    unit = _settle(_book(runtime=runtime), files, facts)

    assert (unit.completeness, unit.reason) == (AMBIGUOUS, reason)


FORTY = _numbered(range(1, 41))
TWO_DISCS = [f"{disc}-{track:02} Dune.mp3" for disc in (1, 2) for track in (1, 2, 3)]
RUNNING = ["01.mp3", "02.mp3", "03.mp3", "04.mp3"]
FOLDERS = ["CD1/01.mp3", "CD1/02.mp3", "CD2/01.mp3", "CD2/02.mp3"]


def _discs(names: Sequence[str], tracks: Sequence[str], discs: str) -> dict[str, dict[str, str]]:
    return {
        name: {"disc": disc, "track": track}
        for name, track, disc in zip(names, tracks, discs, strict=True)
    }


SIDE = ["1-01 Arrival.mp3", "1-02 Spice.mp3"]
BOOK_SIDE = ["Dune 1 - 01 - Arrival.mp3", "Dune 1 - 02 - Spice.mp3"]
SIDES = ["1-01 Arrival.mp3", "1-02 Spice.mp3", "2-01 Muad'Dib.mp3"]
#: Named apart or kept apart, so only the runtime or an album joins them.
NEEDS_RUNTIME = {
    "Disc 1/Dune.m4b",
    "01 - Dune [Prologue].m4b",
    f"Dune [{ASIN}] - 02.m4b",
    "Dune 1.m4b",
    "Prologue.mp3",
    "00 - Opening Credits.mp3",
    "01 - Catch 22.mp3",
    "1-01 Arrival.mp3",
    "Dune 1 - 01 - Arrival.mp3",
}


@pytest.mark.parametrize("runtime", [RUNTIME, None])
@pytest.mark.parametrize(
    "names,tags,order",
    [
        (SIDE, {}, SIDE),
        (BOOK_SIDE, {}, BOOK_SIDE),
        (SIDES, {}, SIDES),
        (["Dune.Book.1.of.6.m4b"], {}, ["Dune.Book.1.of.6.m4b"]),
        (["Dune (Book #1 of 6).m4b"], {}, ["Dune (Book #1 of 6).m4b"]),
        (["Dune Vol. 2 of 3.m4b"], {}, ["Dune Vol. 2 of 3.m4b"]),
        (["Dune Books 1 of 6.m4b"], {}, ["Dune Books 1 of 6.m4b"]),
        (["Dune Bk 1 of 6.m4b"], {}, ["Dune Bk 1 of 6.m4b"]),
        (
            AUDIO_BOOK,
            {n: {"album": f"Dune Audio Book ({i} of 2)"} for i, n in enumerate(AUDIO_BOOK, 1)},
            AUDIO_BOOK,
        ),
        (MARKED, {}, MARKED),
        (IDENTIFIED, {}, IDENTIFIED),
        (IDENTIFIED[:1], {}, IDENTIFIED[:1]),
        ([f"Dune_{ASIN}.m4b"], {}, [f"Dune_{ASIN}.m4b"]),
        *(
            (names, {}, names)
            for names in (
                [name.format(number) for number in range(1, 41)] for name in COUNTED.values()
            )
        ),
        (["Dune Book (1 of 6).m4b"], {}, ["Dune Book (1 of 6).m4b"]),
        (["Dune Book [1 of 6].m4b"], {}, ["Dune Book [1 of 6].m4b"]),
        (["Dune - Part 1.m4b"], {}, ["Dune - Part 1.m4b"]),
        (
            ["CD1/01 of 04.mp3", "CD1/02 of 04.mp3", "CD2/03 of 04.mp3", "CD2/04 of 04.mp3"],
            {},
            ["CD1/01 of 04.mp3", "CD1/02 of 04.mp3", "CD2/03 of 04.mp3", "CD2/04 of 04.mp3"],
        ),
        (
            ["CD1/01 of 02.mp3", "CD1/02 of 02.mp3", "CD2/01 of 02.mp3", "CD2/02 of 02.mp3"],
            {},
            ["CD1/01 of 02.mp3", "CD1/02 of 02.mp3", "CD2/01 of 02.mp3", "CD2/02 of 02.mp3"],
        ),
        (FORTY, {}, FORTY),
        (TWO_DISCS, {}, TWO_DISCS),
        (RUNNING, _discs(RUNNING, "1212", "1122"), RUNNING),
        (RUNNING, _discs(RUNNING, "1234", "1122"), RUNNING),
        (FOLDERS, _discs(FOLDERS, "1212", "1111"), FOLDERS),
        (
            ["CD1/01.mp3", "CD1/02.mp3", "CD2/03.mp3", "CD2/04.mp3"],
            {},
            ["CD1/01.mp3", "CD1/02.mp3", "CD2/03.mp3", "CD2/04.mp3"],
        ),
        (["CD1/01.mp3", "CD2/02.mp3"], {}, ["CD1/01.mp3", "CD2/02.mp3"]),
        (["Disc 1/Dune.m4b", "Disc 2/Dune.m4b"], {}, ["Disc 1/Dune.m4b", "Disc 2/Dune.m4b"]),
        (
            ["a/01.mp3", "a/02.mp3"],
            {"a/01.mp3": {"album": "Dune - Part 1"}, "a/02.mp3": {"album": "Dune - Part 2"}},
            ["a/01.mp3", "a/02.mp3"],
        ),
        (["Dune 1.m4b", "Dune 2.m4b"], {}, ["Dune 1.m4b", "Dune 2.m4b"]),
        (
            ["Epilogue.mp3", "Prologue.mp3"],
            {"Epilogue.mp3": {"track": "2"}, "Prologue.mp3": {"track": "1"}},
            ["Prologue.mp3", "Epilogue.mp3"],
        ),
        (
            ["00 - Opening Credits.mp3", "01 - Dune.mp3"],
            {},
            ["00 - Opening Credits.mp3", "01 - Dune.mp3"],
        ),
        (_numbered([1, 2]), {n: {"track": "1"} for n in _numbered([1, 2])}, _numbered([1, 2])),
        (["Dune.m4b"], {"Dune.m4b": {"track": "1/1", "disc": "1/1"}}, ["Dune.m4b"]),
        (
            ["01 - Catch 22.mp3", "02 - The 39 Steps.mp3"],
            {},
            ["01 - Catch 22.mp3", "02 - The 39 Steps.mp3"],
        ),
        (["Part 1 of 2.mp3", "Part 2 of 2.mp3"], {}, ["Part 1 of 2.mp3", "Part 2 of 2.mp3"]),
    ],
)
def test_real_layouts_are_one_book_in_order(
    names: list[str], tags: dict[str, dict[str, str]], order: list[str], runtime: int | None
) -> None:
    files, facts = _download(names, tags)

    unit = _settle(_book(runtime=runtime), files, facts)

    if runtime is None and NEEDS_RUNTIME & set(names):
        assert (unit.completeness, unit.reason) == (AMBIGUOUS, "it may hold more than one book")
        return
    assert (unit.completeness, unit.reason, _order(unit)) == (COMPLETE, "", order)
    assert unit.representative == ROOT / order[0]


CHAPTERS = ["01 - The Desert.mp3", "02 - The Spice.mp3"]


def test_titled_chapters_need_a_shared_album_or_the_runtime() -> None:
    files, facts = _download(CHAPTERS)
    assert _settle(_book(), files, facts).completeness is COMPLETE

    unsure = _settle(_book(runtime=None), files, facts)
    assert (unsure.completeness, unsure.reason) == (AMBIGUOUS, "it may hold more than one book")

    files, facts = _download(CHAPTERS, {name: {"album": "Dune"} for name in CHAPTERS})
    assert _settle(_book(runtime=None), files, facts).completeness is COMPLETE

    files, facts = _download(CHAPTERS, seconds=SECONDS * 2)
    assert _settle(_book(), files, facts).completeness is AMBIGUOUS


def test_an_unread_part_leaves_an_undecided_unit_incomplete() -> None:
    book = _book()
    files, facts = _download(CHAPTERS, unread=CHAPTERS[1:])
    unit = _settle(book, files, facts)
    assert (unit.completeness, unit.reason) == (INCOMPLETE, "1 of 2 files could not be read")

    files, facts = _download(_numbered([1, 3]), unread=_numbered([1, 3]))
    unit = _settle(book, files, facts)
    assert (unit.completeness, unit.reason) == (INCOMPLETE, "2 of 2 files could not be read")

    # Names alone number these; verifying still calls them unproven.
    files, facts = _download(FORTY, unread=FORTY[:2])
    assert _settle(book, files, facts).completeness is COMPLETE


@pytest.mark.parametrize(
    "title,name", [("Henry IV, Part 2", "Henry IV, Part 2.m4b"), ("Dune CD 2", "Dune CD2.mp3")]
)
def test_a_part_number_in_the_editions_title_is_its_own(title: str, name: str) -> None:
    book = _book(title=title)
    files, facts = _download([name], {name: {"album": title, "disc": "2"}})

    assert _settle(book, files, facts).completeness is COMPLETE


@pytest.mark.parametrize("runtime", [RUNTIME, None])
@pytest.mark.parametrize("count", ["[1 of 2]", "(1 of 2)"])
def test_a_series_word_in_the_editions_title_counts_no_series(
    count: str, runtime: int | None
) -> None:
    book = _book(title="The Jungle Book", runtime=runtime)
    files, facts = _download([f"The Jungle Book {count}.m4b"])

    unit = _settle(book, files, facts)

    assert (unit.completeness, unit.reason) == (AMBIGUOUS, "part 2 of 2 is missing")


@pytest.mark.parametrize("runtime", [RUNTIME, None])
def test_a_series_label_in_a_subtitle_is_no_word_of_the_title(runtime: int | None) -> None:
    alias = "The Way of Kings: The Stormlight Archive, Book 1"
    book = _book(title="The Way of Kings", aliases=(alias,), runtime=runtime)
    stated = "The Way of Kings (Book 1 of 5)"
    chapters = [f"{stated}/{number:02}.mp3" for number in range(1, 41)]

    for names, tags in (
        ([f"{stated}.m4b"], {}),
        (chapters, {name: {"album": stated} for name in chapters}),
    ):
        files, facts = _download(names, tags)

        unit = _settle(book, files, facts)

        assert (unit.completeness, unit.reason) == (COMPLETE, "")


@pytest.mark.parametrize("runtime", [RUNTIME, None])
def test_a_series_label_leaves_the_titles_own_series_word(runtime: int | None) -> None:
    alias = "The Jungle Book: The Mowgli Stories, Book 1"
    book = _book(title="The Jungle Book", aliases=(alias,), runtime=runtime)
    files, facts = _download(["The Jungle Book (1 of 2).m4b"])

    unit = _settle(book, files, facts)

    assert (unit.completeness, unit.reason) == (AMBIGUOUS, "part 2 of 2 is missing")


def test_abridged_in_the_editions_title_is_no_statement() -> None:
    book = _book(title="The Abridged History")

    plain = _facts(SECONDS, {"album": "The Abridged History"})
    stated = _facts(SECONDS, {"album": "The Abridged History (Abridged)"})

    assert _verify(book, [plain])[1] is None
    assert _verify(book, [stated])[1] == "it is tagged abridged"


def test_files_that_are_not_audio_are_no_parts() -> None:
    book = _book()
    files, facts = _download(["Dune.m4b"])

    unit = book.module.settle_units(
        book.items, [*files, ROOT / "cover.jpg", ROOT / "Dune.pdf"], facts
    )

    assert unit is not None
    assert [part.source for part in unit.parts] == files
    assert book.module.settle_units(book.items, [ROOT / "cover.jpg"], {}) is None


def _verify(
    book: Book, facts: Sequence[MediaFacts], release: str | None = None, suffix: str = "mp3"
) -> tuple[str | None, str | None, str | None]:
    files = [ROOT / f"{number:02}.{suffix}" for number in range(1, len(facts) + 1)]
    probed = {path: one for path, one in zip(files, facts, strict=True)}
    unit = book.module.settle_units(book.items, files, probed)
    assert unit is not None
    verdict = book.module.verify_unit(book.items, unit, probed, release)
    return verdict.quality, verdict.refusal, verdict.unproven


@pytest.mark.parametrize(
    "percent,refusal",
    [
        (89, "it runs 8 h 54 min, the book 10 h 0 min; it may be abridged or incomplete"),
        (90, None),
        (110, None),
        (
            111,
            (
                "it runs 11 h 6 min, the book 10 h 0 min; "
                "it may be another recording or hold more than this book"
            ),
        ),
    ],
)
def test_runtime_limits(percent: int, refusal: str | None) -> None:
    part = _facts(SECONDS * percent / 200)

    assert _verify(_book(), [part, part]) == ("mp3-low", refusal, None)


@pytest.mark.parametrize("runtime", [None, 0])
def test_an_unknown_runtime_is_not_checked(runtime: int | None) -> None:
    assert _verify(_book(runtime=runtime), [_facts(60)]) == ("mp3-low", None, None)


def test_a_part_without_a_duration_is_unproven() -> None:
    quality, refusal, unproven = _verify(_book(), [_facts(SECONDS), _facts(0)])

    assert (quality, refusal, unproven) == (
        "mp3-low",
        None,
        "1 of 2 files could not be read; check that ffprobe works",
    )


@pytest.mark.parametrize(
    "asin,percent,accepted",
    [
        (ASIN, 100, True),
        (OTHER_RECORDING, 100, False),
        ("B00UNKNOWN", 100.5, True),
        ("B00UNKNOWN", 102, False),
        ("0441013597", 102, False),
        ("not an asin", 102, True),
    ],
)
def test_the_asin_of_the_files(asin: str, percent: float, accepted: bool) -> None:
    _quality, refusal, _unproven = _verify(
        _book(), [_facts(SECONDS * percent / 100, {"asin": asin})]
    )

    assert refusal == (None if accepted else f"it is tagged as another recording (ASIN {asin})")


def test_an_unknown_asin_needs_a_known_runtime() -> None:
    _quality, refusal, _unproven = _verify(
        _book(runtime=None), [_facts(SECONDS, {"asin": "B00UNKNOWN"})]
    )

    assert refusal == "it is tagged as another recording (ASIN B00UNKNOWN)"


def test_an_unread_part_leaves_an_unknown_asin_unproven() -> None:
    parts = [_facts(SECONDS, {"asin": "B00UNKNOWN"}), _facts(0)]

    _quality, refusal, unproven = _verify(_book(runtime=None), parts)

    assert (refusal, unproven) == (None, "1 of 2 files could not be read; check that ffprobe works")


@pytest.mark.parametrize(
    "edition,stated,refusal",
    [
        ("german", ["deu", "ger"], None),
        ("english", ["deu", "ger"], "it is in german"),
        ("english", ["eng", "und", ""], None),
        ("german", ["eng"], "it is in english"),
        ("german", ["und", ""], None),
        ("german", ["eng", "deu"], None),
        ("", ["deu"], None),
    ],
)
def test_the_language_of_the_files(edition: str, stated: list[str], refusal: str | None) -> None:
    parts = [_facts(SECONDS / len(stated), language=code) for code in stated]

    assert _verify(_book(language=edition), parts)[1] == refusal


@pytest.mark.parametrize(
    ("edition", "stream_language", "tag_language", "refusal"),
    [
        ("english", "und", "German", "it is in german"),
        ("english", "", "German", "it is in german"),
        ("german", "und", "English", "it is in english"),
        ("english", "und", "English", None),
        ("german", "und", "de", None),
        ("english", "und", "de_DE", "it is in german"),
        ("english", "und", "Klingon", None),
        ("english", "und", "und", None),
        # Explicit non-und stream language takes precedence over a conflicting container tag.
        ("english", "eng", "German", None),
        ("german", "eng", "German", "it is in english"),
    ],
)
def test_the_language_falls_back_to_container_tags_when_stream_is_und(
    edition: str, stream_language: str, tag_language: str, refusal: str | None
) -> None:
    part = _facts(SECONDS, {"language": tag_language}, language=stream_language)

    assert _verify(_book(language=edition), [part])[1] == refusal


def test_probed_m4b_with_und_stream_and_container_language_is_verified() -> None:
    german_m4b = read_probe(
        {
            "format": {
                "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
                "duration": str(SECONDS),
                "tags": {"LANGUAGE": "German"},
            },
            "streams": [
                {
                    "index": 0,
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "bit_rate": "64000",
                    "tags": {"language": "und"},
                }
            ],
        }
    )

    assert _verify(_book(language="english"), [german_m4b], suffix="m4b")[1] == "it is in german"
    assert _verify(_book(language="german"), [german_m4b], suffix="m4b")[1] is None


@pytest.mark.parametrize(
    "tag,value,abridged,refused",
    [
        ("album", "Dune (Abridged)", False, True),
        ("title", "Dune - abridged", False, True),
        ("album", "Dune (Unabridged)", False, False),
        ("album", "Dune, Un-abridged", False, False),
        ("album", "Dune (Abridged)", True, False),
        ("album", "Dune (Abridged)", None, False),
    ],
)
def test_abridgement_of_the_files(
    tag: str, value: str, abridged: bool | None, refused: bool
) -> None:
    refusal = _verify(_book(abridged=abridged), [_facts(SECONDS, {tag: value})])[1]

    assert refusal == ("it is tagged abridged" if refused else None)


def test_quality_goes_by_codec_and_the_lowest_part() -> None:
    low = _facts(SECONDS / 2, bitrate=64_000)
    high = _facts(SECONDS / 2, bitrate=192_000)
    aac = _facts(SECONDS, codec="aac", bitrate=128_000)

    assert _verify(_book(), [high, low], "flac")[0] == "mp3-low"
    assert _verify(_book(), [high, high], "flac")[0] == "mp3-high"
    assert _verify(_book(), [replace(low, duration_seconds=SECONDS)], suffix="m4b")[0] == "mp3-low"
    assert _verify(_book(), [aac], suffix="m4b")[0] == "m4b-high"
    assert _verify(_book(), [aac], suffix="m4a")[0] == "aac-standard"


@pytest.mark.parametrize(
    "release,quality",
    [("m4b-high", None), ("unknown", "mp3-standard"), (None, "mp3-standard")],
)
def test_without_a_probe_the_name_decides(release: str | None, quality: str | None) -> None:
    book = _book()
    files = [ROOT / "Dune.mp3"]
    unit = _settle(book, files, {})

    verdict = book.module.verify_unit(book.items, unit, {}, release)

    assert unit.completeness is COMPLETE
    assert (verdict.quality, verdict.refusal) == (quality, None)
    assert verdict.unproven == "1 of 1 files could not be read; check that ffprobe works"


def test_the_parts_that_were_read_outrank_the_name() -> None:
    book = _book()
    files = [ROOT / "01.mp3", ROOT / "02.mp3"]
    facts = {files[0]: _facts(SECONDS / 2)}
    unit = _settle(book, files, facts)

    verdict = book.module.verify_unit(book.items, unit, facts, "flac")

    assert verdict.quality == "mp3-low"
    assert verdict.unproven == "1 of 2 files could not be read; check that ffprobe works"
