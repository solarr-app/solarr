"""Dramatized and full-cast audiobooks against plain readings of the same book."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from solarr.host import WriteCoordinator
from solarr.library_writes import LibraryWriteService
from solarr.media import AudiobookRecord
from solarr.quality import DEFAULT_AUDIOBOOK_PROFILE
from solarr.storage import LibraryStore, QualityProfileStore

from .test_audiobook_matching import _book, _discovered, _mismatch, _module, _refusal
from .test_library_writes import _audiobook_result, _engine

GRAPHIC = "GraphicAudio"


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
    name = "Frank Herbert - Dune (Dramatized Adaptation) Omnibus [M4B]"

    assert _refusal(_module(DRAMATIZED), name, "drama") == "the name also says: omnibus"


def test_a_search_leaves_out_a_bracketed_production() -> None:
    module = _module(DRAMATIZED)

    assert module.search_query(module.expand(DRAMATIZED.target)) == "Frank Herbert Dune"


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
