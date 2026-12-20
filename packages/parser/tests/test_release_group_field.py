"""Regression tests for gap G-1 (docs/divergences.md §6).

``parse_release_group(name)`` returned the group while ``parse(name).release_group``
was ``None`` on every path except anime, so the field and the companion function
disagreed for ordinary standard-TV and movie release names. No upstream-extracted
corpus group asserts ``ParsedRelease.release_group`` outside the anime/unicode
fixtures, which is why the defect was invisible to the corpus.

These are package tests, not corpus cases: the corpus is an extraction of upstream
fixtures and stays byte-identical to it. Expected values are what upstream's
``ParseTitle`` assigns — it calls ``ParseReleaseGroup(releaseTitle)`` once, for
every release shape — and match what our ported ``parse_release_group()`` already
returns for these names.
"""

from __future__ import annotations

import pytest

import solarr_parser as sp

STANDARD_EPISODE = [
    ("Show.Name.S01E01.720p.HDTV.x264-GROUP", "GROUP"),
    ("The.Series.Title.S04E13.720p.WEB-DL.AAC2.0.H.264-Cyphanix", "Cyphanix"),
    ("Series.Title.S01E05.Episode.Title.HDTV.x264-FiHTV", "FiHTV"),
    ("Series.Title.2011.S02E08.720p.HDTV.x264-IMMERSE", "IMMERSE"),
    ("Series.Title.S01E01.Pilot.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-EPSiLON", "EPSiLON"),
    ("Series.Title.S01E01E02.720p.HDTV.x264-DEMAND", "DEMAND"),
    ("Series.Title.S01.1080p.WEB-DL.DD5.1.H.264-NTb", "NTb"),
    ("The.Daily.Show.2015.03.09.Malala.Yousafzai.720p.CC.WEBRip.AAC2.0.x264-monkee", "monkee"),
    ("Series.Title.S01E01.1080p.AMZN.WEB-DL.DDP5.1.H.264-NTb.mkv", "NTb"),
]

MOVIE = [
    ("Some.Movie.2018.1080p.BluRay.x264-SPARKS", "SPARKS"),
    ("Some.Movie.2016.1080p.BluRay.DTS.x264-HDMaNiAcS", "HDMaNiAcS"),
    ("The.Movie.Title.2019.German.DL.1080p.BluRay.x264-EmpireHD", "EmpireHD"),
    ("Some.Movie.2012.Extended.Cut.1080p.BluRay.x264-GECKOS", "GECKOS"),
    ("Some.Movie.2020.2160p.WEB-DL.DDP5.1.Atmos.HDR.HEVC-EVO.mkv", "EVO"),
]

ANIME = [
    ("[HorribleSubs] Series Title - 01 [720p].mkv", "HorribleSubs"),
    ("[SubDESU]_Series_Title_-_01_(1280x720_x264-AAC)_[3ECFCB6A].mkv", "SubDESU"),
    (
        "[Tsundere] Series Title - 01 [BDRip h264 1920x1080 10bit FLAC][1234ABCD].mkv",
        "Tsundere",
    ),
]

# Names the upstream fixtures themselves pin as group-less (space-separated,
# `.mkv`-terminated, `[HTDV-720p]`) — the negative half is upstream-anchored too.
NO_GROUP = [
    "Series Title S01E01 720p HDTV x264 GROUP",
    "Series.Title.S02E01.720p.WEB-DL.DD5.1.H.264.mkv",
    "Series Title - S01E01 - Pilot [HTDV-720p]",
    "Some Movie 2018 1080p BluRay x264 SPARKS",
]


@pytest.mark.parametrize(("title", "expected"), STANDARD_EPISODE + MOVIE + ANIME)
def test_release_group_field_is_filled(title: str, expected: str) -> None:
    release = sp.parse(title)
    assert release is not None, f"parse() returned None for {title!r}"
    assert release.release_group == expected


@pytest.mark.parametrize("title", NO_GROUP)
def test_release_group_field_unset_when_name_states_none(title: str) -> None:
    release = sp.parse(title)
    assert release is not None, f"parse() returned None for {title!r}"
    assert release.release_group is None


@pytest.mark.parametrize(
    "title",
    [t for t, _ in STANDARD_EPISODE + MOVIE + ANIME] + NO_GROUP,
)
def test_field_agrees_with_companion_function(title: str) -> None:
    """The point of the fix: the field and ``parse_release_group()`` cannot disagree.

    Upstream assigns ``ReleaseGroup = ParseReleaseGroup(releaseTitle)`` once for
    every release shape; the facets may only refine it, never leave it unset.
    """
    release = sp.parse(title)
    assert release is not None
    if sp.parse_release_group(title) is not None:
        assert release.release_group is not None
