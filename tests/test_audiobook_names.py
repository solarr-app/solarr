"""What Solarr makes of an audiobook release name's facts.

What a name states is tested in the parser, by ``corpus/audiobook/``.
"""

from __future__ import annotations

import pytest

from solarr.media._audiobook_names import read_release_name
from solarr.media.audiobook import AudiobookReading, AudiobookReleaseReader


@pytest.mark.parametrize(
    ("name", "quality"),
    [
        ("Dune by Frank Herbert [ENG / M4B] [VIP]", "m4b-standard"),
        ("Frank Herbert - Dune (Unabridged) [MP3] [64 Kbps]", "mp3-low"),
        ("Dune by Frank Herbert [M4B] [128 Kbps]", "m4b-high"),
        ("Frank.Herbert.Dune.2007.MP3.192kbps.READ.BY.Scott.Brick-GRP", "mp3-high"),
        ("Frank Herbert - Dune FLAC PROPER", "flac"),
        ("Dune by Frank Herbert", "unknown"),
        ("Dune by Frank Herbert [GER / MP3]", "mp3-standard"),
        ("Dune (Abridged) by Frank Herbert [M4A]", "aac-standard"),
        ("Dune by Frank Herbert [AAC]", "aac-standard"),
        ("Dune by Frank Herbert [Opus]", "aac-standard"),
        ("Dune by Frank Herbert [OGG]", "aac-standard"),
        ("Dune by Frank Herbert [WMA]", "unknown"),
        # The lowest of several, so that none is over-claimed.
        ("Dune by Frank Herbert [M4B / MP3]", "mp3-standard"),
        ("Dune by Frank Herbert [FLAC / WMA]", "unknown"),
        ("Dune by Frank Herbert [MP3] [192 kbps] [64 kbps]", "mp3-low"),
    ],
)
def test_grades_the_formats_and_bitrates_a_name_states(name: str, quality: str) -> None:
    reading = read_release_name(name)
    assert reading is not None
    assert reading.quality == quality


def test_the_reader_carries_the_name_reading() -> None:
    reader = AudiobookReleaseReader()
    title = "Frank.Herbert.Dune.MP3.192kbps-GRP"
    reading = reader.parse_title(title)
    assert reading is not None
    assert (reading.quality_definition_id, reading.release_group) == ("mp3-high", "GRP")
    assert isinstance(reading.detail, AudiobookReading)
    assert reading.detail.name == read_release_name(title)
    assert reader.parse_candidates(title) == (reading,)
    assert reader.parse_with_context(title, "Dune") == (reading,)
    assert reader.release_group(title) == "GRP"
    assert reader.fallback_candidates(title) == ()
