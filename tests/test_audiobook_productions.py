"""Dramatized and full-cast audiobooks against plain readings of the same book."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from solarr.host import WriteCoordinator
from solarr.library.writes import LibraryWriteService
from solarr.media import AudiobookModule, AudiobookRecord
from solarr.quality.definitions import DEFAULT_AUDIOBOOK_PROFILE
from solarr.storage.database import LibraryStore
from solarr.storage.quality import QualityProfileStore

from .test_audiobook_matching import (
    _book,
    _discovered,
    _mismatch,
    _module,
    _offered,
    _refusal,
    _running,
    _scoped,
)
from .test_library_writes import _audiobook_result, _engine

GRAPHIC = "GraphicAudio"


def _with_stated_title(
    module: AudiobookModule, name: str, key: str = "dune", *, title: str
) -> str | None:
    mismatch, refusal = _offered(module, name, key=key, title=title)
    return mismatch or refusal


def _recording(
    key: str = "dune",
    title: str = "Dune",
    *,
    narrators: tuple[str, ...] = ("Scott Brick",),
    publisher: str = "",
    aliases: tuple[str, ...] = (),
    author: str = "Frank Herbert",
    asin: str | None = None,
) -> AudiobookRecord:
    record = _book(key, title, narrator="", aliases=aliases, author=author, asin=asin)
    (edition,) = record.editions
    return replace(record, editions=(replace(edition, narrators=narrators),), publisher=publisher)


PLAIN = _recording()
#: Two people read this one in turns, or act it: nothing on record says.
UNKNOWN = _recording(narrators=("Scott Brick", "Simon Vance"))
DRAMATIZED = _recording("drama", "Dune [Dramatized Adaptation]", narrators=("Full Cast", "Ann Lee"))


@pytest.mark.parametrize(
    "stated",
    [
        "GraphicAudio",
        "Graphic Audio",
        "Dramatized",
        "Dramatised",
        "Dramatized Adaptation",
        "Full Cast",
        "Full-Cast Edition",
        "Audio Drama",
        "Radio Drama",
        "BBC Radio Dramatisation",
    ],
)
def test_a_stated_production_contradicts_a_plain_reading_and_leaves_an_unknown_to_a_person(
    stated: str,
) -> None:
    name = f"Frank Herbert - Dune ({stated}) [M4B]"

    assert (_mismatch(_module(PLAIN), name) or "").startswith("it is ")
    assert _mismatch(_module(UNKNOWN), name) is None
    assert (_refusal(_module(UNKNOWN), name) or "").startswith(
        "the library does not say this recording is "
    )


@pytest.mark.parametrize(
    "record",
    [
        _recording(publisher="Graphic Audio LLC", narrators=("Ann Lee", "Ben Ray")),
        _recording(publisher="GraphicAudio", narrators=("Ann Lee",)),
        _recording(title="Dune (GraphicAudio)"),
    ],
)
@pytest.mark.parametrize("stated", ["GraphicAudio", "Dramatized Adaptation", "Full Cast"])
def test_a_graphicaudio_recording_takes_what_such_a_production_is_called(
    record: AudiobookRecord, stated: str
) -> None:
    name = f"Frank Herbert - Dune [{stated}] [M4B]"

    assert _refusal(_module(record), name) is None
    assert _mismatch(_module(record), name) is None


@pytest.mark.parametrize(
    ("record", "accepted", "left"),
    [
        (_recording(title="Dune [Dramatized Adaptation]"), "Dramatised", "Full Cast"),
        (_recording(narrators=("Full Cast",)), "Full Cast", "GraphicAudio"),
        (
            _recording(aliases=("Dune: A Full-Cast BBC Radio Dramatisation",)),
            "Radio Drama",
            "GraphicAudio",
        ),
        (_recording(publisher="GraphicAudio"), "Dramatized", "Radio Drama"),
    ],
)
def test_only_the_production_on_record_is_taken_unasked(
    record: AudiobookRecord, accepted: str, left: str
) -> None:
    module = _module(record)

    assert _refusal(module, f"Frank Herbert - Dune ({accepted}) [M4B]") is None
    assert _mismatch(module, f"Frank Herbert - Dune ({left}) [M4B]") is None
    assert _refusal(module, f"Frank Herbert - Dune ({left}) [M4B]") is not None


@pytest.mark.parametrize(
    "credit",
    [
        "Various",
        "Cast",
        "Ann Lee, Ben Ray",
        "Ann Lee & Ben Ray",
        "Ann Lee with Ben Ray",
        "BBC Radio 4",
        "L.A. Theatre Works",
    ],
)
def test_a_credit_for_more_than_one_person_does_not_make_a_plain_reading(credit: str) -> None:
    module = _module(_recording(narrators=(credit,)))

    assert _mismatch(module, "Frank Herbert - Dune (Dramatized)") is None
    assert _refusal(module, "Frank Herbert - Dune (Dramatized)") is not None


@pytest.mark.parametrize("narrators", [(), ("Scott Brick", "Simon Vance"), ("Scott Brick",)])
def test_a_dramatized_release_goes_to_the_dramatized_one_of_two(narrators: tuple[str, ...]) -> None:
    module = _module(_recording(narrators=narrators), DRAMATIZED)

    for stated in ("Dramatized Adaptation", "Full Cast", "Full Cast Dramatized"):
        name = f"Frank Herbert - Dune ({stated}) [M4B]"
        assert _discovered(module, name) == ["drama"]
        assert _refusal(module, name, "drama") is None
        assert _mismatch(module, name) or _refusal(module, name)


@pytest.mark.parametrize("plain", [PLAIN, UNKNOWN])
def test_a_name_without_a_production_goes_to_the_other_of_two(plain: AudiobookRecord) -> None:
    module = _module(plain, DRAMATIZED)
    name = "Frank Herbert - Dune (Unabridged) [M4B]"

    assert _discovered(module, name) == ["dune"]
    assert _refusal(module, name) is None
    assert _refusal(module, name, "drama") == (
        "the name does not say it is dramatized and a full-cast production"
    )


def test_two_dramatized_recordings_are_left_to_a_person() -> None:
    module = _module(DRAMATIZED, _recording(title="Dune (Dramatized)"))
    name = "Frank Herbert - Dune [Dramatized] [M4B]"

    assert _discovered(module, name) == ["drama", "dune"]
    for key in ("dune", "drama"):
        assert "two recordings" in (_refusal(module, name, key) or "")


def test_a_name_without_a_production_is_taken_with_a_narrator_or_the_asin() -> None:
    record = _recording(
        narrators=("Ann Lee", "Frank Herbert"), publisher=GRAPHIC, asin="B0DRAMA001"
    )
    module = _module(record)

    assert _refusal(module, "Frank Herbert - Dune {Ann Lee} [M4B]") is None
    assert _refusal(module, "Frank Herbert - Dune B0DRAMA001 [M4B]") is None
    # The author is named in every name, so it does not say who reads it.
    assert _refusal(module, "Frank Herbert - Dune [M4B]") is not None


def test_read_by_a_full_cast_names_no_narrator() -> None:
    name = "Frank Herbert - Dune read by Full Cast [M4B]"
    acted = _module(_recording(narrators=("Ann Lee", "Ben Ray"), publisher=GRAPHIC))

    assert _mismatch(acted, name) is None
    assert _refusal(acted, name) is None
    assert _mismatch(_module(PLAIN), name) == "it is a full-cast production"
    assert _refusal(_module(UNKNOWN), name) is not None


def test_one_part_of_a_dramatization_must_be_named() -> None:
    title = "Dune (Part 1 of 2) (Dramatized Adaptation)"
    module = _module(_recording(title=title, publisher=GRAPHIC))

    assert _refusal(module, f"Frank Herbert - {title} [M4B]") is None
    assert _refusal(module, "Frank Herbert - Dune (GraphicAudio) [M4B]") == (
        "the name leaves out: part 1 of 2"
    )


@pytest.mark.parametrize(
    "bracket",
    [
        "(Part 1) [Dramatized]",
        "(Part One of Two) (Dramatized)",
        "(Book 1, Part 1 of 2) [Dramatized]",
        "(Dramatized Adaptation, Part 1 of 2)",
        "(1 of 2) [Dramatized]",
    ],
)
def test_a_part_is_known_however_the_title_writes_it(bracket: str) -> None:
    module = _module(_recording(title=f"Dune {bracket}", narrators=("Ann Lee", "Ben Ray")))

    for name in ("Dune (Dramatized) [M4B]", "Dune read by Ann Lee"):
        assert "leaves out: part" in (_refusal(module, f"Frank Herbert - {name}") or "")


@pytest.mark.parametrize("stated", ["(1 of 2)", "(Part 1 of 2)"])
@pytest.mark.parametrize("bracket", ["(1 of 2)", "(Part 1 of 2)"])
def test_a_release_goes_to_the_part_it_names(bracket: str, stated: str) -> None:
    first = _recording("first", f"Dune {bracket} [Dramatized Adaptation]", publisher=GRAPHIC)
    second = _recording("second", "Dune (Part 2 of 2) (Dramatized)", publisher=GRAPHIC)
    module = _module(first, second)
    name = f"Frank Herbert - Dune {stated} (GraphicAudio) [M4B]"

    assert _discovered(module, name) == ["first"]
    assert _refusal(module, name, "first") is None
    assert _refusal(module, name, "second") == "the name leaves out: part 2 of 2"


def test_the_books_own_asin_leaves_a_stated_production_to_a_person() -> None:
    module = _module(_recording(asin="B0DRAMA001"))
    name = "Frank Herbert - Dune (Full Cast) B0DRAMA001 [M4B]"

    assert _mismatch(module, name) is None
    assert _refusal(module, name) == (
        "the library does not say this recording is a full-cast production"
    )


def test_every_other_word_still_needs_an_explanation() -> None:
    name = "Frank Herbert - Dune (Dramatized Adaptation) Remix [M4B]"

    assert _refusal(_module(DRAMATIZED), name, "drama") == "the name also says: remix"


def test_a_search_leaves_out_a_bracketed_production() -> None:
    module = _module(DRAMATIZED)

    assert module.search_query(module.expand(DRAMATIZED.target)) == "Frank Herbert Dune"


@pytest.mark.parametrize(
    ("record", "title", "agrees"),
    [
        (PLAIN, "Dune", True),
        (PLAIN, "Dune (Dramatized)", False),
        (UNKNOWN, "Dune (Full Cast)", False),
    ],
)
def test_a_stated_title_that_names_a_production_contradicts_a_plain_name(
    record: AudiobookRecord, title: str, agrees: bool
) -> None:
    decided = _with_stated_title(_module(record), "Frank Herbert - Dune [M4B]", title=title)

    assert decided == (None if agrees else f"the indexer calls it {title}")


@pytest.mark.parametrize(
    ("title", "agrees"),
    [
        ("Dune", True),
        ("Dune [Dramatized Adaptation]", True),
        ("Dune (Part 1 of 2) (GraphicAudio)", True),
        ("Dune (Part 2 of 2) (GraphicAudio)", False),
        ("Dune (Radio Drama)", False),
    ],
)
def test_a_stated_title_must_fit_the_production_and_its_part(title: str, agrees: bool) -> None:
    module = _module(_recording(title="Dune (Part 1 of 2) [Dramatized]", publisher=GRAPHIC))
    name = "Frank Herbert - Dune (Part 1 of 2) (GraphicAudio) [M4B]"

    assert (_with_stated_title(module, name, title=title) is None) is agrees


def test_a_stated_title_does_not_state_the_production_for_the_name() -> None:
    name = "Frank Herbert - Dune [M4B]"

    assert "does not say it is" in (
        _with_stated_title(_module(DRAMATIZED), name, "drama", title="Dune (Dramatized)") or ""
    )


def test_a_plain_name_with_a_dramatized_stated_title_is_taken_for_neither_of_two() -> None:
    module = _module(PLAIN, DRAMATIZED)

    for key in ("dune", "drama"):
        assert (
            _with_stated_title(module, "Frank Herbert - Dune", key, title="Dune (Dramatized)")
            is not None
        )


@pytest.mark.parametrize(
    "stated",
    [
        "Part [1 hr 5 min]",
        "Part 1 & 2",
        "Part 1 and 2",
        "Part 1-2",
        "Part 1 + 2",
        "Part 1, 2",
        "(1 of 2) (2 of 2)",
        "Book 1 of 2",
        "CD 1 of 2",
    ],
)
def test_another_number_does_not_state_the_part(stated: str) -> None:
    for bracket in ("(Part 1 of 2)", "(Part 1)"):
        record = _recording(title=f"Dune {bracket} (Dramatized)", publisher=GRAPHIC)
        name = f"Frank Herbert - Dune (GraphicAudio) {stated}"
        for position in ("1", "2"):
            placed = replace(record, series="Dune Chronicles", series_position=position)
            assert _refusal(_module(placed), name) is not None


@pytest.mark.parametrize("stated", ["Part One of Two", "Part I of II", "Part 1 of 2"])
def test_a_part_may_be_numbered_in_any_way(stated: str) -> None:
    module = _module(_recording(title="Dune (Part 1 of 2) (Dramatized)", publisher=GRAPHIC))

    assert _refusal(module, f"Frank Herbert - Dune ({stated}) (GraphicAudio) [M4B]") is None


def test_the_running_time_does_not_stand_in_for_the_production() -> None:
    module = _module(_running(PLAIN, 1262), _running(DRAMATIZED, 420))
    plain, acted = "Frank Herbert - Dune [21h 2m]", "Frank Herbert - Dune [7h 0m]"

    assert _discovered(module, plain) == ["dune"]
    assert _refusal(module, plain) is None
    assert _mismatch(module, acted) is not None
    assert _refusal(module, acted, "drama") is not None
    assert _refusal(module, f"{acted} (GraphicAudio)", "drama") is not None
    assert _refusal(module, f"{acted} (Dramatized)", "drama") is None


def test_a_numbered_title_loses_its_production_bracket_too() -> None:
    module = _module(_recording(title="Dune 2 [Dramatized Adaptation]", narrators=("Full Cast",)))

    for number in ("2", "II", "Two"):
        assert _refusal(module, f"Frank Herbert - Dune {number} (Full Cast) [M4B]") is None


@pytest.mark.parametrize("narrators", [("Ann Lee",), ("Ann Lee", "Ben Ray")])
def test_a_production_of_the_first_book_is_not_the_numbered_title(
    narrators: tuple[str, ...],
) -> None:
    """The library having a plain "The Chosen" does not rule its dramatization out."""

    first = replace(
        _recording("first", "The Chosen", narrators=narrators), series="Chosen", series_position="1"
    )
    module = _module(first, _recording("one", "The Chosen One", publisher=GRAPHIC))
    name = "Frank Herbert - The Chosen 1 (GraphicAudio) [M4B]"

    assert "another book" in (_refusal(module, name, "one") or "")
    assert "one" not in _discovered(module, name)
    spelled = "Frank Herbert - The Chosen One (GraphicAudio) [M4B]"
    assert _refusal(module, spelled, "one") is None


def test_a_narrator_inside_the_title_does_not_state_the_production() -> None:
    module = _module(
        _recording(
            title="Paul Atreides Speaks", narrators=("Paul Atreides", "Ann Lee"), publisher=GRAPHIC
        )
    )

    assert _refusal(module, "Frank Herbert - Paul Atreides Speaks [M4B]") is not None
    assert _refusal(module, "Frank Herbert - Paul Atreides Speaks {Ann Lee} [M4B]") is None


@pytest.mark.parametrize("credit", ["performed by Full Cast", "- Narrator: Full Cast"])
def test_every_credit_may_name_a_full_cast(credit: str) -> None:
    name = f"Frank Herbert's Dune {credit}"

    assert _refusal(_module(DRAMATIZED), name, "drama") is None
    assert _mismatch(_module(PLAIN), name) == "it is a full-cast production"


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Rocky II", "Rocky (2 of 2)"),
        ("Rocky II [Dramatized Adaptation]", "Rocky (2 of 2)"),
        ("Rocky II", "Rocky 2/2"),
        ("The Chosen One", "The Chosen (1 of 2)"),
        ("The Chosen One", "The Chosen 1 of 2"),
        ("Rocky", "Rocky (2 of 2)"),
        ("Rocky", "Rocky 2/2"),
    ],
)
@pytest.mark.parametrize("publisher", ["", GRAPHIC])
def test_one_part_is_not_the_book_its_number_would_complete(
    title: str, name: str, publisher: str
) -> None:
    record = replace(
        _recording(title=title, publisher=publisher), series="Saga", series_position="2"
    )
    production = " (GraphicAudio)" if publisher else ""

    module, release = _module(record), f"Frank Herbert - {name}{production} [M4B]"

    if title == "Rocky":
        assert "one part of the book" in (_refusal(module, release) or "")
    else:
        assert _scoped(module, release) is None


def test_a_numbered_part_in_the_title_itself_is_the_title() -> None:
    module = _module(_recording(title="Henry IV, Part Two"))

    for name in ("Henry IV, Part Two", "Henry IV Part 2", "Henry 4 Part II"):
        assert _refusal(module, f"Frank Herbert - {name} [M4B]") is None


def test_a_full_cast_credit_does_not_hide_the_other_production() -> None:
    module = _module(
        _recording(narrators=("Full Cast",)),
        _recording("drama", narrators=("Ann Lee", "Ben Ray"), publisher=GRAPHIC),
    )
    both = "Frank Herbert - Dune (GraphicAudio) (Full Cast) [M4B]"

    assert _discovered(module, both) == ["drama"]
    assert _refusal(module, both, "drama") is None
    for key in ("dune", "drama"):
        name = "Frank Herbert - Dune (Full Cast) [M4B]"
        assert _mismatch(module, name, key) is None
        assert "two recordings" in (_refusal(module, name, key) or "")


def test_a_part_is_told_from_the_whole_production() -> None:
    module = _module(
        _recording(title="Dune (Part 1) [Dramatized]", publisher=GRAPHIC),
        _recording("whole", publisher=GRAPHIC),
    )
    part, whole = (
        f"Frank Herbert - Dune {one} [M4B]" for one in ("(Part 1) (Dramatized)", "(Dramatized)")
    )

    assert (_discovered(module, part), _refusal(module, part)) == (["dune"], None)
    assert (_discovered(module, whole), _refusal(module, whole, "whole")) == (["whole"], None)


def test_a_release_that_none_takes_is_shown_for_every_recording() -> None:
    parts = [
        _recording(f"part{n}", f"Dune (Part {n}) [Dramatized]", narrators=("Ann Lee", "Ben Ray"))
        for n in (1, 2)
    ]

    assert _discovered(_module(PLAIN, *parts), "Frank Herbert - Dune {Ann Lee} [M4B]") == [
        "dune",
        "part1",
        "part2",
    ]


def test_a_title_of_several_parts_does_not_take_one() -> None:
    module = _module(_recording(title="Dune (Part 1 & 2) [Dramatized]", publisher=GRAPHIC))

    assert _refusal(module, "Frank Herbert - Dune (Part 1) (GraphicAudio) [M4B]") is not None


def test_a_production_word_does_not_complete_another_title() -> None:
    module = _module(_recording(title="The Cast", publisher=GRAPHIC))

    assert _refusal(module, "Frank Herbert - The Full Cast [M4B]") == "the name also says: full"
    assert _refusal(module, "Frank Herbert - The Cast (GraphicAudio) [M4B]") is None


@pytest.mark.parametrize("part", ["(2 of 2)", "(2/2)", "[02/02]", "(Part 2 of 2)"])
@pytest.mark.parametrize("position", ["", "2"])
def test_a_part_does_not_also_complete_the_title_of_another_book(part: str, position: str) -> None:
    title = "{} (Part 2 of 2) [Dramatized Adaptation]"
    second = replace(
        _recording("second", title.format("Rocky II"), publisher=GRAPHIC),
        series="Saga",
        series_position=position,
    )
    module = _module(second, _recording("first", title.format("Rocky"), publisher=GRAPHIC))
    name = f"Frank Herbert - Rocky {part} (GraphicAudio) [M4B]"

    assert _discovered(_module(second), name) == []
    assert _discovered(module, name) == ["first"]
    assert _refusal(module, name, "first") is None
    both = f"Frank Herbert - Rocky 2 {part} (GraphicAudio) [M4B]"
    assert _discovered(module, both) == ["second"]
    assert _refusal(module, both, "second") is None


@pytest.mark.parametrize(
    ("title", "series", "position", "name"),
    [
        ("Dune", "Saga", "6", "Dune (Saga 6 of 6)"),
        ("Henry IV, Part Two", "Saga", "2", "Henry IV Part 2 (2)"),
        ("The Reckoning", "Henry Part 1", "2", "The Reckoning (Henry Part 1, Book 2)"),
    ],
)
def test_the_count_of_a_series_is_no_part(
    title: str, series: str, position: str, name: str
) -> None:
    record = replace(_recording(title=title), series=series, series_position=position)

    assert _refusal(_module(record), f"Frank Herbert - {name} [M4B]") is None


def test_a_production_beside_one_in_the_title_is_explained() -> None:
    module = _module(_recording(title="Dune GraphicAudio", publisher=GRAPHIC))

    assert _refusal(module, "Frank Herbert - Dune GraphicAudio (Full Cast) [M4B]") is None


def test_a_refresh_that_states_the_publisher_tells_the_production(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        QualityProfileStore(engine).add(DEFAULT_AUDIOBOOK_PROFILE)
        library = LibraryStore(engine=engine)
        service = LibraryWriteService(engine, WriteCoordinator())
        now = datetime(2026, 12, 28, tzinfo=UTC)
        plain = _audiobook_result("com", "B0DRAMA001", narrators=("Ann Lee", "Ben Ray"))
        added = service.add_audiobook(
            plain,
            owner="audiobook",
            provider_instance_key="audible",
            refreshed=now,
            root_folder_key="/media",
            profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
            path="/media/Frank Herbert/Dune",
        )
        assert library.audiobook_record(added.target) == added
        name = "Frank Herbert - Dune (GraphicAudio) [M4B]"
        key = added.target.key
        assert _refusal(library.audiobook_module("audiobook"), name, key) is not None

        acted = replace(plain, publisher="Graphic Audio LLC")
        service.refresh_audiobook(added.target, lambda *_: ("audible", acted), now)

        # The module held from before the refresh is not the one answering.
        assert _refusal(library.audiobook_module("audiobook"), name, key) is None
    finally:
        engine.dispose()
