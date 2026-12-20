"""How a row names the items it is about: by label and name, ranges and sections."""

from __future__ import annotations

import pytest

from solarr.media import (
    ItemGroup,
    ItemPresentation,
    LibraryTarget,
    MediaItem,
    TargetPresentation,
    describe_items,
    item_summary,
)

SHOW = LibraryTarget("tv", "show")
NAMES = {"s01e02": "Good News About Hell"}


def _episode(season: int, number: int) -> ItemPresentation:
    key = f"s{season:02d}e{number:02d}"
    heading = "Specials" if season == 0 else f"Season {season}"
    return ItemPresentation(
        MediaItem(SHOW, key),
        key.upper(),
        (season, number),
        group=ItemGroup(heading, "season", season, heading, season),
        name=NAMES.get(key),
    )


EPISODES = tuple(
    _episode(season, number)
    # Out of order, as a module may present them: the reading follows ``ordering``.
    for season in (2, 1, 3, 4, 0)
    for number in (range(6, 0, -1) if season else (1,))
)


def _season(number: int) -> set[str]:
    return {e.item.key for e in EPISODES if e.ordering[0] == number}


@pytest.mark.parametrize(
    ("keys", "said"),
    (
        (set[str](), ""),
        ({"s01e02"}, "S01E02 · Good News About Hell"),
        ({"s01e03"}, "S01E03"),
        ({"s01e02", "s01e03"}, "S01E02, S01E03"),
        ({"s01e02", "s01e03", "s01e04", "s01e06"}, "S01E02–S01E04, S01E06"),
        (_season(2), "Season 2"),
        (_season(1) | _season(2), "Season 1, Season 2"),
        (_season(1) | _season(2) | _season(3), "Season 1–Season 3"),
        # A section's end and the next one's start are no run.
        ({"s01e05", "s01e06", "s02e01", "s02e02"}, "S01E05, S01E06, S02E01, S02E02"),
        (_season(1) | {"s02e01"}, "Season 1, S02E01"),
        # One special is an episode, not a whole section.
        ({"s00e01", "s01e01"}, "S00E01, S01E01"),
        ({"gone"}, "1 item"),
        ({"gone", "s01e02"}, "2 items"),
    ),
)
def test_items_are_named_by_what_a_reader_calls_them(keys: set[str], said: str) -> None:
    assert describe_items(EPISODES, keys) == said


def test_a_sentence_can_leave_the_name_out() -> None:
    assert describe_items(EPISODES, {"s01e02"}, names=False) == "S01E02"


def test_editions_are_listed_because_they_run_from_nothing_to_nothing() -> None:
    film = LibraryTarget("movie", "dune")
    editions = tuple(
        ItemPresentation(MediaItem(film, label), label, (index,))
        for index, label in enumerate(("Dune", "Extended", "Final Cut"))
    )
    assert (
        describe_items(editions, {"Dune", "Extended", "Final Cut"}) == "Dune, Extended, Final Cut"
    )


def test_a_title_that_is_its_one_item_is_not_named_twice() -> None:
    film = LibraryTarget("movie", "film")
    edition = ItemPresentation(MediaItem(film, "default"), "Film", (0,))
    cut = ItemPresentation(MediaItem(film, "cut"), "Director's Cut", (1,))
    presentation = TargetPresentation(film, "movie", "Film", "film", 2020, (edition, cut))

    assert item_summary(presentation, ("default",)) == ""
    assert item_summary(presentation, ("cut",)) == "Director's Cut"
