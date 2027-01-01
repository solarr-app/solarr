"""Which audiobook a release name is, and whether it is taken unasked."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from solarr.acquisition.availability import AvailabilityGate
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.media import (
    AudiobookEdition,
    AudiobookModule,
    AudiobookRecord,
    ClaimCoordinator,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
)
from solarr_plugin_api import Release

from . import test_audiobook_host as host

TODAY = date(2026, 6, 1)


def _book(
    key: str = "dune",
    title: str = "Dune",
    *,
    author: str = "Frank Herbert",
    narrator: str = "Scott Brick",
    language: str = "english",
    abridged: bool | None = False,
    series: str = "",
    position: str = "",
    aliases: tuple[str, ...] = (),
    asin: str | None = None,
    released: date | None = date(2007, 1, 2),
) -> AudiobookRecord:
    target = LibraryTarget("audiobook", key)
    edition = AudiobookEdition(
        MediaItem(target, "default"),
        is_default=True,
        language=language,
        abridged=abridged,
        release_date=released,
        audible_asin=asin,
        narrators=(narrator,) if narrator else (),
    )
    return AudiobookRecord(
        target,
        title,
        aliases,
        1965,
        (edition,),
        author=author,
        narrator=narrator,
        series=series,
        series_position=position,
        asin=asin,
        abridged=abridged,
        release_date=released,
    )


DUNE = _book(series="Dune Chronicles", position="1", asin="B002V1OF70")
MESSIAH = _book(
    "messiah", "Dune Messiah", series="Dune Chronicles", position="2", asin="B002V8MATE"
)


def _module(*books: AudiobookRecord) -> AudiobookModule:
    return AudiobookModule("audiobook", books)


def _discovered(module: AudiobookModule, name: str) -> list[str]:
    claims = ClaimCoordinator((module,)).resolve(name)
    return sorted(claim.target.key for claim in claims)


def _scoped(module: AudiobookModule, name: str, key: str = "dune") -> MediaClaim | None:
    claims = ClaimCoordinator((module,)).resolve(name, scope=(LibraryTarget("audiobook", key),))
    return next(iter(claims), None)


def _refusal(module: AudiobookModule, name: str, key: str = "dune") -> str | None:
    claim = _scoped(module, name, key)
    assert claim is not None, name
    return module.claim_refusal(claim, frozenset(claim.items), TODAY)


def _mismatch(module: AudiobookModule, name: str, key: str = "dune") -> str | None:
    claim = _scoped(module, name, key)
    assert claim is not None, name
    return module.claim_mismatch(claim, frozenset(claim.items))


def test_discovered_release_needs_title_and_author_or_asin() -> None:
    module = _module(DUNE, MESSIAH)

    assert _discovered(module, "Dune by Frank Herbert [M4B]") == ["dune"]
    assert _discovered(module, "Frank Herbert - Dune [M4B]") == ["dune"]
    assert _discovered(module, "Dune [M4B]") == []
    assert _discovered(module, "Dune: House Atreides by Brian Herbert [M4B]") == []
    assert _discovered(module, "B002V1OF70 [M4B]") == ["dune"]
    assert _scoped(module, "Dune [M4B]") is not None
    assert _refusal(module, "Dune [M4B]") == "the name does not say who wrote it"


def test_the_longest_title_wins_between_two_books() -> None:
    module = _module(DUNE, MESSIAH)

    assert _discovered(module, "Dune Messiah by Frank Herbert [M4B]") == ["messiah"]


@pytest.mark.parametrize(
    ("name", "left"),
    [
        ("Dune Messiah by Frank Herbert [M4B]", "messiah"),
        ("Dune: Messiah by Frank Herbert", "messiah"),
        ("Frank Herbert - Dune-Messiah", "messiah"),
        ("Dune 1-6 by Frank Herbert", "6"),
        ("Dune Saga Books by Frank Herbert", "saga books"),
        ("Dune (Dune Chronicles, Book 2) by Frank Herbert", "book 2"),
        ("Dune Complete by Frank Herbert", "complete"),
    ],
)
def test_automatic_grab_needs_every_word_explained(name: str, left: str) -> None:
    assert _refusal(_module(DUNE), name) == f"the name also says: {left}"


@pytest.mark.parametrize(
    "name",
    [
        "Frank Herbert - Dune MP3 CD 2007",
        "Frank Herbert - Dune - MP3 CD - 2007",
        "Frank Herbert - Dune (MP3 CD 2007)",
        "Frank Herbert - Dune - Unabridged CD 2007 MP3",
        "Frank Herbert - Dune (2007) MP3 CD 64 kbps",
        "Frank Herbert - Dune (2007) [CD 64 kbps MP3]",
    ],
)
def test_a_year_or_a_bitrate_after_cd_numbers_no_disc(name: str) -> None:
    assert _refusal(_module(DUNE), name) is None


@pytest.mark.parametrize(
    "name",
    ["Frank Herbert - Dune MP3 CD 1", "Frank Herbert - Dune MP3 CD 1 of 2"],
)
def test_one_disc_of_a_series_first_book_is_not_taken_for_it(name: str) -> None:
    assert _refusal(_module(DUNE), name) is not None


@pytest.mark.parametrize(
    "name",
    [
        "Frank Herbert - Dune Chronicles 01 - Dune (Unabridged) [MP3] [64 Kbps]",
        "Frank Herbert - Dune (Dune Chronicles, Book 1) [M4B]",
        "Frank Herbert - Dune (2007) {Scott Brick} [M4B]",
        "Herbert, Frank - Dune (1965)",
    ],
)
def test_a_fully_explained_name_is_accepted(name: str) -> None:
    assert _refusal(_module(DUNE), name) is None
    assert _discovered(_module(DUNE), name) == ["dune"]


def test_a_series_name_alone_is_not_the_book_of_the_same_word() -> None:
    assert _refusal(_module(DUNE), "Frank Herbert - Dune Chronicles [M4B]") == (
        "the name does not give the title on its own"
    )


@pytest.mark.parametrize("stated", ["S Brick", "Brick", "Scott M Brick"])
def test_a_short_form_of_the_narrator_is_that_narrator(stated: str) -> None:
    module = _module(DUNE, _book("second", narrator="Simon Vance"))
    name = f"Dune by Frank Herbert read by {stated}"
    full = _scoped(module, "Dune by Frank Herbert read by Scott Brick")
    claim = _scoped(module, name)

    assert full is not None
    assert claim is not None
    assert _mismatch(module, name) is None
    assert _refusal(module, name) is None
    assert module.claim_preference(claim) == module.claim_preference(full)
    assert _discovered(module, name) == ["dune"]


@pytest.mark.parametrize("stated", ["T Brick", "Scott Vance", "S Vance"])
def test_another_initial_or_surname_is_another_narrator(stated: str) -> None:
    name = f"Dune by Frank Herbert read by {stated}"

    assert _mismatch(_module(DUNE), name) == f"it is read by {stated}"


BUTLERIAN = _book(
    "jihad",
    "Dune: The Butlerian Jihad",
    author="Brian Herbert",
    aliases=("Legends of Dune: The Butlerian Jihad (Book One)",),
)


@pytest.mark.parametrize("name", ["Brian Herbert - Dune", "Brian Herbert - Legends of Dune [M4B]"])
def test_a_title_prefix_alone_is_left_to_a_person(name: str) -> None:
    module = _module(BUTLERIAN)

    assert _discovered(module, name) == ["jihad"]
    assert _refusal(module, name, "jihad") == "the name leaves out: the butlerian jihad"


@pytest.mark.parametrize(
    "name",
    [
        "Brian Herbert - Dune: The Butlerian Jihad",
        "Brian Herbert - Legends of Dune - The Butlerian Jihad",
    ],
)
def test_the_whole_title_is_accepted(name: str) -> None:
    assert _refusal(_module(BUTLERIAN), name, "jihad") is None


def test_a_title_before_its_bracket_is_whole() -> None:
    module = _module(_book(title="Dune (Movie Tie-In)"))

    assert _refusal(module, "Frank Herbert - Dune") is None


def test_books_sharing_a_prefix_are_not_two_recordings() -> None:
    heretics = _book("second", "Dune: Heretics")
    module = _module(_book(title="Dune: Messiah"), heretics)

    assert _refusal(module, "Frank Herbert - Dune") == "the name leaves out: messiah"
    assert _refusal(module, "Frank Herbert - Dune: Messiah") is None


def test_an_unknown_asin_is_refused() -> None:
    assert _refusal(_module(DUNE), "Dune by Frank Herbert B0ZZZZZZZZ") == (
        "the name states another ASIN"
    )


def test_known_subtitle_is_accepted_and_another_is_not() -> None:
    habits = _book(
        "habits",
        "Atomic Habits",
        author="James Clear",
        narrator="James Clear",
        aliases=("Atomic Habits: An Easy & Proven Way to Build Good Habits & Break Bad Ones",),
    )
    module = _module(habits)
    known = "James Clear - Atomic Habits: An Easy and Proven Way to Build Good Habits and Break Bad Ones"

    assert _refusal(module, known, "habits") is None
    assert _refusal(module, "James Clear - Atomic Habits [M4B]", "habits") is None
    assert _refusal(module, "James Clear - Atomic Habits Workbook", "habits") == (
        "the name also says: workbook"
    )


@pytest.mark.parametrize(
    ("name", "unknown"),
    [
        ("Dune by Frank Herbert (Abridged)", {"abridged": None}),
        ("Dune by Frank Herbert read by Simon Vance", {"narrator": ""}),
        ("Dune by Frank Herbert [GER / M4B]", {"language": ""}),
    ],
)
def test_explicit_contradictions_are_mismatches(name: str, unknown: dict[str, object]) -> None:
    lacking = _book(**unknown)  # ty: ignore[invalid-argument-type]

    assert _mismatch(_module(DUNE), name) is not None
    assert _mismatch(_module(lacking), name) is None


def test_another_recordings_asin_is_a_mismatch() -> None:
    module = _module(DUNE, MESSIAH)

    assert _mismatch(module, "Dune by Frank Herbert B002V8MATE") is not None
    assert _mismatch(module, "Dune by Frank Herbert B002V1OF70") is None


def test_a_listed_narrator_behind_another_is_no_contradiction() -> None:
    module = _module(DUNE)

    assert _mismatch(module, "Dune by Frank Herbert read by Simon Vance, Scott Brick") is None


@pytest.mark.parametrize(
    ("other", "name", "expected"),
    [
        ({}, "Dune by Frank Herbert", []),
        ({"narrator": "Simon Vance"}, "Dune by Frank Herbert", []),
        ({"narrator": "Simon Vance"}, "Dune by Frank Herbert read by Scott Brick", ["dune"]),
        ({}, "Dune by Frank Herbert read by Scott Brick", []),
        ({"narrator": ""}, "Dune by Frank Herbert read by Scott Brick", []),
        ({"language": "german"}, "Dune by Frank Herbert [ENG / M4B]", ["dune"]),
        ({"asin": "B0OTHER000"}, "Dune by Frank Herbert B002V1OF70", ["dune"]),
    ],
)
def test_two_recordings_need_the_name_to_choose(
    other: dict[str, str], name: str, expected: list[str]
) -> None:
    module = _module(DUNE, _book("second", **other))  # ty: ignore[invalid-argument-type]
    accepted = [
        key
        for key in ("dune", "second")
        if (claim := _scoped(module, name, key)) is not None
        and module.claim_mismatch(claim, frozenset(claim.items)) is None
        and module.claim_refusal(claim, frozenset(claim.items), TODAY) is None
    ]

    assert accepted == expected
    discovered = _discovered(module, name)
    # RSS grabs only a release naming one title.
    assert (discovered if len(discovered) == 1 and discovered[0] in accepted else []) == expected


@pytest.mark.parametrize(("narrator", "grabbed"), [("Scott Brick", 0), ("Simon Vance", 1)])
def test_rss_sync_takes_two_recordings_only_when_the_name_chooses(
    tmp_path: Path, narrator: str, grabbed: int
) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    host._configure_providers(database)
    app = create_app(database, "api-secret", plugins=host._plugins())
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        host._seed_dune_pair(app, tmp_path / "library")
        second = host._dune_audiobook(asin="B0SECOND00")
        second = replace(
            second,
            credits=(second.credits[0], replace(second.credits[1], name=narrator)),
        )
        root = str(tmp_path / "library")
        runtime.library_writes.add_audiobook(
            second,
            owner="audiobook",
            provider_instance_key="audible-test",
            refreshed=host.NOW,
            root_folder_key=root,
            profile_key="audio-std",
            path=f"{root}/Frank Herbert/Dune two",
        )

        def feed(name: str) -> None:
            host._FEED_RELEASES = (
                Release(name, f"http://feed.invalid/{len(name)}", protocol="torrent"),
            )
            runtime.rss_sync.run()

        feed("Frank Herbert - Dune [M4B 64kbps]")
        assert host._GRABBED == []
        feed("Frank Herbert - Dune read by Scott Brick [M4B 64kbps]")
        assert len(host._GRABBED) == grabbed


@pytest.mark.parametrize(
    ("title", "author", "name"),
    [
        ("Les Misérables", "Victor Hugo", "Les Miserables by Victor Hugo"),
        ("The Hobbit", "J.R.R. Tolkien", "Hobbit by J R R Tolkien"),
        ("The Hobbit", "J.R.R. Tolkien", "The Hobbit by JRR Tolkien"),
    ],
)
def test_accents_initials_and_leading_article_match(title: str, author: str, name: str) -> None:
    module = _module(_book(title=title, author=author))

    assert _discovered(module, name) == ["dune"]
    assert _refusal(module, name) is None


@pytest.mark.parametrize(
    ("released", "held"),
    [
        (TODAY - timedelta(days=1), False),
        (TODAY, False),
        (TODAY + timedelta(days=1), True),
        (None, False),
    ],
)
def test_future_book_is_held_back(released: date | None, held: bool) -> None:
    book = _book(released=released)
    module = _module(book)
    gate = AvailabilityGate(lambda _target: None, clock=lambda: host.NOW)

    assert host.NOW.date() == TODAY
    unreleased = module.wanted_exclusions(book.target, TODAY).unreleased
    assert unreleased == (frozenset({"default"}) if held else frozenset())
    assert (gate.held(module, book.target) is not None) is held


def test_names_prefer_a_stated_asin_then_narrator_then_unabridged() -> None:
    module = _module(DUNE)

    def preference(name: str) -> tuple[int, ...]:
        claim = _scoped(module, name)
        assert claim is not None
        assert module.claim_pack(claim) is None
        return module.claim_preference(claim)

    assert (
        preference("Dune B002V1OF70")
        > preference("Dune read by Scott Brick")
        > preference("Dune (Unabridged)")
        > preference("Dune")
    )


@pytest.mark.parametrize("categories", [(2000,), (3030,), ()])
def test_film_and_audiobook_dune_each_get_their_own_release(categories: tuple[int, ...]) -> None:
    film = LibraryTarget("movie", "dune")
    movie = MovieRecord(
        film, "Dune", (), 2021, (MovieEdition(MediaItem(film, "default"), is_default=True),)
    )
    coordinator = ClaimCoordinator((MovieModule("movie", (movie,)), _module(DUNE)))

    def owners(name: str) -> set[str]:
        return {claim.target.owner for claim in coordinator.resolve(name, categories=categories)}

    video = owners("Dune.2021.1080p.BluRay.x264-GROUP")
    audio = owners("Frank Herbert - Dune [M4B]")

    assert video <= {"movie"}
    assert audio <= {"audiobook"}
    assert video or categories == (3030,)
    assert audio or categories == (2000,)


def _two_readings(first: str = "Scott Brick", second: str = "Full Cast") -> AudiobookModule:
    return _module(_book(narrator=first), _book("second", narrator=second))


@pytest.mark.parametrize(
    "name",
    [
        "Frank Herbert - Dune (Unabridged) {Scott Brick} [M4B]",
        "Frank Herbert - Dune [Scott Brick] [M4B]",
        "Frank Herbert - Dune (Scott Brick) [M4B]",
        "Frank Herbert - Dune Scott Brick M4B",
    ],
)
def test_a_full_narrator_name_tells_two_recordings_apart(name: str) -> None:
    module = _two_readings()

    assert _refusal(module, name) is None
    assert _mismatch(module, name) is None
    assert _mismatch(module, name, "second") == "it is read by Scott Brick"
    assert _discovered(module, name) == ["dune"]


@pytest.mark.parametrize(
    "name",
    ["Frank Herbert - Dune {Brick} [M4B]", "Frank Herbert - Dune Brick M4B"],
)
def test_a_surname_alone_does_not_tell_recordings_apart(name: str) -> None:
    module = _two_readings()

    for key in ("dune", "second"):
        assert _mismatch(module, name, key) is None
        assert _refusal(module, name, key) is not None


def test_a_narrator_both_recordings_share_says_nothing() -> None:
    def cast_of(key: str, narrator: str) -> AudiobookRecord:
        record = _book(key, narrator=narrator)
        (edition,) = record.editions
        return replace(record, editions=(replace(edition, narrators=(narrator, "Simon Vance")),))

    module = _module(cast_of("dune", "Scott Brick"), cast_of("second", "Orlagh Cassidy"))
    shared = "Frank Herbert - Dune {Simon Vance} [M4B]"
    both = "Frank Herbert - Dune {Scott Brick, Simon Vance} [M4B]"

    for key in ("dune", "second"):
        assert _mismatch(module, shared, key) is None
        assert _refusal(module, shared, key) is not None
    assert _refusal(module, both) is None
    assert _mismatch(module, both, "second") == "it is read by Scott Brick"


def test_an_author_who_reads_their_own_book_proves_nothing() -> None:
    module = _two_readings("Frank Herbert", "Scott Brick")
    name = "Frank Herbert - Dune {Frank Herbert} [M4B]"

    for key in ("dune", "second"):
        assert _mismatch(module, name, key) is None
        assert _refusal(module, name, key) is not None


def test_a_narrator_named_like_the_title_proves_nothing() -> None:
    module = _two_readings("Dune", "Scott Brick")
    name = "Frank Herbert - Dune [M4B]"

    for key in ("dune", "second"):
        assert _mismatch(module, name, key) is None
        assert _refusal(module, name, key) is not None


def test_a_recording_with_no_narrator_on_record_is_not_contradicted() -> None:
    module = _two_readings("Scott Brick", "")
    name = "Frank Herbert - Dune {Scott Brick} [M4B]"

    assert _mismatch(module, name, "second") is None
    assert _refusal(module, name) is not None


@pytest.mark.parametrize(
    ("author", "name"),
    [
        ("Frank Herbert", "Frank Herbert's Dune MP3"),
        ("Frank Herbert", "Frank Herbert’s Dune MP3"),
        ("Frank Herbert", "Frank Herberts Dune MP3"),
        ("Frank Herbert", "Frank.Herberts.Dune.MP3"),
        ("Frank Herbert", "Dune - Frank Herbert's MP3"),
        ("Douglas Adams", "Douglas Adams' Dune MP3"),
        ("Douglas Adams", "Douglas Adams's Dune MP3"),
        ("J.R.R. Tolkien", "J.R.R. Tolkien's Dune MP3"),
        ("Ursula K. Le Guin", "Ursula Le Guins Dune MP3"),
        ("Voltaire", "Voltaire's Dune MP3"),
    ],
)
def test_a_possessive_author_is_that_author(author: str, name: str) -> None:
    module = _module(_book(author=author))

    assert _discovered(module, name) == ["dune"]
    assert _refusal(module, name) is None


@pytest.mark.parametrize(
    ("author", "name"),
    [
        ("Frank Herbert", "Franks Herbert Dune MP3"),
        ("Frank Herbert", "Frank's Herbert Dune MP3"),
        ("Frank Herbert", "Brian Herberts Dune MP3"),
        ("Frank Herbert", "Brian Herbert's Dune MP3"),
        ("Frank Herbert", "Frank and Brian Herbert's Dune MP3"),
        ("Stephen King", "Stephen Kingsley Dune MP3"),
        ("Stephen King", "Stephen Kingsley's Dune MP3"),
        ("Voltaire", "Voltaires Dune MP3"),
        # Not a possessive: nothing owned stands directly behind it.
        ("John Robert", "John Roberts - Dune MP3"),
        ("John Robert", "Dune - John Roberts"),
    ],
)
def test_another_author_ending_in_s_is_not_a_possessive(author: str, name: str) -> None:
    module = _module(_book(author=author))

    assert _discovered(module, name) == []
    assert _refusal(module, name) == "the name does not say who wrote it"


MONSTERS = "He Who Fights with Monsters"


def _monsters(title: str = f"{MONSTERS} 11", **known: str) -> AudiobookRecord:
    return _book(title=title, author="Shirtaloon", series=MONSTERS, position="11", **known)  # ty: ignore[invalid-argument-type]


FOURTH_WING = _book(
    title="Fourth Wing (The Empyrean, 1)",
    author="Rebecca Yarros",
    series="The Empyrean",
    position="1",
)


@pytest.mark.parametrize(
    ("book", "name"),
    [
        (_monsters(), "Shirtaloon - He Who Fights with Monsters XI M4B"),
        (_monsters(), "Shirtaloon - He Who Fights with Monsters Book 11 M4B"),
        (_monsters(), "Shirtaloon - He Who Fights with Monsters, Book Eleven M4B"),
        (_monsters(), "Shirtaloon - He Who Fights with Monsters Bk. 11 M4B"),
        (_monsters(), "Shirtaloon.He.Who.Fights.with.Monsters.XI.M4B"),
        (_monsters(f"{MONSTERS}, Book 11"), "Shirtaloon - He Who Fights with Monsters 11 M4B"),
        (_monsters(f"{MONSTERS} XI"), "Shirtaloon - He Who Fights with Monsters 11 M4B"),
        (
            _book(title="Slaughterhouse-Five", author="Kurt Vonnegut"),
            "Kurt Vonnegut - Slaughterhouse 5 MP3",
        ),
        (
            _book(title="The Thirteen Clocks", author="James Thurber"),
            "The 13 Clocks - James Thurber",
        ),
        (_book(title="Room Twenty-One", author="Ann Ash"), "Ann Ash - Room 21"),
        (_book(title="Room 21", author="Ann Ash"), "Ann Ash - Room Twenty One"),
        (FOURTH_WING, "Rebecca Yarros - The Empyrean Book One - Fourth Wing M4B"),
        (FOURTH_WING, "Rebecca Yarros - The Empyrean, Bk. 1 - Fourth Wing M4B"),
        (FOURTH_WING, "Rebecca Yarros - The Empyrean I - Fourth Wing M4B"),
        (FOURTH_WING, "Rebecca Yarros - The Empyrean One - Fourth Wing M4B"),
        (DUNE, "Frank Herbert - Dune I MP3"),
        (DUNE, "Frank Herbert - Dune Book One MP3"),
    ],
)
def test_a_number_may_be_written_in_any_way(book: AudiobookRecord, name: str) -> None:
    module = _module(book)

    assert _discovered(module, name) == ["dune"]
    assert _refusal(module, name) is None


@pytest.mark.parametrize(
    ("name", "left"),
    [
        ("Frank Herbert - Dune II MP3", "ii"),
        ("Frank Herbert - Dune 3 MP3", "3"),
        ("Frank Herbert - Dune Book Two MP3", "book two"),
        ("Frank Herbert - Dune Bk 2 MP3", "bk 2"),
        ("Frank Herbert - Dune MIX", "mix"),
        ("Frank Herbert - Dune XXX", "xxx"),
        # Words of their own, not the position.
        ("Frank Herbert - Dune One MP3", "one"),
        ("Frank Herbert - Dune & I MP3", "i"),
        ("Frank Herbert - Dune and I MP3", "i"),
        ("Frank Herbert - I Dune MP3", "i"),
    ],
)
def test_another_number_is_not_the_position(name: str, left: str) -> None:
    assert _refusal(_module(DUNE), name) == f"the name also says: {left}"


@pytest.mark.parametrize(("position", "word"), [("6", "Vi"), ("400", "CD"), ("30", "Xxx")])
def test_a_word_like_a_numeral_is_not_a_position(position: str, word: str) -> None:
    module = _module(_book(title="A Woman Named", series="Women", position=position))

    assert _refusal(module, f"Frank Herbert - A Woman Named {word}") is not None


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("A Woman Named Vi", "A Woman Named 6"),
        ("Vitamin MIX", "Vitamin 1009"),
        ("Room 11", "Room XII"),
        ("Room XI", "Room 11.5"),
        ("Room Twenty-One", "Room 20"),
        ("The Chosen One", "The Chosen Book 1"),
        ("The Chosen, Book One", "The Chosen One"),
        # Written as a volume of "The Chosen".
        ("The Chosen One", "The Chosen #1"),
        ("The Chosen One", "The Chosen 01"),
        ("The King and I", "The King Book One"),
        ("The King and I", "The King 1"),
        ("The King & I", "The King One"),
        # A number on its own says too little.
        ("V", "5"),
        ("The Thirteen", "13"),
    ],
)
def test_a_different_title_is_not_found_by_its_number(title: str, name: str) -> None:
    module = _module(_book(title=title))

    release = f"Frank Herbert - {name} MP3"
    assert _discovered(module, release) == []
    claim = _scoped(module, release)
    assert claim is None or _refusal(module, release) is not None


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Station Eleven", "Station [11 CD MP3]"),
        ("Station Eleven", "Station 11 CD MP3"),
        ("Station Eleven", "Station 11-CD MP3"),
        ("Station Eleven", "Station 11-12 CD MP3"),
        ("Station Eleven", "Station 11 CDs MP3"),
        ("Station Eleven", "Station [11 CD 64 kbps MP3]"),
        ("Station Eleven", "Station [11 MB M4B]"),
        ("Station Eleven", "Station 11 MB M4B"),
        ("Station Eleven", "Station [11 Hours Freeleech] M4B"),
        ("Station Eleven", "Station [11-12 hours] M4B"),
        ("Station Eleven", "Station [11 - 12 hours] M4B"),
        ("Station Eleven", "Station [11 hours] [10 hrs 40 min] M4B"),
        ("Station Eleven", "Station 11-12 hrs 30 min M4B"),
        ("Station Ten", "Station [10.25 GB] M4B"),
        ("Station Ten", "Station [10,5 hours] M4B"),
        ("Station One", "Station 1,024 MB M4B"),
        ("Station XI", "Station [11 CD MP3]"),
        ("Station Eleven", "Station [11 MP3 CD]"),
        ("Station Eleven", "Station [11 Unabridged CD]"),
        ("Station Eleven", "Station [11+ CD MP3]"),
        ("Station Eleven", "Station [11.25 hrs] M4B"),
        ("Station Eleven", "Station [11:30 hours] M4B"),
        ("Station Eleven", "Station [11/12 hours] M4B"),
        ("Station Five", "Station [5-12 hours] M4B"),
        ("Nintendo Sixty-Four", "Nintendo [64 VBR MP3]"),
        ("Nintendo Sixty-Four", "Nintendo [64/128 kbps MP3]"),
        ("The Jungle Book Two", "The Jungle Book [2 CD MP3]"),
        ("The Jungle Book 2", "The Jungle Book [2 MB M4B]"),
        # Written with the same digits, but in a bracket of their own or measured.
        ("Station 11", "Station 11 MB M4B"),
        ("Nintendo 64", "Nintendo 64 kbps MP3"),
        ("Station 11", "Station [11 CD MP3]"),
        ("Station 11", "Station [11-12 hours] M4B"),
        ("Nintendo Sixty-Four", "Nintendo [64 kbps] MP3"),
        ("Nintendo Sixty-Four", "Nintendo 64 kbps MP3"),
        ("Nintendo Sixty-Four", "Nintendo [64-kbps] MP3"),
        ("Nintendo Sixty-Four", "Nintendo 64-128 kbps MP3"),
        ("Nintendo 64", "Nintendo [64 kbps] MP3"),
    ],
)
def test_a_measured_number_does_not_complete_a_title(title: str, name: str) -> None:
    release = f"Frank Herbert - {name}"
    module = _module(_book(title=title))

    assert _discovered(module, release) == []
    assert _scoped(module, release) is None


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Station Eleven", "Station 11 [10h 5m]"),
        ("Station Eleven", "Station 11 [CD MP3]"),
        ("Station Eleven", "Station 11 - CD MP3"),
        ("Station Eleven", "Station (11) MP3"),
        ("Station Eleven", "Station (11, Unabridged) MP3"),
        ("Station Eleven", "Station (11 Unabridged) MP3"),
        ("Station Eleven", "Station [11 64kbps] MP3"),
        ("Station Eleven", "[Station 11 MP3]"),
        ("Station Eleven", "Station Eleven CD MP3"),
        ("Station Eleven", "Station 11 (2014) [M4B 64 kbps]"),
        ("Station 11", "Station 11 CD MP3"),
        ("Station, Book 11", "Station Book 11 CD MP3"),
        ("Station XI", "Station Book 11 CD MP3"),
        ("Station, Part Two", "Station Part 2 CD MP3"),
        ("Slaughterhouse-Five", "Slaughterhouse 5 MP3"),
        ("Room Twenty-One", "Room 21 64kbps"),
        ("Room Twenty-One", "Room 21 64 kbps MP3"),
        ("Room Twenty-One", "Room 21 - 64 kbps MP3"),
        ("Room Twenty-One", "Room.21.64.kbps.MP3"),
        ("Room Twenty-One", "Room 21-64 kbps MP3"),
        ("Room Twenty-One", "Room 21-350 MB M4B"),
        ("Room Twenty-One", "Room 21 VBR MP3"),
        ("Nintendo 64", "Nintendo 64 64 kbps MP3"),
        ("Slaughterhouse 5", "Slaughterhouse.5.96.MB.MP3"),
        ("The Jungle Book Two", "The Jungle Book 2 MP3"),
        ("Twenty-Four Hours", "[24 Hours] M4B"),
        ("Twenty-Four Hours", "[24 Hours] [64 kbps MP3]"),
        ("Station Eleven", "Station [11 CD MP3] B002V1OF70"),
    ],
)
def test_a_number_beside_a_measure_still_completes_a_title(title: str, name: str) -> None:
    release = f"Frank Herbert - {name}"
    module = _module(_book(title=title, asin="B002V1OF70" if "B002" in name else None))

    assert _discovered(module, release) == ["dune"]
    assert _refusal(module, release) is None


def test_a_measured_number_leaves_a_release_to_the_shorter_title() -> None:
    module = _module(_book(title="Station Eleven"), _book("short", "Station"))

    for measure in ("[11 hours]", "[11 MB M4B]", "[11 Hours Freeleech]"):
        assert _discovered(module, f"Frank Herbert - Station {measure} MP3") == ["short"]


def test_a_title_as_written_wins_over_one_that_fits_by_number() -> None:
    module = _module(_book(title="Room Five"), _book("digit", title="Room 5"))
    either = "the library has another book whose title fits the name as well"

    assert _discovered(module, "Frank Herbert - Room 5 MP3") == ["digit"]
    assert _discovered(module, "Frank Herbert - Room Five MP3") == ["dune"]
    assert _refusal(module, "Frank Herbert - Room 5 MP3", "digit") is None
    assert _refusal(module, "Frank Herbert - Room 5 MP3") == either
    assert _refusal(module, "Frank Herbert - Room V MP3") == either


def test_a_longer_title_by_number_wins_over_the_series_first_book() -> None:
    first = _book("first", MONSTERS, author="Shirtaloon", series=MONSTERS, position="1")
    module = _module(first, _monsters())
    name = "Shirtaloon - He Who Fights with Monsters XI M4B"

    assert _discovered(module, name) == ["dune"]
    assert _refusal(module, name) is None
    assert _refusal(module, name, "first") == "the name also says: xi"


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("Frank Herbert - Dune Books 1-6 MP3", "Books 1-6"),
        ("Frank.Herbert.Dune.Books.1-6.MP3", "Books 1-6"),
        ("Frank_Herbert_Dune_Books_1-6", "Books 1-6"),
        ("Dune: Books 1-6 by Frank Herbert", "Books 1-6"),
        ("Frank Herbert - Dune Vol. 1-6 MP3", "Vol 1-6"),
        ("Frank Herbert - Dune Books 1 to 6 MP3", "Books 1 to 6"),
        ("Frank Herbert - Dune Books One and Two MP3", "Books One and Two"),
        ("Frank Herbert - Dune Books 1 & 2 MP3", "Books 1 & 2"),
        ("Frank Herbert - Dune Books I-III MP3", "Books I-III"),
        ("Dune Trilogy - Frank Herbert MP3", "Trilogy"),
        ("Frank Herbert - Dune Omnibus MP3", "Omnibus"),
        ("Frank Herbert - Dune Box Set MP3", "Box Set"),
        ("Frank Herbert - Dune Boxed Set MP3", "Boxed Set"),
        ("Frank Herbert - Dune Complete Series MP3", "Complete Series"),
        ("Frank Herbert - The Complete Dune Series MP3", "Complete Dune Series"),
        ("Frank Herbert - Dune Books 1-3 (1 of 5) MP3", "Books 1-3"),
        ("Frank Herbert - Dune 1-6 Omnibus MP3", "Omnibus"),
        ("Frank Herbert - Dune 1-3 Trilogy MP3", "Trilogy"),
        ("Frank Herbert - Dune Chronicles Complete Series 1-6 MP3", "Complete Series"),
    ],
)
def test_a_pack_is_refused_as_several_books(name: str, said: str) -> None:
    assert _refusal(_module(DUNE), name) == f"it holds several books: {said}"


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("Frank Herbert Dune (1 of 2) MP3", "1 of 2"),
        ("Frank Herbert Dune (2 of 2) MP3", "2 of 2"),
        ("Frank Herbert - Dune Part 1", "Part 1"),
        ("Frank.Herbert.Dune.Part.2.MP3", "Part 2"),
        ("Frank Herbert - Dune Part One MP3", "Part One"),
        ("Frank Herbert - Dune Part 1 of 3 MP3", "Part 1 of 3"),
        ("Frank Herbert - Dune MP3 CD 1", "CD 1"),
        ("Frank Herbert - Dune CD1 MP3", "CD1"),
        ("Frank Herbert - Dune Disc 02 MP3", "Disc 02"),
        ("Frank Herbert - Dune Track 7 MP3", "Track 7"),
    ],
)
def test_a_part_is_refused_as_one_part(name: str, said: str) -> None:
    assert _refusal(_module(DUNE), name) == f"it is only one part of the book: {said}"


@pytest.mark.parametrize(
    "name",
    [
        "Frank Herbert - Dune 2026-09-16 MP3",
        "Frank.Herbert.-.Dune.2026-09-16.MP3",
        "Frank Herbert - Dune (v5.0) Extra MP3",
        "Frank Herbert - Dune 5.5 MP3",
        "Frank Herbert - Dune Book 5.5 MP3",
        "Frank Herbert - Dune Part 5.5 MP3",
        "Frank Herbert - Dune (Book 1 of 6) MP3",
        "Frank Herbert - Dune (Book 2) MP3",
        "Frank Herbert - Dune 17CD MP3",
        "Frank Herbert - Dune Complete MP3",
        "Frank Herbert - Dune Book 1 - 3 hours",
        "Frank Herbert - Dune Chronicles Trilogy - Dune MP3",
        "Frank Herbert - Dune Trilogy, Book 1 - Dune MP3",
    ],
)
def test_other_numbers_are_neither_a_pack_nor_a_part(name: str) -> None:
    refused = _refusal(_module(DUNE), name)

    assert refused is not None
    assert refused.startswith("the name also says: ")


@pytest.mark.parametrize(
    "title",
    ["The Dune Omnibus", "Dune, Part Two", "Dune Trilogy", "Dune: Books 1-3", "Dune Box Set"],
)
def test_a_title_that_says_pack_or_part_is_not_refused_for_it(title: str) -> None:
    module = _module(_book(title=title))

    assert _refusal(module, f"Frank Herbert - {title} MP3") is None
    assert _refusal(module, f"Frank Herbert - {title} Workbook MP3") == (
        "the name also says: workbook"
    )


@pytest.mark.parametrize(
    ("title", "position", "numbered", "name"),
    [
        ("The Chosen", "1", "The Chosen One", "The Chosen 1"),
        ("The Chosen", "1", "The Chosen One", "The Chosen 01"),
        ("The Chosen", "1", "The Chosen One", "The Chosen I"),
        ("The Chosen", "1", "The Chosen One", "The Chosen 1 read by Scott Brick"),
        ("The King", "1", "The King and I", "The King Book 1"),
        ("The Jungle", "2", "The Jungle Book 2", "The Jungle 2"),
    ],
)
def test_a_volume_of_one_book_is_not_another_book_ending_in_that_number(
    title: str, position: str, numbered: str, name: str
) -> None:
    volume = _book(title=title, series=title, position=position)
    module = _module(volume, _book("second", numbered, narrator="Simon Vance"))
    release = f"Frank Herbert - {name} MP3"

    assert _discovered(module, release) == ["dune"]
    assert _refusal(module, release) is None
    claim = _scoped(module, release, "second")
    assert (
        claim is None
        or _mismatch(module, release, "second")
        or _refusal(module, release, "second") is not None
    )


def test_a_decimal_position_is_not_read_from_a_numeral() -> None:
    assert _refusal(_module(_monsters(MONSTERS)), f"Shirtaloon - {MONSTERS} XI.5 MP3") is not None
    assert _discovered(_module(DUNE), f"Frank Herbert - Dune {'9' * 5000}") == ["dune"]


@pytest.mark.parametrize("volume", [", I", " (I)", " - I", ": I", "-I", " - 1", " (Book I)"])
def test_a_marked_off_volume_number_is_not_the_end_of_another_title(volume: str) -> None:
    first = _book(title="The Chosen", series="Dark Saga", position="1")
    module = _module(first, _book("second", "The Chosen One"))
    release = f"Frank Herbert - The Chosen{volume} MP3"

    assert _discovered(module, release) == ["dune"]
    claim = _scoped(module, release, "second")
    assert claim is None or _refusal(module, release, "second") is not None


def test_two_recordings_with_a_number_written_differently_are_both_found() -> None:
    module = _module(_monsters(), _monsters(key="second", narrator="Simon Vance"))
    name = "Shirtaloon - He Who Fights with Monsters XI"

    assert _discovered(module, f"{name} M4B") == ["dune", "second"]
    assert _refusal(module, f"{name} M4B") == (
        "the library has two recordings of this book; the name does not say which"
    )
    assert _discovered(module, f"{name} read by Simon Vance M4B") == ["second"]


@pytest.mark.parametrize(
    ("code", "language"), [("DEU", "german"), ("GER", "german"), ("ROM", "romanian")]
)
def test_a_language_code_accepts_its_own_recording_only(code: str, language: str) -> None:
    name = f"Dune by Frank Herbert [{code} / M4B]"

    assert _refusal(_module(_book(language=language)), name) is None
    assert _mismatch(_module(_book(language=language)), name) is None
    assert _mismatch(_module(DUNE), name) == f"it is in {language}"


@pytest.mark.parametrize(
    "credit",
    [
        "Performed by {}",
        "Narrator: {}",
        "Narr. {}",
        "Gelesen von {}",
        "Lu par {}",
        "Leído por {}",
        "Read by {}",
    ],
)
def test_a_credited_narrator_is_compared(credit: str) -> None:
    def name(narrator: str) -> str:
        return f"Frank Herbert - Dune ({credit.format(narrator)}) MP3"

    module = _module(DUNE)

    assert _refusal(module, name("Scott Brick")) is None
    assert _mismatch(module, name("Scott Brick")) is None
    assert _mismatch(module, name("Simon Vance, Scott Brick")) is None
    assert _mismatch(module, name("Jim Dale")) == "it is read by Jim Dale"


def test_german_edition_words_are_compared() -> None:
    module = _module(DUNE)

    assert _refusal(module, "Frank Herbert - Dune (Hörbuch, Ungekürzt) MP3") is None
    assert _mismatch(module, "Frank Herbert - Dune (Hörbuch, Ungekürzt) MP3") is None
    assert _mismatch(module, "Frank Herbert - Dune (Gekürzt) MP3") == "it is abridged"


@pytest.mark.parametrize(
    "title",
    [
        "The Narrator",
        "Stories Performed by Candlelight",
        "The Narrator: Dark Secrets",
        "Das Hörbuch",
        "Lu par hasard",
    ],
)
def test_a_title_may_hold_a_credit_or_edition_word(title: str) -> None:
    module = _module(_book(title=title))
    name = f"Frank Herbert - {title} [M4B]"

    assert _refusal(module, name) is None
    assert _mismatch(module, name) is None
    credited = f"Frank Herbert - {title} (Read by Jim Dale) [M4B]"
    assert "Jim Dale" in (_mismatch(module, credited) or "")


@pytest.mark.parametrize(
    ("title", "name", "stated"),
    [
        ("The Narrator", "The Narrator (Narrator: Jim Dale)", "Jim Dale"),
        ("The Narrator", "Narrator: Dark Secrets", "Dark Secrets"),
        (
            "Stories Performed by Candlelight",
            "Stories Performed by Candlelight and Moonlight",
            "Candlelight, Moonlight",
        ),
    ],
)
def test_a_credit_word_in_the_title_hides_no_other_narrator(
    title: str, name: str, stated: str
) -> None:
    module = _module(_book(title=title))

    assert _mismatch(module, f"Frank Herbert - {name} [M4B]") == f"it is read by {stated}"


def test_a_byline_behind_a_credit_in_the_title_is_no_narrator() -> None:
    module = _module(_book(title="Stories Performed by Candlelight"))
    name = "Stories.Performed.by.Candlelight.Frank.Herbert.MP3-GRP"

    assert _mismatch(module, name) is None
    assert _refusal(module, name) is None


def test_a_title_word_alone_is_not_taken_for_the_format() -> None:
    assert _refusal(_module(DUNE), "Frank Herbert - Dune The Narrator [M4B]") == (
        "the name also says: narrator"
    )


def _running(record: AudiobookRecord, minutes: int | None) -> AudiobookRecord:
    (edition,) = record.editions
    return replace(record, editions=(replace(edition, runtime_minutes=minutes),))


@pytest.mark.parametrize(
    ("minutes", "stated", "reason"),
    [
        (1264, "3h 2m", "it runs 3 h 2 min, the book 21 h 4 min"),
        (1264, "21h 4m", None),
        # 90 to 110 %, as for the finished download, and a minute for rounding.
        (1000, "14h 59m", None),
        (1000, "14h 58m", "it runs 14 h 58 min, the book 16 h 40 min"),
        (1000, "18h 21m", None),
        (1000, "18h 22m", "it runs 18 h 22 min, the book 16 h 40 min"),
        # Hours alone are up to an hour off.
        (1264, "18h", None),
        (1264, "17h", "it runs 17 h 0 min, the book 21 h 4 min"),
        (1264, "24h", None),
        (1264, "25h", "it runs 25 h 0 min, the book 21 h 4 min"),
        (119, "1h", None),
        (182, "1h", "it runs 1 h 0 min, the book 3 h 2 min"),
        (None, "3h 2m", None),
        (0, "3h 2m", None),
    ],
)
def test_a_stated_running_time_is_compared(
    minutes: int | None, stated: str, reason: str | None
) -> None:
    module = _module(_running(DUNE, minutes))
    name = f"Frank Herbert - Dune [{stated}] M4B"

    assert _mismatch(module, name) == reason
    assert _refusal(module, name) is None
    assert _mismatch(module, "Frank Herbert - Dune M4B") is None


@pytest.mark.parametrize("title", ["24 Hours", "12 Hours 30 Minutes"])
def test_a_title_is_no_running_time(title: str) -> None:
    module = _module(_running(_book(title=title), 600))

    for name in (f"Frank Herbert - {title} [M4B]", f"Frank Herbert [{title}] [M4B]"):
        assert _refusal(module, name) is None
        assert _mismatch(module, name) is None
    assert _mismatch(module, f"Frank Herbert - {title} [3h 2m] [M4B]") == (
        None if title.startswith("12") else "it runs 3 h 2 min, the book 10 h 0 min"
    )


def test_a_series_name_is_no_running_time() -> None:
    module = _module(_running(_book(series="24 Hours", position="3"), 600))

    for stated in ("24 Hours", "24 Hours #3"):
        assert _mismatch(module, f"Frank Herbert - Dune ({stated}) [M4B]") is None


def test_a_running_time_tells_two_recordings_apart() -> None:
    module = _module(_running(DUNE, 1264), _running(_book("second"), 480))
    name = "Frank Herbert - Dune [21h 4m] M4B"

    assert _refusal(module, name) is None
    assert _discovered(module, name) == ["dune"]
    assert _refusal(module, "Frank Herbert - Dune M4B") is not None


def test_a_title_with_its_number_written_differently_is_no_running_time() -> None:
    module = _module(_running(_book(title="Twenty-Four Hours"), 300))

    assert _mismatch(module, "Frank Herbert - [24 Hours] MP3") is None
    assert _mismatch(module, "Frank Herbert - 24 Hours [9h 2m] MP3") == (
        "it runs 9 h 2 min, the book 5 h 0 min"
    )


def _offered(
    module: AudiobookModule,
    name: str,
    *,
    key: str = "dune",
    author: str = "",
    title: str = "",
    languages: tuple[str, ...] = (),
    lead_narrator: str = "",
    runtime_minutes: int | None = None,
    abridged: bool | None = None,
    asin: str = "",
) -> tuple[str | None, str | None]:
    """The mismatch and the refusal of a release its indexer says more about."""

    release = Release(
        name,
        "http://feed.invalid/1",
        protocol="torrent",
        author=author,
        book_title=title,
        languages=languages,
        lead_narrator=lead_narrator,
        runtime_minutes=runtime_minutes,
        abridged=abridged,
        asin=asin,
    )
    claims = ClaimCoordinator((module,)).resolve(
        name, scope=(LibraryTarget("audiobook", key),), offered=release
    )
    (claim,) = claims
    items = frozenset(claim.items)
    return module.claim_mismatch(claim, items), module.claim_refusal(claim, items, TODAY)


def test_indexer_lead_narrator_distinguishes_recordings() -> None:
    new = _book("new-dune", narrator="Dylan Reilly Fitzpatrick")
    edition = replace(new.editions[0], narrators=("Dylan Reilly Fitzpatrick", "Scott Brick"))
    module = _module(DUNE, replace(new, editions=(edition,)))
    name = "Dune by Frank Herbert [ENG / M4B]"

    assert _offered(module, name, key="new-dune")[1] is not None
    assert _offered(module, name, key="new-dune", lead_narrator="Scott Brick")[1] is not None
    assert _offered(module, name, key="new-dune", lead_narrator="Dylan Reilly Fitzpatrick") == (
        None,
        None,
    )
    assert _offered(module, name, lead_narrator="Dylan Reilly Fitzpatrick")[0] == (
        "the indexer credits Dylan Reilly Fitzpatrick as narrator"
    )
    # "Full Cast" is a production label, not a person's name.
    assert _offered(_module(DUNE), name, lead_narrator="Full Cast") == (None, None)


def test_indexer_stated_runtime_abridged_and_asin() -> None:
    long_book = _running(_book("long", asin="B002V1OF70"), 682)
    short_book = _running(_book("short", asin="B0000547CO"), 213)
    module = _module(long_book, short_book)
    name = "Frank Herbert - Dune [M4B]"

    # Runtime from description distinguishes recordings and rejects wrong lengths.
    assert _offered(module, name, key="long", runtime_minutes=213)[0] == (
        "the indexer says it runs 3 h 33 min, the book 11 h 22 min"
    )
    assert _offered(module, name, key="long", runtime_minutes=680) == (None, None)

    # Abridged state from description contradicts an unabridged recording.
    assert _offered(_module(long_book), name, key="long", abridged=True)[0] == (
        "the indexer says it is abridged"
    )
    assert _offered(_module(long_book), name, key="long", abridged=False) == (None, None)

    # ASIN from description contradicts another library recording, refuses an unknown ASIN,
    # and resolves between namesakes.
    assert _offered(module, name, key="long", asin="B0000547CO")[0] == (
        "the indexer states the ASIN of another recording"
    )
    assert _offered(_module(long_book), name, key="long", asin="B0UNKNOWN1") == (
        None,
        "the indexer states another ASIN",
    )
    # Even when the release name carries the book's own ASIN, a conflicting indexer ASIN refuses.
    assert _offered(
        _module(long_book), "Frank Herbert - Dune [M4B] [B002V1OF70]", key="long", asin="B0UNKNOWN1"
    ) == (None, "the indexer states another ASIN")
    assert _offered(module, name, key="long", asin="B002V1OF70") == (None, None)


def test_discover_falls_back_to_shorter_title_when_indexer_evidence_contradicts_longer() -> None:
    adaptation = _running(
        _book(
            "adaptation",
            "George Orwell's 1984",
            author="George Orwell",
            narrator="Andrew Garfield",
            asin="B0CR55267T",
        ),
        213,
    )
    original = _running(
        _book(
            "original",
            "1984",
            author="George Orwell",
            narrator="Simon Prebble",
            asin="B002V19RO6",
        ),
        682,
    )
    module = _module(adaptation, original)
    release = Release(
        "George Orwell's 1984 [M4B]",
        "http://feed.invalid/1",
        protocol="torrent",
        runtime_minutes=682,
    )
    claims = ClaimCoordinator((module,)).resolve(release.title, offered=release)
    assert [claim.target.key for claim in claims] == ["original"]


def test_reader_label_credits_narrator() -> None:
    module = _module(DUNE)

    assert _refusal(module, "Frank Herbert - Dune (Reader: Scott Brick) [M4B]") is None
    assert _mismatch(module, "Frank Herbert - Dune (Reader: Simon Vance) [M4B]") == (
        "it is read by Simon Vance"
    )


@pytest.mark.parametrize(
    "author",
    [
        "Frank Herbert",
        "Herbert, Frank",
        "Brian Herbert, Frank Herbert",
        "Herbert, Brian, Herbert, Frank",
        "Kevin J. Anderson & Frank Herbert",
        "FRANK HERBERT",
    ],
)
def test_a_stated_author_stands_in_for_one_the_name_leaves_out(author: str) -> None:
    module = _module(DUNE)

    assert _refusal(module, "Dune [M4B]") == "the name does not say who wrote it"
    assert _offered(module, "Dune [M4B]", author=author) == (None, None)


@pytest.mark.parametrize("author", ["Brian Herbert", "Brian Herbert, Frank Smith", "Frank"])
def test_an_author_who_is_not_the_books_stands_in_for_none(author: str) -> None:
    mismatch, refusal = _offered(_module(DUNE), "Dune [M4B]", author=author)

    assert mismatch is None
    assert refusal is not None


@pytest.mark.parametrize(
    ("author", "expected"),
    [
        ("Frank Herbert", None),
        ("F. Herbert", None),
        ("Herbert", None),
        (" - ", None),
        ("Brian Herbert", "the indexer says it is by Brian Herbert"),
        ("Brian Herbert, Frank Smith", "the indexer says it is by Brian Herbert, Frank Smith"),
        ("Herbert, F.", None),
        ("Herbert, Brian", "the indexer says it is by Herbert, Brian"),
        ("Smith, Frank", "the indexer says it is by Smith, Frank"),
        (
            "Smith, Frank, Herbert, Brian",
            "the indexer says it is by Smith, Frank, Herbert, Brian",
        ),
        ("Smith, F., Herbert, Brian", "the indexer says it is by Smith, F., Herbert, Brian"),
        (
            "Herbert, Brian, Anderson, Kevin J.",
            "the indexer says it is by Herbert, Brian, Anderson, Kevin J.",
        ),
    ],
)
def test_a_stated_author_beside_a_named_one(author: str, expected: str | None) -> None:
    name = "Dune by Frank Herbert [M4B]"

    assert _offered(_module(DUNE), name, author=author) == (None, expected)


@pytest.mark.parametrize(
    ("title", "agrees"),
    [
        ("Dune", True),
        ("Dune (Unabridged)", True),
        ("Dune: Dune Chronicles, Book 1", True),
        ("Dune by Frank Herbert", True),
        ("Dune Messiah", False),
        ("Dune Chronicles", False),
        ("Dune: House Atreides", False),
        ("Dune, Book 2", False),
        ("Soul Catcher", False),
        ("Dune [ENG / M4B]", True),
        ("Dune read by Scott Brick", True),
        ("Dune (Abridged)", False),
        ("Dune [German]", False),
        ("Dune read by Simon Vance", False),
        ("Dune [B0AAAAAAAA]", False),
    ],
)
def test_a_stated_title_that_is_not_the_books_needs_a_person(title: str, agrees: bool) -> None:
    expected = None if agrees else f"the indexer calls it {title}"

    assert _offered(_module(DUNE), "Dune by Frank Herbert [M4B]", title=title) == (None, expected)


def test_a_stated_title_may_leave_out_the_subtitle_the_name_gives() -> None:
    module = _module(_book(title="Mistborn: The Final Empire", author="Brandon Sanderson"))
    whole = "Mistborn The Final Empire by Brandon Sanderson [M4B]"

    assert _offered(module, whole, title="Mistborn") == (None, None)
    # The name is what must give it.
    assert _offered(
        module, "Mistborn by Brandon Sanderson [M4B]", title="Mistborn: The Final Empire"
    ) == (None, "the name leaves out: the final empire")


@pytest.mark.parametrize(
    ("tag", "languages", "mismatch", "refusal"),
    [
        ("", ("English",), None, None),
        ("", ("en",), None, None),
        ("", ("German", "English"), None, None),
        ("", ("Klingon",), None, None),
        ("", ("German",), "it is in german", None),
        ("", ("de",), "it is in german", None),
        ("GER / ", ("German",), "it is in german", None),
        ("ENG / ", ("English",), None, None),
        (
            "ENG / ",
            ("German",),
            None,
            "the indexer says it is in german, the name in english",
        ),
        (
            "GER / ",
            ("English",),
            None,
            "the indexer says it is in english, the name in german",
        ),
    ],
)
def test_a_stated_language(
    tag: str, languages: tuple[str, ...], mismatch: str | None, refusal: str | None
) -> None:
    name = f"Dune by Frank Herbert [{tag}M4B]"

    assert _offered(_module(DUNE), name, languages=languages) == (mismatch, refusal)


def test_a_stated_language_chooses_between_two_recordings() -> None:
    module = _module(DUNE, _book("german", language="german"))
    name = "Dune by Frank Herbert [M4B]"

    assert _offered(module, name)[1] is not None
    assert _offered(module, name, languages=("English",)) == (None, None)
    assert _offered(module, name, key="german", languages=("German",)) == (None, None)


@pytest.mark.parametrize("pass_", ["search", "rss"])
@pytest.mark.parametrize(
    ("author", "grabbed"), [("Frank Herbert", 1), ("", 0), ("Brian Herbert", 0)]
)
def test_a_release_without_its_author_is_grabbed_on_the_indexers_word(
    tmp_path: Path, pass_: str, author: str, grabbed: int
) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    host._configure_providers(database)
    app = create_app(database, "api-secret", plugins=host._plugins())
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        host._seed_dune_pair(app, tmp_path / "library")
        host._FEED_RELEASES = host._SEARCH_RELEASES = (
            Release(
                "Dune [M4B 64kbps]",
                "http://feed.invalid/1",
                protocol="torrent",
                categories=(3030,),
                author=author,
            ),
        )

        if pass_ == "search":
            runtime.search_sweep.run()
        else:
            runtime.rss_sync.run()

        assert len(host._GRABBED) == grabbed


def test_what_an_indexer_states_changes_no_film() -> None:
    film = LibraryTarget("movie", "dune")
    movie = MovieRecord(
        film, "Dune", (), 2021, (MovieEdition(MediaItem(film, "default"), is_default=True),)
    )
    coordinator = ClaimCoordinator((MovieModule("movie", (movie,)),))
    name = "Dune.2021.1080p.BluRay.x264-GROUP"
    release = Release(
        name,
        "http://feed.invalid/1",
        protocol="torrent",
        author="Someone Else",
        book_title="Another",
        languages=("German",),
    )

    plain = coordinator.resolve(name)
    assert plain
    assert coordinator.resolve(name, offered=release) == plain


@pytest.mark.parametrize(
    ("author", "stated", "credited"),
    [
        ("E. Lockhart", "E. Lockhart", True),
        ("E. Lockhart", "Lockhart, E.", True),
        ("E. Lockhart", "June Lockhart", False),
        ("Homer", "Homer", True),
        ("Homer", "Homer Hickam", False),
        ("E. Lockhart", "Lockhart, June", False),
        ("E. Lockhart", "Lockhart, J.", False),
        ("E. Lockhart", "Lockhart, June Mary", False),
        ("Homer", "Hickam, Homer", False),
        ("Homer", "Homer, Robert Fagles", True),
        ("Ursula K. Le Guin", "Le Guin, Ursula K.", True),
        ("Ursula K. Le Guin", "Ursula Le Guin", True),
        ("J.R.R. Tolkien", "Tolkien, J. R. R.", True),
        ("Kevin J. Anderson", "Herbert, Brian, Anderson, Kevin J.", True),
    ],
)
def test_one_shared_word_credits_nobody_else(author: str, stated: str, credited: bool) -> None:
    module = _module(_book(author=author))

    assert _offered(module, "Dune [M4B]", author=stated) == (
        None,
        None if credited else f"the indexer says it is by {stated}",
    )


@pytest.mark.parametrize(
    ("title", "agrees"),
    [
        ("The Empyrean, Book One: Fourth Wing", True),
        ("Rebecca Yarros's Fourth Wing", True),
        ("The Empyrean, Book Two: Fourth Wing", False),
    ],
)
def test_a_stated_title_may_write_numbers_and_owners_as_a_name_may(
    title: str, agrees: bool
) -> None:
    expected = None if agrees else f"the indexer calls it {title}"
    name = "Rebecca Yarros - Fourth Wing [M4B]"

    assert _offered(_module(FOURTH_WING), name, title=title) == (None, expected)


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("The Chosen One", "The Chosen [1 hr 5 min]"),
        ("The Jungle Book 2", "The Jungle [2 hrs 5 min]"),
        ("Station Eleven", "Station [11 Hours]"),
        ("Station Eleven", "Station - 11 hours 5 minutes"),
        ("Station Eleven", "Station 11:05:00"),
        ("Station 11", "Station [11 hours]"),
    ],
)
def test_a_running_time_does_not_complete_a_title(title: str, name: str) -> None:
    module = _module(_running(_book(title=title), 600))

    assert _discovered(module, f"Frank Herbert - {name} M4B") == []


def test_a_running_time_does_not_choose_a_title_ending_in_a_number() -> None:
    one = _running(_book("one", "The Chosen One"), 600)
    chosen = _running(_book("chosen", "The Chosen", series="The Chosen", position="1"), 600)
    module = _module(one, chosen)
    name = "Frank Herbert - The Chosen [1 hr 5 min] M4B"

    assert _discovered(module, name) == ["chosen"]
    assert _mismatch(module, name, "chosen") == "it runs 1 h 5 min, the book 10 h 0 min"


@pytest.mark.parametrize("title", ["Eleven Hours", "11 Hours"])
def test_a_running_time_like_the_title_beside_it_is_compared(title: str) -> None:
    module = _module(_running(_book(title=title), 240))

    assert _mismatch(module, f"Frank Herbert - {title} [11 Hours] M4B") == (
        "it runs 11 h 0 min, the book 4 h 0 min"
    )
    assert _mismatch(module, "Frank Herbert - [11 Hours] M4B") is None


@pytest.mark.parametrize("stated", ["The Chosen 1", "The Chosen I"])
def test_a_stated_title_that_fits_another_book_as_well_needs_a_person(stated: str) -> None:
    one = _book("one", "The Chosen One")
    chosen = _book("chosen", "The Chosen", series="The Chosen", position="1")

    assert _offered(
        _module(one, chosen),
        "The Chosen One [M4B]",
        key="one",
        author="Frank Herbert",
        title=stated,
    ) == (None, f"the indexer calls it {stated}")
    assert _offered(
        _module(one), "The Chosen One [M4B]", key="one", author="Frank Herbert", title=stated
    ) == (None, None)


def test_a_number_does_not_choose_between_books_of_two_stated_authors() -> None:
    one = _book("one", "The Chosen One", author="Ann Lee")
    chosen = _book("chosen", "The Chosen", author="Bob Ray", series="The Chosen", position="1")

    assert _offered(
        _module(one, chosen), "The Chosen 1 [M4B]", key="one", author="Ann Lee, Bob Ray"
    ) == (None, "the library has another book whose title fits the name as well")


def test_the_books_asin_also_settles_a_number_in_a_stated_title() -> None:
    module = _module(_book(title="Station Eleven", asin="B002V1OF70"))
    name = "Frank Herbert - Station 11 CD MP3"

    assert _offered(module, f"{name} B002V1OF70", title="Station 11 CD MP3") == (None, None)
    assert _offered(module, "Frank Herbert - Station Eleven MP3", title="Station 11 CD MP3") == (
        None,
        "the indexer calls it Station 11 CD MP3",
    )


@pytest.mark.parametrize(
    "name",
    [
        "George Orwell's 1984 [M4B]",
        "George Orwell’s 1984 (2024) [M4B]",
        "George Orwells 1984 [M4B]",
        "George Orwell - George Orwell's 1984 [M4B]",
    ],
)
def test_a_longer_written_title_rival_refuses_automatic_grab_for_the_shorter_book(
    name: str,
) -> None:
    adaptation = _running(
        _book(
            "adaptation",
            "George Orwell's 1984",
            author="George Orwell",
            narrator="Andrew Garfield",
            asin="B0CR55267T",
        ),
        213,
    )
    original = _running(
        _book(
            "original",
            "1984",
            author="George Orwell",
            narrator="Simon Prebble",
            asin="B002V19RO6",
        ),
        682,
    )
    module = _module(adaptation, original)

    assert _mismatch(module, name, "original") is None
    assert _refusal(module, name, "original") == (
        "the library has another book whose title fits the name better"
    )
    assert _refusal(module, name, "adaptation") is None


def test_a_longer_title_rival_yields_to_clear_evidence_for_the_shorter_book() -> None:
    adaptation = _running(
        _book(
            "adaptation",
            "George Orwell's 1984",
            author="George Orwell",
            narrator="Andrew Garfield",
            asin="B0CR55267T",
        ),
        213,
    )
    original = _running(
        _book(
            "original",
            "1984",
            author="George Orwell",
            narrator="Simon Prebble",
            asin="B002V19RO6",
        ),
        682,
    )
    module = _module(adaptation, original)

    assert _refusal(module, "George Orwell - 1984 [M4B]", "original") is None
    assert _refusal(module, "George Orwell's 1984 B002V19RO6 [M4B]", "original") is None
    assert _refusal(module, "George Orwell's 1984 [11h 22m] [M4B]", "original") is None
    assert _refusal(module, "George Orwell's 1984 read by Simon Prebble [M4B]", "original") is None


def test_stated_lead_narrator_uses_fits_and_settles_production_and_preference() -> None:
    initialed = _book("init", "Dune", narrator="Michael J. Sullivan", asin="B002V1OF70")
    module = _module(initialed)
    name = "Frank Herbert - Dune [M4B]"

    assert _offered(module, name, key="init", lead_narrator="Michael Sullivan") == (None, None)
    assert _offered(module, name, key="init", lead_narrator="M. Sullivan") == (None, None)
    assert _offered(module, name, key="init", lead_narrator="K. Sullivan") == (
        "the indexer credits K. Sullivan as narrator",
        None,
    )

    drama = replace(
        _book("drama", "Dune [Dramatized Adaptation]", narrator="Ann Lee", asin="B0DRAMA001"),
        publisher="GraphicAudio",
    )
    drama_module = _module(drama)
    assert _offered(drama_module, name, key="drama")[1] is not None
    for partial in ("A. Lee", "A Lee", "Ann L.", "Ann Ann"):
        assert _offered(drama_module, name, key="drama", lead_narrator=partial)[1] is not None
    assert _offered(drama_module, name, key="drama", lead_narrator="Ann Lee") == (None, None)
    assert _offered(drama_module, name, key="drama", asin="B0DRAMA001") == (None, None)

    plain_release = Release(name, "http://feed.invalid/1", protocol="usenet")
    stated_release = Release(
        name,
        "http://feed.invalid/2",
        protocol="usenet",
        lead_narrator="Michael J. Sullivan",
        abridged=False,
        asin="B002V1OF70",
    )
    coordinator = ClaimCoordinator((module,))
    (plain_claim,) = coordinator.resolve(name, scope=(initialed.target,), offered=plain_release)
    (stated_claim,) = coordinator.resolve(name, scope=(initialed.target,), offered=stated_release)
    assert module.claim_preference(stated_claim) > module.claim_preference(plain_claim)


def test_needs_release_nfo_and_needs_discovery_nfo() -> None:
    def needs(
        module: AudiobookModule,
        name: str,
        *,
        key: str = "dune",
        lead_narrator: str = "",
        runtime_minutes: int | None = None,
        asin: str = "",
    ) -> bool:
        release = Release(
            name,
            "http://feed.invalid/1",
            protocol="usenet",
            lead_narrator=lead_narrator,
            runtime_minutes=runtime_minutes,
            asin=asin,
        )
        claims = ClaimCoordinator((module,)).resolve(
            name, scope=(LibraryTarget("audiobook", key),), offered=release
        )
        (claim,) = claims
        return module.needs_release_nfo(claim, frozenset(claim.items), None)

    single = _module(_running(_book("dune", narrator="Scott Brick", asin="B002V1OF70"), 1262))
    assert needs(single, "Frank Herbert - Dune [M4B]") is True
    assert needs(single, "Frank Herbert - Dune read by Scott Brick [M4B]") is False
    assert needs(single, "Frank Herbert - Dune [M4B]", lead_narrator="Scott Brick") is False
    assert needs(single, "Frank Herbert - Dune [M4B]", lead_narrator="Simon Vance") is False
    assert needs(single, "Frank Herbert - Dune B002V1OF70 [M4B]") is False
    assert needs(single, "Frank Herbert - Dune [M4B]", asin="B002V1OF70") is False
    assert needs(single, "Frank Herbert - Dune [M4B] extra words") is False

    # No narrator on record, but runtime is known.
    no_narrator = _module(_running(_book("dune", narrator=""), 600))
    assert needs(no_narrator, "Frank Herbert - Dune [M4B]") is True
    assert needs(no_narrator, "Frank Herbert - Dune [10h 0m] [M4B]") is False
    assert needs(no_narrator, "Frank Herbert - Dune [M4B]", runtime_minutes=600) is False

    # Missing production flag can be settled by NFO.
    drama = replace(
        _book("drama", "Dune [Dramatized Adaptation]", narrator="Ann Lee", asin="B0DRAMA001"),
        publisher="GraphicAudio",
    )
    assert needs(_module(drama), "Frank Herbert - Dune [M4B]", key="drama") is True

    # Namesake discovery needs NFO until settled by narrator/runtime/abridged/ASIN.
    other = _running(_book("other", narrator="Simon Vance", asin="B0000547CO"), 480)
    pair = _module(_running(_book("dune", narrator="Scott Brick", asin="B002V1OF70"), 1262), other)
    coordinator = ClaimCoordinator((pair,))
    ambiguous = Release("Frank Herbert - Dune [M4B]", "http://feed.invalid/1", protocol="usenet")
    assert pair.needs_discovery_nfo(coordinator.resolve(ambiguous.title, offered=ambiguous)) is True
    settled = Release(
        "Frank Herbert - Dune [M4B]",
        "http://feed.invalid/1",
        protocol="usenet",
        asin="B002V1OF70",
    )
    assert pair.needs_discovery_nfo(coordinator.resolve(settled.title, offered=settled)) is False
    assert (
        pair.needs_discovery_nfo(coordinator.resolve("Frank Herbert - Dune B002V1OF70 [M4B]"))
        is False
    )


def test_a_production_tagged_longer_title_rival_still_blocks_the_shorter_book() -> None:
    adaptation = _book(
        "adaptation",
        "George Orwell's 1984",
        author="George Orwell",
        narrator="Full Cast",
    )
    original = _book("original", "1984", author="George Orwell", narrator="Simon Prebble")
    module = _module(adaptation, original)

    assert _refusal(module, "George Orwell's 1984 [M4B]", "original") == (
        "the library has another book whose title fits the name better"
    )


def test_a_stated_title_matching_a_longer_rival_respects_release_evidence() -> None:
    adaptation = _running(
        _book(
            "adaptation",
            "George Orwell's 1984",
            author="George Orwell",
            narrator="Andrew Garfield",
            asin="B0CR55267T",
        ),
        213,
    )
    original = _running(
        _book(
            "original",
            "1984",
            author="George Orwell",
            narrator="Simon Prebble",
            asin="B002V19RO6",
        ),
        682,
    )
    module = _module(adaptation, original)

    assert _offered(
        module,
        "George Orwell - 1984 [M4B]",
        key="original",
        title="George Orwell's 1984",
    ) == (None, "the indexer calls it George Orwell's 1984")
    assert _offered(
        module,
        "George Orwell - 1984 [11h 22m] [M4B]",
        key="original",
        title="George Orwell's 1984",
    ) == (None, None)
    assert _offered(
        module,
        "George Orwell - 1984 B002V19RO6 [M4B]",
        key="original",
        title="George Orwell's 1984",
    ) == (None, None)


def test_a_longer_rival_elsewhere_in_the_name_does_not_refuse_a_standalone_title() -> None:
    chronicles = _book("chronicles", "Dune Chronicles")
    dune = _book("dune", "Dune", series="Dune Chronicles")
    module = _module(chronicles, dune)

    assert _refusal(module, "Frank Herbert - Dune Chronicles - Dune [M4B]", "dune") is None


def test_leading_the_rival_remains_a_namesake() -> None:
    module = _module(_book("dune", "Dune"), _book("the-dune", "The Dune"))

    assert _refusal(module, "Frank Herbert - The Dune [M4B]", "dune") == (
        "the library has two recordings of this book; the name does not say which"
    )
