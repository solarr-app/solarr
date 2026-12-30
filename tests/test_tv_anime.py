"""Which series count as anime, from their metadata alone."""

from __future__ import annotations

import pytest

from solarr.media import MovieModule, TvModule
from solarr.media.audiobook import AudiobookModule
from solarr.media.tv_anime import looks_like_anime
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataResult


def _series(genres: tuple[str, ...], language: str) -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "A Series",
        (MetadataIdentifier("tvdb", "1"),),
        genres=genres,
        original_language=language,
    )


@pytest.mark.parametrize(
    ("genres", "language", "anime"),
    [
        (("Anime",), "", True),
        (("Drama", "ANIME"), "en", True),
        (("anime",), "Japanese", True),
        (("Animation",), "ja", True),
        (("animation",), "jpn", True),
        (("Comedy", "Animation"), "Japanese", True),
        (("Animation",), "en", False),
        (("Animation",), "", False),
        (("Drama",), "ja", False),
        ((), "ja", False),
        ((), "", False),
    ],
)
def test_anime_is_told_from_genre_and_language(
    genres: tuple[str, ...], language: str, anime: bool
) -> None:
    metadata = _series(genres, language)

    assert looks_like_anime(metadata) is anime
    assert TvModule("tv", ()).request_variant(metadata) == ("anime" if anime else None)


def test_movies_and_books_have_no_variants() -> None:
    metadata = _series(("Anime",), "ja")

    assert MovieModule("movie", ()).request_variant(metadata) is None
    assert AudiobookModule("audiobook", ()).request_variant(metadata) is None
