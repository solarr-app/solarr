"""Whether a series is anime, from its metadata alone."""

from __future__ import annotations

from solarr.quality.languages import original_language
from solarr_parser import Language
from solarr_plugin_api import MetadataResult

__all__ = ["looks_like_anime"]


def looks_like_anime(metadata: MetadataResult) -> bool:
    """The genre "Anime", or "Animation" made in Japanese."""

    genres = {genre.casefold() for genre in metadata.genres}
    return "anime" in genres or (
        "animation" in genres and original_language(metadata.original_language) is Language.JAPANESE
    )
