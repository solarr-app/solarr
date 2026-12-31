"""Upstream's own words for its resources, and what each one addresses.

Every string here is Sonarr's or Radarr's, not Solarr's, so it lives in the
compatibility package (ADR-0018 Decision 5) even though the store that enforces
it is storage. That inversion is what this module is for: it imports nothing —
not from ``solarr``, not from SQLAlchemy — so ``solarr.storage`` can depend on
it without depending on the surfaces, and no import cycle is closed. Keep it
that way; a single application import here would put the vocabulary back where
it came from.
"""

from __future__ import annotations

from dataclasses import dataclass

# Upstream spells its own resources, and each surface numbers each of them
# independently (ADR-0025 Decision 2). A typo'd resource must not open a silent
# new namespace, so nothing outside these two tuples is allocatable.
COMPAT_SURFACES: tuple[str, ...] = ("radarr", "sonarr")
# Every upstream application this host answers as. Readarr is answered for its
# indexers and connection test only, so it has no library and no compat ids.
ANSWERED_SURFACES: tuple[str, ...] = (*COMPAT_SURFACES, "readarr")
COMPAT_RESOURCES: tuple[str, ...] = (
    "series",
    "episode",
    "episodeFile",
    "movie",
    "movieFile",
    "qualityprofile",
    "customformat",
    "tag",
    "rootfolder",
    "qualitydefinition",
)


@dataclass(frozen=True, slots=True)
class CompatProjection:
    """One namespace of compatibility ids: a surface and a resource of it."""

    surface: str
    resource: str


def validated(surface: str, resource: str) -> CompatProjection:
    """The pair, or a refusal: an unknown spelling is never allocatable.

    This is the typo guard, and it is deliberately a function of the vocabulary
    rather than of the store — the store enforces it on every call, but what
    counts as a real resource is upstream's fact, not storage's.
    """

    if surface not in COMPAT_SURFACES:
        raise ValueError(f"unknown compatibility surface: {surface!r}")
    if resource not in COMPAT_RESOURCES:
        raise ValueError(f"unknown compatibility resource: {resource!r}")
    return CompatProjection(surface, resource)


# What each native library record is addressed as (ADR-0025 Decision 3). A movie
# projects onto its target rather than onto its edition items, so an edition has
# no id at all and a movie's file hangs off the target's projection.
SERIES = CompatProjection("sonarr", "series")
EPISODE = CompatProjection("sonarr", "episode")
EPISODE_FILE = CompatProjection("sonarr", "episodeFile")
MOVIE = CompatProjection("radarr", "movie")
MOVIE_FILE = CompatProjection("radarr", "movieFile")

FILE_PROJECTIONS: tuple[CompatProjection, ...] = (EPISODE_FILE, MOVIE_FILE)

# Which file resource a file gets is read off the projections that already
# exist rather than decided from the owner (ADR-0025 Decisions 3 and 6), and
# the two upstream applications disagree about where to look: Sonarr numbers
# the file of an *episode*, Radarr the file of a *movie*, which is a target.
# Each rule is therefore a pair — the projection that must already address the
# content, and the file projection it earns — split by what that projection is
# keyed on. Item-addressed rules are tried first: an item that is addressed in
# its own right owns its file.
FILE_BY_PROJECTED_ITEM: tuple[tuple[CompatProjection, CompatProjection], ...] = (
    (EPISODE, EPISODE_FILE),
)
FILE_BY_PROJECTED_TARGET: tuple[tuple[CompatProjection, CompatProjection], ...] = (
    (MOVIE, MOVIE_FILE),
)

# A root folder is the one library record both surfaces can address, numbered
# independently on each (ADR-0025 Decision 2): one surface's root folder 1 and
# the other's are unrelated directories that happen to share an integer, which
# is exactly what the slice 2.0 capture recorded — one surface's `/tv` and the
# other's `/movies` are both id 1.
SONARR_ROOT_FOLDER = CompatProjection("sonarr", "rootfolder")
RADARR_ROOT_FOLDER = CompatProjection("radarr", "rootfolder")

ROOT_FOLDER_PROJECTIONS: tuple[CompatProjection, ...] = (
    RADARR_ROOT_FOLDER,
    SONARR_ROOT_FOLDER,
)

# Which surface addresses a root folder is decided by what lives in it, so the
# rule is written as a pair per surface: the target projection whose presence
# under a folder makes that folder the surface's, and the folder projection it
# earns.
ROOT_FOLDER_BY_CONTENT: tuple[tuple[CompatProjection, CompatProjection], ...] = (
    (SERIES, SONARR_ROOT_FOLDER),
    (MOVIE, RADARR_ROOT_FOLDER),
)

# Unlike a root folder, a quality profile really does belong to both surfaces:
# every library row on either one carries a `qualityProfileId`, and the profile
# a target selects releases with is the same object whichever surface is
# asking. The two integers are still independent (ADR-0025 Decision 2).
QUALITY_PROFILE_PROJECTIONS: tuple[CompatProjection, ...] = (
    CompatProjection("radarr", "qualityprofile"),
    CompatProjection("sonarr", "qualityprofile"),
)

# Only video profiles project onto Sonarr and Radarr; other quality domains
# have no *arr surface and allocate no compat ids.
QUALITY_PROFILE_PROJECTIONS_BY_DOMAIN: dict[str, tuple[CompatProjection, ...]] = {
    "video": QUALITY_PROFILE_PROJECTIONS,
}

# The media kind each surface's application manages: series are Sonarr's and
# movies Radarr's. A surface's size limits and custom formats are that kind's
# (ADR-0048 Decision 3).
SURFACE_KINDS: dict[str, str] = {"radarr": "movie", "sonarr": "tv"}

# A custom format is the other configuration record both surfaces address: a
# profile's `formatItems` names formats on whichever surface is asking. Each
# surface lists only the formats judging its kind; the integers are
# independent (ADR-0025 Decision 2, ADR-0028 Decision 5).
CUSTOM_FORMAT_PROJECTIONS: tuple[CompatProjection, ...] = (
    CompatProjection("radarr", "customformat"),
    CompatProjection("sonarr", "customformat"),
)
