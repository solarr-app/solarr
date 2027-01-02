"""Reading a language stated outside a release name.

A leaf module: both custom formats and the media modules they import use it.
"""

from __future__ import annotations

from solarr_parser import Language


def original_language(stated: str) -> Language | None:
    """The language a metadata provider's ``original_language`` states, or a
    file's own tag.

    Providers state an ISO 639 code (TMDB, TVDB) or the English name (TVmaze).
    None when it is empty or a language the parser does not know.
    """

    name = stated.strip().casefold()
    if name in (Language.UNKNOWN, Language.ORIGINAL):
        return None
    try:
        return Language(name)
    except ValueError:
        return Language.from_iso639(name.replace("_", "-"))
