"""A release named only by a season's own title, with no numbering at all.

Upstream's ``ParseSeasonTitle``: anime season packs are often named after the
season (``[Group] Series Title Curse (BD 1080p)``), and only a library's
season-scoped title says which series and season that is. The reading is a
whole-season pack with no season number; the caller supplies the season.

This is not a recognizer behind the seam: a name with no numbering is not a
release the candidate parser reads (upstream's ``ParseTitle`` rejects it too),
so it never competes with one. A caller asks for it only when nothing else
reads the name.
"""

from __future__ import annotations

import re

from ._assemble import RawFacts
from ._title import normalize_title
from .types import Episodes, ParsedRelease

# Upstream ``AnimeSeasonReleaseMetadataRegex``: one bracketed group of
# metadata, innermost brackets only.
_METADATA_RE = re.compile(r"\[[^\[\]]+\]|\([^()]+\)|\{[^{}]+\}")
# An extra is not the season. Upstream's ``AnimeSpecialMarkerRegex`` names
# ``special|ova|ovd|ncop|nced`` anywhere in the name.
_SPECIAL_MARKER_RE = re.compile(r"\b(?:specials?|ova|ovd|ncop\d*|nced\d*)\b", re.IGNORECASE)
# The other extras fansub batches ship beside a season, which upstream would
# read as the season itself, are refused only in the bracketed metadata that
# comes off before matching (``[Group] Title Curse [Bonus]`` would otherwise
# read as the season). In the title text they are part of the title, which a
# library season must state whole to claim it, so a season named
# ``Bonus Stage`` or ``Vol. 2`` is still claimed.
_EXTRA_MARKER_RE = re.compile(
    r"\b(?:oad|sp\d+|movie|pv\d*|cm\d*|menu|recap|extras?|bonus|trailer|preview"
    r"|vol(?:ume)?\.?\s*\d+)\b",
    re.IGNORECASE,
)
_DUPLICATE_SPACES_RE = re.compile(r"\s{2,}")
_BRACKETS = frozenset("[](){}")


def parse_season_title(raw: str) -> ParsedRelease | None:
    facts = RawFacts(raw)
    release_title = facts.release_title
    if _SPECIAL_MARKER_RE.search(release_title) or any(
        _EXTRA_MARKER_RE.search(metadata) for metadata in _METADATA_RE.findall(release_title)
    ):
        return None
    title = _DUPLICATE_SPACES_RE.sub(" ", _METADATA_RE.sub(" ", release_title)).strip()
    # A bracket left over means the metadata did not come off cleanly, so
    # what remains is not a title.
    if not title or _BRACKETS & set(title):
        return None
    return ParsedRelease(
        release_title=release_title,
        title=title,
        title_without_year=title,
        normalized_title=normalize_title(title),
        quality=facts.quality,
        languages=facts.languages,
        release_group=facts.release_group,
        episodes=Episodes(is_full_season=True, is_season_title=True),
    )
