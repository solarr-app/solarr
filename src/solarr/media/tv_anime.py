"""Which series metadata describes as anime."""

from __future__ import annotations

from solarr.quality.languages import original_language
from solarr_parser import Language
from solarr_plugin_api import MetadataResult


def looks_like_anime(metadata: MetadataResult) -> bool:
    """Whether metadata names the series anime, or an animation made in Japanese.

    TVDB and TVmaze have a genre "Anime"; TMDB only says "Animation".
    """

    genres = {genre.strip().casefold() for genre in metadata.genres}
    return "anime" in genres or (
        "animation" in genres and original_language(metadata.original_language) is Language.JAPANESE
    )
