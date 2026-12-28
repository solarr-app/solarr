from __future__ import annotations

from datetime import date

import pytest

from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataCandidate,
    MetadataCollection,
    MetadataCredit,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)


def test_audiobook_metadata_models_validate_and_default() -> None:
    identifier = MetadataIdentifier("audible", "B08G9PRS1K")
    series_id = MetadataIdentifier("audible", "B07H2D1W3F")
    collection = MetadataCollection("The Lord of the Rings", series_id, position="1")
    default_collection = MetadataCollection("Standalone Series", series_id)
    assert default_collection.position == ""

    candidate = MetadataCandidate(
        MetadataKind.AUDIOBOOK,
        identifier,
        "The Fellowship of the Ring",
        year=2021,
        authors=("J. R. R. Tolkien",),
        narrators=("Andy Serkis",),
        abridged=False,
    )
    assert candidate.kind is MetadataKind.AUDIOBOOK
    assert candidate.kind.value == "audiobook"
    assert candidate.authors == ("J. R. R. Tolkien",)
    assert candidate.narrators == ("Andy Serkis",)
    assert candidate.abridged is False

    default_candidate = MetadataCandidate(
        MetadataKind.MOVIE,
        MetadataIdentifier("tmdb", "120"),
        "The Fellowship of the Ring",
    )
    assert default_candidate.authors == ()
    assert default_candidate.narrators == ()
    assert default_candidate.abridged is None

    credits = (
        MetadataCredit("author", "J. R. R. Tolkien"),
        MetadataCredit("narrator", "Andy Serkis"),
    )
    result = MetadataResult(
        MetadataKind.AUDIOBOOK,
        "The Fellowship of the Ring",
        (identifier,),
        year=2021,
        runtime_minutes=1358,
        collection=collection,
        credits=credits,
        publisher="HarperAudio",
        release_date=date(2021, 9, 16),
        abridged=False,
    )
    assert result.credits == credits
    assert result.publisher == "HarperAudio"
    assert result.release_date == date(2021, 9, 16)
    assert result.abridged is False
    assert result.collection == collection

    default_result = MetadataResult(
        MetadataKind.MOVIE,
        "The Fellowship of the Ring",
        (MetadataIdentifier("tmdb", "120"),),
    )
    assert default_result.credits == ()
    assert default_result.publisher == ""
    assert default_result.release_date is None
    assert default_result.abridged is None

    with pytest.raises(AttributeError):
        credits[0].name = "Other"  # ty: ignore[invalid-assignment] -- asserts immutability
    with pytest.raises(ValueError, match="non-blank"):
        MetadataCredit(" ", "Andy Serkis")
    with pytest.raises(ValueError, match="non-blank"):
        MetadataCredit("narrator", "   ")

    episode = EpisodeMetadata(MetadataIdentifier("tvdb", "1"), 1, 1, "Pilot")
    with pytest.raises(ValueError, match="movie metadata cannot contain episodes"):
        MetadataResult(
            MetadataKind.MOVIE, "Film", (MetadataIdentifier("tmdb", "1"),), episodes=(episode,)
        )
    with pytest.raises(ValueError, match="audiobook metadata cannot contain episodes"):
        MetadataResult(MetadataKind.AUDIOBOOK, "Book", (identifier,), episodes=(episode,))
