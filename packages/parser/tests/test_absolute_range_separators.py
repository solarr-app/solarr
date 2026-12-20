"""Regression tests for gap G-2 (docs/divergences.md §6).

``[Group] Show - 01 to 02 [720p].mkv`` parsed as title ``Show - 01 to`` with a
single absolute number ``2``: ``_episodes.py`` knew ``to`` as a range separator
(``1x01 to 10``) while ``_absolute.py`` knew only ``-`` and ``~``. Batch anime
releases state their range either way, so the two modules disagreed about the
same word.

These are package tests, not corpus cases: the corpus is a byte-faithful
extraction of upstream's fixtures and gains nothing from us. Expected values are
what the already-passing symbol forms of the very same names produce — a ``to``
range is the same statement spelled with a word, so ``- 01 to 12`` must read as
``- 01 - 12`` does.

The negatives are load-bearing. ``Series Title - S06E13 - 5 to 9 [DVD]`` is a
real corpus case whose *episode title* is "5 to 9"; the zero-padding rule that
keeps ``Series 2 - 05`` from reading as a range is what keeps it out of this
one's way too.
"""

from __future__ import annotations

import pytest

import solarr_parser as sp

# Each entry: a batch release name and the absolute numbers it states. The
# ``to``, ``-`` and ``~`` spellings of one name are listed side by side, because
# the point of the fix is that they cannot disagree.
BATCH_RANGES = [
    ("[HorribleSubs] Series Title - 01 to 12 [720p].mkv", tuple(range(1, 13))),
    ("[HorribleSubs] Series Title - 01 - 12 [720p].mkv", tuple(range(1, 13))),
    ("[HorribleSubs] Series Title - 01 ~ 12 [720p].mkv", tuple(range(1, 13))),
    ("[Erai-raws] Series Title - 01 to 24 [1080p][Multiple Subtitle]", tuple(range(1, 25))),
    ("[Erai-raws] Series Title - 01 - 24 [1080p][Multiple Subtitle]", tuple(range(1, 25))),
    ("[Judas] Series Title - 01 to 13 (BD 1080p x265 10bit AAC).mkv", tuple(range(1, 14))),
    ("[Group] Show - 01 to 02 [720p].mkv", (1, 2)),
    ("[Group] Show - 01 - 02 [720p].mkv", (1, 2)),
]

# ``to`` is a word in a release name, so its case is not meaningful.
CASE_VARIANTS = [
    ("[Group] Show - 01 TO 03 [1080p].mkv", (1, 2, 3)),
    ("[Group] Show - 01 To 03 [1080p].mkv", (1, 2, 3)),
]


@pytest.mark.parametrize(("title", "expected"), BATCH_RANGES + CASE_VARIANTS)
def test_absolute_range_expands(title: str, expected: tuple[int, ...]) -> None:
    release = sp.parse(title)
    assert release is not None, f"parse() returned None for {title!r}"
    assert release.episodes is not None
    assert release.episodes.absolute_numbers == expected


@pytest.mark.parametrize(("title", "expected"), BATCH_RANGES + CASE_VARIANTS)
def test_absolute_range_separator_is_not_left_in_the_title(
    title: str, expected: tuple[int, ...]
) -> None:
    """The separator and both numbers belong to the marker, never to the title."""
    del expected
    release = sp.parse(title)
    assert release is not None
    assert release.title in {"Series Title", "Show"}


def test_to_and_dash_spellings_agree() -> None:
    """One name, three separators, one reading."""
    readings: set[tuple[int, ...]] = set()
    for separator in ("to", "-", "~"):
        release = sp.parse(f"[HorribleSubs] Series Title - 01 {separator} 12 [720p].mkv")
        assert release is not None and release.episodes is not None
        readings.add(release.episodes.absolute_numbers)
    assert readings == {tuple(range(1, 13))}


# ``1x01 to 10`` — the spelling ``_episodes.py`` already understood, pinned so the
# shared vocabulary does not regress the standard-numbering half.
STANDARD_RANGES = [
    ("Big Time Rush 1x01 to 10 480i DD2 0 Sianto", (1,), tuple(range(1, 11))),
    ("Series Title 1x01 to 03 720p HDTV x264", (1,), (1, 2, 3)),
]


@pytest.mark.parametrize(("title", "seasons", "numbers"), STANDARD_RANGES)
def test_standard_to_range_still_expands(
    title: str, seasons: tuple[int, ...], numbers: tuple[int, ...]
) -> None:
    release = sp.parse(title)
    assert release is not None, f"parse() returned None for {title!r}"
    assert release.episodes is not None
    assert release.episodes.seasons == seasons
    assert release.episodes.numbers == numbers


# ``to`` between two numbers is not always a range: an episode title may simply
# contain one. Both of these are real corpus cases (sonarr
# ``single_episode_parser_fixture`` / ``path_parser_fixture``) and must keep
# reading as the single episode their ``S06E13`` marker states.
NOT_A_RANGE = [
    "Series Title - S06E13 - 5 to 9 [DVD]",
    "Series Title - S06E13 - 5 to 9 - 720p BluRay.mkv",
]


@pytest.mark.parametrize("title", NOT_A_RANGE)
def test_to_in_an_episode_title_is_not_a_range(title: str) -> None:
    release = sp.parse(title)
    assert release is not None, f"parse() returned None for {title!r}"
    assert release.episodes is not None
    assert release.episodes.seasons == (6,)
    assert release.episodes.numbers == (13,)


def test_unpadded_numbers_do_not_form_an_absolute_range() -> None:
    """The zero-padding guard applies to ``to`` exactly as it does to ``-``:
    ``Series 2 - 05`` is a season-and-episode statement, not a batch."""
    for separator in ("to", "-"):
        release = sp.parse(f"[Group] Series 2 {separator} 5 [720p].mkv")
        assert release is not None
        assert release.episodes is not None
        assert release.episodes.absolute_numbers != (2, 3, 4, 5)
