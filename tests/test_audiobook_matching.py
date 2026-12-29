"""Which audiobook a release name is, and whether it is taken unasked."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from solarr.api import create_app
from solarr.availability import AvailabilityGate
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
from solarr.routes.kernel import Runtime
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
        ("Dune: Books 1-6 by Frank Herbert", "books 6"),
        ("Dune Saga Books by Frank Herbert", "saga books"),
        ("Dune (Dune Chronicles, Book 2) by Frank Herbert", "book 2"),
        ("Dune Complete by Frank Herbert", "complete"),
        ("Frank Herbert - Dune Part 1", "part"),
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


def _offered(
    module: AudiobookModule,
    name: str,
    *,
    key: str = "dune",
    author: str = "",
    title: str = "",
    languages: tuple[str, ...] = (),
) -> tuple[str | None, str | None]:
    """The mismatch and the refusal of a release its indexer says more about."""

    release = Release(
        name,
        "http://feed.invalid/1",
        protocol="torrent",
        author=author,
        book_title=title,
        languages=languages,
    )
    claims = ClaimCoordinator((module,)).resolve(
        name, scope=(LibraryTarget("audiobook", key),), offered=release
    )
    (claim,) = claims
    items = frozenset(claim.items)
    return module.claim_mismatch(claim, items), module.claim_refusal(claim, items, TODAY)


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
